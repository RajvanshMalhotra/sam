package ai.sam.app.car

/*
 * THESIS: Sam's screen is a calm desktop, like Ubuntu's or a Mac's: a wallpaper, a slim top bar, a dock that hides
 *   until you tap, and Sam talking through notifications that drop in and leave. The driver lives in Maps; this is
 *   home, and the same dock follows them over Maps behind a handle on the screen's edge.
 * OWN-WORLD: folded-silk wallpaper, ember to aubergine by day and plum to ink by night (by the real sun); dark plum
 *   glass surfaces (top bar, dock, notifications) opaque enough to read on any wallpaper; the Ubuntu face; Sam's warm
 *   orange for his voice, cool blue for the driver's.
 * FIRST VIEWPORT: the wallpaper, almost alone. Top bar: Sam's state on the left, the date and time centred, mute, SOS
 *   and settings on the right. Dock hidden at the left edge; a tap anywhere brings it. Sam's notification drops below
 *   the top bar while he listens, thinks or speaks.
 * Signature: inside Sam's notification a level line follows the voice: blue while you talk, orange while he does.
 */

import ai.sam.app.MainActivity
import ai.sam.app.R
import ai.sam.app.TripStarter
import ai.sam.app.car.scene.SunClock
import ai.sam.app.core.SamState
import ai.sam.app.core.SamStatus
import ai.sam.app.nav.MapsLauncher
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
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.os.Build
import android.os.Bundle
import android.text.TextUtils
import android.util.TypedValue
import android.view.Gravity
import android.view.MotionEvent
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.view.WindowManager
import android.view.animation.DecelerateInterpolator
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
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
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.launch
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/** Sam's home: on a phone on its mount in a car with no screen, and on an aftermarket Android stereo. */
class CarActivity : AppCompatActivity() {
    private lateinit var wallpaper: ImageView
    private lateinit var dock: Dock
    private lateinit var stateDot: View
    private lateinit var stateText: TextView
    private lateinit var clock: TextView
    private lateinit var mute: ImageView
    private lateinit var muteGlass: GlassBackground
    private lateinit var banner: LinearLayout
    private lateinit var bannerFace: SamAtom
    private lateinit var bannerTitle: TextView
    private lateinit var level: View
    private lateinit var levelTrack: FrameLayout
    private lateinit var bannerBody: TextView
    private lateinit var bannerExtra: LinearLayout
    private lateinit var actionRow: LinearLayout
    private lateinit var actionText: TextView
    private lateinit var closeRow: TextView
    private lateinit var welcome: LinearLayout
    private lateinit var startButton: TextView
    private lateinit var hint: TextView
    private var dockShown = false
    private var bigClock: View? = null
    private lateinit var welcomeLine: TextView
    /** The driver's reading language: english, hindi or hinglish (chosen in settings). */
    private val lang get() = SamState.display.value
    private var glassSource: GlassSource? = null
    private val glassViews = mutableListOf<View>()        // redrawn when the wallpaper behind them changes
    private var dockTimer: Job? = null
    private var bannerTimer: Job? = null
    private var bannerUp = false
    private var shownWallpaper: String? = null       // which picture is up: Sam's day or night one, or the driver's own
    private var cardKey: Any? = null
    private var dismissedKey: Any? = null
    private var choosing: String? = null           // the place tapped, until Maps opens
    private var debugSun: Double? = null
    private var wide = false
    private val motion get() = ValueAnimator.areAnimatorsEnabled()
    private val prefs by lazy { getSharedPreferences("sam", MODE_PRIVATE) }

