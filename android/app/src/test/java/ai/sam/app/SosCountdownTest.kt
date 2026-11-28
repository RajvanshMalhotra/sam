package ai.sam.app

import ai.sam.app.safety.SosCountdown
import ai.sam.app.safety.SosCountdown.State
import ai.sam.app.safety.SosText
import org.junit.Assert.*
import org.junit.Test

class SosCountdownTest {
    private val c = SosCountdown(lengthMs = 10_000)

    @Test fun countsDownFromTenAndFiresExactlyOnce() {
        assertTrue(c.start(0))
        assertEquals(State.Counting(10), c.state)
        assertFalse(c.tick(250))
        assertEquals(State.Counting(10), c.state)
        assertFalse(c.tick(1000))
        assertEquals(State.Counting(9), c.state)
        assertFalse(c.tick(9_999))
        assertEquals(State.Counting(1), c.state)
        assertTrue(c.tick(10_000))
        assertEquals(State.Fired, c.state)
        assertFalse(c.tick(10_250))
    }

    @Test fun cancelStopsItForGood() {
        c.start(0)
        assertTrue(c.cancel())
        assertFalse(c.tick(20_000))
        assertEquals(State.Cancelled, c.state)
        assertFalse(c.cancel())
    }

    @Test fun aSecondTriggerDoesNotRestartTheCount() {
        c.start(0)
        assertFalse(c.start(5_000))
        assertTrue(c.tick(10_000))
    }

    @Test fun aNewSosCanStartAfterTheLastOneEnded() {
        c.start(0)
        c.cancel()
        assertTrue(c.start(30_000))
        assertEquals(State.Counting(10), c.state)
        assertTrue(c.tick(40_000))
    }

    @Test fun cancelAfterFiringIsTooLate() {
        c.start(0)
        c.tick(10_000)
        assertFalse(c.cancel())
        assertEquals(State.Fired, c.state)
    }

    @Test fun smsCarriesAMapLinkThatFitsOneMessage() {
        val sms = SosText.sms(12.971599, 77.594566, 30_000)
        assertTrue(sms, sms.contains("https://maps.google.com/?q=12.97160,77.59457"))
        assertFalse(sms, sms.contains("min ago"))
        assertTrue(sms.length <= 160 && sms.all { it.code < 128 })
    }

    @Test fun aSecondSmsPointsToTheHospitalsAroundThatSpot() {
        val en = SosText.hospitals(12.971599, 77.594566)!!
        assertTrue(en, en.contains("https://www.google.com/maps/search/hospital/@12.97160,77.59457,14z"))
        assertTrue(en.length <= 160 && en.all { it.code < 128 })
        assertTrue(SosText.hospitals(12.9, 77.5, "hi")!!.contains("अस्पताल"))
        assertNull(SosText.hospitals(null, null))
    }

    @Test fun smsSaysWhenTheFixIsOldOrMissing() {
        assertTrue(SosText.sms(12.9, 77.5, 5 * 60_000).contains("as of 5 min ago"))
        val none = SosText.sms(null, null, null)
        assertTrue(none, none.contains("not available") && !none.contains("http"))
    }
}
