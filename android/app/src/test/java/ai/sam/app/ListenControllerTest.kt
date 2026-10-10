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
        assertEquals(emptyList<Command>(), c.onFrame(frame(200), wakeDetected = false, playerBusy = false))
        assertEquals(State.IDLE, c.state)
    }

    @Test fun wakeWhileSamIsSpeakingIsIgnored() {
        assertEquals(emptyList<Command>(), c.onFrame(frame(200), wakeDetected = true, playerBusy = true))
        assertEquals(State.IDLE, c.state)
    }

    @Test fun wakeStartsStreamingAndSilenceEndsIt() {
        assertEquals(listOf(Command.Earcon, Command.SendWake), c.onFrame(frame(200), true, false))
        assertEquals(State.STREAMING, c.state)
        val speech = c.onFrame(frame(3000), false, false)
        assertTrue(speech.single() is Command.SendAudio)
        var last = emptyList<Command>()
        repeat(22) { last = c.onFrame(frame(0), false, false) }
        assertEquals(Command.SendAudioEnd, last.last())
        assertEquals(State.IDLE, c.state)
    }

    @Test fun pcmBytesAreLittleEndian() {
        assertArrayEquals(byteArrayOf(0x34, 0x12, 0xFF.toByte(), 0xFF.toByte()),
            ListenController.toBytes(shortArrayOf(0x1234, -1)))
    }
}
