package ai.sam.app

import ai.sam.app.nav.MapsUri
import ai.sam.app.net.NavPoint
import org.junit.Assert.assertEquals
import org.junit.Test

class MapsUriTest {
    private val hubli = NavPoint(15.36, 75.12, "Hubli")

    @Test fun destinationOnly() = assertEquals(
        "https://www.google.com/maps/dir/?api=1&destination=15.36%2C75.12&travelmode=driving&dir_action=navigate",
        MapsUri.build(hubli, emptyList()))

    @Test fun withWaypoints() = assertEquals(
        "https://www.google.com/maps/dir/?api=1&destination=15.36%2C75.12" +
            "&waypoints=15.0%2C75.5%7C15.2%2C75.3&travelmode=driving&dir_action=navigate",
        MapsUri.build(hubli, listOf(NavPoint(15.0, 75.5, "HP"), NavPoint(15.2, 75.3, "Dhaba"))))
}
