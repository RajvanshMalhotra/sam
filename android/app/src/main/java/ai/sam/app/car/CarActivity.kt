package ai.sam.app.car

import ai.sam.app.MainActivity
import ai.sam.app.R
import ai.sam.app.TripStarter
import ai.sam.app.core.SamState
import ai.sam.app.core.SamStatus
import ai.sam.app.nav.MapsLauncher
import ai.sam.app.net.Briefing
import ai.sam.app.net.NavPoint
import ai.sam.app.net.Navigate
import ai.sam.app.net.PhoneAction
import ai.sam.app.net.PlaceCard
import ai.sam.app.phone.PhoneActions
import ai.sam.app.safety.Sos
import android.Manifest
import android.animation.ObjectAnimator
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
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.view.WindowManager
import android.widget.HorizontalScrollView
import android.widget.ImageButton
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
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.launch
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/**
 * Sam's app. In a car with no screen, the phone on its mount is the whole interface; on an aftermarket Android stereo
 * it's the same screen, wider. Read at arm's length in glare and at night, so: one status line in big type, what Sam
 * said, what he found as kilometre stones to tap, and one big Talk button where the thumb reaches. The visual
 * language is Indian road signage: places are milestones (yellow cap, white stone, the km big), the trip briefing is
 * a green direction board. Upright, it stacks; sideways or on a stereo, Sam on the left and what he found on the right.
 */
class CarActivity : AppCompatActivity() {
    private lateinit var lamp: View
    private lateinit var statusText: TextView
    private lateinit var voiceChip: TextView
    private lateinit var heardText: TextView
    private lateinit var saidText: TextView
    private lateinit var actionRow: LinearLayout
    private lateinit var actionText: TextView
    private lateinit var talk: LinearLayout
    private lateinit var talkIcon: ImageView
    private lateinit var talkText: TextView
    private lateinit var connection: TextView
    private lateinit var clock: TextView
    private lateinit var foundTitle: TextView
    private lateinit var foundBox: LinearLayout
    private lateinit var song: TextView
    private lateinit var playPause: ImageButton
    private lateinit var mute: TextView
    private lateinit var trip: TextView
    private val modeButtons = mutableMapOf<String, TextView>()
    private var pulse: ValueAnimator? = null
    private var choosing: String? = null          // the stone tapped, until Maps opens
    private var wide = true
    private var compact = false

