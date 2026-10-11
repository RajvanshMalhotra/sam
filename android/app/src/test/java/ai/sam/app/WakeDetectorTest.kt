package ai.sam.app

import ai.sam.app.wake.WakeDetector
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class WakeDetectorTest {
    private val frame = ShortArray(512)

    @Test
    fun `mic frames are regrouped into 1280-sample chunks`() {
        val sizes = mutableListOf<Int>()
        val d = WakeDetector(score = { sizes += it.size; 0f })
        repeat(5) { d.offer(frame) }                 // 2560 samples = 2 chunks
        assertEquals(listOf(1280, 1280), sizes)
    }

    @Test
    fun `chunk samples keep their order across frame boundaries`() {
        var seen: ShortArray? = null
        val d = WakeDetector(score = { seen = it; 0f })
        d.offer(ShortArray(512) { 1 })
        d.offer(ShortArray(512) { 2 })
        d.offer(ShortArray(512) { 3 })
        val c = seen!!
        assertEquals(1, c[0].toInt()); assertEquals(2, c[512].toInt()); assertEquals(3, c[1024].toInt())
        assertEquals(3, c[1279].toInt())
    }

    @Test
    fun `fires only after patience consecutive chunks reach the threshold`() {
        val scores = ArrayDeque(listOf(0.6f, 0.2f, 0.6f, 0.7f))
        val d = WakeDetector(score = { scores.removeFirst() }, threshold = 0.5f, patience = 2)
        val fired = List(10) { d.offer(frame) }      // 5120 samples = 4 chunks
        assertEquals(listOf(9), fired.indices.filter { fired[it] })   // 4th chunk completes in the 10th frame
    }

    @Test
    fun `stays quiet for the refractory period after firing`() {
        val d = WakeDetector(score = { 0.9f }, threshold = 0.5f, patience = 1, refractoryChunks = 3)
        val chunk = ShortArray(1280)
        val fired = List(6) { d.offer(chunk) }
        assertEquals(listOf(true, false, false, false, true, false), fired)
    }

    @Test
    fun `a frame spanning two chunks reports a detection from either`() {
        val scores = ArrayDeque(listOf(0f, 0.9f))
        val d = WakeDetector(score = { scores.removeFirst() }, threshold = 0.5f, patience = 1)
        assertTrue(d.offer(ShortArray(2560)))
        assertFalse(d.offer(ShortArray(100)))
    }
}
