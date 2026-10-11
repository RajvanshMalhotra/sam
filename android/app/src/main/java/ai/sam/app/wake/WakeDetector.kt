package ai.sam.app.wake

import kotlin.math.min

/**
 * Turns mic frames of any size into 80 ms chunks and decides when the wake phrase was said.
 * [patience] consecutive chunks at or above [threshold] are needed to fire, which trades a little
 * latency for fewer false wakes; [refractoryChunks] stops one utterance firing twice.
 */
class WakeDetector(
    private val score: (ShortArray) -> Float,
    private val threshold: Float = 0.5f,
    private val patience: Int = 1,
    private val refractoryChunks: Int = 25,
) {
    private val chunk = ShortArray(OwwPipeline.CHUNK)
    private var filled = 0
    private var run = 0
    private var cooldown = 0

    var lastScore = 0f
        private set

    /** Mic thread. True if the wake phrase completed in this frame. */
    fun offer(frame: ShortArray): Boolean {
        var fired = false
        var i = 0
        while (i < frame.size) {
            val n = min(chunk.size - filled, frame.size - i)
            frame.copyInto(chunk, filled, i, i + n)
            filled += n
            i += n
            if (filled == chunk.size) {
                filled = 0
                if (onChunk(score(chunk.copyOf()))) fired = true
            }
        }
        return fired
    }

    private fun onChunk(s: Float): Boolean {
        lastScore = s
        if (cooldown > 0) {
            cooldown--
            return false
        }
        run = if (s >= threshold) run + 1 else 0
        if (run < patience) return false
        run = 0
        cooldown = refractoryChunks
        return true
    }
}
