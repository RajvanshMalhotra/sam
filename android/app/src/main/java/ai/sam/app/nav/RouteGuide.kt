package ai.sam.app.nav

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlin.math.PI
import kotlin.math.asin
import kotlin.math.cos
import kotlin.math.sin
import kotlin.math.sqrt

@Serializable data class RouteStep(val lat: Double, val lng: Double, @SerialName("distance_m") val distanceM: Int,
                                   val maneuver: String, val instruction: String = "")

/** The drive from Sam's server (Google's route, turn by turn), as the map on Sam's own screen shows it. */
@Serializable data class DriveRoute(
    @SerialName("distance_m") val distanceM: Int,
    @SerialName("duration_s") val durationS: Int,
    val points: List<List<Double>>,
    val steps: List<RouteStep> = emptyList(),
)

/** Where the car is on its route: the next turn, how far to it, and what's left of the drive. */
data class Progress(
    val next: RouteStep?,          // null: the last stretch, straight to the destination
    val toNextM: Double,
    val leftM: Double,
    val leftS: Int,
    val offRouteM: Double,         // how far the car is from the route's line
)

/**
 * Follows the car along a route: the nearest point of the line to the GPS fix, then the first turn that starts
 * ahead of it. Distances run along the line, not as the crow flies, so "300 m" is the road's 300 m.
 */
class RouteGuide(val route: DriveRoute) {
    private val lat = DoubleArray(route.points.size) { route.points[it][0] }
    private val lng = DoubleArray(route.points.size) { route.points[it][1] }
    /** Distance along the line from the start to each point. */
    private val along = DoubleArray(lat.size).also { a ->
        for (i in 1 until a.size) a[i] = a[i - 1] + meters(lat[i - 1], lng[i - 1], lat[i], lng[i])
    }
    private val total = along.lastOrNull() ?: 0.0
    /** Where on the line each turn starts; the first step is the departure, not a turn to show. */
    private val stepAt = route.steps.map { s -> nearest(s.lat, s.lng, 0, lat.size).first }
    private var last = 0                      // searched from here on, so a road that loops back can't jump ahead

    fun progress(atLat: Double, atLng: Double): Progress {
        if (lat.isEmpty()) return Progress(null, 0.0, 0.0, 0, 0.0)
        // a little behind the last match too: GPS wobbles back as well as forward
        val (i, off) = nearest(atLat, atLng, maxOf(0, last - 20), lat.size).let { (j, d) ->
            if (d > 250) nearest(atLat, atLng, 0, lat.size) else j to d
        }
        last = i
        val here = along[i]
        val k = stepAt.indices.firstOrNull { it > 0 && stepAt[it] > i }
        val next = k?.let { route.steps[it] }
        val toNext = k?.let { along[stepAt[it]] - here } ?: (total - here)
        val left = (total - here).coerceAtLeast(0.0)
        val leftS = if (total > 0) (route.durationS * left / total).toInt() else 0
        return Progress(next, toNext.coerceAtLeast(0.0), left, leftS, off)
    }

    private fun nearest(atLat: Double, atLng: Double, from: Int, to: Int): Pair<Int, Double> {
        var best = from; var bestD = Double.MAX_VALUE
        for (j in from until to) {
            val d = meters(atLat, atLng, lat[j], lng[j])
            if (d < bestD) { bestD = d; best = j }
        }
        return best to bestD
    }

    companion object {
        /** The car is off the route when it is this far from the line for a while: ask for a new one. */
        const val OFF_ROUTE_M = 70.0

        fun meters(aLat: Double, aLng: Double, bLat: Double, bLng: Double): Double {
            val p1 = aLat * PI / 180; val p2 = bLat * PI / 180
            val dp = p2 - p1; val dl = (bLng - aLng) * PI / 180
            val h = sin(dp / 2) * sin(dp / 2) + cos(p1) * cos(p2) * sin(dl / 2) * sin(dl / 2)
            return 2 * 6_371_000.0 * asin(sqrt(h.coerceIn(0.0, 1.0)))
        }

        /** "300 m", "1.2 km", "14 km": rounded the way a driver reads a sign. */
        fun distance(m: Double): String = when {
            m < 50 -> "Now"
            m < 1000 -> "${(m / 50).toInt().coerceAtLeast(1) * 50} m"
            m < 10_000 -> "%.1f km".format(m / 1000)
            else -> "${(m / 1000).toInt()} km"
        }

        /** The arrow for Google's manoeuvre: which way, and how sharply (degrees, left negative); a U-turn or
         *  roundabout is drawn as such. */
        fun turn(maneuver: String): Pair<Float, String> = when (maneuver) {
            "TURN_LEFT" -> -90f to "turn"
            "TURN_RIGHT" -> 90f to "turn"
            "TURN_SLIGHT_LEFT", "RAMP_LEFT", "FORK_LEFT", "MERGE" -> -40f to "turn"
            "TURN_SLIGHT_RIGHT", "RAMP_RIGHT", "FORK_RIGHT" -> 40f to "turn"
            "TURN_SHARP_LEFT" -> -135f to "turn"
            "TURN_SHARP_RIGHT" -> 135f to "turn"
            "UTURN_LEFT" -> -180f to "uturn"
            "UTURN_RIGHT" -> 180f to "uturn"
            "ROUNDABOUT_LEFT" -> -90f to "roundabout"
            "ROUNDABOUT_RIGHT" -> 90f to "roundabout"
            else -> 0f to "turn"
        }

        /** Google's "Turn left onto Seneca St" → "Seneca St": the road is what the eye looks for on a sign. */
        fun road(instruction: String): String {
            // notes in brackets ("(signs for Noida)", "(on the left)") are never the road
            val plain = instruction.lineSequence().first().replace(Regex("\\s*\\([^)]*(\\)|$)"), "").trim()
            val m = Regex("\\b(?:onto|on|toward|towards|for|via)\\s+(.+)$", RegexOption.IGNORE_CASE).find(plain)
            return (m?.groupValues?.get(1) ?: plain).trim()
        }
    }
}