    /** The driver's own picture as the wallpaper: from the phone's photo picker, no storage permission needed. */
    private val pickWallpaper = registerForActivityResult(ActivityResultContracts.PickVisualMedia()) { uri ->
        if (uri != null) lifecycleScope.launch {
            val ok = kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) { Wallpaper.save(this@CarActivity, uri) }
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
                launch {
                    val fmt = SimpleDateFormat("EEE d MMM   HH:mm", Locale.getDefault())
                    while (true) { clock.text = fmt.format(Date()); updateWallpaper(); delay(20_000) }
                }
            }
        }
    }

    override fun onStart() { super.onStart(); SamState.homeVisible.value = true }

    /** Back from Maps the system bars come back with us: hide them again so the top bar is the only one. */
    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        if (hasFocus) WindowInsetsControllerCompat(window, window.decorView).hide(WindowInsetsCompat.Type.systemBars())
    }
    override fun onStop() { SamState.homeVisible.value = false; super.onStop() }

    override fun onResume() {
        super.onResume()
        dock.render()                                  // apps may have been added or removed meanwhile
        updateWallpaper()
        showStatus(SamState.status.value, SamState.muted.value, SamState.running.value, SamState.connected.value, SamState.voice.value)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        readDebugSun(intent); shownWallpaper = null; updateWallpaper()
    }

    /** Debug builds only: `--ef debug_sun <degrees>` fixes the sun's height, to see day and night on an emulator. */
    private fun readDebugSun(intent: Intent?) {
        if (ai.sam.app.BuildConfig.DEBUG && intent?.hasExtra("debug_sun") == true) debugSun = intent.getFloatExtra("debug_sun", 20f).toDouble()
    }

    /** The driver's own picture if they chose one, else Sam's day or night wallpaper by the real sun; at night a
     *  chosen picture is dimmed, so it never glares. A slow crossfade when it changes. */
    private fun updateWallpaper() {
        val loc = SamState.lastLocation
        val elevation = debugSun ?: SunClock.at(loc?.latitude ?: 12.97, loc?.longitude ?: 77.59, System.currentTimeMillis()).elevation
        val isNight = elevation < -4
        val custom = Wallpaper.custom(this)
        val key = (custom?.lastModified()?.toString() ?: "sam") + if (isNight) ":night" else ":day"
        if (key == shownWallpaper) return
        val first = shownWallpaper == null
        shownWallpaper = key
        val show = {
            val mine = if (custom != null) Wallpaper.load(this) else null
            val bitmap = mine ?: android.graphics.BitmapFactory.decodeResource(resources, if (isNight) R.drawable.wallpaper_night else R.drawable.wallpaper_day)
            val dim = if (mine != null && isNight) android.graphics.PorterDuffColorFilter(0x73000000, android.graphics.PorterDuff.Mode.SRC_ATOP) else null
            wallpaper.setImageBitmap(bitmap)
            wallpaper.colorFilter = dim
            val (blurred, scale) = GlassBackground.blur(bitmap)          // what the glass panels see through
            glassSource = GlassSource(blurred, scale, wallpaper, dim)
            wallpaper.post { glassViews.forEach { it.invalidate() } }
        }
        if (first || !motion) { show(); return }
        wallpaper.animate().alpha(0f).setDuration(300).withEndAction { show(); wallpaper.animate().alpha(1f).setDuration(700).start() }.start()
    }

    /** Long press on the desktop, as on any desktop: change the wallpaper. */
    private fun askWallpaper() {
        val options = mutableListOf("Choose from your photos")
        if (Wallpaper.custom(this) != null) { options += "Turn the picture"; options += "Use Sam's wallpaper" }
        androidx.appcompat.app.AlertDialog.Builder(this).setTitle("Change wallpaper")
            .setItems(options.toTypedArray()) { _, i ->
                when (options[i]) {
                    "Choose from your photos" -> pickWallpaper.launch(androidx.activity.result.PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly))
                    "Turn the picture" -> lifecycleScope.launch {
                        kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) { Wallpaper.turn(this@CarActivity) }
                        shownWallpaper = null; updateWallpaper()
                    }
                    else -> { Wallpaper.clear(this); shownWallpaper = null; updateWallpaper() }
                }
            }
            .setNegativeButton("Cancel", null).show()
    }

    private fun flashHint(line: String) {
        hint.text = line; hint.animate().alpha(1f).setDuration(150).start()
        lifecycleScope.launch { delay(3_500); hint.text = Words.t("hint", lang); showHint() }
    }

    // ---- the top bar and Sam's notification ----------------------------------------------------------------

    private var dockRunning: Boolean? = null

    private fun showStatus(status: SamStatus, muted: Boolean, running: Boolean, connected: Boolean, voice: String?) {
        if (running != dockRunning) { dockRunning = running; dock.render() }      // End trip comes and goes with the trip
        stateText.text = CarText.topBarState(status, muted, running, connected, voice, lang)
        (stateDot.background as GradientDrawable).setColor(when {
            !running || !connected -> OFF
            muted -> MUTED
            status == SamStatus.LISTENING -> COOL
            status == SamStatus.SPEAKING -> WARM
            status == SamStatus.THINKING -> Color.WHITE
            else -> READY
        })
        mute.visibility = if (running) View.VISIBLE else View.GONE
        mute.setImageResource(if (muted) R.drawable.ic_mic_off else R.drawable.ic_mic)
        mute.contentDescription = if (muted) "Unmute Sam" else "Mute Sam"
        mute.background = if (muted) GradientDrawable().apply { shape = GradientDrawable.OVAL; setColor(WARM) } else muteGlass
        mute.imageTintList = ColorStateList.valueOf(if (muted) INK else TEXT)
        bannerFace.status = if (running) status else SamStatus.OFF
        bannerFace.voiceName = voice
        dock.sam.status = if (running) status else SamStatus.OFF
        dock.sam.voiceName = voice
        dock.sam.contentDescription = if (running) "Talk to Sam" else "Start Sam"
        val setUp = !prefs.getString("token", "").isNullOrBlank()
        startButton.text = Words.t(if (setUp) "start" else "setup", lang)
        welcomeLine.text = Words.t("welcome", lang)
        if (hint.alpha < 0.5f || hint.text != Words.t("holdSos", lang)) hint.text = Words.t("hint", lang)
        welcome.visibility = if (running) View.GONE else View.VISIBLE
        bannerTitle.text = CarText.bannerTitle(status, voice, lang)
        if (running && status != SamStatus.WAITING && status != SamStatus.OFF) showBanner() else scheduleBannerHide()
        showWords()
        showHint()
    }

    private fun showWords() {
        val status = SamState.status.value
        bannerBody.text = when (status) {
            SamStatus.LISTENING -> ""
            SamStatus.THINKING -> SamState.heard.value.takeIf { it.isNotBlank() }?.let { "“$it”" } ?: ""
            else -> SamState.said.value
        }
        bannerBody.setTextColor(if (status == SamStatus.THINKING) TEXT_DIM else TEXT)
        bannerBody.visibility = if (bannerBody.text.isBlank()) View.GONE else View.VISIBLE
    }

    private fun showLevel(v: Float) {
        bannerFace.level = v; dock.sam.level = v               // the atom's electrons quicken with Sam's voice
        val listening = SamState.status.value == SamStatus.LISTENING
        val speaking = SamState.status.value == SamStatus.SPEAKING
        levelTrack.visibility = if (listening || speaking) View.VISIBLE else View.GONE
        (level.background as GradientDrawable).setColor(if (listening) COOL else WARM)
        val full = levelTrack.width
        if (full > 0) {
            val w = (full * (0.06f + 0.94f * v)).toInt()
            level.layoutParams = (level.layoutParams as FrameLayout.LayoutParams).apply { width = w; gravity = Gravity.CENTER_HORIZONTAL }
            level.requestLayout()
        }
    }

    private fun showBanner() {
        bannerTimer?.cancel()
        if (bannerUp) return
        bannerUp = true
        banner.visibility = View.VISIBLE
        bigClock?.animate()?.alpha(0f)?.setDuration(if (motion) 180 else 0)?.start()   // Sam's words, not the time behind them
        showHint()
        if (motion) {
            banner.translationY = -dp(40f); banner.alpha = 0f
            banner.animate().translationY(0f).alpha(1f).setDuration(260).setInterpolator(DecelerateInterpolator(2f)).start()
        }
    }

    /** Sam's notification leaves on its own after he's done, unless it holds something to tap. */
    private fun scheduleBannerHide() {
        bannerTimer?.cancel()
        if (!bannerUp) return
        bannerTimer = lifecycleScope.launch {
            delay(if (cardKey != null && cardKey != dismissedKey) 90_000 else 9_000)
            hideBanner()
        }
    }

    private fun hideBanner() {
        if (!bannerUp) return
        bannerUp = false
        if (motion) banner.animate().translationY(-dp(30f)).alpha(0f).setDuration(220).withEndAction { banner.visibility = View.GONE; showHint() }.start()
        else { banner.visibility = View.GONE; showHint() }
        bigClock?.animate()?.alpha(1f)?.setDuration(if (motion) 300 else 0)?.start()
    }

    /** One quiet line at the foot of an empty desktop. */
    private fun showHint() {
        val idle = SamState.running.value && !bannerUp && !dockShown
        hint.animate().alpha(if (idle) 1f else 0f).setDuration(if (motion) 300 else 0).start()
    }

    /** What Sam found, inside his notification: the briefing, or the places, each one tap to go. */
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
        val has = bannerExtra.childCount > 0
        val short = resources.configuration.screenHeightDp < 480
        bannerBody.maxLines = if (has && short) 2 else 5
        bannerExtra.visibility = if (has) View.VISIBLE else View.GONE
        closeRow.visibility = View.GONE
        if (has) { dismissedKey = null; showBanner(); scheduleBannerHide() }
    }

    private fun briefing(b: Briefing) {
        if (b.destination == null) {
            bannerExtra.addView(text(Words.t("headed", lang), 16f, TEXT_DIM, SamType.body(this)))
            return
        }
        bannerExtra.addView(LinearLayout(this).apply {
            gravity = Gravity.BOTTOM
            addView(text(b.destination, 26f, TEXT, SamType.headline(context)).apply { maxLines = 1; ellipsize = TextUtils.TruncateAt.END },
                LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
            b.km?.let { addView(text("$it km", 22f, KM, SamType.number(context))) }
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

    private fun choose(p: PlaceCard) {
        if (SamState.running.value && SamState.connected.value) {
            choosing = p.placeId                    // "Starting…" until Maps opens: nothing is claimed early
            SamState.chosen.tryEmit(p.placeId)
            cardKey = null; showCard(SamState.places.value, SamState.briefing.value)
        } else {
            MapsLauncher.launch(this, Navigate(NavPoint(p.lat, p.lng, p.name), emptyList()))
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

    /** A tap on the desktop shows the dock; it slides away again after a few quiet seconds. */
    private fun toggleDock(show: Boolean = !dockShown) {
        dockTimer?.cancel()
        dockShown = show
        val hidden = -(dock.width + dp(24)).toFloat()
        dock.animate().translationX(if (show) 0f else hidden).alpha(if (show) 1f else 0f)
            .setDuration(if (motion) (if (show) 240L else 200L) else 0L).setInterpolator(DecelerateInterpolator(2f)).start()
        dock.importantForAccessibility = if (show) View.IMPORTANT_FOR_ACCESSIBILITY_YES else View.IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS
        if (show) dockTimer = lifecycleScope.launch { delay(6_000); toggleDock(false) }
        showHint()
    }

    // ---- layout --------------------------------------------------------------------------------------------

    private fun build(): View {
        wallpaper = ImageView(this).apply {
            scaleType = ImageView.ScaleType.CENTER_CROP
            importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
        }

        // the top bar: Sam's state, the date and time, mute, SOS and settings
        stateDot = View(this).apply { background = GradientDrawable().apply { shape = GradientDrawable.OVAL; setColor(OFF) } }
        stateText = text("Sam is off", 15f, TEXT, SamType.label(this)).apply { maxLines = 1; ellipsize = TextUtils.TruncateAt.END }
        val state = LinearLayout(this).apply {
            gravity = Gravity.CENTER_VERTICAL
            background = glass(this, 24)
            setPadding(dp(14), 0, dp(16), 0)
            isClickable = true; isFocusable = true
            accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE
            addView(stateDot, LinearLayout.LayoutParams(dp(10), dp(10)).apply { marginEnd = dp(8) })
            addView(stateText)
            setOnClickListener { talkOrStart() }
        }
        clock = text("", 15f, TEXT, SamType.label(this)).apply {
            gravity = Gravity.CENTER; background = glass(this, 24); setPadding(dp(16), 0, dp(16), 0)
        }
        mute = ImageView(this).apply {
            muteGlass = glass(this, 24); background = muteGlass
            setPadding(dp(12), dp(12), dp(12), dp(12))
            isClickable = true; isFocusable = true
            setOnClickListener { SamState.muted.value = !SamState.muted.value }
        }
        // SOS sits alone in the bottom corner, away from mute, settings and the dock, and starts only when held
        val sos = SosButton(this, onSos = { Sos.trigger(this, "car screen") }, onTooShort = { flashHint(Words.t("holdSos", lang)) })
            .apply { typeface(SamType.headline(this@CarActivity)) }
        val gear = ImageView(this).apply {
            setImageResource(R.drawable.ic_settings)
            imageTintList = ColorStateList.valueOf(TEXT)
            background = glass(this, 24)
            setPadding(dp(12), dp(12), dp(12), dp(12))
            contentDescription = "Settings: voices, connection, SOS contacts"
            isClickable = true; isFocusable = true
            setOnClickListener { openSettings() }
        }
        val topBar = FrameLayout(this).apply {
            background = GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM, intArrayOf(BAR, 0x00000000))
            setPadding(dp(12), dp(10), dp(12), dp(18))
            addView(state, FrameLayout.LayoutParams(WRAP_CONTENT, dp(48), Gravity.START or Gravity.CENTER_VERTICAL))
            addView(clock, FrameLayout.LayoutParams(WRAP_CONTENT, dp(48), Gravity.CENTER).apply { if (!wide) topMargin = 0 })
            addView(LinearLayout(context).apply {
                gravity = Gravity.CENTER_VERTICAL
                addView(mute, LinearLayout.LayoutParams(dp(48), dp(48)))
                addView(gear, LinearLayout.LayoutParams(dp(48), dp(48)).apply { marginStart = dp(8) })
            }, FrameLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT, Gravity.END or Gravity.CENTER_VERTICAL))
        }
        if (!wide) clock.visibility = View.GONE    // upright the bar has no room in the middle: the time sits on the wallpaper
        // a soft shadow under the big clock: it reads on any wallpaper, a white sky full of clouds included
        val bigTime = text("", 64f, Color.WHITE, SamType.body(this)).apply {
            gravity = Gravity.CENTER; includeFontPadding = false; setPadding(dp(12), dp(4), dp(12), dp(4))
            setShadowLayer(dp(10f), 0f, dp(2f), 0x99000000.toInt())
        }
        val bigDate = text("", 17f, Color.WHITE, SamType.label(this)).apply {
            gravity = Gravity.CENTER; setPadding(dp(8), 0, dp(8), dp(4)); setShadowLayer(dp(8f), 0f, dp(1f), 0x99000000.toInt())
        }
        val clockUpright = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL; gravity = Gravity.CENTER_HORIZONTAL
            importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
            addView(bigTime); addView(bigDate)
        }
        bigClock = clockUpright

        // Sam's notification, dropping from the top bar
        bannerFace = SamAtom(this).apply { importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO }
        bannerTitle = text("Sam", 15f, TEXT_DIM, SamType.label(this))
        level = View(this).apply { background = GradientDrawable().apply { cornerRadius = dp(2f); setColor(WARM) } }
        levelTrack = FrameLayout(this).apply {
            visibility = View.GONE
            addView(level, FrameLayout.LayoutParams(dp(12), dp(3), Gravity.CENTER_HORIZONTAL))
        }
        bannerBody = text("", 20f, TEXT, SamType.subtitle(this)).apply {
            setLineSpacing(0f, 1.15f)
            maxLines = 5; ellipsize = TextUtils.TruncateAt.END
            TextViewCompat.setAutoSizeTextTypeUniformWithConfiguration(this, 15, 21, 1, TypedValue.COMPLEX_UNIT_SP)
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
        // a × in the corner, as desktop notifications have: it never runs off a short screen like a bottom row did
        closeRow = text("", 1f, TEXT_DIM, SamType.label(this)).apply { visibility = View.GONE }
        val closeX = ImageView(this).apply {
            setImageResource(R.drawable.ic_close); imageTintList = ColorStateList.valueOf(TEXT_DIM)
            setPadding(dp(12), dp(12), dp(12), dp(12))
            contentDescription = "Close Sam's message"
            isClickable = true; isFocusable = true
            setOnClickListener { dismissedKey = cardKey; hideBanner() }
        }
        banner = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            background = glass(this, 26)
            elevation = dp(14f)
            setPadding(dp(16), dp(8), dp(16), dp(14))
            visibility = View.GONE
            addView(LinearLayout(context).apply {
                gravity = Gravity.CENTER_VERTICAL
                addView(bannerFace, LinearLayout.LayoutParams(dp(40), dp(40)).apply { marginEnd = dp(12) })
                addView(LinearLayout(context).apply {
                    orientation = LinearLayout.VERTICAL
                    addView(bannerTitle)
                    addView(levelTrack, LinearLayout.LayoutParams(MATCH_PARENT, dp(3)).apply { topMargin = dp(6) })
                }, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
                addView(closeX, LinearLayout.LayoutParams(dp(48), dp(48)).apply { marginEnd = -dp(8) })
            })
            addView(bannerBody, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = dp(10) })
            addView(bannerExtra, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = dp(6) })
            addView(actionRow, LinearLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT).apply { topMargin = dp(8) })
            addView(closeRow, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT))
            setOnTouchListener { _, _ -> bannerTimer?.cancel(); scheduleBannerHide(); false }
        }

        // the dock, hidden at the left edge until a tap
        dock = Dock(this, editable = true, onSam = { toggleDock(false); talkOrStart() }, onOpened = { toggleDock(false) },
            onEndTrip = { toggleDock(false); TripStarter.stop(this) })
        dock.background = glass(dock, 28)

        // Sam off: one button and one line, centred on the wallpaper
        startButton = pill("Start Sam", WARM, INK) { talkOrStart() }.apply { textSize = 20f; typeface = SamType.headline(this@CarActivity) }
        welcome = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER_HORIZONTAL
            addView(startButton, LinearLayout.LayoutParams(dp(240), dp(60)))
            welcomeLine = text(Words.t("welcome", lang), 15f, TEXT, SamType.body(this@CarActivity)).apply {
                gravity = Gravity.CENTER; background = glass(this, 18); setPadding(dp(16), dp(8), dp(16), dp(8))
            }
            addView(welcomeLine, LinearLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT).apply { topMargin = dp(14) })
        }
        hint = text(Words.t("hint", lang), 14f, TEXT, SamType.body(this)).apply {
            gravity = Gravity.CENTER; alpha = 0f
            maxWidth = resources.displayMetrics.widthPixels - dp(132)       // clear of the screen edge and the SOS corner
            background = glass(this, 18); setPadding(dp(16), dp(8), dp(16), dp(8))
        }

        val root = FrameLayout(this).apply {
            setBackgroundColor(0xFF140F17.toInt())
            addView(wallpaper, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
            addView(topBar, FrameLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT, Gravity.TOP))
            if (!wide) addView(clockUpright, FrameLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT, Gravity.CENTER_HORIZONTAL or Gravity.TOP).apply { topMargin = dp(84) })
            addView(welcome, FrameLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT, Gravity.CENTER))
            addView(banner, FrameLayout.LayoutParams(if (wide) dp(520) else MATCH_PARENT, WRAP_CONTENT, Gravity.TOP or Gravity.CENTER_HORIZONTAL).apply {
                topMargin = dp(72); marginStart = dp(12); marginEnd = dp(12)
            })
            addView(dock, FrameLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT, Gravity.START or Gravity.CENTER_VERTICAL).apply { marginStart = dp(12); topMargin = dp(36) })
            addView(hint, FrameLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT, Gravity.BOTTOM or Gravity.CENTER_HORIZONTAL).apply {
                bottomMargin = dp(28); marginStart = dp(16); marginEnd = dp(96)
            })
            addView(sos, FrameLayout.LayoutParams(dp(68), dp(68), Gravity.BOTTOM or Gravity.END).apply { bottomMargin = dp(22); marginEnd = dp(18) })
            isClickable = true
            setOnClickListener { toggleDock() }                         // a tap on the wallpaper: the dock
            setOnLongClickListener { askWallpaper(); true }             // a long press: change the wallpaper
        }
        if (!wide) lifecycleScope.launch {                               // upright: the time sits large on the wallpaper
            val time = SimpleDateFormat("HH:mm", Locale.getDefault()); val day = SimpleDateFormat("EEEE d MMMM", Locale.getDefault())
            while (true) { bigTime.text = time.format(Date()); bigDate.text = day.format(Date()); delay(20_000) }
        }
        dock.post { dock.translationX = -(dock.width + dp(24)).toFloat(); dock.alpha = 0f
            dock.importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS }
        return root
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
        // the desktop's tokens: plum glass surfaces, near-white text, Sam's warm orange and the driver's cool blue
        val SURFACE = 0xFF1B1622.toInt()      // notifications: opaque, nothing shows through what Sam says
        val BAR = 0xCC0E0A12.toInt()
        val CHIP = 0xCC191420.toInt()
        val ROW = 0x8CFFFFFF.toInt()          // a brighter inset inside the glass
        val TEXT = 0xFF15121A.toInt()         // ink on the white glass
        val TEXT_DIM = 0xFF4E4856.toInt()
        val KM = 0xFFB54E0C.toInt()           // Sam's orange, deep enough to read on white
        val WARM = 0xFFF58A3A.toInt()
        val COOL = 0xFF7CC0FF.toInt()
        val READY = 0xFF8FD6A4.toInt()
        val MUTED = 0xFF8A8290.toInt()
        val OFF = 0xFF6A6270.toInt()
        val GO = 0xFF1F7A45.toInt()
        val INK = 0xFF1A0E08.toInt()
        val SOS = 0xFFE5484D.toInt()
    }
}
