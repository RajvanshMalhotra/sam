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
import ai.sam.app.net.Places
import ai.sam.app.phone.PhoneActions
import ai.sam.app.safety.Sos
import android.Manifest
import android.animation.ObjectAnimator
import android.animation.PropertyValuesHolder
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
import android.widget.FrameLayout
import android.widget.ImageButton
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.core.view.WindowCompat
import androidx.core.widget.TextViewCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.WindowInsetsControllerCompat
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
 * Sam's own car screen: the whole interface in a car with no screen (the phone on a mount), and the same app
 * installed on an aftermarket Android stereo. One job comes first: talking to Sam. What he found sits beside it to
 * tap, and what he actually did is shown as done. Wide screens put the two side by side; a phone held upright stacks.
 */
class CarActivity : AppCompatActivity() {
    private lateinit var orb: FrameLayout
    private lateinit var orbIcon: ImageView
    private lateinit var statusText: TextView
    private lateinit var heardText: TextView
    private lateinit var voiceChip: TextView
    private lateinit var saidText: TextView
    private lateinit var actionRow: LinearLayout
    private lateinit var actionText: TextView
    private lateinit var talk: LinearLayout
    private lateinit var talkIcon: ImageView
    private lateinit var talkText: TextView
    private lateinit var connection: TextView
    private lateinit var connectionDot: View
    private lateinit var clock: TextView
    private lateinit var placesTitle: TextView
    private lateinit var placesHint: TextView
    private lateinit var placesList: LinearLayout
    private lateinit var song: TextView
    private lateinit var playPause: ImageButton
    private lateinit var mute: LinearLayout
    private lateinit var muteIcon: ImageView
    private lateinit var muteText: TextView
    private lateinit var trip: TextView
    private val modeButtons = mutableMapOf<String, TextView>()
    private var pulse: ValueAnimator? = null
    private var choosing: String? = null          // the place tapped, until Maps opens
    private var wide = true
    private var compact = false

