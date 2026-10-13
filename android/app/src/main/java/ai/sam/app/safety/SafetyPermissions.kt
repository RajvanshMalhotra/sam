package ai.sam.app.safety

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import androidx.core.content.ContextCompat

/** The permissions SOS and auto-answer use, each with the one sentence shown before Android asks. */
object SafetyPermissions {
    val WHY = linkedMapOf(
        Manifest.permission.SEND_SMS to
            "Send SMS: an SOS texts your emergency contacts where you are, even without mobile data.",
        Manifest.permission.CALL_PHONE to
            "Make calls: an SOS rings your first emergency contact on speaker.",
        Manifest.permission.ACCESS_FINE_LOCATION to
            "Location: the SOS message carries a map link to where you are.",
        Manifest.permission.READ_PHONE_STATE to
            "Phone status: Sam goes quiet and stops listening while you are on a call.",
        Manifest.permission.ANSWER_PHONE_CALLS to
            "Answer calls: Sam picks up your emergency contacts while you drive, and every call for 30 minutes after an SOS.",
        Manifest.permission.READ_CALL_LOG to
            "Call log: Android only tells an app who is calling through this permission; Sam uses it to recognise your emergency contacts and never reads your call history.",
    )

    fun missing(context: Context): List<String> =
        WHY.keys.filter { ContextCompat.checkSelfPermission(context, it) != PackageManager.PERMISSION_GRANTED }

    /** What doesn't work right now, in plain words; empty when everything does. */
    fun gaps(context: Context): List<String> {
        val off = missing(context).toSet()
        return buildList {
            if (Manifest.permission.SEND_SMS in off) add("SMS off: an SOS opens your messages app instead of texting by itself.")
            if (Manifest.permission.CALL_PHONE in off) add("Calls off: an SOS opens the dialer instead of calling.")
            if (Manifest.permission.ACCESS_FINE_LOCATION in off) add("Location off: the SOS message can't say where you are.")
            if (Manifest.permission.READ_PHONE_STATE in off || Manifest.permission.ANSWER_PHONE_CALLS in off)
                add("Auto-answer off: calls ring as usual.")
            else if (Manifest.permission.READ_CALL_LOG in off)
                add("Contacts aren't recognised when they call (call log off); after an SOS every call is still answered.")
        }
    }
}
