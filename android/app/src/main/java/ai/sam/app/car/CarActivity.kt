package ai.sam.app.car

/*
 * THESIS: Sam's screen is the car's one screen, as Android Auto and CarPlay are: the map, Sam, the music and the
 *   driver's apps, all on one glance, never a jump into another app to drive.
 * OWN-WORLD: deep blue velvet with one gold star, under clear glass like a Mac's (the velvet through it, a
 *   bright rim, a mirror's sheen); the map in a card with a green road sign for the next turn; Sam's warm orange for his
 *   voice, cool blue for the driver's.
 * FIRST VIEWPORT: sideways, an app rail down the left (the time, Sam, the driver's apps, SOS at its foot), the map
 *   filling the middle, and on the right Sam's card over the music card. Upright, the map on top, Sam and the music
 *   under it, and the apps along the foot.
 * Signature: inside Sam's card a level line follows the voice: blue while you talk, orange while he does.
 */

import ai.sam.app.MainActivity
import ai.sam.app.R
import ai.sam.app.TripStarter
import ai.sam.app.car.scene.SunClock
import ai.sam.app.core.SamState
import ai.sam.app.core.SamStatus
import ai.sam.app.net.Briefing
import ai.sam.app.net.NavPoint
import ai.sam.app.net.Navigate
import ai.sam.app.net.PlaceCard
import ai.sam.app.net.Places
import ai.sam.app.safety.Sos
import android.Manifest
import android.animation.ValueAnimator
import android.content.Intent
import android.content.res.ColorStateList
import android.graphics.Bitmap
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.os.Build
import android.os.Bundle
import android.text.TextUtils
import android.util.TypedValue
import android.view.Gravity
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.view.WindowManager
import android.widget.FrameLayout
import android.widget.HorizontalScrollView
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.WindowInsetsControllerCompat
import androidx.core.widget.TextViewCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.lifecycleScope
import androidx.lifecycle.repeatOnLifecycle
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/** Sam's home: on a phone on its mount in a car with no screen, and on an aftermarket Android stereo. */
class CarActivity : AppCompatActivity() {
    private lateinit var wallpaper: ImageView
    private lateinit var dock: Dock
    private lateinit var mapCard: MapCard
    private lateinit var music: MusicCard
    private lateinit var side: View                   // Sam's card and the music: hidden while the map has the screen
    private lateinit var body: View
    private lateinit var clock: TextView
    private lateinit var mute: ImageView
    private lateinit var muteRing: GradientDrawable
    private lateinit var bannerFace: SamAtom
    private lateinit var bannerTitle: TextView
    private lateinit var level: View
    private lateinit var levelTrack: FrameLayout
    private lateinit var bannerBody: TextView
    private lateinit var bannerExtra: LinearLayout
    private lateinit var actionRow: LinearLayout
    private lateinit var actionText: TextView
    private lateinit var closeX: ImageView
    private lateinit var stopPill: LinearLayout
    private lateinit var stopLabel: TextView
    private lateinit var gear: ImageView
    private lateinit var welcome: LinearLayout
    private lateinit var startButton: TextView
    private lateinit var hint: TextView
    private lateinit var welcomeLine: TextView
    /** The driver's reading language: english, hindi or hinglish (chosen in settings). */
    private val lang get() = SamState.display.value
    private var glassSource: GlassSource? = null
    private val glassViews = mutableListOf<View>()        // redrawn when the wallpaper behind them changes
    private var cardTimer: Job? = null
    private var hintTimer: Job? = null
    private var shownWallpaper: String? = null       // which picture is up: the sky at this light, or the driver's own
    private var painting: Job? = null
    private var cardKey: Any? = null
    private var dismissedKey: Any? = null
    private var choosing: String? = null           // the place tapped, until the route is on the map
    private var debugSun: Double? = null
    private var wide = false
    private var mapOnly = false
    private val motion get() = ValueAnimator.areAnimatorsEnabled()
    private val prefs by lazy { getSharedPreferences("sam", MODE_PRIVATE) }

    /** The driver's own picture as the wallpaper: from the phone's photo picker, no storage permission needed. */
    private val pickWallpaper = registerForActivityResult(ActivityResultContracts.PickVisualMedia()) { uri ->
        if (uri != null) lifecycleScope.launch {
            val ok = withContext(Dispatchers.IO) { Wallpaper.save(this@CarActivity, uri) }
            if (ok) { shownWallpaper = null; updateWallpaper() } else flashHint("That picture couldn't be opened. Try another one.")
        }
    }

