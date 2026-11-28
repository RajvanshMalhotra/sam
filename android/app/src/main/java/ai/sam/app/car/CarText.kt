package ai.sam.app.car

import ai.sam.app.core.SamStatus
import ai.sam.app.net.Briefing
import ai.sam.app.net.Navigate
import ai.sam.app.net.PhoneAction
import ai.sam.app.net.PhoneResult
import ai.sam.app.net.PlaceCard

/** What the car screens say, in one place: the stereo/phone dashboard and the Android Auto screen. */
object CarText {
    fun status(status: SamStatus, muted: Boolean, connected: Boolean = true, voice: String? = null): String = when {
        status == SamStatus.OFF -> "Sam is off"
        !connected -> "Reconnecting…"
        muted -> "Muted: Sam isn't listening"
        else -> when (status) {
            SamStatus.LISTENING -> "Listening…"
            SamStatus.THINKING -> "Thinking…"
            SamStatus.SPEAKING -> voice ?: "Speaking"
            else -> "Say “Hey Sam”"
        }
    }

    /** The line above Sam's subtitles: who is talking, or what Sam is doing, in words. */
    fun speakerTag(status: SamStatus, muted: Boolean, running: Boolean, connected: Boolean, voice: String?): String = when {
        !running -> ""
        !connected -> "Reconnecting…"
        muted -> "Muted: Sam isn't listening"
        status == SamStatus.LISTENING -> "Listening…"
        status == SamStatus.THINKING -> "Thinking…"
        status == SamStatus.SPEAKING -> voice ?: "Sam"
        else -> "Say “Hey Sam”"
    }

    /** The top bar's state chip: Sam's state in a few words. */
    fun topBarState(status: SamStatus, muted: Boolean, running: Boolean, connected: Boolean, voice: String?,
                    lang: String = "english"): String = when {
        !running -> Words.t("off", lang)
        !connected -> Words.t("reconnecting", lang)
        muted -> Words.t("muted", lang)
        status == SamStatus.LISTENING -> Words.t("listening", lang)
        status == SamStatus.THINKING -> Words.t("thinking", lang)
        status == SamStatus.SPEAKING -> voice ?: "Sam"             // only who is speaking: "Papa", or "Sam"
        else -> Words.t("ready", lang)
    }

    /** The title of Sam's notification: the speaker's name, or what Sam is doing. */
    fun bannerTitle(status: SamStatus, voice: String?, lang: String = "english"): String = when (status) {
        SamStatus.LISTENING -> Words.t("listening", lang)
        SamStatus.THINKING -> Words.t("thinking", lang)
        else -> voice ?: "Sam"
    }

    /** "350 m", "3.4 km", "11 km": a decimal only where it still helps */
    fun distance(km: Double): String = when {
        km < 1 -> "${maxOf(50, (km * 1000).toInt() / 50 * 50)} m"
        km < 10 -> "%.1f km".format(km)
        else -> "${kotlin.math.round(km).toInt()} km"
    }

    /** Under the subtitles: what tapping Sam does right now. */
    fun podHint(status: SamStatus, muted: Boolean, running: Boolean): String = when {
        !running -> ""
        muted -> "Tap Sam to unmute and talk"
        status == SamStatus.SPEAKING -> "Tap Sam to interrupt"
        status == SamStatus.WAITING -> "Tap Sam, or say “Hey Sam”"
        else -> ""
    }

    /** "km · ★ 4.5 · Open now" on one line of a found place. */
    fun placeFacts(p: PlaceCard): String = listOfNotNull(
        p.km?.let { if (it < 1) "${maxOf(50, (it * 1000).toInt() / 50 * 50)} m" else "%.1f km".format(it).replace(".0 km", " km") },
        p.rating?.let { "★ %.1f".format(it) },
        when (p.openNow) { true -> "Open now"; false -> "Closed"; null -> null },
    ).joinToString("   ")

    /** The big figure on a kilometre stone and its unit: ("48", "km"), ("350", "m"); null when the distance is unknown. */
    fun stoneDistance(km: Double?): Pair<String, String>? = when {
        km == null -> null
        km < 1 -> "${maxOf(50, (km * 1000).toInt() / 50 * 50)}" to "m"
        km < 10 -> "%.1f".format(km) to "km"
        else -> "${km.toInt()}" to "km"
    }

