package ai.sam.app.audio

import kotlin.math.max
import kotlin.math.sqrt

/** Energy-based end-of-speech detection for one utterance after the wake word. */
class EndpointDetector(
    private val frameMs: Int = 32,
    private val silenceMsToEnd: Int = 700,
    private val noSpeechTimeoutMs: Int = 5000,
    private val maxUtteranceMs: Int = 12000,
    private val minThreshold: Double = 500.0,
) {
    enum class Result { CONTINUE, END, NO_SPEECH }

    private var elapsedMs = 0
    private var silenceMs = 0
    private var heard = false
    private var threshold = minThreshold

    fun reset(noiseFloor: Double) {
        elapsedMs = 0
        silenceMs = 0
        heard = false
        threshold = thresholdFor(noiseFloor)
    }

    /** Level that counts as speech over this much cabin noise. */
    fun thresholdFor(noiseFloor: Double): Double = max(minThreshold, noiseFloor * 3)

    fun feed(frame: ShortArray): Result {
        elapsedMs += frameMs
        if (rms(frame) > threshold) {
            heard = true
            silenceMs = 0
        } else if (heard) {
            silenceMs += frameMs
        }
        return when {
            heard && silenceMs >= silenceMsToEnd -> Result.END
            elapsedMs >= maxUtteranceMs -> if (heard) Result.END else Result.NO_SPEECH
            !heard && elapsedMs >= noSpeechTimeoutMs -> Result.NO_SPEECH
            else -> Result.CONTINUE
        }
    }

    companion object {
        fun rms(frame: ShortArray): Double {
            var sum = 0.0
            for (s in frame) sum += s.toDouble() * s
            return sqrt(sum / frame.size)
        }
    }
}
