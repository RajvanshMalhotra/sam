package ai.sam.app

import ai.sam.app.safety.CallGuard
import ai.sam.app.safety.CallGuard.Change
import org.junit.Assert.*
import org.junit.Test

class CallGuardTest {
    private val guard = CallGuard(resumeAfterMs = 1500)

    @Test fun nothingHappensWithoutACall() {
        assertNull(guard.update(false, 0))
        assertNull(guard.update(false, 10_000))
        assertFalse(guard.paused)
    }

    @Test fun aRingingOrActiveCallPausesSamOnce() {
        assertEquals(Change.PAUSE, guard.update(true, 0))
        assertNull(guard.update(true, 500))
        assertNull(guard.update(true, 60_000))
        assertTrue(guard.paused)
    }

    @Test fun samResumesOnlyOnceTheCallHasBeenOverForAMoment() {
        guard.update(true, 0)
        assertNull(guard.update(false, 10_000))     // just hung up
        assertNull(guard.update(false, 11_000))
        assertEquals(Change.RESUME, guard.update(false, 11_500))
        assertNull(guard.update(false, 12_000))
        assertFalse(guard.paused)
    }

    @Test fun aBlipBetweenTwoCallsDoesNotResume() {
        guard.update(true, 0)
        guard.update(false, 1000)
        assertNull(guard.update(true, 1400))        // second call (or audio mode lagging) before the grace ends
        assertNull(guard.update(false, 2000))
        assertNull(guard.update(false, 3000))
        assertEquals(Change.RESUME, guard.update(false, 3500))
    }
}
