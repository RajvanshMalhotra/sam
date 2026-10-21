package ai.sam.app.media

import ai.sam.app.core.SamState
import ai.sam.app.net.PhoneResult
import android.app.SearchManager
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.media.MediaMetadata
import android.media.browse.MediaBrowser
import android.media.session.MediaController
import android.media.session.MediaSessionManager
import android.media.session.PlaybackState
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.provider.MediaStore
import android.service.media.MediaBrowserService

/**
 * Plays a song in their music app, the way voice assistants do: through the app's own media session
 * ("play from search"), so it plays without the app coming up over Maps. Only when the app has no session is it
 * opened with the search, then told to play once its session appears.
 *
 * Opening alone wasn't enough (2026-10-21, a tester's phone): Spotify opened on its search and played nothing,
 * and from the background Android sometimes blocked it from opening at all.
 */
object MusicPlayer {
    private const val PREFS = "sam"
    private const val LISTENED = "music_listened"
    private val main = Handler(Looper.getMainLooper())

    /** The app that last got a song, for the car screen's "Playing … on Spotify". */
    @Volatile var lastApp: String? = null
        private set

    /** Done (null), or why not at once; [later] hears if it didn't play after all. */
    fun play(context: Context, query: String, asked: String?, later: (PhoneResult) -> Unit): PhoneResult? {
        val app = context.applicationContext
        val installed = playable(app)
        val named = MusicApps.named(asked)
        if (named != null && named.pkg !in installed) return PhoneResult("play", "no_app", app = named.name)
        val pkg = MusicApps.choose(asked, installed, listened(app), sessions(app).map { it.packageName })
            ?: return PhoneResult("play", "no_app")
        val name = MusicApps.name(pkg) ?: label(app, pkg)
        lastApp = name
        SamState.log("music: $query in $name")
        main.post {      // media browsers and controllers call back on the main thread
            val session = sessions(app).firstOrNull { it.packageName == pkg }
            if (session != null) {
                val before = session.title()
                session.search(query)
                main.postDelayed({ if (!session.took(before)) open(app, pkg, query, name, later) }, CHECK_MS)
            } else {
                browse(app, pkg, query) { open(app, pkg, query, name, later) }
            }
        }
        return null
    }

    private fun MediaController.search(query: String) = transportControls.playFromSearch(query, Bundle())

    private fun MediaController.playing() = playbackState?.state.let {
        it == PlaybackState.STATE_PLAYING || it == PlaybackState.STATE_BUFFERING || it == PlaybackState.STATE_CONNECTING
    }

    private fun MediaController.title() = metadata?.getString(MediaMetadata.METADATA_KEY_TITLE)

    /** Asked through a session it already had: playing, and something else than before, or the app didn't take it. */
    private fun MediaController.took(before: String?) = playing() && (before == null || title() != before)

    /**
     * No session: connect to the app's media browser, which starts the app in the background with its session.
     * Apps that browse only for their own partners (Spotify does) refuse; then it's opened.
     */
    private fun browse(app: Context, pkg: String, query: String, otherwise: () -> Unit) {
        val service = app.packageManager.queryIntentServices(
            Intent(MediaBrowserService.SERVICE_INTERFACE).setPackage(pkg), 0).firstOrNull()?.serviceInfo
            ?: return otherwise()
        var settled = false
        lateinit var browser: MediaBrowser
        fun give(up: Boolean) {
            if (settled) return
            settled = true
            if (up) { runCatching { browser.disconnect() }; otherwise() }
        }
        browser = MediaBrowser(app, ComponentName(service.packageName, service.name), object : MediaBrowser.ConnectionCallback() {
            override fun onConnected() {
                if (settled) return
                settled = true
                val c = MediaController(app, browser.sessionToken)
                val before = c.title()
                c.search(query)
                main.postDelayed({
                    val ok = c.took(before)
                    runCatching { browser.disconnect() }
                    if (!ok) otherwise()
                }, CHECK_MS)
            }
            override fun onConnectionFailed() = give(true)
            override fun onConnectionSuspended() = give(true)
        }, null)
        main.postDelayed({ give(true) }, CONNECT_MS)
        try { browser.connect() } catch (e: Exception) { give(true) }
    }

