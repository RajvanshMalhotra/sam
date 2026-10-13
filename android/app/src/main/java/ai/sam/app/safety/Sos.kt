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
 * SOS mode. [trigger] is the one entry point: the SOS button, a spoken SOS (sos.request) and, later,
 * a crash detector all call it. It opens the SOS screen and runs a 10-second countdown; unless
 * cancelled it then texts every emergency contact the location and calls the first one (see SosActions).
 * Runs on the main thread, independent of whether a trip is on.
 */
object Sos {
    private val main = Handler(Looper.getMainLooper())
    private val countdown = SosCountdown()
    private val _state = MutableStateFlow<SosCountdown.State>(SosCountdown.State.Idle)
    val state: StateFlow<SosCountdown.State> = _state
    /** What has been done so far, in plain words, for the SOS screen. */
    private val _report = MutableStateFlow<List<String>>(emptyList())
    val report: StateFlow<List<String>> = _report
    private var tone: ToneGenerator? = null
    private var lastBeep = -1

    fun trigger(context: Context, reason: String) {
        val app = context.applicationContext
        main.post { start(app, reason) }
    }

    fun cancel() = main.post {
        if (countdown.cancel()) {
            _state.value = countdown.state
            note("Cancelled. Nobody was alerted.")
            SamState.log("SOS cancelled")
        }
    }

    internal fun note(line: String) = _report.update { it + line }

    private fun start(app: Context, reason: String) {
        if (!countdown.start(SystemClock.elapsedRealtime())) return
        _report.value = emptyList()
        lastBeep = -1
        _state.value = countdown.state
        SamState.log("SOS ($reason): alerting emergency contacts in 10 s unless cancelled")
        try {   // a foreground app, or the trip service holding "display over other apps", may open it
            app.startActivity(Intent(app, SosActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        } catch (e: Exception) {
            SamState.log("SOS screen could not open: ${e.message}")
        }
        tick(app)
    }

    private fun tick(app: Context) {
        val fire = countdown.tick(SystemClock.elapsedRealtime())
        val now = countdown.state
        _state.value = now
        if (fire) {
            SosActions(app).fire()
            return
        }
        if (now !is SosCountdown.State.Counting) return
        if (now.secondsLeft != lastBeep) {   // one beep a second, so it's heard even with the screen out of sight
            lastBeep = now.secondsLeft
            beep()
        }
        main.postDelayed({ tick(app) }, 200)
    }

    private fun beep() {
        try {
            val t = tone ?: ToneGenerator(AudioManager.STREAM_ALARM, 70).also { tone = it }
            t.startTone(ToneGenerator.TONE_PROP_BEEP, 150)
        } catch (e: RuntimeException) {
            // no tone on this device: the screen and Sam's line still say what's happening
        }
    }
}
