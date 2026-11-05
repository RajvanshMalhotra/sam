package ai.sam.app

import ai.sam.app.safety.CrashDetector
import ai.sam.app.safety.SosText
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class CrashDetectorTest {
    private val g = 9.81f

    /** GPS every 2 s at these speeds, from t = 0; an impact of [impactG] at [impactAt] ms. */
    private fun drive(speeds: List<Float>, impactAt: Long, impactG: Float = 6f): Boolean {
        val d = CrashDetector()
        var crashed = false
        speeds.forEachIndexed { i, kmh ->
            val t = i * 2_000L
            if (impactAt in (t - 2_000 + 1)..t) d.onAccel(impactG * g, impactAt)
            d.onSpeed(kmh, t)
            crashed = crashed || d.crashed(t)
        }
        return crashed
    }

    @Test fun an_impact_at_speed_then_a_stop_and_no_movement_is_a_crash() {
        assertTrue(drive(listOf(60f, 60f, 55f, 0f, 0f, 0f, 0f, 0f, 0f, 0f), impactAt = 5_000))
    }

    @Test fun a_pothole_or_breaker_keeps_the_car_moving() {
        assertFalse(drive(listOf(60f, 60f, 55f, 40f, 45f, 50f, 50f, 50f, 50f, 50f), impactAt = 5_000))
    }

    @Test fun a_phone_dropped_in_a_parked_car_is_not_a_crash() {
        assertFalse(drive(listOf(0f, 0f, 0f, 0f, 0f, 0f, 0f, 0f, 0f, 0f), impactAt = 5_000))
    }

    @Test fun hard_braking_without_an_impact_is_not_a_crash() {
        assertFalse(drive(listOf(60f, 60f, 30f, 0f, 0f, 0f, 0f, 0f, 0f, 0f), impactAt = 5_000, impactG = 1.5f))
    }

    @Test fun driving_on_after_the_bump_is_not_a_crash() {
        assertFalse(drive(listOf(60f, 60f, 55f, 0f, 0f, 20f, 30f, 30f, 30f, 30f), impactAt = 5_000))
    }

    @Test fun the_family_alert_is_in_their_language_and_says_it_was_a_crash() {
        val hi = SosText.sms(12.97, 77.59, 0, "hi", crash = true)
        assertTrue(hi.contains("accident") && hi.contains("https://maps.google.com/?q=12.97000,77.59000"))
        assertTrue(SosText.sms(12.97, 77.59, 0, "ta").startsWith("SOS: எனக்கு உதவி தேவை"))
        assertTrue(SosText.sms(null, null, null, "kn", crash = true).contains("ಸ್ಥಳ ಸಿಗಲಿಲ್ಲ"))
        assertTrue(SosText.sms(12.97, 77.59, 0, "xx").startsWith("SOS: I need help."))   // unknown: English
    }
}
