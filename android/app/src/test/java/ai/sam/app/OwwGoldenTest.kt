package ai.sam.app

import ai.sam.app.wake.OnnxOwwModels
import ai.sam.app.wake.OwwPipeline
import ai.sam.app.wake.WakeWord
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder

/**
 * The shipped models, run through the Kotlin port, must score a clip exactly as the Python
 * openWakeWord does (reference made by infra/hpc/oww/golden.py). The clip is road noise with
 * one held-out synthetic "hey sam".
 */
class OwwGoldenTest {
    private fun asset(name: String) = File("src/main/assets/oww/$name").readBytes()
    private fun resource(name: String) = javaClass.getResourceAsStream("/oww/$name")!!.readBytes()

    @Test
    fun `kotlin port matches the python reference chunk for chunk`() {
        val bytes = ByteBuffer.wrap(resource("golden_clip.pcm")).order(ByteOrder.LITTLE_ENDIAN).asShortBuffer()
        val pcm = ShortArray(bytes.remaining()).also { bytes.get(it) }
        val expected = String(resource("golden_scores.txt")).lines().filter { it.isNotBlank() }.map { it.toFloat() }

        val actual = OnnxOwwModels(asset("melspectrogram.onnx"), asset("embedding_model.onnx"), asset("hey_sam.onnx"))
            .use { models ->
                val pipeline = OwwPipeline(models)
                (pcm.indices step OwwPipeline.CHUNK).map { pipeline.process(pcm.copyOfRange(it, it + OwwPipeline.CHUNK)) }
            }

        assertEquals(expected.size, actual.size)
        // Python pre-fills its buffers; from chunk 25 on both see only real audio (see OwwPipeline)
        for (i in WARM_UP until expected.size) assertEquals("chunk $i", expected[i], actual[i], 2e-3f)
        assertTrue("the port must hear the phrase", actual.max() >= WakeWord.THRESHOLD)
    }

    private companion object {
        const val WARM_UP = 24
    }
}
