package ai.sam.app.safety

import ai.sam.app.core.SamState
import android.content.Context
import android.content.Intent
import android.media.AudioManager
import android.media.ToneGenerator
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.update

/**
 * SOS mode. The SOS button and a spoken SOS (sos.request) call [trigger]: the SOS screen and a 10-second
 * countdown; unless cancelled it then texts every emergency contact the location and calls the first one (see
 * SosActions). The crash detector calls [crashCheck]: the same screen, but 10 seconds of "आप ठीक हैं?" first, where
 * any sign of life cancels (a voice, a tap on "I'm OK"); unanswered, the family is alerted in their language and
 * the phone tells bystanders, loud, what happened (spec §6.5). Runs on the main thread, trip or no trip.
 */
object Sos {
    private val main = Handler(Looper.getMainLooper())
    private var countdown = SosCountdown()
    /** True while the countdown is a crash's voice check, and after it fired: the screen says so. */
    private val _crash = MutableStateFlow(false)
    val crash: StateFlow<Boolean> = _crash
    private var announcer: Announcer? = null
    private val _state = MutableStateFlow<SosCountdown.State>(SosCountdown.State.Idle)
    val state: StateFlow<SosCountdown.State> = _state
    /** What has been done so far, in plain words, for the SOS screen. */
    private val _report = MutableStateFlow<List<String>>(emptyList())
    val report: StateFlow<List<String>> = _report
    private var tone: ToneGenerator? = null
    private var lastBeep = -1

    fun trigger(context: Context, reason: String) {
        val app = context.applicationContext
        main.post { start(app, reason, crash = false) }
    }

    /** An impact at speed, then a stop (CrashDetector): ask first, alert only if nobody answers. */
    fun crashCheck(context: Context) {
        val app = context.applicationContext
        main.post { start(app, "crash", crash = true) }
    }

    /** "I'm OK", a voice in the car during a crash check, or Cancel. */
    fun cancel(why: String = "cancel") = main.post {
        if (countdown.cancel()) {
            _state.value = countdown.state
            note(if (_crash.value) "Glad you're OK ($why). Nobody was alerted." else "Cancelled. Nobody was alerted.")
            SamState.log("SOS cancelled ($why)")
            announcer?.stop()
        }
    }

    /** Listening for an answer to "आप ठीक हैं?": a crash check is on and the phone isn't saying it right now. */
    val checking: Boolean get() = _crash.value && countdown.state is SosCountdown.State.Counting &&
        announcer?.speaking != true

    fun stopAnnouncing() = main.post { announcer?.stop() }

    internal fun note(line: String) = _report.update { it + line }

    private fun start(app: Context, reason: String, crash: Boolean) {
        if (countdown.state is SosCountdown.State.Counting) return
        countdown = SosCountdown(if (crash) CRASH_CHECK_MS else 10_000)
        countdown.start(SystemClock.elapsedRealtime())
        _crash.value = crash
        _report.value = emptyList()
        lastBeep = -1
        _state.value = countdown.state
        SamState.log("SOS ($reason): alerting emergency contacts in 10 s unless cancelled")
        try {   // a foreground app, or the trip service holding "display over other apps", may open it
            app.startActivity(Intent(app, SosActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        } catch (e: Exception) {
            SamState.log("SOS screen could not open: ${e.message}")
        }
        if (crash) {
            val a = announcer ?: Announcer(app).also { announcer = it }
            a.say(CHECK_HI)
            a.say(CHECK_EN, Announcer.INDIAN_ENGLISH, queue = true)
        }
        tick(app)
    }

    private fun tick(app: Context) {
        val fire = countdown.tick(SystemClock.elapsedRealtime())
        val now = countdown.state
        _state.value = now
        if (fire) {
            SosActions(app, crash = _crash.value).fire()
            if (_crash.value) {                     // bystander mode: whoever is nearby hears what to do
                val a = announcer ?: Announcer(app).also { announcer = it }
                a.repeat(Bystander.lines(SafetyPrefs(app).bloodGroup))
                note("Telling people nearby, loud, to call 112. Tap Stop announcement to end it.")
            }
            return
        }
        val half = (CRASH_CHECK_MS / 2000).toInt()  // asked again halfway, when there's time to ask twice
        if (CRASH_CHECK_MS >= 16_000 && _crash.value && now is SosCountdown.State.Counting && now.secondsLeft == half &&
            lastBeep != half) {
            announcer?.say(CHECK_HI)
        }
        if (now !is SosCountdown.State.Counting) return
        if (now.secondsLeft != lastBeep) {   // one beep a second, so it's heard even with the screen out of sight
            lastBeep = now.secondsLeft
            beep()
        }
        main.postDelayed({ tick(app) }, 200)
    }

    private const val CRASH_CHECK_MS = 10_000L   // 20 s felt long for help to wait (2026-11-10)
    private const val CHECK_HI = "क्या आप ठीक हैं? ठीक हैं तो बोलिए, मैं ठीक हूँ, या screen पर I'm OK दबाइए।"
    private const val CHECK_EN = "Are you okay? Say I'm okay, or tap I'm OK."

    private fun beep() {
        try {
            val t = tone ?: ToneGenerator(AudioManager.STREAM_ALARM, 70).also { tone = it }
            t.startTone(ToneGenerator.TONE_PROP_BEEP, 150)
        } catch (e: RuntimeException) {
            // no tone on this device: the screen and Sam's line still say what's happening
        }
    }
}
