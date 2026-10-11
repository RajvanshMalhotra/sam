package ai.sam.app

import ai.sam.app.wake.OwwModels
import ai.sam.app.wake.OwwPipeline
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Test

/** Records what each network receives; every chunk yields [melPerCall] mel frames. */
private class RecordingModels(private val melPerCall: Int = 8, override val featureFrames: Int = 16) : OwwModels {
    val melInputs = mutableListOf<FloatArray>()
    val embedInputs = mutableListOf<Array<FloatArray>>()
    val scoreInputs = mutableListOf<Array<FloatArray>>()
    private var melCount = 0
    private var embedCount = 0

    // mel frame n has every bin = n, so the transform and windowing are visible in the inputs
    override fun melspectrogram(samples: FloatArray): Array<FloatArray> {
        melInputs += samples
        return Array(melPerCall) { FloatArray(32) { (melCount).toFloat() }.also { melCount++ } }
    }

    // embedding n has every dim = n
    override fun embed(window: Array<FloatArray>): FloatArray {
        embedInputs += window
        return FloatArray(96) { embedCount.toFloat() }.also { embedCount++ }
    }

    override fun score(features: Array<FloatArray>): Float {
        scoreInputs += features
        return 0.9f
    }
}

class OwwPipelineTest {
    private fun chunk(value: Short) = ShortArray(OwwPipeline.CHUNK) { value }

    @Test
    fun `mel input is the new chunk plus three hops of context, as int16 values`() {
        val models = RecordingModels()
        val p = OwwPipeline(models)
        p.process(chunk(1))
        p.process(chunk(2))
        p.process(chunk(3))
        assertEquals(1280, models.melInputs[0].size)
        assertEquals(1760, models.melInputs[1].size)
        assertEquals(1760, models.melInputs[2].size)
        assertEquals(2f, models.melInputs[2][0])     // 480 samples of the previous chunk
        assertEquals(2f, models.melInputs[2][479])
        assertEquals(3f, models.melInputs[2][480])
        assertEquals(3f, models.melInputs[2][1759])
    }

    @Test
    fun `embedding sees the latest 76 mel frames after the x over 10 plus 2 transform`() {
        val models = RecordingModels(melPerCall = 8)
        val p = OwwPipeline(models)
        repeat(10) { p.process(chunk(0)) }          // 80 mel frames: 0..79
        assertEquals(1, models.embedInputs.size)    // no embedding until 76 real frames exist
        val window = models.embedInputs[0]
        assertEquals(76, window.size)
        assertEquals(4 / 10f + 2f, window[0][0])    // frame 4 is the oldest of the last 76
        assertEquals(79 / 10f + 2f, window[75][31])
    }

    @Test
    fun `scores are zero until the classifier window holds real embeddings`() {
        val models = RecordingModels(melPerCall = 8, featureFrames = 16)
        val p = OwwPipeline(models)
        val scores = List(25) { p.process(chunk(0)) }
        // embeddings start at chunk 10 (index 9); the 16th embedding arrives at chunk 25
        assertEquals(List(24) { 0f }, scores.take(24))
        assertEquals(0.9f, scores[24])
        assertEquals(1, models.scoreInputs.size)
    }

    @Test
    fun `classifier gets the latest featureFrames embeddings oldest first`() {
        val models = RecordingModels(melPerCall = 8, featureFrames = 16)
        val p = OwwPipeline(models)
        repeat(30) { p.process(chunk(0)) }
        val last = models.scoreInputs.last()
        assertEquals(16, last.size)
        assertArrayEquals(FloatArray(96) { 5f }, last[0], 0f)    // embeddings 0..20 exist; window is 5..20
        assertArrayEquals(FloatArray(96) { 20f }, last[15], 0f)
    }

    @Test
    fun `reset forgets all buffered audio`() {
        val models = RecordingModels()
        val p = OwwPipeline(models)
        repeat(30) { p.process(chunk(0)) }
        p.reset()
        assertEquals(0f, p.process(chunk(0)))
        assertEquals(1280, models.melInputs.last().size)
    }
}
