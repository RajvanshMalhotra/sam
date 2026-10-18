package ai.sam.app

import ai.sam.app.audio.EndpointDetector
import ai.sam.app.core.Command
import ai.sam.app.core.ListenController
import ai.sam.app.core.ListenController.State
import org.junit.Assert.*
import org.junit.Test

private const val SPEECH = 0.9f
private const val QUIET = 0.05f

class ListenControllerTest {
    private val c = ListenController(EndpointDetector())
    private val f = ShortArray(512)
    private fun frame(speech: Float, wake: Float? = null, busy: Boolean = false) = c.onFrame(f, speech, wake, busy)

    @Test fun idleFramesWithoutWakeDoNothing() {
        assertEquals(emptyList<Command>(), frame(SPEECH))
        assertEquals(State.IDLE, c.state)
    }

    @Test fun wakeStartsStreamingAndSilenceEndsIt() {
        assertEquals(listOf(Command.Earcon, Command.SendWake()), frame(SPEECH, wake = 0.6f))
        assertEquals(State.STREAMING, c.state)
        assertTrue(frame(SPEECH).single() is Command.SendAudio)
        var last = emptyList<Command>()
        repeat(32) { last = frame(QUIET) }
        assertEquals(Command.SendAudioEnd, last.last())
        assertEquals(State.IDLE, c.state)
    }

    @Test fun clearHeySamWhileSamIsSpeakingInterruptsHim() {
        assertEquals(listOf(Command.StopPlayback, Command.Earcon, Command.SendWake()),
            frame(SPEECH, wake = ListenController.BARGE_IN_SCORE, busy = true))
        assertEquals(State.STREAMING, c.state)
    }

    @Test fun borderlineWakeWhileSamIsSpeakingIsIgnored() {
        // Sam's own voice from the speaker ("...main Sam hoon") must not cut him off
        assertEquals(emptyList<Command>(), frame(SPEECH, wake = 0.6f, busy = true))
        assertEquals(State.IDLE, c.state)
    }

    private fun samSpeaksThenStops() {
        repeat(5) { frame(SPEECH, busy = true) }
        frame(QUIET)
    }

    @Test fun afterSamAnswersAFollowUpNeedsNoWakeWord() {
        samSpeaksThenStops()
        assertEquals(State.FOLLOW_UP, c.state)
        assertEquals(emptyList<Command>(), frame(SPEECH))
        assertEquals(emptyList<Command>(), frame(SPEECH))
        val start = frame(SPEECH)                                  // ~100 ms of speech: it's the user
        assertEquals(Command.SendWake(followUp = true), start.first())   // the server judges it
        assertEquals(3, start.count { it is Command.SendAudio })   // nothing of the question is lost
        assertEquals(State.STREAMING, c.state)
    }

    @Test fun followUpWindowClosesAfterFiveSeconds() {
        samSpeaksThenStops()
        repeat(157) { frame(QUIET) }                               // 5 s of quiet
        assertEquals(State.IDLE, c.state)
        repeat(5) { assertEquals(emptyList<Command>(), frame(SPEECH)) }
    }

    @Test fun roadNoiseDuringFollowUpDoesNotStartATurn() {
        samSpeaksThenStops()
        repeat(100) { assertEquals(emptyList<Command>(), frame(0.3f)) }   // loud but not speech
    }

    @Test fun resetForACallEndsAStreamingTurnAndWaitsForHeySamAgain() {
        frame(SPEECH, wake = 0.6f)
        assertTrue(c.reset())
        assertEquals(State.IDLE, c.state)
        assertEquals(emptyList<Command>(), frame(SPEECH))   // talking on the phone after the call is not a turn
        assertFalse(c.reset())
    }

    @Test fun resetClosesTheFollowUpWindow() {
        samSpeaksThenStops()
        c.reset()
        repeat(5) { assertEquals(emptyList<Command>(), frame(SPEECH)) }
    }

    @Test fun pcmBytesAreLittleEndian() {
        assertArrayEquals(byteArrayOf(0x34, 0x12, 0xFF.toByte(), 0xFF.toByte()),
            ListenController.toBytes(shortArrayOf(0x1234, -1)))
    }
}
