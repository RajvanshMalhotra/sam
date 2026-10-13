package ai.sam.app.safety

import ai.sam.app.core.SamState
import android.Manifest
import android.content.BroadcastReceiver
import android.content.Context
import android.content.pm.PackageManager
import android.os.Handler
import android.os.Looper
import android.telecom.TelecomManager
import androidx.core.content.ContextCompat

/**
 * Picks up calls for the driver: an emergency contact while a trip is on, or anyone for 30 minutes
 * after an SOS (police and ambulances call back from unsaved numbers). It lets the phone ring about
 * twice first, so the driver knows a call is coming, then answers and asks for the loudspeaker.
 *
 * acceptRingingCall() is deprecated since API 29 ("companion apps for wearable devices should use
 * InCallService") but still works for an app holding ANSWER_PHONE_CALLS; InCallService would mean
 * making Sam the phone's dialer app, which is far too much to ask.
 */
object AutoAnswer {
    private const val RING_FIRST_MS = 5_000L       // about two rings
    private const val SPEAKER_AFTER_MS = 1_000L    // the call needs a moment to connect before re-routing
    private const val PREF_UNTIL = "sos_answer_all_until"
    private val main = Handler(Looper.getMainLooper())
    private val watcher = RingWatcher()
    private var askedForSpeaker = false

    /** Called when an SOS fires. Wall-clock time in preferences, so it outlives the app process. */
    fun answerEveryCallForAWhile(context: Context) {
        prefs(context).edit()
            .putLong(PREF_UNTIL, System.currentTimeMillis() + AutoAnswerPolicy.ANSWER_ALL_AFTER_SOS_MS).apply()
    }

    /** From CallReceiver on every phone-state change; finishes [pending] when done with it. */
    fun onPhoneState(context: Context, state: String, number: String?, pending: BroadcastReceiver.PendingResult?) {
        if (state == RingWatcher.IDLE && askedForSpeaker) {
            CallAudio.speakerOff(context)
            askedForSpeaker = false
        }
        val contacts = EmergencyContacts.of(context).all().map { it.number }
        val until = prefs(context).getLong(PREF_UNTIL, 0L)
        val answer = watcher.onPhoneState(state, number) {
            AutoAnswerPolicy.shouldAnswer(it, contacts, SamState.running.value, until, System.currentTimeMillis())
        }
        if (!answer) {
            pending?.finish()
            return
        }
        SamState.log("answering this call for you in a moment")
        main.postDelayed({
            if (answerNow(context)) {
                main.postDelayed({
                    askedForSpeaker = CallAudio.speakerOn(context)
                    SamState.log(if (askedForSpeaker) "asked for loudspeaker" else "call stays on car Bluetooth / headset / earpiece")
                    pending?.finish()
                }, SPEAKER_AFTER_MS)
            } else {
                pending?.finish()
            }
        }, RING_FIRST_MS)
    }

    private fun answerNow(context: Context): Boolean {
        if (SamState.callState.value != RingWatcher.RINGING) return false   // caller gave up, or the driver answered
        if (ContextCompat.checkSelfPermission(context, Manifest.permission.ANSWER_PHONE_CALLS) != PackageManager.PERMISSION_GRANTED) {
            SamState.log("can't answer: 'answer calls' permission is off")
            return false
        }
        return try {
            @Suppress("DEPRECATION")
            context.getSystemService(TelecomManager::class.java).acceptRingingCall()
            SamState.log("call answered")
            true
        } catch (e: SecurityException) {
            SamState.log("can't answer: ${e.message}")
            false
        }
    }

    private fun prefs(context: Context) = context.getSharedPreferences("sam", Context.MODE_PRIVATE)
}
