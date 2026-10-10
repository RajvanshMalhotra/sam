package ai.sam.app

import ai.sam.app.audio.EndpointDetector
import ai.sam.app.audio.EndpointDetector.Result.*
import org.junit.Assert.assertEquals
import org.junit.Test

fun frame(amp: Int) = ShortArray(512) { amp.toShort() }

class EndpointDetectorTest {
    private val d = EndpointDetector().apply { reset(noiseFloor = 100.0) }

    @Test fun rmsOfConstantFrameIsItsAmplitude() = assertEquals(3000.0, EndpointDetector.rms(frame(3000)), 0.001)

    @Test fun endsAfter700msOfSilenceFollowingSpeech() {
        repeat(10) { assertEquals(CONTINUE, d.feed(frame(3000))) }
        repeat(21) { assertEquals(CONTINUE, d.feed(frame(0))) }   // 672 ms
        assertEquals(END, d.feed(frame(0)))                         // 704 ms
    }

    @Test fun givesUpWhenNobodySpeaksFor5s() {
        repeat(156) { assertEquals(CONTINUE, d.feed(frame(0))) }  // 4 992 ms
        assertEquals(NO_SPEECH, d.feed(frame(0)))
    }

    @Test fun capsOneUtteranceAt12s() {
        repeat(374) { assertEquals(CONTINUE, d.feed(frame(3000))) }
        assertEquals(END, d.feed(frame(3000)))
    }

    @Test fun loudCarNoiseRaisesTheThreshold() {
        d.reset(noiseFloor = 2000.0)                                // threshold 6 000
        repeat(156) { d.feed(frame(3000)) }
        assertEquals(NO_SPEECH, d.feed(frame(3000)))
    }
}
