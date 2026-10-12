package ai.sam.app

import ai.sam.app.audio.SileroVad
import org.junit.Assert.assertEquals
import org.junit.Test
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder

/** The Kotlin Silero VAD must give the official silero-vad 5.1.2 wrapper's probabilities on the golden clip. */
class SileroGoldenTest {
    @Test fun `kotlin vad matches the python reference frame for frame`() {
        val raw = javaClass.getResourceAsStream("/oww/golden_clip.pcm")!!.readBytes()
        val shorts = ByteBuffer.wrap(raw).order(ByteOrder.LITTLE_ENDIAN).asShortBuffer()
        val pcm = ShortArray(shorts.remaining()).also { shorts.get(it) }
        val expected = String(javaClass.getResourceAsStream("/vad/golden_probs.txt")!!.readBytes())
            .lines().filter { it.isNotBlank() }.map { it.toFloat() }
        SileroVad(File("src/main/assets/vad/silero_vad.onnx").readBytes()).use { vad ->
            expected.forEachIndexed { i, want ->
                assertEquals("frame $i", want, vad.prob(pcm.copyOfRange(i * 512, (i + 1) * 512)), 2e-3f)
            }
        }
    }
}
