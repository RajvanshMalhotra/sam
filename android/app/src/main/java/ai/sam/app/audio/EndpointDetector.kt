package ai.sam.app.audio

/**
 * End of one utterance after the wake word, from the VAD's per-frame speech probability.
 * Hysteresis: a frame counts as speech at >= 0.5 and as silence below 0.35; frames in between
 * neither end the turn nor reset the silence count. A second of silence ends it, so a thinking
 * pause mid-sentence doesn't.
 */
class EndpointDetector(
    private val frameMs: Int = 32,
    private val silenceMsToEnd: Int = 1000,
    private val noSpeechTimeoutMs: Int = 6000,
    private val maxUtteranceMs: Int = 20000,
) {
    enum class Result { CONTINUE, END, NO_SPEECH }

    private var elapsedMs = 0
    private var silenceMs = 0
    private var heard = false

    fun reset() {
        elapsedMs = 0
        silenceMs = 0
        heard = false
    }

    fun feed(speechProb: Float): Result {
        elapsedMs += frameMs
        if (speechProb >= SPEECH) {
            heard = true
            silenceMs = 0
        } else if (speechProb < SILENCE && heard) {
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
        const val SPEECH = 0.5f
        const val SILENCE = 0.35f
    }
}
