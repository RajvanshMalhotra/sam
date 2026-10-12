package ai.sam.app.audio

import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import ai.onnxruntime.OrtSession
import java.nio.FloatBuffer

/**
 * Silero VAD v5 (MIT) on one 512-sample (32 ms) frame at a time: the probability the frame is speech.
 * Mirrors the official OnnxWrapper: 64 samples of context, recurrent state carried across frames.
 */
class SileroVad(model: ByteArray) : AutoCloseable {
    private val env = OrtEnvironment.getEnvironment()
    private val options = OrtSession.SessionOptions().apply { setIntraOpNumThreads(1); setInterOpNumThreads(1) }
    private val session = env.createSession(model, options)
    private var state = FloatArray(2 * 128)
    private val input = FloatArray(CONTEXT + FRAME)

    fun prob(frame: ShortArray): Float {
        require(frame.size == FRAME) { "expected $FRAME samples, got ${frame.size}" }
        for (i in frame.indices) input[CONTEXT + i] = frame[i] / 32768f
        val x = OnnxTensor.createTensor(env, FloatBuffer.wrap(input), longArrayOf(1, (CONTEXT + FRAME).toLong()))
        val s = OnnxTensor.createTensor(env, FloatBuffer.wrap(state), longArrayOf(2, 1, 128))
        val sr = OnnxTensor.createTensor(env, 16000L)
        val p = listOf(x, s, sr).let { tensors ->
            try {
                session.run(mapOf("input" to x, "state" to s, "sr" to sr)).use { out ->
                    state = (out[1] as OnnxTensor).floatBuffer.let { b -> FloatArray(b.remaining()).also { b.get(it) } }
                    (out[0] as OnnxTensor).floatBuffer.get(0)
                }
            } finally {
                tensors.forEach { it.close() }
            }
        }
        input.copyInto(input, 0, FRAME, FRAME + CONTEXT)   // the last 64 samples become the next context
        return p
    }

    override fun close() {
        session.close()
        options.close()
    }

    companion object {
        const val FRAME = 512
        private const val CONTEXT = 64
    }
}
