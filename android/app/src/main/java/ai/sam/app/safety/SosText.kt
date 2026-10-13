package ai.sam.app.safety

import java.util.Locale

/** The SOS text message: short, plain ASCII so it fits one SMS, with a map link anyone can open. */
object SosText {
    fun sms(lat: Double?, lng: Double?, fixAgeMs: Long?): String {
        if (lat == null || lng == null) return "SOS: I need help. My location is not available, please call me. (sent by Sam)"
        val link = String.format(Locale.US, "https://maps.google.com/?q=%.5f,%.5f", lat, lng)
        val minutes = (fixAgeMs ?: 0) / 60_000
        val age = if (minutes >= 2) " (as of $minutes min ago)" else ""
        return "SOS: I need help. My location$age: $link (sent by Sam)"
    }
}