    /**
     * Opened with the search (some apps play it straight away), then, once its session is up, told to play it
     * unless it already is. If it never plays, Sam says so.
     */
    private fun open(app: Context, pkg: String, query: String, name: String, later: (PhoneResult) -> Unit) {
        val search = Intent(MediaStore.INTENT_ACTION_MEDIA_PLAY_FROM_SEARCH)
            .putExtra(SearchManager.QUERY, query)
            .putExtra(MediaStore.EXTRA_MEDIA_FOCUS, "vnd.android.cursor.item/*")
            .setPackage(pkg)
        val intent = search.takeIf { it.resolveActivity(app.packageManager) != null }
            ?: app.packageManager.getLaunchIntentForPackage(pkg) ?: return later(PhoneResult("play", "no_app", app = name))
        val before = SamState.nowPlaying.value?.title
        try {
            app.startActivity(intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        } catch (e: Exception) {
            SamState.log("music: couldn't open $name: ${e.message}")
            return later(PhoneResult("play", "failed", app = name))
        }
        if (!canSeeSessions(app)) return              // can't tell; the app opened with the search, as before
        val started = System.currentTimeMillis()
        fun poll() {
            val c = sessions(app).firstOrNull { it.packageName == pkg }
            val waited = System.currentTimeMillis() - started
            when {
                c == null && waited < OPEN_MS -> main.postDelayed(::poll, POLL_MS)
                // open now, but its session isn't live: its browser may take Sam now that the app runs
                c == null -> browse(app, pkg, query) {
                    SamState.log("music: $name didn't play it")
                    later(PhoneResult("play", "failed", app = name))
                }
                // up: give the search a moment to start the song itself, else ask the session
                else -> main.postDelayed({
                    if (!c.playing() || c.title() == before) c.search(query)
                }, SETTLE_MS)
            }
        }
        poll()
    }

    /** Apps that can play a search, and the known music apps (some play searches only through their session). */
    fun playable(context: Context): Set<String> {
        val pm = context.packageManager
        val searchers = pm.queryIntentActivities(Intent(MediaStore.INTENT_ACTION_MEDIA_PLAY_FROM_SEARCH), 0)
            .map { it.activityInfo.packageName }
        val known = MusicApps.KNOWN.map { it.pkg }.filter { pm.getLaunchIntentForPackage(it) != null }
        return (searchers + known).filter { it != context.packageName }.toSet()
    }

    private fun canSeeSessions(context: Context) = runCatching { sessionsOrThrow(context); true }.getOrDefault(false)

    private fun sessions(context: Context): List<MediaController> = runCatching { sessionsOrThrow(context) }.getOrDefault(emptyList())

    private fun sessionsOrThrow(context: Context): List<MediaController> =
        context.getSystemService(MediaSessionManager::class.java)
            .getActiveSessions(ComponentName(context, NowPlayingListener::class.java))

    private fun label(context: Context, pkg: String): String = try {
        context.packageManager.getApplicationLabel(context.packageManager.getApplicationInfo(pkg, 0)).toString()
    } catch (e: PackageManager.NameNotFoundException) {
        pkg
    }

    // how long they've listened in each app, counted by NowPlayingListener
    fun listened(context: Context): Map<String, Long> =
        MusicApps.parse(context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getString(LISTENED, null))

    fun addListened(context: Context, pkg: String, ms: Long) {
        if (ms <= 0) return
        val prefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        val now = MusicApps.parse(prefs.getString(LISTENED, null)).toMutableMap()
        now[pkg] = (now[pkg] ?: 0L) + ms
        prefs.edit().putString(LISTENED, MusicApps.join(now)).apply()
    }

    private const val CHECK_MS = 6_000L      // a song from the network can take a few seconds to start
    private const val CONNECT_MS = 4_000L
    private const val OPEN_MS = 10_000L
    private const val POLL_MS = 500L
    private const val SETTLE_MS = 2_500L
}
