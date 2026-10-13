package ai.sam.app

import ai.sam.app.safety.AutoAnswerPolicy
import ai.sam.app.safety.AutoAnswerPolicy.ANSWER_ALL_AFTER_SOS_MS
import ai.sam.app.safety.RingWatcher
import ai.sam.app.safety.RingWatcher.Companion.IDLE
import ai.sam.app.safety.RingWatcher.Companion.OFFHOOK
import ai.sam.app.safety.RingWatcher.Companion.RINGING
import org.junit.Assert.*
import org.junit.Test

class AutoAnswerTest {
    private val contacts = listOf("+91 98450 12345")
    private val now = 1_000_000L

    private fun answer(number: String?, tripOn: Boolean = true, answerAllUntil: Long = 0L) =
        AutoAnswerPolicy.shouldAnswer(number, contacts, tripOn, answerAllUntil, now)

    @Test fun emergencyContactIsAnsweredDuringATrip() {
        assertTrue(answer("09845012345"))
    }

    @Test fun nobodyElseIsAnsweredDuringATrip() {
        assertFalse(answer("9999999999"))
        assertFalse(answer(""))      // hidden or unknown number
        assertFalse(answer(null))    // number not known (no call-log permission)
    }

    @Test fun withoutATripEvenContactsRingNormally() {
        assertFalse(answer("9845012345", tripOn = false))
    }

    @Test fun afterAnSosEveryCallIsAnsweredForThirtyMinutes() {
        val until = now - 1 + ANSWER_ALL_AFTER_SOS_MS
        assertTrue(answer("100", tripOn = false, answerAllUntil = until))
        assertTrue(answer("", tripOn = false, answerAllUntil = until))
        assertTrue(answer(null, tripOn = false, answerAllUntil = until))
        assertFalse(answer("100", tripOn = false, answerAllUntil = now))   // the window has closed
    }

    // ---- one ring, as Android reports it ----

    private val watcher = RingWatcher()
    private val wantsContact = { n: String? -> answer(n) }

    @Test fun theDoubledBroadcastAnswersOnlyOnce() {
        assertFalse(watcher.onPhoneState(RINGING, null, wantsContact))           // copy without the number
        assertTrue(watcher.onPhoneState(RINGING, "9845012345", wantsContact))    // copy with it
        assertFalse(watcher.onPhoneState(RINGING, "9845012345", wantsContact))
    }

    @Test fun anyCallerWindowAnswersOnTheFirstCopy() {
        assertTrue(watcher.onPhoneState(RINGING, null) { true })
        assertFalse(watcher.onPhoneState(RINGING, "") { true })
    }

    @Test fun theNextCallIsDecidedAfresh() {
        assertTrue(watcher.onPhoneState(RINGING, "9845012345", wantsContact))
        watcher.onPhoneState(OFFHOOK, null, wantsContact)
        watcher.onPhoneState(IDLE, null, wantsContact)
        assertTrue(watcher.onPhoneState(RINGING, "9845012345", wantsContact))
    }

    @Test fun aCallWaitingDuringAnotherCallIsNeverAnswered() {
        watcher.onPhoneState(OFFHOOK, null) { true }
        assertFalse(watcher.onPhoneState(RINGING, null) { true })
        assertFalse(watcher.onPhoneState(RINGING, "9845012345") { true })   // still the same waiting call
        watcher.onPhoneState(OFFHOOK, null) { true }
        watcher.onPhoneState(IDLE, null) { true }
        assertTrue(watcher.onPhoneState(RINGING, null) { true })
    }
}