    /** Under the distance: what helps choose, one fact a line. */
    fun stoneFacts(p: PlaceCard): List<String> = listOfNotNull(
        p.rating?.let { "★ %.1f".format(it) },
        when (p.openNow) { true -> "Open now"; false -> "Closed"; null -> null },
    )

    /** The main button says what tapping it does now. */
    fun talkLabel(status: SamStatus, muted: Boolean, running: Boolean): String = when {
        !running -> "Start Sam"
        muted -> "Unmute and talk"
        status == SamStatus.SPEAKING -> "Interrupt"
        status == SamStatus.LISTENING -> "Listening…"
        else -> "Talk to Sam"
    }

    fun connection(running: Boolean, connected: Boolean): String = when {
        !running -> "Off"
        connected -> "Connected"
        else -> "Reconnecting…"
    }

    /** "★ 4.5 · 1.2 km · Open now · Khan Market, New Delhi": what helps choose at a glance, nearest facts first. */
    fun placeLine(p: PlaceCard): String = listOfNotNull(
        p.rating?.let { "★ %.1f".format(it) },
        p.km?.let { if (it < 1) "${(it * 1000).toInt() / 50 * 50} m" else "%.1f km".format(it) },
        when (p.openNow) { true -> "Open now"; false -> "Closed"; null -> null },
        p.area?.substringBefore(", India")?.replace(PLUS_CODE, "")?.takeIf { it.isNotBlank() },   // last: cut first
    ).joinToString(" · ")

    /** "Cafe: 3 found" */
    fun placesTitle(title: String, count: Int): String =
        (title.trim().replaceFirstChar { it.uppercase() }.ifBlank { "Places" }) + ": $count found"

    /** Done, in words that say only what happened: the route is on the map, not "you're on your way". */
    fun routeLine(nav: Navigate, lang: String = "english"): String {
        val stops = nav.waypoints.size
        val dest = nav.destination.label
        return when (lang) {
            "hindi" -> "$dest का रास्ता मैप पर"
            "hinglish" -> "$dest ka raasta map par"
            else -> "Route to $dest on the map"
        } + if (stops > 0) " ($stops stop${if (stops > 1) "s" else ""})" else ""
    }

    fun actionLine(a: PhoneAction, failed: PhoneResult?, musicApp: String? = null): String {
        if (failed != null) {
            val what = when (a.action) {
                "call" -> "call ${a.who.orEmpty()}".trim()
                "whatsapp" -> "write to ${a.who ?: "you"} on WhatsApp"
                "play" -> "play that"
                else -> a.action
            }
            val why = when (failed.reason) {
                "no_contact" -> "no contact by that name"
                "several" -> "more than one match"
                "no_permission" -> "permission needed"
                "no_app" -> "no app for it"
                else -> "it didn't work"
            }
            return "Couldn't $what: $why"
        }
        return when (a.action) {
            "call" -> "Calling ${a.who.orEmpty()}"
            "play" -> "Playing ${a.query.orEmpty()}" + (musicApp?.let { " on $it" } ?: "")
            "pause" -> "Music paused"
            "resume" -> "Music playing"
            "next" -> "Next song"
            "previous" -> "Previous song"
            "alarm" -> "Alarm set for %02d:%02d".format(a.hour ?: 0, a.minute ?: 0)
            "timer" -> "Timer set for ${((a.seconds ?: 0) + 59) / 60} min"
            "calendar" -> "Added to your calendar: ${a.text}"
            "note" -> "Saved as a note"
            "shopping" -> if (a.items.isEmpty()) "Shopping list cleared"
                else "On your shopping list: ${a.items.size} ${if (a.items.size == 1) "thing" else "things"}, in your notifications"
            "open_link" -> "Sent to your notifications: ${a.text}"
            // written, not sent: it goes when they tap Send
            "whatsapp" -> "WhatsApp message ready${a.who?.let { " for $it" } ?: ""}: tap the notification to send"
            else -> ""
        }.trim()
    }

    /** "Mysuru · 145 km · 3 h 10 min" */
    fun briefingRoute(b: Briefing): String? = b.destination?.let { dest ->
        listOfNotNull(dest, b.km?.let { "$it km" }, b.etaMinutes?.let(::duration)).joinToString(" · ")
    }

    fun duration(minutes: Int): String = when {
        minutes < 60 -> "$minutes min"
        minutes % 60 == 0 -> "${minutes / 60} h"
        else -> "${minutes / 60} h ${minutes % 60} min"
    }

