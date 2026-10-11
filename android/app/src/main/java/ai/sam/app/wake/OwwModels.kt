package ai.sam.app.wake

/** The three openWakeWord networks. Shapes follow openwakeword/utils.py. */
interface OwwModels : AutoCloseable {
    /** PCM samples (int16 values as floats) → mel frames × 32, before openWakeWord's x/10 + 2 transform. */
    fun melspectrogram(samples: FloatArray): Array<FloatArray>

    /** 76 × 32 transformed mel window → 96-dim speech embedding. */
    fun embed(window: Array<FloatArray>): FloatArray

    /** [featureFrames] × 96 embeddings, oldest first → wake-phrase probability. */
    fun score(features: Array<FloatArray>): Float

    /** How many embeddings (80 ms each) the classifier looks at. */
    val featureFrames: Int

    override fun close() {}
}