    private val prefs by lazy { getSharedPreferences("sam", MODE_PRIVATE) }
    private val permissions = registerForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) {
        if (TripStarter.ready(this)) TripStarter.start(this) else openSettings()
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        WindowCompat.setDecorFitsSystemWindows(window, false)
        window.attributes = window.attributes.apply {     // the asphalt runs under a camera notch too
            layoutInDisplayCutoutMode = WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES
        }
        WindowInsetsControllerCompat(window, window.decorView).apply {
            hide(WindowInsetsCompat.Type.systemBars())
            systemBarsBehavior = WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
        }
        val c = resources.configuration
        wide = c.screenWidthDp > c.screenHeightDp
        compact = c.screenHeightDp < 480          // a phone on its side: everything must fit in ~360 dp
        setContentView(build())
        if (savedInstanceState == null && prefs.getString("token", "").isNullOrBlank()) openSettings()   // first run

        lifecycleScope.launch {
            repeatOnLifecycle(Lifecycle.State.STARTED) {
                launch {
                    combine(SamState.status, SamState.muted, SamState.running, SamState.connected, SamState.voice) {
                        s, m, r, k, v -> listOf(s, m, r, k, v)
                    }.collect { (s, m, r, k, v) -> showStatus(s as SamStatus, m as Boolean, r as Boolean, k as Boolean, v as String?) }
                }
                launch { SamState.heard.collect { heardText.text = if (it.isBlank()) "" else "You said: $it" } }
                launch { SamState.said.collect { if (SamState.running.value) saidText.text = it } }
                launch {
                    SamState.lastAction.collect {
                        actionText.text = it
                        actionRow.visibility = if (it.isBlank()) View.GONE else View.VISIBLE
                        if (it.startsWith("Route to")) { choosing = null; showFound() }
                    }
                }
                launch { SamState.places.collect { showFound() } }
                launch { SamState.briefing.collect { showFound() } }
                launch {
                    combine(SamState.voice, SamState.voices, SamState.running) { v, all, r -> Triple(v, all, r) }
                        .collect { (v, all, r) ->
                            voiceChip.text = CarText.voiceLabel(v)
                            voiceChip.contentDescription = "${CarText.voiceLabel(v)}. Double tap to change voice."
                            voiceChip.visibility = if (r && all.isNotEmpty()) View.VISIBLE else View.GONE
                        }
                }
                launch { SamState.nowPlaying.collect(::showSong) }
                launch { SamState.mode.collect(::showMode) }
                launch {
                    val fmt = SimpleDateFormat("HH:mm", Locale.getDefault())
                    while (true) { clock.text = fmt.format(Date()); delay(15_000) }
                }
            }
        }
    }

    override fun onResume() {
        super.onResume()
        showStatus(SamState.status.value, SamState.muted.value, SamState.running.value, SamState.connected.value,
            SamState.voice.value)   // back from settings: "Set up Sam" may now be "Start Sam"
    }

    // ---- what it shows -------------------------------------------------------------------------------------

    private fun showStatus(status: SamStatus, muted: Boolean, running: Boolean, connected: Boolean, voice: String?) {
        val shown = if (running) status else SamStatus.OFF
        statusText.text = CarText.status(shown, muted, connected, voice)
        connection.text = CarText.connection(running, connected)
        connection.visibility = if (running) View.VISIBLE else View.GONE    // off, the status line already says so
        val lit = when {
            !running || !connected || muted -> KERB
            status == SamStatus.LISTENING -> CAP
            status == SamStatus.SPEAKING -> GO
            status == SamStatus.THINKING -> REFLECT
            else -> DIM
        }
        (lamp.background as GradientDrawable).setColor(lit)

        val setUp = !prefs.getString("token", "").isNullOrBlank()
        talkText.text = if (!running && !setUp) "Set up Sam" else CarText.talkLabel(status, muted, running)
        talkIcon.setImageResource(when {
            !running -> R.drawable.ic_play
            status == SamStatus.SPEAKING -> R.drawable.ic_stop
            muted -> R.drawable.ic_mic_off
            else -> R.drawable.ic_mic
        })
        val listening = running && status == SamStatus.LISTENING && !muted
        talk.isEnabled = !listening && (connected || !running)
        talk.alpha = if (talk.isEnabled) 1f else 0.6f
        talk.contentDescription = talkText.text

        // off, starting Sam is the one thing to do: no mute for a mic that isn't on, no trip to end
        trip.visibility = if (running) View.VISIBLE else View.GONE
        mute.visibility = if (running) View.VISIBLE else View.GONE
        if (!running) saidText.text = OFF_NOTE else if (saidText.text == OFF_NOTE) saidText.text = SamState.said.value
        mute.text = if (muted) "Unmute" else "Mute"
        mute.background = pill(if (muted) CAP else KERB)
        mute.setTextColor(if (muted) INK else REFLECT)
        modeButtons.values.forEach { it.isEnabled = running; it.alpha = if (running) 1f else 0.45f }

        // the lamp breathes only while Sam listens: the one moment the driver needs to know he's being heard
        pulse?.cancel()
        lamp.alpha = 1f
        if (listening && connected && ValueAnimator.areAnimatorsEnabled()) {
            pulse = ObjectAnimator.ofFloat(lamp, View.ALPHA, 1f, 0.35f).apply {
                duration = 560; repeatMode = ValueAnimator.REVERSE; repeatCount = ValueAnimator.INFINITE; start()
            }
        }
    }

    /** What came last: a briefing (the board) or a search's places (the stones). The service keeps only the newest. */
    private fun showFound() {
        foundBox.removeAllViews()
        val brief = SamState.briefing.value
        val found = SamState.places.value
        when {
            brief != null -> {
                foundTitle.text = "Mission briefing"
                foundBox.addView(board(brief))
                brief.stop?.let {
                    foundBox.addView(text("A stop on the way", 15f, DIM, SamType.label(this)).apply { setPadding(0, dp(14), 0, dp(8)) })
                    foundBox.addView(stones(listOf(it)))
                }
            }
            found != null && found.places.isNotEmpty() -> {
                foundTitle.text = CarText.placesTitle(found.title, found.places.size)
                foundBox.addView(stones(found.places))
            }
            else -> {
                foundTitle.text = "Try saying"
                for (line in CarText.TRY) foundBox.addView(text(line, 17f, REFLECT, SamType.body(this)).apply {
                    setPadding(0, dp(6), 0, dp(6))
                })
            }
        }
    }

    private fun showSong(s: ai.sam.app.core.Song?) {
        song.text = s?.let { it.title + if (it.artist.isNotBlank()) ", ${it.artist}" else "" } ?: "Nothing playing"
        val playing = s?.playing == true
        playPause.setImageResource(if (playing) R.drawable.ic_pause else R.drawable.ic_play)
        playPause.contentDescription = if (playing) "Pause music" else "Play music"
    }

    private fun showMode(mode: String) = modeButtons.forEach { (m, b) ->
        val on = m == mode
        b.background = if (on) pill(REFLECT) else null
        b.setTextColor(if (on) ASPHALT else DIM)
        b.isSelected = on
    }

    // ---- road signage ---------------------------------------------------------------------------------------

    /** The green direction board: where, how far, how long, the weather there. */
    private fun board(b: Briefing): View = LinearLayout(this).apply {
        orientation = LinearLayout.VERTICAL
        background = GradientDrawable().apply { setColor(BOARD); cornerRadius = dp(10).toFloat(); setStroke(dp(3), REFLECT) }
        setPadding(dp(18), dp(14), dp(18), dp(16))
        if (b.destination == null) {
            addView(text("Where to?", 30f, REFLECT, SamType.headline(context)))
            addView(text("Trip mode is on. Tell Sam where you're headed.", 16f, REFLECT, SamType.body(context)).apply {
                setPadding(0, dp(6), 0, 0)
            })
            return@apply
        }
        addView(LinearLayout(context).apply {
            gravity = Gravity.CENTER_VERTICAL
            addView(ImageView(context).apply { setImageResource(R.drawable.ic_directions); imageTintList = ColorStateList.valueOf(REFLECT) },
                LinearLayout.LayoutParams(dp(30), dp(30)).apply { marginEnd = dp(10) })
            addView(text(b.destination, 30f, REFLECT, SamType.headline(context)).apply { maxLines = 1; ellipsize = TextUtils.TruncateAt.END },
                LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
            b.km?.let { addView(text("$it km", 30f, REFLECT, SamType.number(context)).apply { setPadding(dp(10), 0, 0, 0) }) }
        })
        b.etaMinutes?.let {
            addView(text("About ${CarText.duration(it)} to go", 17f, REFLECT, SamType.label(context)).apply {
                setPadding(dp(40), dp(6), 0, 0)
            })
        }
        b.weather?.let { w ->
            addView(LinearLayout(context).apply {
                gravity = Gravity.CENTER_VERTICAL
                addView(ImageView(context).apply { setImageResource(R.drawable.ic_cloud); imageTintList = ColorStateList.valueOf(REFLECT) },
                    LinearLayout.LayoutParams(dp(20), dp(20)).apply { marginEnd = dp(8) })
                addView(text("There now: ${w.replace(" · ", ", ")}", 16f, REFLECT, SamType.body(context)))
            }, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = dp(10); marginStart = dp(40) })
        }
    }

    /** Places as a row of kilometre stones, to swipe and tap. */
    private fun stones(places: List<PlaceCard>): View = HorizontalScrollView(this).apply {
        isHorizontalScrollBarEnabled = false
        addView(LinearLayout(context).apply {
            places.forEach { addView(stone(it), LinearLayout.LayoutParams(dp(if (compact) 128 else 144), WRAP_CONTENT).apply { marginEnd = dp(12) }) }
        })
    }

    private fun stone(p: PlaceCard): View = LinearLayout(this).apply {
        val picked = choosing == p.placeId
        orientation = LinearLayout.VERTICAL
        isClickable = true; isFocusable = true
        val d = CarText.stoneDistance(p.km)
        contentDescription = p.name + (d?.let { ", ${it.first} ${it.second}" } ?: "") + ". Double tap to go."
        val r = dp(if (compact) 64 else 72).toFloat()
        // the yellow cap: rounded like a milestone's head, the place's name on it
        addView(text(p.name, 15f, INK, SamType.title(context)).apply {
            maxLines = 3; ellipsize = TextUtils.TruncateAt.END; gravity = Gravity.CENTER
            background = GradientDrawable().apply { setColor(CAP); cornerRadii = floatArrayOf(r, r, r, r, 0f, 0f, 0f, 0f) }
            setPadding(dp(12), dp(if (compact) 14 else 22), dp(12), dp(if (compact) 6 else 10))
            minHeight = dp(if (compact) 64 else 96)
        }, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT))
        // the white stone: the distance, big, then what helps choose
        addView(LinearLayout(context).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER_HORIZONTAL
            val b = dp(6).toFloat()
            background = GradientDrawable().apply { setColor(STONE); cornerRadii = floatArrayOf(0f, 0f, 0f, 0f, b, b, b, b) }
            setPadding(dp(10), dp(if (compact) 4 else 10), dp(10), dp(if (compact) 8 else 14))
            if (d != null) addView(LinearLayout(context).apply {
                gravity = Gravity.BOTTOM or Gravity.CENTER_HORIZONTAL
                addView(text(d.first, if (compact) 30f else 40f, INK, SamType.number(context)))
                addView(text(" ${d.second}", 17f, INK, SamType.label(context)).apply { setPadding(0, 0, 0, dp(5)) })
            })
            val facts = if (picked) listOf("Starting…") else CarText.stoneFacts(p)
            for (f in facts) addView(text(f, 15f, INK_SOFT, SamType.label(context)).apply { setPadding(0, dp(3), 0, 0) })
            if (d == null && facts.isEmpty()) addView(text("Tap to go", 15f, INK_SOFT, SamType.label(context)))
        }, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT))
        if (picked) foreground = GradientDrawable().apply { setColor(Color.TRANSPARENT); cornerRadius = dp(8).toFloat(); setStroke(dp(4), GO) }
        setOnClickListener { choose(p) }
    }

    // ---- what it does --------------------------------------------------------------------------------------

    private fun choose(p: PlaceCard) {
        if (SamState.running.value && SamState.connected.value) {
            choosing = p.placeId                   // shown as "Starting…" until Maps opens: nothing is claimed early
            SamState.chosen.tryEmit(p.placeId)     // the server starts the route, so Sam knows where they're going
            showFound()
        } else {
            MapsLauncher.launch(this, Navigate(NavPoint(p.lat, p.lng, p.name), emptyList()))
        }
    }

    private fun startOrTalk() {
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

    private fun media(action: String) = PhoneActions.run(this, PhoneAction(action = action))

    // ---- layout --------------------------------------------------------------------------------------------

    private fun build(): View {
        // header: the name, whether the server is there, the mode, the time, settings
        connection = text("Off", 15f, DIM, SamType.body(this))
        clock = text("", 18f, REFLECT, SamType.label(this))
        val modes = LinearLayout(this).apply {
            background = pill(KERB)
            setPadding(dp(3), dp(3), dp(3), dp(3))
            for ((m, label) in listOf("simple" to "Simple", "trip" to "Trip", "date" to "Date")) {
                val b = text(label, 15f, DIM, SamType.label(context)).apply {
                    gravity = Gravity.CENTER
                    setPadding(dp(if (compact) 10 else 13), 0, dp(if (compact) 10 else 13), 0)
                    contentDescription = "$label mode"
                    isClickable = true
                    setOnClickListener { if (SamState.running.value) SamState.modeRequests.tryEmit(m) }
                }
                modeButtons[m] = b
                addView(b, LinearLayout.LayoutParams(WRAP_CONTENT, dp(40)))
            }
        }
        val settings = ImageButton(this).apply {
            setImageResource(R.drawable.ic_settings)
            imageTintList = ColorStateList.valueOf(REFLECT)
            background = null
            contentDescription = "Settings: connection, voices, SOS contacts"
            setOnClickListener { openSettings() }
        }
        val header = LinearLayout(this).apply {
            gravity = Gravity.CENTER_VERTICAL
            addView(LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                addView(text("Sam", 26f, REFLECT, SamType.headline(context)))
                addView(connection)
            })
            addView(View(context), LinearLayout.LayoutParams(0, 1, 1f))
            addView(modes)
            if (wide) addView(clock, LinearLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT).apply { marginStart = dp(16) })
            addView(settings, LinearLayout.LayoutParams(dp(48), dp(48)).apply { marginStart = dp(4) })
        }

        // Sam: his status in big words, whose voice, what you said, what he said, what he did
        lamp = View(this).apply {
            background = GradientDrawable().apply { shape = GradientDrawable.OVAL; setColor(KERB) }
            importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
        }
        statusText = text("", if (compact) 28f else 38f, REFLECT, SamType.headline(this)).apply {
            maxLines = 1; ellipsize = TextUtils.TruncateAt.END
            accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE
        }
        voiceChip = text("", 15f, CAP, SamType.label(this)).apply {
            background = GradientDrawable().apply { cornerRadius = dp(18).toFloat(); setStroke(dp(2), CAP) }
            setPadding(dp(14), dp(8), dp(14), dp(8))
            visibility = View.GONE
            isClickable = true; isFocusable = true
            setOnClickListener {     // Sam's own → each voice they added → back
                SamState.voiceRequests.tryEmit(CarText.nextVoice(SamState.voice.value, SamState.voices.value))
            }
        }
        heardText = text("", 16f, DIM, SamType.body(this)).apply { maxLines = if (compact) 1 else 2; ellipsize = TextUtils.TruncateAt.END }
        if (compact) heardText.visibility = View.GONE        // sideways, the answer matters more than the echo
        saidText = text("", 26f, REFLECT, SamType.body(this)).apply {
            setLineSpacing(0f, 1.12f)     // Devanagari's marks need some room
            // the whole answer, shrinking to fit the space there is rather than cut mid-line
            TextViewCompat.setAutoSizeTextTypeUniformWithConfiguration(this, 14, if (compact) 24 else 30, 1, TypedValue.COMPLEX_UNIT_SP)
        }
        actionText = text("", 16f, GO, SamType.label(this)).apply { maxLines = 2; ellipsize = TextUtils.TruncateAt.END }
        actionRow = LinearLayout(this).apply {
            gravity = Gravity.CENTER_VERTICAL
            visibility = View.GONE
            addView(ImageView(context).apply { setImageResource(R.drawable.ic_check); imageTintList = ColorStateList.valueOf(GO) },
                LinearLayout.LayoutParams(dp(22), dp(22)))
            addView(actionText, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f).apply { marginStart = dp(8) })
        }
        val statusRow = LinearLayout(this).apply {
            gravity = Gravity.CENTER_VERTICAL
            addView(lamp, LinearLayout.LayoutParams(dp(14), dp(14)).apply { marginEnd = dp(12) })
            addView(statusText, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
            if (compact) addView(voiceChip, LinearLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT).apply { marginStart = dp(10) })
        }
        val sam = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            addView(statusRow)
            // a short screen keeps the chip on the status line, so the answer keeps its room
            if (!compact) addView(voiceChip, LinearLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT).apply { topMargin = dp(10) })
            addView(heardText, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = dp(12) })
            addView(saidText, LinearLayout.LayoutParams(MATCH_PARENT, 0, 1f).apply { topMargin = dp(if (compact) 6 else 12) })
            addView(actionRow, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = dp(8) })
        }

        // what Sam found: stones, the board, or what to try
        foundTitle = text("Try saying", 16f, DIM, SamType.label(this))
        foundBox = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        val found = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            addView(foundTitle, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { bottomMargin = dp(10) })
            addView(ScrollView(context).apply { isVerticalScrollBarEnabled = false; addView(foundBox) },
                LinearLayout.LayoutParams(MATCH_PARENT, 0, 1f))
        }

        // the one big button
        talkIcon = ImageView(this).apply { imageTintList = ColorStateList.valueOf(INK) }
        talkText = text("Start Sam", if (compact) 21f else 24f, INK, SamType.label(this))
        talk = LinearLayout(this).apply {
            gravity = Gravity.CENTER
            background = GradientDrawable().apply { setColor(CAP); cornerRadius = dp(18).toFloat() }
            isClickable = true; isFocusable = true
            addView(talkIcon, LinearLayout.LayoutParams(dp(28), dp(28)).apply { marginEnd = dp(12) })
            addView(talkText)
            setOnClickListener { startOrTalk() }
        }

        // the car's controls: music, mute, the trip, SOS
        song = text("", 16f, REFLECT, SamType.body(this)).apply { maxLines = 1; ellipsize = TextUtils.TruncateAt.END }
        playPause = iconButton(R.drawable.ic_play, "Play music") {
            media(if (SamState.nowPlaying.value?.playing == true) "pause" else "resume")
        }
        mute = text("Mute", 16f, REFLECT, SamType.label(this)).apply {
            gravity = Gravity.CENTER; background = pill(KERB); setPadding(dp(16), 0, dp(16), 0)
            isClickable = true
            contentDescription = "Mute: Sam stops listening"
            setOnClickListener { SamState.muted.value = !SamState.muted.value }
        }
        trip = text("End trip", 16f, REFLECT, SamType.label(this)).apply {
            gravity = Gravity.CENTER; background = pill(KERB); setPadding(dp(16), 0, dp(16), 0)
            isClickable = true
            setOnClickListener { TripStarter.stop(this@CarActivity) }
        }
        val sos = text("SOS", 22f, REFLECT, SamType.headline(this)).apply {
            gravity = Gravity.CENTER; background = pill(SOS)
            isClickable = true
            contentDescription = "SOS: starts a countdown you can cancel, then alerts your emergency contacts"
            setOnClickListener { Sos.trigger(this@CarActivity, "car screen") }
        }
        val key = { LinearLayout.LayoutParams(dp(52), dp(52)).apply { marginStart = dp(4) } }
        val music = LinearLayout(this).apply {
            gravity = Gravity.CENTER_VERTICAL
            addView(ImageView(context).apply { setImageResource(R.drawable.ic_music); imageTintList = ColorStateList.valueOf(DIM) },
                LinearLayout.LayoutParams(dp(20), dp(20)).apply { marginEnd = dp(10) })
            addView(song, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
            addView(iconButton(R.drawable.ic_prev, "Previous song") { media("previous") }, key())
            addView(playPause, key())
            addView(iconButton(R.drawable.ic_next, "Next song") { media("next") }, key())
        }

        val talkHeight = dp(if (compact) 60 else 76)
        return LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(ASPHALT)
            val pad = dp(if (compact) 12 else 18)
            setPadding(pad, pad, pad, pad)
            addView(header, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { bottomMargin = dp(if (compact) 8 else 18) })
            if (wide) {     // sideways phone or stereo: Sam and Talk on the left, what he found on the right
                addView(LinearLayout(context).apply {
                    addView(LinearLayout(context).apply {
                        orientation = LinearLayout.VERTICAL
                        addView(sam, LinearLayout.LayoutParams(MATCH_PARENT, 0, 1f))
                        addView(talk, LinearLayout.LayoutParams(MATCH_PARENT, talkHeight).apply { topMargin = dp(12) })
                    }, LinearLayout.LayoutParams(0, MATCH_PARENT, 1f))
                    addView(found, LinearLayout.LayoutParams(0, MATCH_PARENT, 1f).apply { marginStart = dp(24) })
                }, LinearLayout.LayoutParams(MATCH_PARENT, 0, 1f))
                addView(LinearLayout(context).apply {
                    gravity = Gravity.CENTER_VERTICAL
                    background = rounded(SHOULDER, 18)
                    setPadding(dp(16), dp(6), dp(6), dp(6))
                    addView(music, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
                    addView(mute, LinearLayout.LayoutParams(WRAP_CONTENT, dp(52)).apply { marginStart = dp(12) })
                    addView(trip, LinearLayout.LayoutParams(WRAP_CONTENT, dp(52)).apply { marginStart = dp(8) })
                    addView(sos, LinearLayout.LayoutParams(dp(84), dp(52)).apply { marginStart = dp(8) })
                }, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = dp(if (compact) 8 else 12) })
            } else {        // upright on the mount: read top to bottom, Talk and SOS low, where the thumb is
                // what Sam said and what he found share the height: a briefing never pushes his answer off the screen
                addView(sam, LinearLayout.LayoutParams(MATCH_PARENT, 0, 1f))
                addView(found, LinearLayout.LayoutParams(MATCH_PARENT, 0, 1f).apply { topMargin = dp(14) })
                addView(talk, LinearLayout.LayoutParams(MATCH_PARENT, talkHeight).apply { topMargin = dp(18) })
                addView(LinearLayout(context).apply {    // gaps sit after mute and the trip: off, SOS alone fills the row
                    addView(mute, LinearLayout.LayoutParams(0, dp(56), 1f).apply { marginEnd = dp(10) })
                    addView(trip, LinearLayout.LayoutParams(0, dp(56), 1f).apply { marginEnd = dp(10) })
                    addView(sos, LinearLayout.LayoutParams(0, dp(56), 1f))
                }, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = dp(12) })
                addView(LinearLayout(context).apply {
                    background = rounded(SHOULDER, 18)
                    setPadding(dp(16), dp(4), dp(6), dp(4))
                    addView(music, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT))
                }, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = dp(12) })
            }
        }
    }

    private fun text(s: String, sp: Float, color: Int, face: Typeface) = TextView(this).apply {
        text = s; textSize = sp; setTextColor(color); typeface = face
    }

    private fun iconButton(icon: Int, description: String, onTap: () -> Unit) = ImageButton(this).apply {
        setImageResource(icon)
        imageTintList = ColorStateList.valueOf(REFLECT)
        background = pill(KERB)
        contentDescription = description
        setOnClickListener { onTap() }
    }

    private fun pill(color: Int) = rounded(color, 16)
    private fun rounded(color: Int, radiusDp: Int) = GradientDrawable().apply {
        setColor(color); cornerRadius = dp(radiusDp).toFloat()
    }
    private fun dp(v: Int) = (v * resources.displayMetrics.density).toInt()

    override fun onDestroy() {
        pulse?.cancel()
        super.onDestroy()
    }

    private companion object {
        // Indian road signage, at night: asphalt, retroreflective white, the milestone's yellow cap, the
        // direction board's green. Text contrast ≥ 4.5:1 everywhere (REFLECT and DIM on ASPHALT, INK on CAP and STONE).
        val ASPHALT = Color.parseColor("#17191B")
        val SHOULDER = Color.parseColor("#202326")    // the music bar's ground
        val KERB = Color.parseColor("#2D3136")        // quiet buttons
        val REFLECT = Color.parseColor("#F4F4EF")
        val DIM = Color.parseColor("#A2A8AD")
        val CAP = Color.parseColor("#F2C230")         // milestone yellow: the main action and the stones
        val STONE = Color.parseColor("#ECEBE4")
        val INK = Color.parseColor("#1B1A16")
        val INK_SOFT = Color.parseColor("#4A4840")
        val BOARD = Color.parseColor("#0E5A3A")       // NH direction-board green
        val GO = Color.parseColor("#4FD18B")          // done, and speaking
        val SOS = Color.parseColor("#E5484D")
        // what the mic does, said where the driver decides to start it
        const val OFF_NOTE = "Tap Start Sam, then say “Hey Sam” whenever you need him. The phone listens only for " +
            "those two words, and nothing you say leaves it until you say them."
    }
}
