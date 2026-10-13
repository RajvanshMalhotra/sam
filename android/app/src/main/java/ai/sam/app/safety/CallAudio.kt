package ai.sam.app.safety

import android.content.Context
import android.media.AudioDeviceInfo
import android.media.AudioManager
import android.os.Build

/**
 * Where a phone call's audio goes. In a car paired over Bluetooth (or with a headset) the call already
 * plays hands-free, so nothing is forced; only otherwise is the loudspeaker asked for.
 *
 * Limits, honestly: Android lets only the phone/dialer app route a cellular call. Up to Android 11
 * (API 30) setSpeakerphoneOn from any app with MODIFY_AUDIO_SETTINGS switches the live call to the
 * loudspeaker. From Android 12 (API 31) the route comes from setCommunicationDevice, and "priority is
 * given to the application currently controlling the audio mode" — during a cellular call that is the
 * phone app, so the request is accepted but usually has no effect; the driver may have to tap Speaker.
 * Calls Sam *places* (SOS) don't have this problem: they start on speaker via
 * TelecomManager.EXTRA_START_CALL_WITH_SPEAKERPHONE, which the phone app itself honours.
 */
object CallAudio {
    private val HANDS_FREE = setOf(
        AudioDeviceInfo.TYPE_BLUETOOTH_SCO,   // car kit / headset with calling (HFP), not music-only A2DP
        AudioDeviceInfo.TYPE_BLE_HEADSET,
        AudioDeviceInfo.TYPE_WIRED_HEADSET,
        AudioDeviceInfo.TYPE_WIRED_HEADPHONES,
        AudioDeviceInfo.TYPE_USB_HEADSET,
        AudioDeviceInfo.TYPE_HEARING_AID,
    )

    fun handsFreeConnected(context: Context): Boolean =
        context.getSystemService(AudioManager::class.java)
            .getDevices(AudioManager.GET_DEVICES_OUTPUTS).any { it.type in HANDS_FREE }

    /** Best effort; true only means Android accepted the request (see the class note for API 31+). */
    fun speakerOn(context: Context): Boolean {
        if (handsFreeConnected(context)) return false
        val am = context.getSystemService(AudioManager::class.java)
        return try {
            if (Build.VERSION.SDK_INT >= 31) {
                val speaker = am.availableCommunicationDevices.firstOrNull { it.type == AudioDeviceInfo.TYPE_BUILTIN_SPEAKER }
                speaker != null && am.setCommunicationDevice(speaker)
            } else {
                @Suppress("DEPRECATION")
                am.isSpeakerphoneOn = true
                true
            }
        } catch (e: RuntimeException) {
            false
        }
    }

    /** Our request lives as long as the app process does, so it is dropped when the call ends. */
    fun speakerOff(context: Context) {
        if (Build.VERSION.SDK_INT >= 31) {
            try {
                context.getSystemService(AudioManager::class.java).clearCommunicationDevice()
            } catch (e: RuntimeException) {
                // nothing to undo
            }
        }
    }
}
