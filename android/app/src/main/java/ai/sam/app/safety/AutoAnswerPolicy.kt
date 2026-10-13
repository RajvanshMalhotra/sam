package ai.sam.app.safety

/** Which incoming calls Sam answers so the driver never has to touch the phone. */
object AutoAnswerPolicy {
    /** After an SOS, police and ambulance call back from numbers nobody has saved. */
    const val ANSWER_ALL_AFTER_SOS_MS = 30 * 60 * 1000L

    fun shouldAnswer(number: String?, contacts: List<String>, tripOn: Boolean, answerAllUntilMs: Long, nowMs: Long): Boolean =
        nowMs < answerAllUntilMs || (tripOn && contacts.any { PhoneNumbers.same(it, number) })
}

/**
 * Follows one ringing call through Android's phone-state broadcasts and says when to answer it.
 *
 * On API 29+ an app holding READ_CALL_LOG gets each change twice, once without the number and once with
 * it, so the decision is made at most once per ring. A call that rings while another is already on
 * (call waiting) is never answered: that would put the driver's current call on hold.
 */
class RingWatcher {
    private var last = IDLE
    private var callWaiting = false
    private var decided = false

    /** [state] is TelephonyManager's EXTRA_STATE; true exactly once for a call that [wanted] accepts. */
    fun onPhoneState(state: String, number: String?, wanted: (String?) -> Boolean): Boolean {
        val previous = last
        last = state
        if (state != RINGING) {
            decided = false
            return false
        }
        if (previous != RINGING) {
            callWaiting = previous == OFFHOOK
            decided = false
        }
        if (decided || callWaiting || !wanted(number)) return false
        decided = true
        return true
    }

    companion object {
        // TelephonyManager.EXTRA_STATE_* values
        const val IDLE = "IDLE"
        const val RINGING = "RINGING"
        const val OFFHOOK = "OFFHOOK"
    }
}