    /** Under Sam's status: whose voice he speaks in, and that it can be changed. */
    fun voiceLabel(voice: String?): String = if (voice == null) "Voice: Sam's own" else "Voice: $voice"

    /** The voice after this one, in order: Sam's own ("") first, then the ones they added. */
    fun nextVoice(current: String?, voices: List<String>): String {
        val all = listOf("") + voices
        return all[(all.indexOf(current ?: "").coerceAtLeast(0) + 1) % all.size]
    }

    /** Google's "JM66+9JP, " at the start of an address: means nothing to a driver */
    private val PLUS_CODE = Regex("^[23456789CFGHJMPQRVWX]{4,8}\\+[23456789CFGHJMPQRVWX]{2,3},?\\s*")

    val TRY = listOf(
        "“Hey Sam, suit up”",
        "“Hey Sam, Papa ki awaaz mein bolo”",
        "“Hey Sam, koi achha dhaba batao”",
        "“Hey Sam, Udaipur ka 2 din ka plan bana do”",
        "“Hey Sam, Arijit ke gaane chalao”",
        "“Hey Sam, Mummy ko call karo”",
    )
}

/** The desktop's words in the driver's reading language: English, Hindi (Devanagari) or Hinglish (Roman letters).
 *  Neutral forms for Sam, whose voice may be anyone's. */
object Words {
    private val TABLE: Map<String, Triple<String, String, String>> = mapOf(       // english, hindi, hinglish
        "off" to Triple("Sam is off", "Sam बंद है", "Sam band hai"),
        "ready" to Triple("Sam is ready", "Sam तैयार है", "Sam ready hai"),
        "reconnecting" to Triple("Reconnecting…", "दोबारा जुड़ रहे हैं…", "Dobara jud rahe hain…"),
        "muted" to Triple("Muted", "म्यूट है", "Mute hai"),
        "listening" to Triple("Listening…", "सुन रहे हैं…", "Sun rahe hain…"),
        "thinking" to Triple("Thinking…", "सोच रहे हैं…", "Soch rahe hain…"),
        "hint" to Triple("Say “Hey Sam”, or tap anywhere for your apps", "“Hey Sam” बोलिए, या ऐप्स के लिए कहीं भी छुइए",
            "“Hey Sam” boliye, ya apps ke liye kahin bhi tap kijiye"),
        "idle" to Triple("Say “Hey Sam”: where to, a song, a call, anything", "“Hey Sam” बोलिए: कहाँ जाना है, गाना, कॉल, कुछ भी",
            "“Hey Sam” boliye: kahan jaana hai, gaana, call, kuch bhi"),
        "start" to Triple("Start Sam", "Sam शुरू करें", "Sam shuru karein"),
        "setup" to Triple("Set up Sam", "Sam सेट करें", "Sam set up karein"),
        "welcome" to Triple("Then say “Hey Sam”. He listens for nothing else.", "फिर “Hey Sam” बोलिए। Sam बस यही सुनते हैं।",
            "Phir “Hey Sam” boliye. Sam bas yahi sunte hain."),
        "toGo" to Triple("About %s to go", "लगभग %s बाकी", "Lagbhag %s baaki"),
        "thereNow" to Triple("There now: %s", "वहाँ अभी: %s", "Wahan abhi: %s"),
        "stopHere" to Triple("Stop here", "यहाँ रुकें", "Yahan rukein"),
        "go" to Triple("Go", "चलें", "Chalein"),
        "stop" to Triple("Stop", "रोकें", "Roko"),
        "starting" to Triple("Starting…", "शुरू हो रहा है…", "Shuru ho raha hai…"),
        "holdSos" to Triple("Hold SOS for a second to call for help", "मदद के लिए SOS को एक सेकंड दबाए रखें",
            "Madad ke liye SOS ko ek second dabaaye rakhein"),
        "headed" to Triple("Trip mode is on. Tell Sam where you're headed.", "Trip mode चालू है। Sam को बताइए कहाँ जाना है।",
            "Trip mode on hai. Sam ko bataiye kahan jaana hai."),
    )

    fun t(key: String, lang: String): String {
        val (en, hi, hg) = TABLE[key] ?: return key
        return when (lang) { "hindi" -> hi; "hinglish" -> hg; else -> en }
    }
}
