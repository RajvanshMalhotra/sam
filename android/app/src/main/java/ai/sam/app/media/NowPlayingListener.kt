package ai.sam.app.media

import ai.sam.app.core.SamState
import ai.sam.app.core.Song
import android.content.ComponentName
import android.content.pm.PackageManager
import android.media.MediaMetadata
import android.media.session.MediaController
import android.media.session.MediaSessionManager
import android.media.session.PlaybackState
import android.service.notification.NotificationListenerService

/**
 * What the phone is playing, from the media apps' own sessions (title, artist, app). Android hands media sessions
 * only to an app the user allowed as a notification listener; notifications themselves are not read.
 */
class NowPlayingListener : NotificationListenerService() {
    private var sessions: MediaSessionManager? = null
    private var controllers: List<MediaController> = emptyList()
    private val callback = object : MediaController.Callback() {
        override fun onMetadataChanged(metadata: MediaMetadata?) = publish()
        override fun onPlaybackStateChanged(state: PlaybackState?) = publish()
    }
    private val since = mutableMapOf<String, Long>()     // app -> when it started playing, for listening time
    private val changed = MediaSessionManager.OnActiveSessionsChangedListener { watch(it ?: emptyList()) }

    override fun onListenerConnected() {
        val manager = getSystemService(MediaSessionManager::class.java) ?: return
        sessions = manager
        val me = ComponentName(this, NowPlayingListener::class.java)
        try {
            manager.addOnActiveSessionsChangedListener(changed, me)
            watch(manager.getActiveSessions(me))
        } catch (e: SecurityException) {
            SamState.log("music: not allowed to see what is playing")
        }
    }

    override fun onListenerDisconnected() {
        sessions?.removeOnActiveSessionsChangedListener(changed)
        watch(emptyList())
    }

    private fun watch(now: List<MediaController>) {
        controllers.forEach { it.unregisterCallback(callback) }
        controllers = now
        controllers.forEach { it.registerCallback(callback) }
        publish()
    }

    /** Adds up how long each app plays, so a song goes to the app they listen to most (MusicApps.choose). */
    private fun count() {
        val now = System.currentTimeMillis()
        val playing = controllers.filter { it.playbackState?.state == PlaybackState.STATE_PLAYING }.map { it.packageName }.toSet()
        for (pkg in since.keys - playing) MusicPlayer.addListened(this, pkg, now - since.remove(pkg)!!)
        for (pkg in playing - since.keys) since[pkg] = now
    }

    private fun publish() {
        count()
        val c = controllers.firstOrNull { it.playbackState?.state == PlaybackState.STATE_PLAYING }
            ?: controllers.firstOrNull()
        val meta = c?.metadata
        val title = meta?.getString(MediaMetadata.METADATA_KEY_TITLE).orEmpty()
        if (c == null || title.isBlank()) {
            SamState.nowPlaying.value = SamState.nowPlaying.value?.copy(playing = false)
            return
        }
        SamState.nowPlayingArt.value = meta?.getBitmap(MediaMetadata.METADATA_KEY_ALBUM_ART)
            ?: meta?.getBitmap(MediaMetadata.METADATA_KEY_ART)
        val artist = meta?.getString(MediaMetadata.METADATA_KEY_ARTIST)
            ?: meta?.getString(MediaMetadata.METADATA_KEY_ALBUM_ARTIST).orEmpty()
        SamState.nowPlaying.value = Song(title.take(200), artist.take(200), appName(c.packageName),
            c.playbackState?.state == PlaybackState.STATE_PLAYING, c.packageName)
    }

    private fun appName(pkg: String): String = try {
        packageManager.getApplicationLabel(packageManager.getApplicationInfo(pkg, 0)).toString()
    } catch (e: PackageManager.NameNotFoundException) {
        pkg
    }
}
