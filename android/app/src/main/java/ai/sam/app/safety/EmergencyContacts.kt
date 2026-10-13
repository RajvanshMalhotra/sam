package ai.sam.app.safety

import android.content.Context
import android.content.SharedPreferences
import kotlinx.serialization.Serializable
import kotlinx.serialization.builtins.ListSerializer
import kotlinx.serialization.json.Json

@Serializable
data class EmergencyContact(val name: String, val number: String)

/** The driver's emergency contacts. Kept only on this phone (app-private preferences); never sent to the server. */
class EmergencyContacts(private val prefs: SharedPreferences) {
    fun all(): List<EmergencyContact> = decode(prefs.getString(KEY, null))

    /** False when the number is empty or already saved (in any spelling). */
    fun add(contact: EmergencyContact): Boolean {
        val now = all()
        val next = withAdded(now, contact)
        if (next.size == now.size) return false
        prefs.edit().putString(KEY, encode(next)).apply()
        return true
    }

    fun remove(number: String) {
        prefs.edit().putString(KEY, encode(all().filterNot { PhoneNumbers.same(it.number, number) })).apply()
    }

    companion object {
        private const val KEY = "sos_contacts"
        private val serializer = ListSerializer(EmergencyContact.serializer())

        fun of(context: Context) = EmergencyContacts(context.getSharedPreferences("sam", Context.MODE_PRIVATE))

        fun withAdded(list: List<EmergencyContact>, contact: EmergencyContact): List<EmergencyContact> =
            if (PhoneNumbers.key(contact.number).isEmpty() || list.any { PhoneNumbers.same(it.number, contact.number) }) list
            else list + contact.copy(name = contact.name.trim().ifEmpty { contact.number.trim() }, number = contact.number.trim())

        fun encode(list: List<EmergencyContact>): String = Json.encodeToString(serializer, list)

        /** A damaged entry must never break SOS: it reads as no contacts rather than a crash. */
        fun decode(raw: String?): List<EmergencyContact> =
            raw?.let { runCatching { Json.decodeFromString(serializer, it) }.getOrNull() } ?: emptyList()
    }
}
