package ai.sam.app

import ai.sam.app.nav.DriveRoute
import ai.sam.app.nav.RouteGuide
import ai.sam.app.nav.RouteStep
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class RouteGuideTest {
    // about 1.1 km north, a right turn, then about 1.1 km east
    private val pts = (0..10).map { listOf(12.97 + it * 0.001, 77.59) } + (1..10).map { listOf(12.98, 77.59 + it * 0.001) }
    private val route = DriveRoute(2200, 600, pts, listOf(
        RouteStep(12.97, 77.59, 1100, "DEPART", "Head north on MG Road"),
        RouteStep(12.98, 77.59, 1100, "TURN_RIGHT", "Turn right onto Seneca St"),
    ))

    @Test fun theNextTurnIsTheFirstOneAheadAndDistancesRunAlongTheRoad() {
        val g = RouteGuide(route)
        val start = g.progress(12.97, 77.59)
        assertEquals("TURN_RIGHT", start.next?.maneuver)
        assertEquals(1112.0, start.toNextM, 15.0)
        assertEquals(600.0, start.leftS.toDouble(), 15.0)
        val halfway = g.progress(12.975, 77.59)
        assertEquals(556.0, halfway.toNextM, 15.0)
        assertTrue(halfway.offRouteM < 5)
        val after = g.progress(12.98, 77.595)       // past the turn: the destination is next
        assertNull(after.next)
        assertEquals(after.leftM, after.toNextM, 0.1)
        assertEquals(545.0, after.leftM, 25.0)
    }

    @Test fun aCarAwayFromTheLineIsOffTheRoute() {
        assertTrue(RouteGuide(route).progress(12.975, 77.6).offRouteM > RouteGuide.OFF_ROUTE_M)
    }

    @Test fun signsReadTheWayADriverReadsThem() {
        assertEquals("Now", RouteGuide.distance(20.0))
        assertEquals("300 m", RouteGuide.distance(320.0))
        assertEquals("1.2 km", RouteGuide.distance(1240.0))
        assertEquals("14 km", RouteGuide.distance(14_400.0))
        assertEquals("Seneca St", RouteGuide.road("Turn right onto Seneca St"))
        assertEquals("NH 275", RouteGuide.road("Keep left toward NH 275"))
        assertEquals("Head north", RouteGuide.road("Head north"))
        // a note in brackets is never the road: "(… on the left)" became "the left)" on the sign (2026-11-09)
        assertEquals("Ring Rd", RouteGuide.road("Keep left to stay on Ring Rd (signs for Noida) (on the left)"))
        assertEquals("Slight left", RouteGuide.road("Slight left (on the left)"))
        assertEquals(-90f to "turn", RouteGuide.turn("TURN_LEFT"))
        assertEquals(180f to "uturn", RouteGuide.turn("UTURN_RIGHT"))
        assertEquals(0f to "turn", RouteGuide.turn("SOMETHING_NEW"))
    }

    @Test fun anEmptyRouteIsHarmless() {
        val p = RouteGuide(DriveRoute(0, 0, emptyList())).progress(12.0, 77.0)
        assertNull(p.next); assertEquals(0.0, p.leftM, 0.0)
    }
}
