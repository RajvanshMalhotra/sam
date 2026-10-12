package ai.sam.app

import ai.sam.app.audio.UtteranceGate
import ai.sam.app.net.UtteranceStart
import org.junit.Assert.*
import org.junit.Test

class UtteranceGateTest {
    private var now = 1000.0
    private val gate = UtteranceGate { now }

    private fun start(id: String, expiresAt: Double?) = UtteranceStart(id, "answer", expiresAt, "x", 16000)

    @Test fun freshUtterancePlaysUntilItsEnd() {
        assertTrue(gate.onStart(start("a", 1030.0)))
        assertTrue(gate.shouldPlayAudio())
        gate.onEnd("a")
        assertFalse(gate.shouldPlayAudio())
    }

    @Test fun expiredUtteranceIsDroppedWithItsAudio() {
        now = 1031.0
        assertFalse(gate.onStart(start("late", 1030.0)))
        assertFalse(gate.shouldPlayAudio())
    }

    @Test fun utteranceWithoutExpiryAlwaysPlays() {
        now = 9_999_999.0
        assertTrue(gate.onStart(start("safety", null)))
    }

    @Test fun endForAnotherIdDoesNotStopPlayback() {
        gate.onStart(start("a", 1030.0))
        gate.onEnd("b")
        assertTrue(gate.shouldPlayAudio())
    }

    @Test fun cancelSilencesTheRestOfTheCurrentUtterance() {
        gate.onStart(start("a", 1030.0))
        gate.cancel()
        assertFalse(gate.shouldPlayAudio())
        assertTrue(gate.onStart(start("b", 1030.0)))
        assertTrue(gate.shouldPlayAudio())
    }
}
