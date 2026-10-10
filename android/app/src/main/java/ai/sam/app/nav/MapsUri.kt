package ai.sam.app.nav

import ai.sam.app.net.NavPoint
import java.net.URLEncoder

object MapsUri {
    fun build(destination: NavPoint, waypoints: List<NavPoint>): String {
        val sb = StringBuilder("https://www.google.com/maps/dir/?api=1")
        sb.append("&destination=").append(enc(latLng(destination)))
        if (waypoints.isNotEmpty()) {
            sb.append("&waypoints=").append(enc(waypoints.joinToString("|") { latLng(it) }))
        }
        sb.append("&travelmode=driving&dir_action=navigate")
        return sb.toString()
    }

    private fun latLng(p: NavPoint) = "${p.lat},${p.lng}"
    private fun enc(s: String) = URLEncoder.encode(s, "UTF-8")
}
