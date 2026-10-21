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

    @Test fun afterSamAnswersSpeechIsNotHeardWithoutHeySam() {
        // "theek hai" or talk between passengers right after an answer must not start a turn
        samSpeaksThenStops()
        assertEquals(State.IDLE, c.state)
        repeat(50) { assertEquals(emptyList<Command>(), frame(SPEECH)) }
        assertEquals(listOf(Command.Earcon, Command.SendWake()), frame(SPEECH, wake = 0.6f))
    }

    @Test fun afterSamAsksSomethingTheReplyNeedsNoHeySam() {
        // "एक और सुनाऊँ?" ... "haan sunao": the reply goes to the server, flagged as a follow-up for it to judge
        repeat(5) { frame(QUIET, busy = true) }
        c.askedBack()                                       // the question's last audio is still playing
        repeat(5) { assertEquals(emptyList<Command>(), frame(SPEECH, busy = true)) }   // his own voice isn't the reply
        frame(QUIET)
        assertEquals(State.FOLLOW_UP, c.state)
        frame(SPEECH); frame(SPEECH)
        val start = frame(SPEECH)
        assertEquals(Command.SendWake(followUp = true), start.first())
        assertEquals(3, start.count { it is Command.SendAudio })   // the first words aren't lost
        assertEquals(State.STREAMING, c.state)
    }

    @Test fun noReplyInTimeMeansHeySamAgain() {
        c.askedBack()
        frame(QUIET)
        repeat(ListenController.FOLLOW_UP_MS / 32 + 1) { frame(QUIET) }
        assertEquals(State.IDLE, c.state)
        repeat(20) { assertEquals(emptyList<Command>(), frame(SPEECH)) }
    }

    @Test fun aLineAfterTheQuestionWaitsForSamToFinish() {
        c.askedBack()
        c.saysMore()                                        // another line followed the question
        frame(QUIET)
        assertEquals(State.IDLE, c.state)
    }

    @Test fun resetForACallEndsAStreamingTurnAndWaitsForHeySamAgain() {
        frame(SPEECH, wake = 0.6f)
        assertTrue(c.reset())
        assertEquals(State.IDLE, c.state)
        assertEquals(emptyList<Command>(), frame(SPEECH))   // talking on the phone after the call is not a turn
        assertFalse(c.reset())
    }

    @Test fun pcmBytesAreLittleEndian() {
        assertArrayEquals(byteArrayOf(0x34, 0x12, 0xFF.toByte(), 0xFF.toByte()),
            ListenController.toBytes(shortArrayOf(0x1234, -1)))
    }
}
