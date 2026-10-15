package ai.sam.app

import ai.sam.app.audio.EndpointDetector
import ai.sam.app.audio.EndpointDetector.Result.CONTINUE
import ai.sam.app.audio.EndpointDetector.Result.END
import ai.sam.app.audio.EndpointDetector.Result.NO_SPEECH
import org.junit.Assert.assertEquals
import org.junit.Test

/** Frames are 32 ms; values are the VAD's speech probability. */
class EndpointDetectorTest {
    private val d = EndpointDetector().apply { reset() }

    @Test fun endsAfterOneSecondOfSilenceFollowingSpeech() {
        repeat(10) { assertEquals(CONTINUE, d.feed(0.9f)) }
        repeat(31) { assertEquals(CONTINUE, d.feed(0.1f)) }   // 992 ms
        assertEquals(END, d.feed(0.1f))                       // 1 024 ms
    }

    @Test fun aThinkingPauseMidSentenceDoesNotEndTheTurn() {
        repeat(30) { d.feed(0.9f) }                           // "Mysuru mein..."
        repeat(25) { assertEquals(CONTINUE, d.feed(0.1f)) }   // 800 ms "umm" pause
        repeat(30) { assertEquals(CONTINUE, d.feed(0.9f)) }   // "...acha dosa kahan milega"
    }

    @Test fun uncertainFramesNeitherEndNorExtendSilence() {
        repeat(10) { d.feed(0.9f) }
        repeat(20) { d.feed(0.1f) }
        repeat(50) { assertEquals(CONTINUE, d.feed(0.42f)) }  // between the two thresholds
        repeat(11) { assertEquals(CONTINUE, d.feed(0.1f)) }
        assertEquals(END, d.feed(0.1f))                       // 32 silent frames in total
    }

    @Test fun givesUpWhenNobodySpeaksFor6s() {
        repeat(187) { assertEquals(CONTINUE, d.feed(0.1f)) }  // 5 984 ms
        assertEquals(NO_SPEECH, d.feed(0.1f))
    }

    @Test fun capsOneUtteranceAt40s() {   // 20 s cut long requests short (3c5cc4c)
        repeat(1249) { assertEquals(CONTINUE, d.feed(0.9f)) }
        assertEquals(END, d.feed(0.9f))
    }
}
