package ai.sam.app.safety

import android.content.Context

/** The family's language for alerts, and the driver's blood group for bystanders: both kept only on this phone. */
class SafetyPrefs(context: Context) {
    private val prefs = context.getSharedPreferences("sam", Context.MODE_PRIVATE)

    var familyLanguage: String
        get() = prefs.getString("family_language", "hi") ?: "hi"
        set(v) = prefs.edit().putString("family_language", v).apply()

    var bloodGroup: String
        get() = prefs.getString("blood_group", "") ?: ""
        set(v) = prefs.edit().putString("blood_group", v.trim().uppercase().take(4)).apply()
}

/** What a bystander hears after a crash (spec §6.5), in Hindi and English, loud, on the phone's speaker. */
object Bystander {
    fun lines(bloodGroup: String): List<Pair<String, java.util.Locale>> {
        val blood = bloodGroup.takeIf { it.isNotBlank() }
        return listOf(
            ("इस गाड़ी में accident हुआ है। कृपया 112 पर call कीजिए। परिवार को location भेज दी गई है।" +
                (blood?.let { " Driver का blood group $it है।" } ?: "")) to Announcer.HINDI,
            ("There has been an accident. Please call 112. The family has been sent the location." +
                (blood?.let { " The driver's blood group is $it." } ?: "")) to Announcer.INDIAN_ENGLISH,
        )
    }
}
