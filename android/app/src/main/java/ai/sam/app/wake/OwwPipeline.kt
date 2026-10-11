package ai.sam.app.wake

import kotlin.math.max

/**
 * Streaming port of openWakeWord's AudioFeatures + Model.predict for fixed 80 ms chunks.
 * openWakeWord pre-fills its buffers with ones and random noise; we instead return 0 until
 * the buffers hold real audio (~2 s after start). From then on scores match the Python reference.
 */
class OwwPipeline(private val models: OwwModels) {
    private var recent = FloatArray(0)
    private val mel = ArrayDeque<FloatArray>()
    private val features = ArrayDeque<FloatArray>()

    /** One 1280-sample chunk in, wake-phrase probability out. */
    fun process(chunk: ShortArray): Float {
        require(chunk.size == CHUNK) { "expected $CHUNK samples, got ${chunk.size}" }
        val joined = FloatArray(recent.size + CHUNK)
        recent.copyInto(joined)
        for (i in chunk.indices) joined[recent.size + i] = chunk[i].toFloat()
        recent = joined.copyOfRange(max(0, joined.size - MEL_INPUT), joined.size)

        for (frame in models.melspectrogram(recent)) {
            mel.addLast(FloatArray(frame.size) { frame[it] / 10f + 2f })
        }
        while (mel.size > MEL_WINDOW) mel.removeFirst()
        if (mel.size < MEL_WINDOW) return 0f

        features.addLast(models.embed(mel.toTypedArray()))
        while (features.size > models.featureFrames) features.removeFirst()
        if (features.size < models.featureFrames) return 0f
        return models.score(features.toTypedArray())
    }

    fun reset() {
        recent = FloatArray(0)
        mel.clear()
        features.clear()
    }

    companion object {
        /** 80 ms at 16 kHz: one embedding per chunk. */
        const val CHUNK = 1280
        /** The chunk plus three 10 ms hops of context, as openWakeWord feeds its mel model. */
        private const val MEL_INPUT = CHUNK + 160 * 3
        private const val MEL_WINDOW = 76
    }
}
