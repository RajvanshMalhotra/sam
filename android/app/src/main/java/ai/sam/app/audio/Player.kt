package ai.sam.app.audio

import android.content.Context
import android.media.AudioAttributes
import android.media.AudioFocusRequest
import android.media.AudioFormat
import android.media.AudioManager
import android.media.AudioTrack
import android.os.Handler
import android.os.Looper

/** Streams Sam's PCM to the car speakers (Bluetooth A2DP / Android Auto) as navigation-guidance audio, ducking music. */
class Player(context: Context) {
    private val audioManager = context.getSystemService(AudioManager::class.java)
    private val attrs = AudioAttributes.Builder()
        .setUsage(AudioAttributes.USAGE_ASSISTANCE_NAVIGATION_GUIDANCE)
        .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
        .build()
    private val focus = AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT_MAY_DUCK)
        .setAudioAttributes(attrs).build()
    private val main = Handler(Looper.getMainLooper())
    private var track: AudioTrack? = null
    private var rate = 0
    @Volatile private var framesWritten = 0L

    val isBusy: Boolean
        get() = track?.let { framesWritten > (it.playbackHeadPosition.toLong() and 0xFFFFFFFFL) } ?: false

    fun begin(sampleRate: Int) {
        if (track == null || rate != sampleRate) {
            track?.release()
            rate = sampleRate
            framesWritten = 0
            track = AudioTrack.Builder()
                .setAudioAttributes(attrs)
                .setAudioFormat(AudioFormat.Builder().setSampleRate(sampleRate)
                    .setEncoding(AudioFormat.ENCODING_PCM_16BIT).setChannelMask(AudioFormat.CHANNEL_OUT_MONO).build())
                .setTransferMode(AudioTrack.MODE_STREAM)
                .build()
                .also { it.play() }
        }
        audioManager.requestAudioFocus(focus)
        scheduleFocusRelease()
    }

    fun write(pcm: ByteArray) {
        val t = track ?: return
        t.write(pcm, 0, pcm.size)
        framesWritten += pcm.size / 2
    }

    private fun scheduleFocusRelease() {
        main.removeCallbacksAndMessages(null)
        main.postDelayed(object : Runnable {
            override fun run() {
                if (isBusy) main.postDelayed(this, 200) else audioManager.abandonAudioFocusRequest(focus)
            }
        }, 300)
    }

    fun release() {
        main.removeCallbacksAndMessages(null)
        audioManager.abandonAudioFocusRequest(focus)
        track?.release()
        track = null
    }
}
