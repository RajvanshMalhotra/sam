package ai.sam.app

import android.Manifest
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.provider.Settings
import androidx.core.content.ContextCompat

/** Starts Sam from the settings saved on the setup screen, so the car screens can start a trip with one tap. */
object TripStarter {
    /** Set up once on the phone screen: server, token, the mic and location permissions, and drawing over other
     *  apps (Sam opens Google Maps from the background). */
    fun ready(context: Context): Boolean {
        val prefs = context.getSharedPreferences("sam", Context.MODE_PRIVATE)
        ai.sam.app.core.Defaults.seed(prefs)
        val granted = listOf(Manifest.permission.RECORD_AUDIO, Manifest.permission.ACCESS_FINE_LOCATION).all {
            ContextCompat.checkSelfPermission(context, it) == PackageManager.PERMISSION_GRANTED
        }
        return granted && Settings.canDrawOverlays(context) &&
            !prefs.getString("url", BuildConfig.DEFAULT_URL).isNullOrBlank() && !prefs.getString("token", "").isNullOrBlank()
    }

    fun start(context: Context) {
        val prefs = context.getSharedPreferences("sam", Context.MODE_PRIVATE)
        val intent = Intent(context, SamService::class.java)
            .putExtra(SamService.EXTRA_URL, prefs.getString("url", BuildConfig.DEFAULT_URL).orEmpty().trim())
            .putExtra(SamService.EXTRA_TOKEN, prefs.getString("token", "").orEmpty().trim())
            .putExtra(SamService.EXTRA_USER, ai.sam.app.core.UserId.of(prefs))
            .putExtra(SamService.EXTRA_MODE, prefs.getString("mode", "simple"))
        ContextCompat.startForegroundService(context, intent)
    }

    fun stop(context: Context) = context.stopService(Intent(context, SamService::class.java))
}
