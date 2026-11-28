package ai.sam.app.safety

import java.util.Locale

/**
 * The SOS text message, in the family's language (spec §6.5), with a map link anyone can open. A crash says Sam
 * noticed it and got no answer; an SOS says the driver asked for help.
 * English stays plain ASCII so it fits one SMS; the others go as Unicode, in two or three parts.
 */
object SosText {
    val LANGUAGES = listOf("en" to "English", "hi" to "हिन्दी", "ta" to "தமிழ்", "te" to "తెలుగు", "kn" to "ಕನ್ನಡ",
        "mr" to "मराठी", "bn" to "বাংলা")

    private class Lines(val sos: String, val crash: String, val here: String, val unknown: String, val ago: String)

    // {where}: the map link (or "unknown" line); {min}: minutes old
    private val lines = mapOf(
        "en" to Lines("SOS: I need help. {where} (sent by Sam)",
            "Sam noticed what looks like a car accident and I didn't answer. {where} Please call me or 112. (sent by Sam)",
            "My location: {link}", "My location is not available, please call me.", " (as of {min} min ago)"),
        "hi" to Lines("SOS: मुझे मदद चाहिए। {where} (Sam ने भेजा)",
            "Sam को लगा कि मेरी गाड़ी का accident हुआ है, और मैंने जवाब नहीं दिया। {where} कृपया मुझे या 112 पर call करें। (Sam ने भेजा)",
            "मेरी location: {link}", "मेरी location नहीं मिल पाई, कृपया मुझे call करें।", " ({min} मिनट पहले की)"),
        "ta" to Lines("SOS: எனக்கு உதவி தேவை. {where} (Sam அனுப்பியது)",
            "Sam ஒரு கார் விபத்தைக் கண்டறிந்தது, நான் பதில் சொல்லவில்லை. {where} தயவுசெய்து என்னை அல்லது 112-ஐ அழைக்கவும். (Sam அனுப்பியது)",
            "என் இருப்பிடம்: {link}", "என் இருப்பிடம் கிடைக்கவில்லை, தயவுசெய்து என்னை அழைக்கவும்.", " ({min} நிமிடங்களுக்கு முன்)"),
        "te" to Lines("SOS: నాకు సహాయం కావాలి. {where} (Sam పంపింది)",
            "Sam ఒక కారు ప్రమాదాన్ని గుర్తించింది, నేను స్పందించలేదు. {where} దయచేసి నాకు లేదా 112కి కాల్ చేయండి. (Sam పంపింది)",
            "నా లొకేషన్: {link}", "నా లొకేషన్ దొరకలేదు, దయచేసి నాకు కాల్ చేయండి.", " ({min} నిమిషాల క్రితం)"),
        "kn" to Lines("SOS: ನನಗೆ ಸಹಾಯ ಬೇಕು. {where} (Sam ಕಳುಹಿಸಿದೆ)",
            "Sam ಕಾರು ಅಪಘಾತವನ್ನು ಗುರುತಿಸಿದೆ, ನಾನು ಉತ್ತರಿಸಲಿಲ್ಲ. {where} ದಯವಿಟ್ಟು ನನಗೆ ಅಥವಾ 112ಕ್ಕೆ ಕರೆ ಮಾಡಿ. (Sam ಕಳುಹಿಸಿದೆ)",
            "ನನ್ನ ಸ್ಥಳ: {link}", "ನನ್ನ ಸ್ಥಳ ಸಿಗಲಿಲ್ಲ, ದಯವಿಟ್ಟು ನನಗೆ ಕರೆ ಮಾಡಿ.", " ({min} ನಿಮಿಷಗಳ ಹಿಂದೆ)"),
        "mr" to Lines("SOS: मला मदत हवी आहे. {where} (Sam ने पाठवले)",
            "Sam ला माझ्या गाडीचा अपघात झाल्यासारखे वाटले, आणि मी उत्तर दिले नाही. {where} कृपया मला किंवा 112 ला कॉल करा. (Sam ने पाठवले)",
            "माझे लोकेशन: {link}", "माझे लोकेशन मिळाले नाही, कृपया मला कॉल करा.", " ({min} मिनिटांपूर्वीचे)"),
        "bn" to Lines("SOS: আমার সাহায্য দরকার। {where} (Sam পাঠিয়েছে)",
            "Sam আমার গাড়ির দুর্ঘটনা শনাক্ত করেছে, আমি সাড়া দিইনি। {where} দয়া করে আমাকে বা 112-এ কল করুন। (Sam পাঠিয়েছে)",
            "আমার লোকেশন: {link}", "আমার লোকেশন পাওয়া যায়নি, দয়া করে আমাকে কল করুন।", " ({min} মিনিট আগের)"),
    )

    private val nearHospitals = mapOf("en" to "Hospitals near me: {link}", "hi" to "मेरे पास के अस्पताल: {link}",
        "ta" to "அருகிலுள்ள மருத்துவமனைகள்: {link}", "te" to "దగ్గరలోని ఆసుపత్రులు: {link}",
        "kn" to "ಹತ್ತಿರದ ಆಸ್ಪತ್ರೆಗಳು: {link}", "mr" to "जवळची रुग्णालये: {link}", "bn" to "কাছের হাসপাতাল: {link}")

    /** A second, short SMS: the hospitals around that spot on a map, so whoever reads it can send help there. */
    fun hospitals(lat: Double?, lng: Double?, language: String = "en"): String? {
        if (lat == null || lng == null) return null
        val link = String.format(Locale.US, "https://www.google.com/maps/search/hospital/@%.5f,%.5f,14z", lat, lng)
        return (nearHospitals[language] ?: nearHospitals.getValue("en")).replace("{link}", link)
    }

    fun sms(lat: Double?, lng: Double?, fixAgeMs: Long?, language: String = "en", crash: Boolean = false): String {
        val l = lines[language] ?: lines.getValue("en")
        val where = if (lat == null || lng == null) l.unknown else {
            val link = String.format(Locale.US, "https://maps.google.com/?q=%.5f,%.5f", lat, lng)
            val minutes = (fixAgeMs ?: 0) / 60_000
            l.here.replace("{link}", link) + if (minutes >= 2) l.ago.replace("{min}", minutes.toString()) else ""
        }
        return (if (crash) l.crash else l.sos).replace("{where}", where)
    }
}
