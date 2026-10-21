package ai.sam.app.media

/**
 * Which music app plays a song: the one they named ("YouTube Music pe chalao"), else the one they listen to most
 * (measured from the media sessions Sam already sees), else the one they used last, else the first known one.
 * No extra permission: Android has no "favourite music app" setting, and asking which one is a question while driving.
 */
object MusicApps {
    class App(val pkg: String, val name: String, val said: List<String>)

    /** India's music apps, most common first. "gaana" alone means "a song", so only "gaana app" names Gaana. */
    val KNOWN = listOf(
        App("com.spotify.music", "Spotify", listOf("spotify")),
        App("com.google.android.apps.youtube.music", "YouTube Music", listOf("youtube music", "yt music", "youtube")),
        App("com.jio.media.jiobeats", "JioSaavn", listOf("jiosaavn", "jio saavn", "saavn")),
        App("com.bsbportal.music", "Wynk Music", listOf("wynk")),
        App("com.gaana", "Gaana", listOf("gaana app", "gaana.com")),
        App("com.amazon.mp3", "Amazon Music", listOf("amazon music", "amazon")),
        App("com.apple.android.music", "Apple Music", listOf("apple music", "apple")),
    )

    /** A minute of listening before it counts: one song Sam started in another app doesn't change their app. */
    const val MIN_LISTENED_MS = 60_000L

    fun named(said: String?): App? {
        val s = said?.lowercase()?.trim().orEmpty()
        if (s.isEmpty()) return null
        return KNOWN.firstOrNull { app -> app.said.any { it in s } }   // by what they say, never "Gaana" by its name
    }

    fun name(pkg: String): String? = KNOWN.firstOrNull { it.pkg == pkg }?.name

    /**
     * [installed]: the apps on the phone that can play a search. [listened]: ms of playing per app. [recent]: apps
     * with a media session now, most recent first. Null only when no app can play.
     */
    fun choose(asked: String?, installed: Collection<String>, listened: Map<String, Long>, recent: List<String>): String? {
        named(asked)?.pkg?.takeIf { it in installed }?.let { return it }
        listened.filter { it.key in installed && it.value >= MIN_LISTENED_MS }.maxByOrNull { it.value }?.let { return it.key }
        recent.firstOrNull { it in installed }?.let { return it }
        KNOWN.firstOrNull { it.pkg in installed }?.let { return it.pkg }
        return installed.minOrNull()
    }

    /** "com.spotify.music=3600000,com.gaana=60000", as kept in the app's preferences. */
    fun parse(saved: String?): Map<String, Long> = saved.orEmpty().split(',').mapNotNull { pair ->
        val (pkg, ms) = pair.split('=').takeIf { it.size == 2 } ?: return@mapNotNull null
        ms.toLongOrNull()?.let { pkg.trim() to it }
    }.toMap()

    fun join(listened: Map<String, Long>): String = listened.entries.joinToString(",") { "${it.key}=${it.value}" }
}
