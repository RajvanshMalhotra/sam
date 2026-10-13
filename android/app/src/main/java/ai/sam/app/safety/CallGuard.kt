package ai.sam.app.safety

/**
 * While any call rings or is on, Sam gets out of the way: the call needs the mic, and Sam must not talk
 * over it. Resuming waits a moment after the call ends, so the hang-up tone and the phone switching its
 * audio back are not heard as speech.
 */
class CallGuard(private val resumeAfterMs: Long = 1500) {
    enum class Change { PAUSE, RESUME }

    var paused = false
        private set
    private var quietSince: Long? = null

    /** Called every few hundred ms; returns a change only on the frame where one happens. */
    fun update(callActive: Boolean, nowMs: Long): Change? {
        if (callActive) {
            quietSince = null
            if (paused) return null
            paused = true
            return Change.PAUSE
        }
        if (!paused) return null
        val since = quietSince ?: nowMs.also { quietSince = it }
        if (nowMs - since < resumeAfterMs) return null
        paused = false
        quietSince = null
        return Change.RESUME
    }
}
