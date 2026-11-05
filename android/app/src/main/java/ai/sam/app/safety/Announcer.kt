package ai.sam.app.safety

import ai.sam.app.core.SamState
import android.content.Context
import android.media.AudioAttributes
import android.media.AudioManager
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.speech.tts.TextToSpeech
import java.util.Locale

/**
 * Safety lines spoken on the phone itself, loud, with Android's own speech engine: they must work with no data,
 * after a crash, when Sam's server can't be reached (spec §6.5: "works offline"). The crash voice check and the
 * bystander announcement use it; Sam's own voice stays for everything else.
 */
class Announcer(context: Context) {
    private val app = context.applicationContext
    private val main = Handler(Looper.getMainLooper())
    private val audio = app.getSystemService(AudioManager::class.java)
    @Volatile private var ready = false
    private val waiting = mutableListOf<Pair<String, Locale>>()
    private val tts: TextToSpeech = TextToSpeech(app) { status ->
        main.post {
            ready = status == TextToSpeech.SUCCESS
            if (!ready) SamState.log("phone speech engine unavailable: safety lines shown, not spoken")
            waiting.forEach { (text, locale) -> say(text, locale, queue = true) }
            waiting.clear()
        }
    }.apply {
        setAudioAttributes(AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_ALARM)
            .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build())
    }
    private var repeating: Runnable? = null

    /** Says it now, at full alarm volume; queue = after what is being said. */
    fun say(text: String, locale: Locale = HINDI, queue: Boolean = false): Boolean = main.post {
        if (!ready) { waiting += text to locale; return@post }
        audio.setStreamVolume(AudioManager.STREAM_ALARM, audio.getStreamMaxVolume(AudioManager.STREAM_ALARM), 0)
        tts.language = if (tts.isLanguageAvailable(locale) >= TextToSpeech.LANG_AVAILABLE) locale else Locale.ENGLISH
        tts.speak(text, if (queue) TextToSpeech.QUEUE_ADD else TextToSpeech.QUEUE_FLUSH, Bundle(), text.hashCode().toString())
    }

    /** Bystander mode: the lines again and again, every [everyMs], until [stop] or [forMs] has passed. */
    fun repeat(lines: List<Pair<String, Locale>>, everyMs: Long = 20_000, forMs: Long = 5 * 60_000) = main.post {
        stopNow()
        val until = System.currentTimeMillis() + forMs
        val loop = object : Runnable {
            override fun run() {
                if (System.currentTimeMillis() > until) return
                lines.forEachIndexed { i, (text, locale) -> say(text, locale, queue = i > 0) }
                main.postDelayed(this, everyMs)
            }
        }
        repeating = loop
        loop.run()
    }

    /** Its own voice must not count as the driver answering. */
    val speaking: Boolean get() = ready && tts.isSpeaking

    fun stop() = main.post { stopNow() }

    private fun stopNow() {
        repeating?.let { main.removeCallbacks(it) }
        repeating = null
        if (ready) tts.stop()
    }

    companion object {
        val HINDI: Locale = Locale("hi", "IN")
        val INDIAN_ENGLISH: Locale = Locale("en", "IN")
    }
}
