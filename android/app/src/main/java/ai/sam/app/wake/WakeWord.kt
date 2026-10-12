package ai.sam.app.wake

import android.content.Context

/**
 * On-device "Hey Sam" detector (openWakeWord, custom-trained). Audio never leaves the phone
 * for wake detection. Thresholds come from the evaluation in docs/benchmarks.md.
 */
class WakeWord(context: Context) {
    private val models = OnnxOwwModels(
        melspec = context.asset("oww/melspectrogram.onnx"),
        embedding = context.asset("oww/embedding_model.onnx"),
        wake = context.asset("oww/hey_sam.onnx"),
    )
    private val pipeline = OwwPipeline(models)
    private val detector = WakeDetector(pipeline::process, threshold = THRESHOLD, patience = PATIENCE)

    /** Mic thread: call with every frame, even while listening, so the buffers stay continuous. */
    /** The score that fired when "Hey Sam" was heard on this frame, else null. */
    fun detected(frame: ShortArray): Float? = if (detector.offer(frame)) detector.lastScore else null

    fun close() = models.close()

    private fun Context.asset(name: String) = assets.open(name).use { it.readBytes() }

    companion object {
        const val THRESHOLD = 0.5f
        const val PATIENCE = 1
    }
}
