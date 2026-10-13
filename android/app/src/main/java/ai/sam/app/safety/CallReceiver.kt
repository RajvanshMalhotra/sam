package ai.sam.app.safety

import ai.sam.app.core.SamState
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.telephony.TelephonyManager

/**
 * Android's phone-state broadcast (needs READ_PHONE_STATE; the caller's number also needs READ_CALL_LOG).
 * Declared in the manifest, so it also works with no trip running, e.g. in the 30 minutes after an SOS.
 * Chosen over a CallScreeningService, which would need the call-screening role and so would push out
 * the driver's spam blocker (Truecaller and the like).
 */
class CallReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != TelephonyManager.ACTION_PHONE_STATE_CHANGED) return
        val state = intent.getStringExtra(TelephonyManager.EXTRA_STATE) ?: return
        SamState.callState.value = state
        @Suppress("DEPRECATION")
        val number = intent.getStringExtra(TelephonyManager.EXTRA_INCOMING_NUMBER)
        AutoAnswer.onPhoneState(context.applicationContext, state, number, goAsync())
    }
}
