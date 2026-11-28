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
        // a quick tunnel's address dies when the tunnel restarts, so when a new build arrives an older one, even typed
        // in, is dead and the build's is the newest (a phone kept an old one and reached no server at all, 2026-11-08);
        // one typed in after the build arrived is kept
        val stale = lastDefault != BuildConfig.DEFAULT_URL && url.orEmpty().contains("trycloudflare.com")
        val fromBuild = url.isNullOrBlank() || url == lastDefault || stale
        if (BuildConfig.DEFAULT_URL.isNotBlank() && fromBuild) e.putString("url", BuildConfig.DEFAULT_URL)
        e.putString("url_default", BuildConfig.DEFAULT_URL).apply()
    }
}
