package ai.sam.app.core

import android.content.SharedPreferences
import java.util.UUID

/**
 * Who this phone is to Sam's server: its memories and voices are kept under it. Every install used to be "driver",
 * so two testers' phones shared one memory and one set of voices, and a friend's "Papa" answered on another phone
 * (2026-10-21). A new install gets its own; one that already saved an id keeps it.
 */
object UserId {
    private const val KEY = "user"

    fun of(prefs: SharedPreferences): String =
        prefs.getString(KEY, null)?.trim()?.takeIf { it.isNotEmpty() }
            ?: fresh().also { prefs.edit().putString(KEY, it).apply() }

    fun fresh(): String = "driver-" + UUID.randomUUID().toString().take(8)
}
