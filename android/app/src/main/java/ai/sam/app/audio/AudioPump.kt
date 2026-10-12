package ai.sam.app.audio

import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.atomic.AtomicLong
import kotlin.concurrent.thread

interface PcmSink {
    fun configure(sampleRate: Int)
    fun write(pcm: ByteArray)
    /** Drop whatever the speaker still has buffered. */
    fun flush() {}
}

/**
 * Feeds PCM to a (possibly blocking) sink on its own thread, so the WebSocket reader never waits on the speaker.
 * Commands run strictly in the order they were enqueued.
 */
class AudioPump(private val sink: PcmSink) {
    private sealed interface Cmd {
        class Configure(val sampleRate: Int) : Cmd
        class Data(val pcm: ByteArray) : Cmd
        data object Flush : Cmd
        data object Stop : Cmd
    }

    private val queue = LinkedBlockingQueue<Cmd>()
    private val pending = AtomicLong(0)
    private val worker = thread(name = "sam-player", isDaemon = true) {
        while (true) {
            when (val cmd = queue.take()) {
                is Cmd.Configure -> sink.configure(cmd.sampleRate)
                is Cmd.Data -> try { sink.write(cmd.pcm) } finally { pending.addAndGet(-cmd.pcm.size.toLong()) }
                Cmd.Flush -> sink.flush()
                Cmd.Stop -> return@thread
            }
        }
    }

    /** Bytes enqueued but not yet handed to the sink. */
    val pendingBytes: Long get() = pending.get()

    fun configure(sampleRate: Int) = queue.put(Cmd.Configure(sampleRate))

    fun write(pcm: ByteArray) {
        pending.addAndGet(pcm.size.toLong())
        queue.put(Cmd.Data(pcm))
    }

    /** Drops queued audio (the user interrupted) and flushes the speaker. Order with later writes is kept. */
    fun flush() {
        queue.removeIf { cmd -> cmd is Cmd.Data && pending.addAndGet(-cmd.pcm.size.toLong()) >= 0 }
        queue.put(Cmd.Flush)
    }

    fun stop() {
        queue.put(Cmd.Stop)
        worker.join(2000)
    }
}
