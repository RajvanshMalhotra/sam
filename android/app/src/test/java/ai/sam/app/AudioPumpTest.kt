package ai.sam.app

import ai.sam.app.audio.AudioPump
import ai.sam.app.audio.PcmSink
import org.junit.Assert.*
import org.junit.Test
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

class AudioPumpTest {
    /** A speaker that blocks like AudioTrack.write in MODE_STREAM until [release] opens. */
    private class BlockingSink : PcmSink {
        val release = CountDownLatch(1)
        val events = CopyOnWriteArrayList<String>()
        override fun configure(sampleRate: Int) { events += "rate:$sampleRate" }
        override fun flush() { events += "flush" }
        override fun write(pcm: ByteArray) {
            release.await(5, TimeUnit.SECONDS)
            events += "pcm:${pcm.size}"
        }
    }

    @Test fun writesReturnImmediatelyWhileTheSpeakerIsBusy() {
        val sink = BlockingSink()
        val pump = AudioPump(sink)
        val started = System.nanoTime()
        pump.configure(16000)
        repeat(3) { pump.write(ByteArray(6400)) }
        val elapsedMs = (System.nanoTime() - started) / 1_000_000
        assertTrue("enqueue took $elapsedMs ms", elapsedMs < 100)
        assertEquals(19200L, pump.pendingBytes)
        sink.release.countDown()
        pump.stop()
        assertEquals(listOf("rate:16000", "pcm:6400", "pcm:6400", "pcm:6400"), sink.events)
        assertEquals(0L, pump.pendingBytes)
    }

    @Test fun flushDropsQueuedAudioAndTellsTheSpeaker() {
        val sink = BlockingSink()
        val pump = AudioPump(sink)
        pump.configure(16000)
        repeat(3) { pump.write(ByteArray(6400)) }
        Thread.sleep(50)                     // the first write is now blocked in the speaker
        pump.flush()
        assertEquals(6400L, pump.pendingBytes)   // only the one already handed over remains
        sink.release.countDown()
        pump.stop()
        assertEquals(listOf("rate:16000", "pcm:6400", "flush"), sink.events)
        assertEquals(0L, pump.pendingBytes)
    }
}
