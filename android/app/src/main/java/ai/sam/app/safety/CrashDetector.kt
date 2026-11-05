package ai.sam.app.safety

/**
 * Crash check, step one (spec §6.5): all of these, from the phone's own sensors.
 *  1. a sharp impact on the accelerometer (over 4 g),
 *  2. while the car was doing over ~20 km/h in the seconds before,
 *  3. then speed ~0 straight after, and no movement for the next several seconds.
 * A speed breaker or pothole keeps the car moving; a phone dropped in a parked car had no speed before. Only then
 * does Sam ask "आप ठीक हैं?" (the voice check, [Sos.crashCheck]), and any sign of life cancels.
 */
class CrashDetector(
    private val impactMs2: Float = 4f * 9.81f,
    private val movingKmh: Float = 20f,
    private val stoppedKmh: Float = 3f,
    private val beforeMs: Long = 8_000,
    private val stillForMs: Long = 8_000,
) {
    private val speeds = ArrayDeque<Pair<Long, Float>>()   // (when, km/h), the last ~30 s of GPS fixes
    private var impactAt: Long? = null
    private var movingBefore = false

    /** Every accelerometer sample: the magnitude of (x, y, z) in m/s², gravity included. */
    fun onAccel(magnitude: Float, nowMs: Long) {
        if (magnitude < impactMs2 || impactAt != null) return
        movingBefore = speeds.any { (t, kmh) -> nowMs - t <= beforeMs && kmh >= movingKmh }
        if (movingBefore) impactAt = nowMs
    }

    fun onSpeed(kmh: Float, nowMs: Long) {
        speeds.addLast(nowMs to kmh)
        while (speeds.isNotEmpty() && nowMs - speeds.first().first > 30_000) speeds.removeFirst()
        val at = impactAt ?: return
        if (nowMs - at < 2_000) return                       // the fix taken at the moment of impact is noise
        if (kmh > stoppedKmh) { impactAt = null; return }    // still driving: a pothole, a breaker
    }

    /** True once, when an impact at speed has been followed by a stop and no movement: time for the voice check. */
    fun crashed(nowMs: Long): Boolean {
        val at = impactAt ?: return false
        if (nowMs - at < stillForMs + 2_000) return false
        val after = speeds.filter { (t, _) -> t - at >= 2_000 }
        impactAt = null
        return after.size >= 2 && after.all { it.second <= stoppedKmh }
    }
}
