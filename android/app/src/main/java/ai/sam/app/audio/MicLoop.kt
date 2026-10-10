package ai.sam.app.audio

import android.annotation.SuppressLint
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import kotlin.concurrent.thread
import kotlin.math.max

/** Reads 16 kHz mono PCM16 frames from the phone mic on a dedicated thread. Nothing is stored. */
class MicLoop(private val frameSize: Int, private val onFrame: (ShortArray) -> Unit) {
    @Volatile private var running = false
    private var worker: Thread? = null

    @SuppressLint("MissingPermission") // RECORD_AUDIO is granted before the service starts
    fun start() {
        running = true
        worker = thread(name = "sam-mic", priority = Thread.MAX_PRIORITY) {
            val minBuf = AudioRecord.getMinBufferSize(16000, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
            val rec = AudioRecord(MediaRecorder.AudioSource.VOICE_RECOGNITION, 16000,
                AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT, max(minBuf, frameSize * 8))
            rec.startRecording()
            try {
                while (running) {
                    val frame = ShortArray(frameSize)
                    var read = 0
                    while (read < frameSize && running) {
                        val n = rec.read(frame, read, frameSize - read)
                        if (n < 0) break
                        read += n
                    }
                    if (read == frameSize) onFrame(frame)
                }
            } finally {
                rec.stop()
                rec.release()
            }
        }
    }

    fun stop() {
        running = false
        worker?.join(500)
    }
}