    private val permissions = registerForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) {
        if (TripStarter.ready(this)) TripStarter.start(this) else openSettings()
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        WindowCompat.setDecorFitsSystemWindows(window, false)
        window.attributes = window.attributes.apply {      // the wallpaper runs under a camera cutout on any edge
            layoutInDisplayCutoutMode = if (Build.VERSION.SDK_INT >= 30) WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_ALWAYS
                else WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES
        }
        WindowInsetsControllerCompat(window, window.decorView).apply {
            hide(WindowInsetsCompat.Type.systemBars())
            systemBarsBehavior = WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
        }
        wide = resources.configuration.let { it.screenWidthDp > it.screenHeightDp }
        ai.sam.app.core.Defaults.seed(prefs)
        SamState.display.value = prefs.getString("display", "hinglish") ?: "hinglish"
        setContentView(build())
        mapCard.onCreate(savedInstanceState)
        readDebugSun(intent)
        if (savedInstanceState == null && prefs.getString("token", "").isNullOrBlank()) openSettings()   // first run

        lifecycleScope.launch {
            repeatOnLifecycle(Lifecycle.State.STARTED) {
                launch {
                    combine(SamState.status, SamState.muted, SamState.running, SamState.connected, SamState.voice) {
                        s, m, r, k, v -> listOf(s, m, r, k, v)
                    }.collect { (s, m, r, k, v) -> showStatus(s as SamStatus, m as Boolean, r as Boolean, k as Boolean, v as String?) }
                }
                launch { SamState.said.collect { showWords() } }
                launch { SamState.heard.collect { showWords() } }
                launch {
                    SamState.lastAction.collect {
                        actionText.text = it
                        actionRow.visibility = if (it.isBlank()) View.GONE else View.VISIBLE
                        if (it.startsWith("Route to")) choosing = null
                    }
                }
                launch { combine(SamState.places, SamState.briefing) { p, b -> p to b }.collect { (p, b) -> showCard(p, b) } }
                launch { SamState.level.collect(::showLevel) }
                launch { SamState.display.collect {             // the reading language changed: every word follows
                    showStatus(SamState.status.value, SamState.muted.value, SamState.running.value, SamState.connected.value, SamState.voice.value)
                    cardKey = null; showCard(SamState.places.value, SamState.briefing.value)
                } }
                launch { SamState.drive.collect { mapCard.show(it); if (it != null) choosing = null } }
                launch { combine(SamState.nowPlaying, SamState.nowPlayingArt) { s, a -> s to a }.collect { (s, a) -> music.bind(s, a) } }
                launch {
                    val fmt = SimpleDateFormat("HH:mm", Locale.getDefault())
                    var n = 0
                    while (true) {
                        clock.text = fmt.format(Date())
                        mapCard.tick()
                        if (n++ % 20 == 0) updateWallpaper()
                        delay(1_000)
                    }
                }
            }
        }
    }

    override fun onStart() { super.onStart(); mapCard.onStart(); SamState.homeVisible.value = true }

    /** Back from another app the system bars come back with us: hide them again. */
    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        if (hasFocus) WindowInsetsControllerCompat(window, window.decorView).hide(WindowInsetsCompat.Type.systemBars())
    }
    override fun onStop() { SamState.homeVisible.value = false; mapCard.onStop(); super.onStop() }
    override fun onPause() { mapCard.onPause(); super.onPause() }
    override fun onDestroy() { mapCard.onDestroy(); super.onDestroy() }
    override fun onLowMemory() { super.onLowMemory(); mapCard.onLowMemory() }
    override fun onSaveInstanceState(outState: Bundle) { super.onSaveInstanceState(outState); mapCard.onSave(outState) }

    override fun onResume() {
        super.onResume()
        mapCard.onResume()
        dock.render()                                  // apps may have been added or removed meanwhile
        music.bind(SamState.nowPlaying.value, SamState.nowPlayingArt.value)   // back from allowing music access
        updateWallpaper()
        showStatus(SamState.status.value, SamState.muted.value, SamState.running.value, SamState.connected.value, SamState.voice.value)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)                              // turning the phone rebuilds the screen from the latest one
        readDebugSun(intent); shownWallpaper = null; updateWallpaper()
    }

    /** Debug builds only, for screen checks on an emulator: `--ef debug_sun <degrees>` fixes the sun's height,
     *  `--ez debug_sky true` shows the wallpaper alone, `--es debug_drive "lat,lng,Name"` routes there as Sam would, `--es debug_say "…"` shows Sam saying it, `--es debug_ask "…"` asks Sam
     *  it as if said (a running trip), `--es debug_song "Title|Artist|App"` puts a sample song in the music card. */
    private fun readDebugSun(intent: Intent?) {
        if (!ai.sam.app.BuildConfig.DEBUG || intent == null) return
        if (intent.hasExtra("debug_sun")) debugSun = intent.getFloatExtra("debug_sun", 20f).toDouble()
        if (intent.hasExtra("debug_sky")) body.visibility = if (intent.getBooleanExtra("debug_sky", false)) View.GONE else View.VISIBLE
        intent.getStringExtra("debug_ask")?.let { SamState.debugText.tryEmit(it) }   // a typed request, as if said
        intent.getStringExtra("debug_song")?.split("|", limit = 3)?.let { p ->   // a sample song
            SamState.nowPlaying.value = ai.sam.app.core.Song(p[0], p.getOrElse(1) { "" }, p.getOrElse(2) { "" }, true)
        }
        intent.getStringExtra("debug_say")?.let {               // the screen as it is while Sam says this line
            SamState.running.value = true; SamState.connected.value = true
            SamState.said.value = it; SamState.status.value = SamStatus.SPEAKING
        }
        intent.getStringExtra("debug_drive")?.split(",", limit = 3)?.let { (lat, lng, name) ->
            SamState.drive.value = Navigate(NavPoint(lat.toDouble(), lng.toDouble(), name), emptyList())
        }
    }

    /** The driver's own picture if they chose one, else Sam's: deep blue velvet with one gold star. At night a chosen
     *  picture is dimmed, so it never glares, and the map turns to its night streets. A slow crossfade when it changes. */
    private fun updateWallpaper() {
        val sun = debugSun?.let { SunClock.Sun(it, morning = false) } ?: SunClock.now()
        val isNight = sun.elevation < -4
        mapCard.setNight(isNight)
        val custom = Wallpaper.custom(this)
        val key = custom?.lastModified()?.let { "$it:${if (isNight) "night" else "day"}" } ?: "star"
        if (key == shownWallpaper || painting?.isActive == true) return
        val first = shownWallpaper == null
        painting = lifecycleScope.launch {
            val bitmap: Bitmap = withContext(Dispatchers.Default) {
                (if (custom != null) Wallpaper.load(this@CarActivity) else null)
                    ?: android.graphics.BitmapFactory.decodeResource(resources, R.drawable.wallpaper_star)
            }
            val (blurred, scale) = withContext(Dispatchers.Default) { GlassBackground.blur(bitmap) }   // what the glass sees
            shownWallpaper = key
            val dim = if (custom != null && isNight) android.graphics.PorterDuffColorFilter(0x73000000, android.graphics.PorterDuff.Mode.SRC_ATOP) else null
            val show = {
                wallpaper.setImageBitmap(bitmap)
                wallpaper.colorFilter = dim
                glassSource = GlassSource(blurred, scale, wallpaper, dim)
                wallpaper.post { glassViews.forEach { it.invalidate() } }
            }
            if (first || !motion) show()
            else wallpaper.animate().alpha(0f).setDuration(300).withEndAction { show(); wallpaper.animate().alpha(1f).setDuration(700).start() }.start()
        }
    }

    /** Long press on the wallpaper, as on any desktop: change it. */
    private fun askWallpaper() {
        val options = mutableListOf("Choose from your photos")
        if (Wallpaper.custom(this) != null) { options += "Turn the picture"; options += "Use Sam's wallpaper" }
        androidx.appcompat.app.AlertDialog.Builder(this).setTitle("Change wallpaper")
            .setItems(options.toTypedArray()) { _, i ->
                when (options[i]) {
                    "Choose from your photos" -> pickWallpaper.launch(androidx.activity.result.PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly))
                    "Turn the picture" -> lifecycleScope.launch {
                        withContext(Dispatchers.IO) { Wallpaper.turn(this@CarActivity) }
                        shownWallpaper = null; updateWallpaper()
                    }
                    else -> { Wallpaper.clear(this); shownWallpaper = null; updateWallpaper() }
                }
            }
            .setNegativeButton("Cancel", null).show()
    }

    /** A line that comes and goes over the map: "hold SOS", a picture that wouldn't open. */
    private fun flashHint(line: String) {
        hintTimer?.cancel()
        hint.text = line; hint.animate().alpha(1f).setDuration(150).start()
        hintTimer = lifecycleScope.launch { delay(3_500); hint.animate().alpha(0f).setDuration(if (motion) 300 else 0).start() }
    }

    // ---- Sam's card --------------------------------------------------------------------------------------------

    private var dockRunning: Boolean? = null

    private fun showStatus(status: SamStatus, muted: Boolean, running: Boolean, connected: Boolean, voice: String?) {
        if (running != dockRunning) { dockRunning = running; dock.render() }      // End trip comes and goes with the trip
        mute.visibility = if (running) View.VISIBLE else View.GONE
        mute.setImageResource(if (muted) R.drawable.ic_mic_off else R.drawable.ic_mic)
        mute.contentDescription = if (muted) "Unmute Sam" else "Mute Sam"
        mute.background = if (muted) GradientDrawable().apply { shape = GradientDrawable.OVAL; setColor(WARM) } else muteRing
        mute.imageTintList = ColorStateList.valueOf(if (muted) INK else TEXT)
        bannerFace.status = if (running) status else SamStatus.OFF
        bannerFace.voiceName = voice
        dock.sam.status = if (running) status else SamStatus.OFF
        dock.sam.voiceName = voice
        dock.sam.contentDescription = if (running) "Talk to Sam" else "Start Sam"
        val setUp = !prefs.getString("token", "").isNullOrBlank()
        startButton.text = Words.t(if (setUp) "start" else "setup", lang)
        welcomeLine.text = Words.t("welcome", lang)
        welcome.visibility = if (running) View.GONE else View.VISIBLE
        bannerTitle.text = if (running) CarText.bannerTitle(status, voice, lang) else "Sam"
        showStop(running && status == SamStatus.SPEAKING)
        stopLabel.text = Words.t("stop", lang)
        if (running && status != SamStatus.WAITING && status != SamStatus.OFF) cardTimer?.cancel() else scheduleCardClose()
        showWords()
    }

    private fun showWords() {
        val status = SamState.status.value
        val running = SamState.running.value
        bannerBody.text = when {
            !running -> ""
            status == SamStatus.LISTENING -> ""
            status == SamStatus.THINKING -> SamState.heard.value.takeIf { it.isNotBlank() }?.let { "“$it”" } ?: ""
            else -> SamState.said.value.ifBlank { Words.t("idle", lang) }
        }
        bannerBody.setTextColor(if (status == SamStatus.THINKING || SamState.said.value.isBlank()) TEXT_DIM else TEXT)
        bannerBody.visibility = if (bannerBody.text.isBlank()) View.GONE else View.VISIBLE
    }

    private fun showLevel(v: Float) {
        bannerFace.level = v; dock.sam.level = v               // the atom's electrons quicken with Sam's voice
        val listening = SamState.status.value == SamStatus.LISTENING
        val speaking = SamState.status.value == SamStatus.SPEAKING
        levelTrack.visibility = if (listening || speaking) View.VISIBLE else View.INVISIBLE
        (level.background as GradientDrawable).setColor(if (listening) COOL else WARM)
        val full = levelTrack.width
        if (full > 0) {
            val w = (full * (0.06f + 0.94f * v)).toInt()
            level.layoutParams = (level.layoutParams as FrameLayout.LayoutParams).apply { width = w; gravity = Gravity.CENTER_HORIZONTAL }
            level.requestLayout()
        }
    }

    /** Stop, only while Sam speaks: it fades in beside his name (settings steps aside for it) and out again. */
    private var stopShown = false

    private fun showStop(show: Boolean) {
        if (show == stopShown) return
        stopShown = show
        stopPill.animate().cancel()
        gear.visibility = if (show) View.GONE else View.VISIBLE
        if (show) {
            stopPill.visibility = View.VISIBLE
            if (motion) { stopPill.alpha = 0f; stopPill.scaleX = 0.9f; stopPill.scaleY = 0.9f
                stopPill.animate().alpha(1f).scaleX(1f).scaleY(1f).setDuration(180).start() } else stopPill.alpha = 1f
        } else if (motion) stopPill.animate().alpha(0f).setDuration(160).withEndAction { if (!stopShown) stopPill.visibility = View.GONE }.start()
        else stopPill.visibility = View.GONE
    }

    /** What Sam found stays in his card a while after he's done, then the card goes back to his last words. */
    private fun scheduleCardClose() {
        cardTimer?.cancel()
        if (bannerExtra.visibility != View.VISIBLE) return
        cardTimer = lifecycleScope.launch { delay(90_000); closeCard() }
    }

    private fun closeCard() {
        dismissedKey = cardKey
        bannerExtra.visibility = View.GONE
        closeX.visibility = View.GONE
    }

    /** What Sam found, inside his card: the briefing, or the places, each one tap to go. */
    private fun showCard(found: Places?, brief: Briefing?) {
        val key: Any? = brief ?: found?.takeIf { it.places.isNotEmpty() }
        if (key == cardKey && bannerExtra.childCount > 0) return
        cardKey = key
        bannerExtra.removeAllViews()
        when {
            brief != null -> briefing(brief)
            found != null && found.places.isNotEmpty() -> {
                found.places.take(3).forEach { bannerExtra.addView(placeRow(it, Words.t("go", lang)), rowParams()) }
            }
        }
        val has = bannerExtra.childCount > 0 && key != dismissedKey
        bannerExtra.visibility = if (has) View.VISIBLE else View.GONE
        closeX.visibility = if (has) View.VISIBLE else View.GONE
        if (has) { if (mapOnly) toggleMapOnly(); scheduleCardClose() }
    }

    private fun briefing(b: Briefing) {
        if (b.destination == null) {
            bannerExtra.addView(text(Words.t("headed", lang), 16f, TEXT_DIM, SamType.body(this)))
            return
        }
        bannerExtra.addView(LinearLayout(this).apply {
            gravity = Gravity.BOTTOM
            addView(text(b.destination, 24f, TEXT, SamType.headline(context)).apply { maxLines = 1; ellipsize = TextUtils.TruncateAt.END },
                LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
            b.km?.let { addView(text("$it km", 20f, KM, SamType.number(context))) }
        })
        val facts = listOfNotNull(b.etaMinutes?.let { Words.t("toGo", lang).format(CarText.duration(it)) },
            b.weather?.let { Words.t("thereNow", lang).format(it.replace(" · ", ", ")) })
        for (f in facts) bannerExtra.addView(text(f, 15f, TEXT_DIM, SamType.body(this)).apply { setPadding(0, dp(4), 0, 0) })
        b.stop?.let { bannerExtra.addView(placeRow(it, Words.t("stopHere", lang)), rowParams()) }
    }

    private fun rowParams() = LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = dp(8) }

    private fun placeRow(p: PlaceCard, verb: String): View = LinearLayout(this).apply {
        val picked = choosing == p.placeId
        gravity = Gravity.CENTER_VERTICAL
        background = rounded(ROW, 14)
        setPadding(dp(14), dp(8), dp(8), dp(8))
        isClickable = true; isFocusable = true
        contentDescription = "${p.name}. ${CarText.placeFacts(p).replace("★", "rated")}. Double tap: ${verb.lowercase()}."
        addView(LinearLayout(context).apply {
            orientation = LinearLayout.VERTICAL
            addView(text(p.name, 17f, TEXT, SamType.title(context)).apply { maxLines = 1; ellipsize = TextUtils.TruncateAt.END })
            addView(facts(p))
        }, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
        addView(pill(if (picked) Words.t("starting", lang) else verb, WARM, INK) { choose(p) }, LinearLayout.LayoutParams(WRAP_CONTENT, dp(48)).apply { marginStart = dp(10) })
        setOnClickListener { choose(p) }
    }

    /** "10.7 km  ★ 4.5  Open now", with a drawn star. */
    private fun facts(p: PlaceCard): View = LinearLayout(this).apply {
        gravity = Gravity.CENTER_VERTICAL
        p.km?.let { addView(text(CarText.distance(it), 14f, TEXT_DIM, SamType.body(context)).apply { setPadding(0, 0, dp(12), 0) }) }
        p.rating?.let {
            addView(ImageView(context).apply { setImageResource(R.drawable.ic_star); imageTintList = ColorStateList.valueOf(WARM) },
                LinearLayout.LayoutParams(dp(14), dp(14)).apply { marginEnd = dp(3) })
            addView(text("%.1f".format(it), 14f, TEXT_DIM, SamType.body(context)).apply { setPadding(0, 0, dp(12), 0) })
        }
        when (p.openNow) { true -> "Open now"; false -> "Closed"; null -> null }?.let { addView(text(it, 14f, TEXT_DIM, SamType.body(context))) }
    }

    // ---- what it does --------------------------------------------------------------------------------------

    /** A tapped place: with Sam on, the server starts the route (and Sam says so); with him off, straight on the map. */
    private fun choose(p: PlaceCard) {
        if (SamState.running.value && SamState.connected.value) {
            choosing = p.placeId                    // "Starting…" until the route is on the map: nothing is claimed early
            SamState.chosen.tryEmit(p.placeId)
            cardKey = null; showCard(SamState.places.value, SamState.briefing.value)
        } else {
            SamState.drive.value = Navigate(NavPoint(p.lat, p.lng, p.name), emptyList())
        }
    }

    private fun talkOrStart() {
        if (SamState.running.value) SamState.talk.set(true) else startTrip()
    }

    private fun startTrip() {
        if (TripStarter.ready(this)) return TripStarter.start(this)
        if (prefs.getString("token", "").isNullOrBlank()) return openSettings()
        val needed = mutableListOf(Manifest.permission.RECORD_AUDIO, Manifest.permission.ACCESS_FINE_LOCATION)
        if (Build.VERSION.SDK_INT >= 33) needed += Manifest.permission.POST_NOTIFICATIONS
        permissions.launch(needed.toTypedArray())
    }

    private fun openSettings() = startActivity(Intent(this, MainActivity::class.java).putExtra(MainActivity.EXTRA_FROM_CAR, true))

    /**
     * An app tapped on the rail stays inside Sam where it can, as in Android Auto: a music app plays behind Sam's
     * screen and shows in the music card, the phone opens a list of who to call in Sam's card. Any other app can't
     * run inside another one on Android: it opens beside Sam, in split screen on phones that allow it.
     */
    private fun openInSam(app: String, pkg: String): Boolean {
        if (app == RailApps.DIALER) { showCalls(); return true }
        if (ai.sam.app.media.MusicPlayer.isMusic(this, pkg)) {
            ai.sam.app.media.MusicPlayer.resume(this, pkg)
            if (mapOnly) toggleMapOnly()
            return true
        }
        val intent = packageManager.getLaunchIntentForPackage(pkg) ?: return false
        startActivity(intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_LAUNCH_ADJACENT))
        return true
    }

    /** Who to call, in Sam's card: starred contacts and recent calls, one tap each, the call going straight through. */
    private fun showCalls() {
        if (mapOnly) toggleMapOnly()
        lifecycleScope.launch {
            val people = withContext(Dispatchers.IO) { ai.sam.app.phone.PhoneActions.favourites(this@CarActivity) }
            cardKey = CALLS; dismissedKey = null
            bannerBody.visibility = View.GONE           // his last answer steps aside: the names are what's wanted
            bannerExtra.removeAllViews()
            bannerExtra.addView(text(if (people.isEmpty()) "Say “Hey Sam, call Mummy”, or allow contacts in Settings to see them here."
                else "Who to call?", 16f, TEXT_DIM, SamType.body(this@CarActivity)))
            for (c in people) bannerExtra.addView(LinearLayout(this@CarActivity).apply {
                gravity = Gravity.CENTER_VERTICAL
                background = rounded(ROW, 14)
                setPadding(dp(14), dp(6), dp(8), dp(6))
                contentDescription = "Call ${c.name}"
                addView(text(c.name, 17f, TEXT, SamType.title(context)).apply { maxLines = 1; ellipsize = TextUtils.TruncateAt.END },
                    LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
                addView(pill("Call", GO, INK) { ai.sam.app.phone.PhoneActions.dial(this@CarActivity, c); closeCard() },
                    LinearLayout.LayoutParams(WRAP_CONTENT, dp(48)).apply { marginStart = dp(10) })
            }, rowParams())
            bannerExtra.visibility = View.VISIBLE
            closeX.visibility = View.VISIBLE
            scheduleCardClose()
        }
    }

    /** The Maps icon on the rail: the map takes the whole screen, and a second tap brings Sam and the music back. */
    private fun toggleMapOnly() {
        mapOnly = !mapOnly
        side.visibility = if (mapOnly) View.GONE else View.VISIBLE
    }

    // ---- layout --------------------------------------------------------------------------------------------

    private fun build(): View {
        wallpaper = ImageView(this).apply {
            scaleType = ImageView.ScaleType.CENTER_CROP
            importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
        }

        // mute and settings sit in Sam's card, by his name: his state is the card itself, no pill of its own
        mute = ImageView(this).apply {
            muteRing = GradientDrawable().apply { shape = GradientDrawable.OVAL; setColor(0x1FFFFFFF) }
            background = muteRing
            setPadding(dp(11), dp(11), dp(11), dp(11))
            isClickable = true; isFocusable = true
            setOnClickListener { SamState.muted.value = !SamState.muted.value }
        }
        gear = ImageView(this).apply {
            setImageResource(R.drawable.ic_settings)
            imageTintList = ColorStateList.valueOf(TEXT)
            background = GradientDrawable().apply { shape = GradientDrawable.OVAL; setColor(0x1FFFFFFF) }
            setPadding(dp(11), dp(11), dp(11), dp(11))
            contentDescription = "Settings: voices, connection, SOS contacts"
            isClickable = true; isFocusable = true
            setOnClickListener { openSettings() }
        }
        // SOS sits apart from mute, settings and the apps, at the rail's foot, and starts only when held
        val sos = SosButton(this, onSos = { Sos.trigger(this, "car screen") }, onTooShort = { flashHint(Words.t("holdSos", lang)) })
            .apply { typeface(SamType.headline(this@CarActivity)) }

        // Sam's card: his face and state, what he says, what he found
        bannerFace = SamAtom(this).apply {
            onDark = true
            importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
            isClickable = true; isFocusable = true
            setOnClickListener { talkOrStart() }
        }
        bannerTitle = text("Sam", 16f, TEXT, SamType.title(this))
        level = View(this).apply { background = GradientDrawable().apply { cornerRadius = dp(2f); setColor(WARM) } }
        levelTrack = FrameLayout(this).apply {
            visibility = View.INVISIBLE
            addView(level, FrameLayout.LayoutParams(dp(12), dp(3), Gravity.CENTER_HORIZONTAL))
        }
        bannerBody = text("", 19f, TEXT, SamType.subtitle(this)).apply {
            setLineSpacing(0f, 1.15f)
            TextViewCompat.setAutoSizeTextTypeUniformWithConfiguration(this, 15, 20, 1, TypedValue.COMPLEX_UNIT_SP)
        }
        bannerExtra = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; visibility = View.GONE }
        actionText = text("", 14f, GO, SamType.label(this)).apply { maxLines = 1; ellipsize = TextUtils.TruncateAt.END }
        actionRow = LinearLayout(this).apply {
            gravity = Gravity.CENTER_VERTICAL
            visibility = View.GONE
            addView(ImageView(context).apply { setImageResource(R.drawable.ic_check); imageTintList = ColorStateList.valueOf(GO) },
                LinearLayout.LayoutParams(dp(16), dp(16)).apply { marginEnd = dp(6) })
            addView(actionText)
        }
        closeX = ImageView(this).apply {
            setImageResource(R.drawable.ic_close); imageTintList = ColorStateList.valueOf(TEXT_DIM)
            setPadding(dp(12), dp(12), dp(12), dp(12))
            contentDescription = "Close what Sam found"
            isClickable = true; isFocusable = true
            visibility = View.GONE
            setOnClickListener { closeCard() }
        }
        // Stop: a glass pill with Sam's orange stop square, big enough to hit while driving
        stopLabel = text(Words.t("stop", lang), 16f, TEXT, SamType.label(this))
        stopPill = LinearLayout(this).apply {
            gravity = Gravity.CENTER
            background = GradientDrawable().apply {
                cornerRadius = dp(24f); setColor(0x2EFFFFFF); setStroke(dp(1), 0x73FFFFFF)
            }
            setPadding(dp(14), 0, dp(18), 0)
            visibility = View.GONE
            isClickable = true; isFocusable = true
            contentDescription = "Stop Sam talking"
            addView(View(context).apply { background = GradientDrawable().apply { cornerRadius = dp(3f); setColor(WARM) } },
                LinearLayout.LayoutParams(dp(14), dp(14)).apply { marginEnd = dp(8) })
            addView(stopLabel)
            setOnClickListener { SamState.hush.set(true); showStop(false) }
        }
        startButton = pill("Start Sam", WARM, INK) { talkOrStart() }.apply { textSize = 18f; typeface = SamType.headline(this@CarActivity) }
        welcomeLine = text(Words.t("welcome", lang), 14f, TEXT_DIM, SamType.body(this)).apply { gravity = Gravity.CENTER }
        welcome = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER_HORIZONTAL
            addView(startButton, LinearLayout.LayoutParams(MATCH_PARENT, dp(56)))
            addView(welcomeLine, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = dp(10) })
        }
        val samCard = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            background = glass(this, 26)
            setPadding(dp(16), dp(10), dp(12), dp(14))
            addView(LinearLayout(context).apply {
                gravity = Gravity.CENTER_VERTICAL
                addView(bannerFace, LinearLayout.LayoutParams(dp(44), dp(44)).apply { marginEnd = dp(12) })
                addView(LinearLayout(context).apply {
                    orientation = LinearLayout.VERTICAL
                    addView(bannerTitle)
                    addView(levelTrack, LinearLayout.LayoutParams(MATCH_PARENT, dp(3)).apply { topMargin = dp(6) })
                }, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
                addView(stopPill, LinearLayout.LayoutParams(WRAP_CONTENT, dp(48)).apply { marginStart = dp(8) })
                addView(closeX, LinearLayout.LayoutParams(dp(48), dp(48)))
                addView(mute, LinearLayout.LayoutParams(dp(44), dp(44)).apply { marginStart = dp(4) })
                addView(gear, LinearLayout.LayoutParams(dp(44), dp(44)).apply { marginStart = dp(8) })
            })
            addView(ScrollView(context).apply {
                isVerticalScrollBarEnabled = false
                addView(LinearLayout(context).apply {
                    orientation = LinearLayout.VERTICAL
                    addView(bannerBody, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = dp(8) })
                    addView(bannerExtra, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = dp(6) })
                    addView(actionRow, LinearLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT).apply { topMargin = dp(8) })
                    addView(welcome, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = dp(12) })
                })
            }, LinearLayout.LayoutParams(MATCH_PARENT, 0, 1f))
        }

        music = MusicCard(this, { glass(it, 26) }, compact = !wide)
        mapCard = MapCard(this, lifecycleScope, onWhereTo = { talkOrStart() }, showClock = !wide)
        mapCard.elevation = dp(6f)

        // the driver's apps: Sam first, then theirs; the Maps icon gives the map the screen
        dock = Dock(this, editable = true, onSam = { talkOrStart() }, onEndTrip = { TripStarter.stop(this) },
            horizontal = !wide, onMaps = { toggleMapOnly() }, onDark = true, inSam = ::openInSam)
        dock.background = null; dock.elevation = 0f

        clock = text("", 20f, TEXT, SamType.headline(this)).apply { gravity = Gravity.CENTER }
        hint = text("", 14f, TEXT, SamType.body(this)).apply {
            gravity = Gravity.CENTER; alpha = 0f
            background = glass(this, 18); setPadding(dp(16), dp(8), dp(16), dp(8))
            importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
        }

        val gap = dp(10)
        body = if (wide) {
            val rail = LinearLayout(this).apply {
                orientation = LinearLayout.VERTICAL
                gravity = Gravity.CENTER_HORIZONTAL
                background = glass(this, 28)
                setPadding(dp(4), dp(12), dp(4), dp(10))
                addView(clock, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { bottomMargin = dp(6) })
                addView(ScrollView(context).apply {
                    isVerticalScrollBarEnabled = false
                    addView(dock)
                }, LinearLayout.LayoutParams(WRAP_CONTENT, 0, 1f))
                addView(sos, LinearLayout.LayoutParams(dp(58), dp(58)).apply { topMargin = dp(8) })
            }
            side = LinearLayout(this).apply {
                orientation = LinearLayout.VERTICAL
                addView(samCard, LinearLayout.LayoutParams(MATCH_PARENT, 0, 1f))
                addView(music, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = gap })
            }
            LinearLayout(this).apply {
                setPadding(gap, gap, gap, gap)
                addView(rail, LinearLayout.LayoutParams(dp(80), MATCH_PARENT))
                addView(mapCard, LinearLayout.LayoutParams(0, MATCH_PARENT, 1.55f).apply { marginStart = gap })
                addView(side, LinearLayout.LayoutParams(0, MATCH_PARENT, 1f).apply { marginStart = gap })
            }
        } else {
            val bar = LinearLayout(this).apply {
                gravity = Gravity.CENTER_VERTICAL
                background = glass(this, 28)
                setPadding(dp(6), dp(4), dp(10), dp(4))
                addView(HorizontalScrollView(context).apply {
                    isHorizontalScrollBarEnabled = false
                    addView(dock)
                }, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
                addView(sos, LinearLayout.LayoutParams(dp(58), dp(58)).apply { marginStart = dp(8) })
            }
            side = LinearLayout(this).apply {
                orientation = LinearLayout.VERTICAL
                addView(samCard, LinearLayout.LayoutParams(MATCH_PARENT, 0, 1f))
                addView(music, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = gap })
            }
            LinearLayout(this).apply {
                orientation = LinearLayout.VERTICAL
                setPadding(gap, dp(14), gap, gap)
                addView(mapCard, LinearLayout.LayoutParams(MATCH_PARENT, 0, 1.25f))
                addView(side, LinearLayout.LayoutParams(MATCH_PARENT, 0, 1f).apply { topMargin = gap })
                addView(bar, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = gap })
            }
        }

        return FrameLayout(this).apply {
            setBackgroundColor(0xFF140F17.toInt())
            addView(wallpaper, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
            addView(body, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
            addView(hint, FrameLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT, Gravity.CENTER).apply {
                marginStart = dp(24); marginEnd = dp(24)
            })
            isClickable = true
            setOnLongClickListener { askWallpaper(); true }             // a long press on the wallpaper: change it
            body.setOnLongClickListener { askWallpaper(); true }
        }
    }

    /** Frosted glass over the wallpaper behind `v`; the view is redrawn when the wallpaper changes. */
    private fun glass(v: View, radiusDp: Int): GlassBackground {
        glassViews += v
        return GlassBackground(v, { glassSource }, dp(radiusDp).toFloat())
    }

    private fun pill(label: String, bg: Int, fg: Int, onTap: () -> Unit) = text(label, 16f, fg, SamType.label(this)).apply {
        gravity = Gravity.CENTER
        background = rounded(bg, 24)
        setPadding(dp(18), 0, dp(18), 0)
        minWidth = dp(48); minHeight = dp(48)
        isClickable = true; isFocusable = true
        setOnClickListener { onTap() }
    }

    private fun text(s: String, sp: Float, color: Int, face: Typeface) = TextView(this).apply {
        text = s; textSize = sp; setTextColor(color); typeface = face
    }

    private fun rounded(color: Int, radiusDp: Int) = GradientDrawable().apply { setColor(color); cornerRadius = dp(radiusDp).toFloat() }
    private fun dp(v: Int) = (v * resources.displayMetrics.density).toInt()
    private fun dp(v: Float) = v * resources.displayMetrics.density

    private companion object {
        val CALLS = Any()                     // Sam's card is showing who to call
        // the desktop's tokens: clear dark glass, light text, Sam's warm orange and the driver's cool blue
        val ROW = 0x1FFFFFFF                  // a brighter inset inside the glass
        val TEXT = 0xFFF4F6FB.toInt()         // light on the dark glass
        val TEXT_DIM = 0xFFB8C1D9.toInt()
        val KM = 0xFFFFB067.toInt()           // Sam's orange, light enough to read on the glass
        val WARM = 0xFFF58A3A.toInt()
        val COOL = 0xFF7CC0FF.toInt()
        val GO = 0xFF79E2A2.toInt()
        val INK = 0xFF1A0E08.toInt()
    }
}
