package ai.sam.app.car.scene

import kotlin.math.PI
import kotlin.math.asin
import kotlin.math.atan2
import kotlin.math.cos
import kotlin.math.sin

/** Where the sun is, for the windscreen's light: its height above the horizon in degrees (negative below it), and
 *  whether it's in the east (morning) or the west. NOAA's low-precision formulas: a fraction of a degree is plenty. */
object SunClock {
    data class Sun(val elevation: Double, val morning: Boolean)

    /** The sun where the car is (Bengaluru until the first GPS fix), now. */
    fun now(): Sun {
        val loc = ai.sam.app.core.SamState.lastLocation
        return at(loc?.latitude ?: 12.97, loc?.longitude ?: 77.59, System.currentTimeMillis())
    }

    fun at(lat: Double, lng: Double, epochMillis: Long): Sun {
        val d = epochMillis / 86_400_000.0 - 10_957.5                    // days since J2000.0
        val g = rad((357.529 + 0.98560028 * d) % 360)
        val q = (280.459 + 0.98564736 * d) % 360
        val l = rad(q + 1.915 * sin(g) + 0.020 * sin(2 * g))
        val e = rad(23.439 - 0.00000036 * d)
        val ra = atan2(cos(e) * sin(l), cos(l))
        val dec = asin(sin(e) * sin(l))
        val gmst = ((18.697374558 + 24.06570982441908 * d) % 24 + 24) % 24
        var ha = rad(gmst * 15 + lng) - ra                                 // the sun's hour angle
        ha = ((ha + PI) % (2 * PI) + 2 * PI) % (2 * PI) - PI
        val la = rad(lat)
        val el = asin(sin(la) * sin(dec) + cos(la) * cos(dec) * cos(ha))
        return Sun(el * 180 / PI, morning = ha < 0)
    }

    private fun rad(deg: Double) = deg * PI / 180
}

/** The windscreen's colours at one sun height. */
data class Palette(
    val skyTop: Int, val skyMid: Int, val horizon: Int, val haze: Int,
    val hillsFar: Int, val hillsNear: Int, val ground: Int, val road: Int, val line: Int,
    val sun: Int, val stars: Float,      // 0 by day, 1 at full night
)

/** Painted light through the day: keyframes by sun height, blended in between, so the screen never jumps. */
object Sky {
    private val KEYS: List<Pair<Double, Palette>> = listOf(
        -12.0 to Palette(0xFF06080F.toInt(), 0xFF0C1222.toInt(), 0xFF18213B.toInt(), 0xFF222B48.toInt(),
            0xFF0D1220.toInt(), 0xFF090C16.toInt(), 0xFF080B13.toInt(), 0xFF11141C.toInt(), 0xFF6D7590.toInt(), 0xFFE6EAFF.toInt(), 1f),
        -4.0 to Palette(0xFF19203F.toInt(), 0xFF4B3B63.toInt(), 0xFFC9715A.toInt(), 0xFFE5A177.toInt(),
            0xFF3A3350.toInt(), 0xFF231F35.toInt(), 0xFF1C1928.toInt(), 0xFF24232D.toInt(), 0xFFCDBFB4.toInt(), 0xFFFFC890.toInt(), 0.35f),
        5.0 to Palette(0xFF3B6C9E.toInt(), 0xFF9BB6C8.toInt(), 0xFFF4C58A.toInt(), 0xFFFDF0D5.toInt(),
            0xFF7C8D85.toInt(), 0xFF587863.toInt(), 0xFF4D6656.toInt(), 0xFF46474E.toInt(), 0xFFF1EAD9.toInt(), 0xFFFFE2B0.toInt(), 0f),
        16.0 to Palette(0xFF3878B8.toInt(), 0xFF8EB9DC.toInt(), 0xFFE3E7DF.toInt(), 0xFFF2F1E8.toInt(),
            0xFF8AA49B.toInt(), 0xFF5B8E7D.toInt(), 0xFF587F62.toInt(), 0xFF51555C.toInt(), 0xFFF4F4EE.toInt(), 0xFFFFF6E0.toInt(), 0f),
        35.0 to Palette(0xFF2F7BC6.toInt(), 0xFF86BCE6.toInt(), 0xFFD9EAF3.toInt(), 0xFFEEF4F5.toInt(),
            0xFF92ADA4.toInt(), 0xFF5E917E.toInt(), 0xFF5C8566.toInt(), 0xFF565A61.toInt(), 0xFFF6F6F2.toInt(), 0xFFFFFAEE.toInt(), 0f),
    )

    fun at(elevation: Double): Palette {
        if (elevation <= KEYS.first().first) return KEYS.first().second
        if (elevation >= KEYS.last().first) return KEYS.last().second
        val i = KEYS.indexOfFirst { it.first > elevation }
        val (e0, a) = KEYS[i - 1]
        val (e1, b) = KEYS[i]
        val t = ((elevation - e0) / (e1 - e0)).toFloat()
        return Palette(mix(a.skyTop, b.skyTop, t), mix(a.skyMid, b.skyMid, t), mix(a.horizon, b.horizon, t),
            mix(a.haze, b.haze, t), mix(a.hillsFar, b.hillsFar, t), mix(a.hillsNear, b.hillsNear, t),
            mix(a.ground, b.ground, t), mix(a.road, b.road, t), mix(a.line, b.line, t), mix(a.sun, b.sun, t),
            a.stars + (b.stars - a.stars) * t)
    }

    fun mix(a: Int, b: Int, t: Float): Int {
        fun ch(shift: Int) = (((a shr shift) and 0xFF) + (((b shr shift) and 0xFF) - ((a shr shift) and 0xFF)) * t).toInt()
        return (0xFF shl 24) or (ch(16) shl 16) or (ch(8) shl 8) or ch(0)
    }

    /** "night", "dawn"/"dusk", "golden", "day": what the light is called, for the screen reader and tests. */
    fun name(sun: SunClock.Sun): String = when {
        sun.elevation < -6 -> "night"
        sun.elevation < 1 -> if (sun.morning) "dawn" else "dusk"
        sun.elevation < 12 -> "golden"
        else -> "day"
    }
}

/** How loud a stretch of PCM16 is, 0 to 1, on a log scale (so speech sits around the middle, not at the floor). */
object Loudness {
    fun of(samples: ShortArray, count: Int = samples.size): Float {
        if (count <= 0) return 0f
        var sum = 0.0
        for (i in 0 until count) sum += samples[i].toDouble() * samples[i]
        return scale(kotlin.math.sqrt(sum / count))
    }

    fun ofBytes(pcm: ByteArray): Float {
        val n = pcm.size / 2
        if (n == 0) return 0f
        var sum = 0.0
        for (i in 0 until n) {
            val s = ((pcm[2 * i + 1].toInt() shl 8) or (pcm[2 * i].toInt() and 0xFF)).toShort().toDouble()
            sum += s * s
        }
        return scale(kotlin.math.sqrt(sum / n))
    }

    private fun scale(rms: Double): Float {
        if (rms < 30) return 0f                                  // the mic's own hiss
        val db = 20 * kotlin.math.log10(rms / 32768.0)            // about -60 (quiet) to -6 (loud)
        return ((db + 55) / 45).toFloat().coerceIn(0f, 1f)
    }
}
