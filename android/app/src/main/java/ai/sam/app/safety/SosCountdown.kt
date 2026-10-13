package ai.sam.app.safety

/** The 10 seconds between asking for SOS and anyone being alerted; Cancel stops it. Fires exactly once. */
class SosCountdown(private val lengthMs: Long = 10_000) {
    sealed interface State {
        data object Idle : State
        data class Counting(val secondsLeft: Int) : State
        data object Fired : State
        data object Cancelled : State
    }

    var state: State = State.Idle
        private set
    private var startedAt = 0L

    /** False if a countdown is already running (a second trigger must not restart it). */
    fun start(nowMs: Long): Boolean {
        if (state is State.Counting) return false
        startedAt = nowMs
        state = State.Counting(secondsLeft(nowMs))
        return true
    }

    /** True on the one tick where the countdown runs out: the caller sends the alerts then. */
    fun tick(nowMs: Long): Boolean {
        if (state !is State.Counting) return false
        if (nowMs - startedAt >= lengthMs) {
            state = State.Fired
            return true
        }
        state = State.Counting(secondsLeft(nowMs))
        return false
    }

    fun cancel(): Boolean {
        if (state !is State.Counting) return false
        state = State.Cancelled
        return true
    }

    private fun secondsLeft(nowMs: Long) = ((lengthMs - (nowMs - startedAt) + 999) / 1000).toInt()
}