    private val permissions = registerForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) {
        if (TripStarter.ready(this)) TripStarter.start(this) else openSetup()
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        WindowCompat.setDecorFitsSystemWindows(window, false)
        WindowInsetsControllerCompat(window, window.decorView).apply {
            hide(WindowInsetsCompat.Type.systemBars())
            systemBarsBehavior = WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
        }
        val c = resources.configuration
        wide = c.screenWidthDp > c.screenHeightDp
        compact = c.screenHeightDp < 480          // a phone on its side: everything must fit in ~360 dp
        setContentView(build())

        lifecycleScope.launch {
            repeatOnLifecycle(Lifecycle.State.STARTED) {
                launch {
                    combine(SamState.status, SamState.muted, SamState.running, SamState.connected) { s, m, r, k ->
                        listOf(s, m, r, k)
                    }.collect { (s, m, r, k) -> showStatus(s as SamStatus, m as Boolean, r as Boolean, k as Boolean) }
                }
                launch { SamState.heard.collect { heardText.text = if (it.isBlank()) "" else "You: $it" } }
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
                            voiceChip.contentDescription = "${CarText.voiceLabel(v).substringBefore(" ·")}. Tap to change voice."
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

    // ---- what it shows -------------------------------------------------------------------------------------

    private fun showStatus(status: SamStatus, muted: Boolean, running: Boolean, connected: Boolean) {
        val shown = if (running) status else SamStatus.OFF
        statusText.text = CarText.status(shown, muted, connected)
        connection.text = CarText.connection(running, connected)
        (connectionDot.background as GradientDrawable).setColor(when { !running -> OFF; connected -> SPEAKING; else -> THINKING })
        val color = when {
            !running || !connected -> OFF
            muted -> MUTED
            else -> when (status) {
                SamStatus.LISTENING -> LISTENING
                SamStatus.THINKING -> THINKING
                SamStatus.SPEAKING -> SPEAKING
                else -> ACCENT
            }
        }
        (orb.background as GradientDrawable).setColor(color)
        orbIcon.setImageResource(if (muted) R.drawable.ic_mic_off else R.drawable.ic_mic)
        orbIcon.imageTintList = ColorStateList.valueOf(if (color == OFF || color == MUTED) Color.WHITE else INK)

        talkText.text = CarText.talkLabel(status, muted, running)
        talkIcon.setImageResource(when {
            !running -> R.drawable.ic_play
            status == SamStatus.SPEAKING -> R.drawable.ic_stop
            else -> R.drawable.ic_mic
        })
        val listening = running && status == SamStatus.LISTENING && !muted
        talk.isEnabled = !listening && (connected || !running)
        talk.alpha = if (talk.isEnabled) 1f else 0.55f
        talk.contentDescription = talkText.text

        // off, "Start Sam" is the one thing to do: no second start button, no mute for a mic that isn't on
        trip.visibility = if (running) View.VISIBLE else View.GONE
        mute.visibility = if (running) View.VISIBLE else View.GONE
        if (!running) saidText.text = OFF_NOTE else if (saidText.text == OFF_NOTE) saidText.text = SamState.said.value
        muteText.text = if (muted) "Unmute" else "Mute"
        muteIcon.setImageResource(if (muted) R.drawable.ic_mic_off else R.drawable.ic_mic)
        mute.background = pill(if (muted) MUTED else PANEL_2)
        modeButtons.values.forEach { it.isEnabled = running; it.alpha = if (running) 1f else 0.5f }

        pulse?.cancel()
        orb.scaleX = 1f; orb.scaleY = 1f; orb.alpha = 1f
        val ms = when (status) { SamStatus.LISTENING -> 520L; SamStatus.SPEAKING -> 760L; SamStatus.THINKING -> 1100L
                                 else -> 0L }
        if (running && connected && !muted && ms > 0 && ValueAnimator.areAnimatorsEnabled()) {   // reduced motion: still
            pulse = ObjectAnimator.ofPropertyValuesHolder(orb,
                PropertyValuesHolder.ofFloat(View.SCALE_X, 1f, 1.1f), PropertyValuesHolder.ofFloat(View.SCALE_Y, 1f, 1.1f),
                PropertyValuesHolder.ofFloat(View.ALPHA, 1f, 0.8f)).apply {
                duration = ms; repeatMode = ValueAnimator.REVERSE; repeatCount = ValueAnimator.INFINITE; start()
            }
        }
    }

    /** The panel shows whatever came last: a briefing or a search's places (the service keeps only the newest). */
    private fun showFound() {
        val brief = SamState.briefing.value
        if (brief != null) showBriefing(brief) else showPlaces(SamState.places.value)
    }

    private fun showBriefing(b: Briefing) {
        placesList.removeAllViews()
        placesTitle.text = "Mission briefing"
        placesHint.text = if (b.destination == null) "Trip mode is on. Tell Sam where you're headed." else "Trip mode is on."
        CarText.briefingRoute(b)?.let { placesList.addView(briefLine(R.drawable.ic_directions, it)) }
        b.weather?.let { placesList.addView(briefLine(R.drawable.ic_cloud, "There: $it")) }
        b.stop?.let { placesList.addView(placeCard(it, 1)) }
    }

    private fun briefLine(icon: Int, line: String) = LinearLayout(this).apply {
        gravity = Gravity.CENTER_VERTICAL
        background = rounded(PANEL_2, 14)
        setPadding(dp(16), dp(14), dp(16), dp(14))
        layoutParams = LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { bottomMargin = dp(10) }
        addView(ImageView(context).apply { setImageResource(icon); imageTintList = ColorStateList.valueOf(ACCENT) },
            LinearLayout.LayoutParams(dp(22), dp(22)).apply { marginEnd = dp(12) })
        addView(text(line, 18f, Color.WHITE, bold = true), LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
    }

    private fun showPlaces(found: Places?) {
        placesList.removeAllViews()
        if (found == null || found.places.isEmpty()) {
            placesTitle.text = "Things to try"
            placesHint.text = "Places Sam finds show up here. Tap one to go."
            for (line in CarText.TRY) placesList.addView(tryLine(line))
            return
        }
        placesTitle.text = CarText.placesTitle(found.title, found.places.size)
        placesHint.text = "Sam suggests the best one or two. Tap any to go."
        found.places.forEachIndexed { i, p -> placesList.addView(placeCard(p, i + 1)) }
    }

    private fun showSong(s: ai.sam.app.core.Song?) {
        song.text = s?.let { it.title + if (it.artist.isNotBlank()) " · ${it.artist}" else "" } ?: "Nothing playing"
        val playing = s?.playing == true
        playPause.setImageResource(if (playing) R.drawable.ic_pause else R.drawable.ic_play)
        playPause.contentDescription = if (playing) "Pause music" else "Play music"
    }

    private fun showMode(mode: String) = modeButtons.forEach { (m, b) ->
        val on = m == mode
        b.background = if (on) pill(ACCENT) else null
        b.setTextColor(if (on) INK else DIM)
        b.isSelected = on
    }

    private fun placeCard(p: PlaceCard, n: Int): View = LinearLayout(this).apply {
        val picked = choosing == p.placeId
        orientation = LinearLayout.HORIZONTAL
        gravity = Gravity.CENTER_VERTICAL
        background = rounded(PANEL_2, 14).apply { if (picked) setStroke(dp(2), ACCENT) }
        setPadding(dp(14), dp(12), dp(12), dp(12))
        layoutParams = LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { bottomMargin = dp(10) }
        addView(text("$n", 16f, DIM, bold = true).apply { gravity = Gravity.CENTER },
            LinearLayout.LayoutParams(dp(28), WRAP_CONTENT))
        addView(LinearLayout(context).apply {
            orientation = LinearLayout.VERTICAL
            addView(text(p.name, 19f, Color.WHITE, bold = true).apply { maxLines = 1; ellipsize = TextUtils.TruncateAt.END })
            val line = CarText.placeLine(p)
            if (line.isNotBlank()) addView(text(line, 15f, DIM).apply { maxLines = 1; ellipsize = TextUtils.TruncateAt.END })
        }, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f).apply { marginStart = dp(6) })
        addView(chip(if (picked) "Starting…" else "Go", R.drawable.ic_directions, ACCENT, INK) { choose(p) }.apply {
            contentDescription = "Go to ${p.name}"
        }, LinearLayout.LayoutParams(WRAP_CONTENT, dp(52)))
        setOnClickListener { choose(p) }
    }

    private fun tryLine(line: String) = text(line, 17f, Color.WHITE).apply {
        background = rounded(PANEL_2, 14)
        setPadding(dp(16), dp(14), dp(16), dp(14))
        layoutParams = LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { bottomMargin = dp(10) }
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
        val needed = mutableListOf(Manifest.permission.RECORD_AUDIO, Manifest.permission.ACCESS_FINE_LOCATION)
        if (Build.VERSION.SDK_INT >= 33) needed += Manifest.permission.POST_NOTIFICATIONS
        permissions.launch(needed.toTypedArray())
    }

    private fun openSetup() = startActivity(Intent(this, MainActivity::class.java).putExtra(MainActivity.EXTRA_FROM_CAR, true))

    private fun media(action: String) = PhoneActions.run(this, PhoneAction(action = action))

    // ---- layout --------------------------------------------------------------------------------------------

    private fun build(): View {
        // header: who, whether Sam can hear the server, the mode, the time
        connectionDot = View(this).apply { background = GradientDrawable().apply { shape = GradientDrawable.OVAL; setColor(OFF) } }
        connection = text("Off", 14f, DIM)
        clock = text("", 18f, Color.WHITE, bold = true)
        val modes = LinearLayout(this).apply {
            background = rounded(PANEL_2, 20)
            setPadding(dp(4), dp(4), dp(4), dp(4))
            for ((m, label) in listOf("simple" to "Simple", "trip" to "Trip", "date" to "Date")) {
                val b = text(label, 15f, DIM, bold = true).apply {
                    gravity = Gravity.CENTER
                    setPadding(dp(14), 0, dp(14), 0)
                    contentDescription = "$label mode"
                    setOnClickListener { if (SamState.running.value) SamState.modeRequests.tryEmit(m) }
                }
                modeButtons[m] = b
                addView(b, LinearLayout.LayoutParams(WRAP_CONTENT, dp(36)))
            }
        }
        val header = LinearLayout(this).apply {
            gravity = Gravity.CENTER_VERTICAL
            addView(text("Sam", 24f, Color.WHITE, bold = true))
            addView(connectionDot, LinearLayout.LayoutParams(dp(10), dp(10)).apply { marginStart = dp(14); marginEnd = dp(6) })
            addView(connection)
            addView(View(context), LinearLayout.LayoutParams(0, 1, 1f))
            addView(modes)
            if (wide) addView(clock, LinearLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT).apply { marginStart = dp(16) })
        }

        // Sam: what he's doing, what was said, what he did, and the one main button
        orbIcon = ImageView(this).apply { setImageResource(R.drawable.ic_mic); importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO }
        val orbSize = dp(when { compact -> 64; wide -> 104; else -> 88 })
        orb = FrameLayout(this).apply {
            background = GradientDrawable().apply { shape = GradientDrawable.OVAL; setColor(OFF) }
            addView(orbIcon, FrameLayout.LayoutParams(orbSize * 4 / 10, orbSize * 4 / 10, Gravity.CENTER))
            importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
        }
        statusText = text("", if (compact) 20f else 24f, Color.WHITE, bold = true).apply {
            accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE
        }
        heardText = text("", 15f, DIM).apply { maxLines = if (compact) 1 else 2; ellipsize = TextUtils.TruncateAt.END }
        voiceChip = text("", 14f, ACCENT, bold = true).apply {
            background = pill(PANEL_2)
            setPadding(dp(12), dp(6), dp(12), dp(6))
            visibility = View.GONE
            isClickable = true; isFocusable = true
            setOnClickListener {     // Sam's own → each voice they added → back
                SamState.voiceRequests.tryEmit(CarText.nextVoice(SamState.voice.value, SamState.voices.value))
            }
        }
        saidText = text("", 20f, Color.WHITE).apply {
            setLineSpacing(0f, 1.15f)
            // the whole answer, shrinking to fit the space there is rather than cut mid-line
            TextViewCompat.setAutoSizeTextTypeUniformWithConfiguration(this, 13, 20, 1, TypedValue.COMPLEX_UNIT_SP)
        }
        actionText = text("", 15f, ACCENT).apply { maxLines = 2; ellipsize = TextUtils.TruncateAt.END }
        actionRow = LinearLayout(this).apply {
            gravity = Gravity.CENTER_VERTICAL
            visibility = View.GONE
            addView(ImageView(context).apply { setImageResource(R.drawable.ic_check); imageTintList = ColorStateList.valueOf(ACCENT) },
                LinearLayout.LayoutParams(dp(20), dp(20)))
            addView(actionText, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f).apply { marginStart = dp(8) })
        }
        talkIcon = ImageView(this).apply { imageTintList = ColorStateList.valueOf(INK) }
        talkText = text("Start Sam", if (compact) 19f else 22f, INK, bold = true)
        talk = LinearLayout(this).apply {
            gravity = Gravity.CENTER
            background = pill(ACCENT)
            isClickable = true; isFocusable = true
            addView(talkIcon, LinearLayout.LayoutParams(dp(26), dp(26)).apply { marginEnd = dp(10) })
            addView(talkText)
            setOnClickListener { startOrTalk() }
        }
        val statusRow = LinearLayout(this).apply {
            gravity = Gravity.CENTER_VERTICAL
            clipChildren = false; clipToPadding = false     // the pulse grows past the circle's own box
            addView(orb, LinearLayout.LayoutParams(orbSize, orbSize))
            addView(LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                addView(statusText)
                addView(heardText, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = dp(4) })
                addView(voiceChip, LinearLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT).apply { topMargin = dp(8) })
            }, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f).apply { marginStart = dp(18) })
        }
        val sam = panel().apply {
            addView(statusRow, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT))
            addView(saidText, LinearLayout.LayoutParams(MATCH_PARENT, 0, 1f).apply { topMargin = dp(if (compact) 8 else 16) })
            addView(actionRow, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = dp(8) })
            addView(talk, LinearLayout.LayoutParams(MATCH_PARENT, dp(if (compact) 56 else 68)).apply { topMargin = dp(12) })
        }

        // what Sam found
        placesTitle = text("Things to try", 19f, Color.WHITE, bold = true)
        placesHint = text("", 14f, DIM)
        placesList = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        val found = panel().apply {
            addView(placesTitle)
            addView(placesHint, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = dp(2); bottomMargin = dp(12) })
            addView(ScrollView(context).apply { isVerticalScrollBarEnabled = false; addView(placesList) },
                LinearLayout.LayoutParams(MATCH_PARENT, 0, 1f))
        }

        val main = LinearLayout(this).apply {
            orientation = if (wide) LinearLayout.HORIZONTAL else LinearLayout.VERTICAL
            if (wide) {
                addView(sam, LinearLayout.LayoutParams(0, MATCH_PARENT, 1f))
                addView(found, LinearLayout.LayoutParams(0, MATCH_PARENT, 1.15f).apply { marginStart = dp(12) })
            } else {
                addView(sam, LinearLayout.LayoutParams(MATCH_PARENT, 0, 1f))
                addView(found, LinearLayout.LayoutParams(MATCH_PARENT, 0, 1f).apply { topMargin = dp(12) })
            }
        }

        // the car's controls: music, mute, the trip, SOS
        song = text("", 16f, Color.WHITE).apply { maxLines = 1; ellipsize = TextUtils.TruncateAt.END }
        playPause = iconButton(R.drawable.ic_play, "Play music") {
            media(if (SamState.nowPlaying.value?.playing == true) "pause" else "resume")
        }
        muteIcon = ImageView(this).apply { imageTintList = ColorStateList.valueOf(Color.WHITE) }
        muteText = text("Mute", 16f, Color.WHITE, bold = true)
        mute = LinearLayout(this).apply {
            gravity = Gravity.CENTER
            background = pill(PANEL_2)
            setPadding(dp(14), 0, dp(14), 0)
            isClickable = true
            addView(muteIcon, LinearLayout.LayoutParams(dp(22), dp(22)).apply { marginEnd = dp(8) })
            addView(muteText)
            setOnClickListener { SamState.muted.value = !SamState.muted.value }
        }
        trip = text("End trip", 16f, Color.WHITE, bold = true).apply {
            gravity = Gravity.CENTER; background = pill(PANEL_2); setPadding(dp(16), 0, dp(16), 0)
            setOnClickListener { TripStarter.stop(this@CarActivity) }
        }
        val sos = text("SOS", 18f, Color.WHITE, bold = true).apply {
            gravity = Gravity.CENTER; background = pill(SOS)
            contentDescription = "SOS: starts a countdown you can cancel, then alerts your emergency contacts"
            setOnClickListener { Sos.trigger(this@CarActivity, "car screen") }
        }
        val key = { LinearLayout.LayoutParams(dp(56), dp(56)).apply { marginStart = dp(6) } }
        val bar = LinearLayout(this).apply {
            gravity = Gravity.CENTER_VERTICAL
            background = rounded(PANEL, 20)
            setPadding(dp(16), dp(8), dp(8), dp(8))
            addView(ImageView(context).apply { setImageResource(R.drawable.ic_music); imageTintList = ColorStateList.valueOf(DIM) },
                LinearLayout.LayoutParams(dp(22), dp(22)).apply { marginEnd = dp(10) })
            addView(song, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
            addView(iconButton(R.drawable.ic_prev, "Previous song") { media("previous") }, key())
            addView(playPause, key())
            addView(iconButton(R.drawable.ic_next, "Next song") { media("next") }, key())
            if (wide) {
                addView(mute, LinearLayout.LayoutParams(WRAP_CONTENT, dp(56)).apply { marginStart = dp(16) })
                addView(trip, LinearLayout.LayoutParams(WRAP_CONTENT, dp(56)).apply { marginStart = dp(8) })
                addView(sos, LinearLayout.LayoutParams(dp(84), dp(56)).apply { marginStart = dp(8) })
            }
        }

        return LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(BG)
            val pad = dp(if (compact) 10 else 16)
            setPadding(pad, pad, pad, pad)
            addView(header, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { bottomMargin = dp(if (compact) 8 else 12) })
            addView(main, LinearLayout.LayoutParams(MATCH_PARENT, 0, 1f))
            if (!wide) {   // a phone held upright: mute, the trip and SOS get their own row, so the song has room
                addView(LinearLayout(context).apply {
                    addView(mute, LinearLayout.LayoutParams(0, dp(56), 1f))
                    addView(trip, LinearLayout.LayoutParams(0, dp(56), 1f).apply { marginStart = dp(10) })
                    addView(sos, LinearLayout.LayoutParams(0, dp(56), 1f).apply { marginStart = dp(10) })
                }, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = dp(12) })
            }
            addView(bar, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = dp(if (compact) 8 else 12) })
        }
    }

    private fun panel() = LinearLayout(this).apply {
        orientation = LinearLayout.VERTICAL
        clipChildren = false; clipToPadding = false
        background = rounded(PANEL, 20)
        val pad = dp(if (compact) 14 else 20)
        setPadding(pad, pad, pad, pad)
    }

    private fun text(s: String, sp: Float, color: Int, bold: Boolean = false) = TextView(this).apply {
        text = s; textSize = sp; setTextColor(color)
        if (bold) typeface = Typeface.create("sans-serif-medium", Typeface.NORMAL)
    }

    private fun chip(label: String, icon: Int, bg: Int, fg: Int, onTap: () -> Unit) = LinearLayout(this).apply {
        gravity = Gravity.CENTER
        background = pill(bg)
        setPadding(dp(16), 0, dp(18), 0)
        isClickable = true; isFocusable = true
        addView(ImageView(context).apply { setImageResource(icon); imageTintList = ColorStateList.valueOf(fg) },
            LinearLayout.LayoutParams(dp(22), dp(22)).apply { marginEnd = dp(6) })
        addView(text(label, 16f, fg, bold = true))
        setOnClickListener { onTap() }
    }

    private fun iconButton(icon: Int, description: String, onTap: () -> Unit) = ImageButton(this).apply {
        setImageResource(icon)
        imageTintList = ColorStateList.valueOf(Color.WHITE)
        background = pill(PANEL_2)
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
        // the design tokens: one dark palette, chosen for glare and night driving; text contrast ≥ 4.5:1 on PANEL
        val BG = Color.parseColor("#0B0E13")
        val PANEL = Color.parseColor("#151A21")
        val PANEL_2 = Color.parseColor("#212833")
        val INK = Color.parseColor("#06201D")       // text on the accent
        val DIM = Color.parseColor("#A3ADBA")
        val ACCENT = Color.parseColor("#2EC4B6")
        val LISTENING = Color.parseColor("#4C9BFF")
        val THINKING = Color.parseColor("#F4B400")
        val SPEAKING = Color.parseColor("#3DD68C")
        val MUTED = Color.parseColor("#5B6472")
        val OFF = Color.parseColor("#3A414D")
        val SOS = Color.parseColor("#E5484D")
        // what the mic does, said where the driver decides to start it
        const val OFF_NOTE = "Tap Start Sam, then say “Hey Sam” whenever you need him. The phone listens only for " +
            "those two words, and nothing you say leaves it until you say them."
    }
}
