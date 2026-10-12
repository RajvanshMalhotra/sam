package ai.sam.app

import ai.sam.app.audio.EndpointDetector
import ai.sam.app.core.Command
import ai.sam.app.core.ListenController
import ai.sam.app.core.ListenController.State
import org.junit.Assert.*
import org.junit.Test

class ListenControllerTest {
    private val c = ListenController(EndpointDetector())

    @Test fun idleFramesWithoutWakeDoNothing() {
        assertEquals(emptyList<Command>(), c.onFrame(frame(200), wakeScore = null, playerBusy = false))
        assertEquals(State.IDLE, c.state)
    }

    @Test fun wakeStartsStreamingAndSilenceEndsIt() {
        assertEquals(listOf(Command.Earcon, Command.SendWake), c.onFrame(frame(200), 0.6f, false))
        assertEquals(State.STREAMING, c.state)
        val speech = c.onFrame(frame(3000), null, false)
        assertTrue(speech.single() is Command.SendAudio)
        var last = emptyList<Command>()
        repeat(22) { last = c.onFrame(frame(0), null, false) }
        assertEquals(Command.SendAudioEnd, last.last())
        assertEquals(State.IDLE, c.state)
    }

    @Test fun clearHeySamWhileSamIsSpeakingInterruptsHim() {
        assertEquals(listOf(Command.StopPlayback, Command.Earcon, Command.SendWake),
            c.onFrame(frame(200), ListenController.BARGE_IN_SCORE, playerBusy = true))
        assertEquals(State.STREAMING, c.state)
    }

    @Test fun borderlineWakeWhileSamIsSpeakingIsIgnored() {
        // Sam's own voice from the speaker ("...main Sam hoon") must not cut him off
        assertEquals(emptyList<Command>(), c.onFrame(frame(200), 0.6f, playerBusy = true))
        assertEquals(State.IDLE, c.state)
    }

    @Test fun saying_hey_sam_does_not_raise_the_noise_floor_so_a_normal_question_is_heard() {
        repeat(100) { c.onFrame(frame(100), null, false) }          // quiet cabin
        repeat(19) { c.onFrame(frame(3000), null, false) }          // "Hey Sam" (0.6 s)
        c.onFrame(frame(3000), 0.9f, false)                        // wake fires at its end
        repeat(30) { c.onFrame(frame(1500), null, false) }          // the question, a bit softer
        var last = emptyList<Command>()
        var frames = 0
        while (c.state == State.STREAMING && frames < 200) { last = c.onFrame(frame(100), null, false); frames++ }
        assertEquals(Command.SendAudioEnd, last.last())
        assertTrue("ended after $frames quiet frames, wanted ~0.7 s of silence", frames <= 23)
    }

    @Test fun pcmBytesAreLittleEndian() {
        assertArrayEquals(byteArrayOf(0x34, 0x12, 0xFF.toByte(), 0xFF.toByte()),
            ListenController.toBytes(shortArrayOf(0x1234, -1)))
    }

    private fun samSpeaksThenStops() {
        repeat(5) { c.onFrame(frame(100), null, playerBusy = true) }
        c.onFrame(frame(100), null, playerBusy = false)
    }

    @Test fun afterSamAnswersAFollowUpNeedsNoWakeWord() {
        repeat(50) { c.onFrame(frame(100), null, false) }
        samSpeaksThenStops()
        assertEquals(State.FOLLOW_UP, c.state)
        assertEquals(emptyList<Command>(), c.onFrame(frame(2000), null, false))
        assertEquals(emptyList<Command>(), c.onFrame(frame(2000), null, false))
        val start = c.onFrame(frame(2000), null, false)        // ~100 ms of speech: it's the user
        assertEquals(Command.SendWake, start.first())
        assertEquals(3, start.count { it is Command.SendAudio })   // nothing of the question is lost
        assertEquals(State.STREAMING, c.state)
    }

    @Test fun followUpWindowClosesAfterFiveSeconds() {
        repeat(50) { c.onFrame(frame(100), null, false) }
        samSpeaksThenStops()
        repeat(157) { c.onFrame(frame(100), null, false) }    // 5 s of quiet
        assertEquals(State.IDLE, c.state)
        repeat(5) { assertEquals(emptyList<Command>(), c.onFrame(frame(2000), null, false)) }
    }

    @Test fun cabinNoiseDuringFollowUpDoesNotStartATurn() {
        repeat(50) { c.onFrame(frame(300), null, false) }
        samSpeaksThenStops()
        repeat(100) { assertEquals(emptyList<Command>(), c.onFrame(frame(300), null, false)) }
    }
}
