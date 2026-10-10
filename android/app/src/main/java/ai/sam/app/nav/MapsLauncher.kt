package ai.sam.app.nav

import ai.sam.app.core.SamState
import ai.sam.app.net.Navigate
import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.net.Uri

object MapsLauncher {
    fun launch(context: Context, nav: Navigate) {
        val uri = Uri.parse(MapsUri.build(nav.destination, nav.waypoints))
        val intent = Intent(Intent.ACTION_VIEW, uri).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        try {
            context.startActivity(Intent(intent).setPackage("com.google.android.apps.maps"))
        } catch (e: ActivityNotFoundException) {
            context.startActivity(intent)
        }
        SamState.log("navigate → ${nav.destination.label} (${nav.waypoints.size} stops)")
    }
}
