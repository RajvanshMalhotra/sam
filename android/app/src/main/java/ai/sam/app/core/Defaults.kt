package ai.sam.app.core

import ai.sam.app.BuildConfig
import android.content.SharedPreferences

/**
 * A tester build shared as a link carries Sam's server and access token, so a friend installs it and drives with no
 * setup (2026-10-27). Nothing typed on the setup screen is ever replaced, except a server address that only ever
 * came from an older build: the tunnel's address changes, and a new build brings the new one.
 */
object Defaults {
    fun seed(prefs: SharedPreferences) {
        val e = prefs.edit()
        if (prefs.getString("token", "").isNullOrBlank() && BuildConfig.DEFAULT_TOKEN.isNotBlank())
            e.putString("token", BuildConfig.DEFAULT_TOKEN)
        val url = prefs.getString("url", null)
        val lastDefault = prefs.getString("url_default", null)
        val fromBuild = url.isNullOrBlank() || url == lastDefault ||
            (lastDefault == null && url.contains("trycloudflare.com"))   // builds before this one kept no record
        if (BuildConfig.DEFAULT_URL.isNotBlank() && fromBuild) e.putString("url", BuildConfig.DEFAULT_URL)
        e.putString("url_default", BuildConfig.DEFAULT_URL).apply()
    }
}
