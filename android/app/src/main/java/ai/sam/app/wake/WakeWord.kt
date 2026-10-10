package ai.sam.app.wake

import ai.picovoice.porcupine.Porcupine
import android.content.Context

/** On-device "Hey Sam" detector. Audio never leaves the phone for wake detection. */
class WakeWord(context: Context, accessKey: String, keywordAsset: String = "hey-sam_en_android.ppn") {
    private val porcupine = Porcupine.Builder()
        .setAccessKey(accessKey)
        .setKeywordPath(keywordAsset)
        .setSensitivity(0.6f)
        .build(context)

    val frameLength: Int get() = porcupine.frameLength

    fun detected(frame: ShortArray): Boolean = porcupine.process(frame) >= 0

    fun close() = porcupine.delete()
}
