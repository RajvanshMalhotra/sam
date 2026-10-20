package ai.sam.app.car

/** Sam's answer on the screens, sentence by sentence: "हम्म…" gives way to the answer, and a new request or a
 *  pause of a few seconds (a reminder, later) starts over. */
object SaidSoFar {
    private const val PAUSE_MS = 5000

    fun next(shown: String, line: String, newAnswer: Boolean, sinceLastMs: Long): String = when {
        newAnswer || sinceLastMs > PAUSE_MS || shown.isBlank() || isFiller(shown) -> line
        else -> "$shown $line"
    }

    private fun isFiller(s: String) = s.endsWith("…") && s.length <= 14
}
