package ai.sam.app.safety

import ai.sam.app.core.SamState
import android.Manifest
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.location.Location
import android.location.LocationManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.SystemClock
import android.telecom.TelecomManager
import android.telephony.SmsManager
import androidx.core.content.ContextCompat

/**
 * What an SOS does once the countdown runs out: SMS every emergency contact a map link (cellular, works
 * without mobile data), then call the first one on speaker. 112 is never dialled automatically (spec
 * §6.5: only when the user asks), so the SOS screen offers it as a button. Every step degrades to a
 * one-tap screen if its permission was refused, and says so.
 */
class SosActions(private val context: Context, private val crash: Boolean = false) {
    fun fire() {
        AutoAnswer.answerEveryCallForAWhile(context)
        val contacts = EmergencyContacts.of(context).all()
        if (contacts.isEmpty()) {
            Sos.note("No emergency contacts saved, so nobody was alerted. Use Call 112 below.")
            SamState.log("SOS fired with no emergency contacts")
            return
        }
        val loc = bestLocation()
        val ageMs = loc?.let { (SystemClock.elapsedRealtimeNanos() - it.elapsedRealtimeNanos) / 1_000_000 }
        // in the family's language: a crash says Sam noticed it and got no answer (spec §6.5)
        val language = SafetyPrefs(context).familyLanguage
        val help = SosText.sms(loc?.latitude, loc?.longitude, ageMs, language, crash)
        val hospitals = SosText.hospitals(loc?.latitude, loc?.longitude, language)
        if (granted(Manifest.permission.SEND_SMS)) {           // the alert stays one SMS; the hospitals follow it
            sendSms(contacts, help)
            hospitals?.let { sendSms(contacts, it, report = false) }
        } else {                                               // one messages screen, both texts in it
            sendSms(contacts, listOfNotNull(help, hospitals).joinToString("\n"))
        }
        call(contacts.first())
        Sos.note("For the next 30 minutes Sam answers every incoming call for you.")
    }

    private fun granted(permission: String) =
        ContextCompat.checkSelfPermission(context, permission) == PackageManager.PERMISSION_GRANTED

    /** The trip's latest GPS fix, or the freshest one Android has cached from any provider. */
    private fun bestLocation(): Location? {
        val fixes = mutableListOf<Location>()
        SamState.lastLocation?.let { fixes += it }
        if (granted(Manifest.permission.ACCESS_FINE_LOCATION) || granted(Manifest.permission.ACCESS_COARSE_LOCATION)) {
            val lm = context.getSystemService(LocationManager::class.java)
            for (provider in listOf(LocationManager.GPS_PROVIDER, LocationManager.NETWORK_PROVIDER, LocationManager.PASSIVE_PROVIDER)) {
                try {
                    lm.getLastKnownLocation(provider)?.let { fixes += it }
                } catch (e: SecurityException) {
                    // permission withdrawn meanwhile
                } catch (e: IllegalArgumentException) {
                    // provider missing on this phone
                }
            }
        }
        if (fixes.isEmpty()) Sos.note("Location unknown (no GPS fix or location permission is off); the SMS says so.")
        return fixes.maxByOrNull { it.elapsedRealtimeNanos }
    }

    private fun sendSms(contacts: List<EmergencyContact>, text: String, report: Boolean = true) {
        if (!granted(Manifest.permission.SEND_SMS)) {
            val to = contacts.joinToString(";") { it.number }
            open(Intent(Intent.ACTION_SENDTO, Uri.parse("smsto:$to")).putExtra("sms_body", text))
            Sos.note("SMS permission is off: your messages app is open with the text ready. Tap Send.")
            return
        }
        val sms = if (Build.VERSION.SDK_INT >= 31) context.getSystemService(SmsManager::class.java)
                  else @Suppress("DEPRECATION") SmsManager.getDefault()
        val parts = sms.divideMessage(text)
        val (sent, failed) = contacts.partition {
            runCatching { sms.sendMultipartTextMessage(it.number, null, parts, null, null) }.isSuccess
        }
        // "sending", not "delivered": Android hands it to the network; there is no delivery report here
        if (sent.isNotEmpty() && report) Sos.note("SMS with your location sending to ${sent.joinToString { it.name }}.")
        if (failed.isNotEmpty()) Sos.note("SMS failed for ${failed.joinToString { it.name }}.")
        SamState.log("SOS SMS: ${sent.size} sent, ${failed.size} failed")
    }

    private fun call(contact: EmergencyContact) {
        if (!granted(Manifest.permission.CALL_PHONE)) {
            open(Intent(Intent.ACTION_DIAL, Uri.fromParts("tel", contact.number, null)))
            Sos.note("Call permission is off: the dialer is open for ${contact.name}. Tap Call.")
            return
        }
        val speaker = !CallAudio.handsFreeConnected(context)
        try {
            context.getSystemService(TelecomManager::class.java).placeCall(
                Uri.fromParts("tel", contact.number, null),
                Bundle().apply { putBoolean(TelecomManager.EXTRA_START_CALL_WITH_SPEAKERPHONE, speaker) })
            Sos.note("Calling ${contact.name}" + if (speaker) " on speaker." else " through the car / headset.")
        } catch (e: SecurityException) {
            open(Intent(Intent.ACTION_DIAL, Uri.fromParts("tel", contact.number, null)))
            Sos.note("Couldn't call ${contact.name} directly: the dialer is open. Tap Call.")
        }
    }

    private fun open(intent: Intent) {
        try {
            context.startActivity(intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        } catch (e: Exception) {
            SamState.log("couldn't open ${intent.action}: ${e.message}")
        }
    }
}
