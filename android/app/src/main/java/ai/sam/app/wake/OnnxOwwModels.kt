package ai.sam.app.wake

import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import ai.onnxruntime.OrtSession
import ai.onnxruntime.TensorInfo
import java.nio.FloatBuffer

/** openWakeWord's networks on ONNX Runtime, single-threaded: one 80 ms chunk costs a few ms. */
class OnnxOwwModels(melspec: ByteArray, embedding: ByteArray, wake: ByteArray) : OwwModels {
    private val env = OrtEnvironment.getEnvironment()
    private val options = OrtSession.SessionOptions().apply {
        setIntraOpNumThreads(1)
        setInterOpNumThreads(1)
    }
    private val melSession = env.createSession(melspec, options)
    private val embedSession = env.createSession(embedding, options)
    private val wakeSession = env.createSession(wake, options)

    override val featureFrames: Int =
        (wakeSession.inputInfo.values.first().info as TensorInfo).shape[1].toInt()

    override fun melspectrogram(samples: FloatArray): Array<FloatArray> {
        val out = run(melSession, samples, longArrayOf(1, samples.size.toLong()))
        return Array(out.size / MEL_BINS) { f -> out.copyOfRange(f * MEL_BINS, (f + 1) * MEL_BINS) }
    }

    override fun embed(window: Array<FloatArray>): FloatArray {
        val flat = FloatArray(window.size * MEL_BINS)
        window.forEachIndexed { i, row -> row.copyInto(flat, i * MEL_BINS) }
        return run(embedSession, flat, longArrayOf(1, window.size.toLong(), MEL_BINS.toLong(), 1))
    }

    override fun score(features: Array<FloatArray>): Float {
        val dim = features[0].size
        val flat = FloatArray(features.size * dim)
        features.forEachIndexed { i, row -> row.copyInto(flat, i * dim) }
        return run(wakeSession, flat, longArrayOf(1, features.size.toLong(), dim.toLong()))[0]
    }

    private fun run(session: OrtSession, data: FloatArray, shape: LongArray): FloatArray =
        OnnxTensor.createTensor(env, FloatBuffer.wrap(data), shape).use { input ->
            session.run(mapOf(session.inputNames.first() to input)).use { result ->
                val buf = (result[0] as OnnxTensor).floatBuffer
                FloatArray(buf.remaining()).also { buf.get(it) }
            }
        }

    override fun close() {
        melSession.close()
        embedSession.close()
        wakeSession.close()
        options.close()
    }

    private companion object {
        const val MEL_BINS = 32
    }
}
