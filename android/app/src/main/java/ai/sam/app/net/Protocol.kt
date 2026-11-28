package ai.sam.app.net

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json

// Mirrors server/sam/protocol.py. Keep field names identical.

@Serializable sealed interface PhoneMsg

@Serializable @SerialName("trip.start")
data class TripStart(
    @SerialName("user_id") val userId: String,
    val mode: String = "simple",
    val destination: String? = null,
    /** The language Sam's words are shown in: english, hindi or hinglish. */
    val display: String = "hinglish",
) : PhoneMsg

@Serializable @SerialName("trip.end") data object TripEnd : PhoneMsg
/** "Hey Sam", or speech in the seconds after Sam spoke (followUp): that may not be for Sam, the server judges. */
@Serializable @SerialName("event.wake")
data class Wake(@SerialName("follow_up") val followUp: Boolean = false) : PhoneMsg
@Serializable @SerialName("audio.end") data object AudioEnd : PhoneMsg
/** Stop tapped while Sam speaks: he goes quiet, the rest of his answer is dropped, and no new turn starts. */
@Serializable @SerialName("event.stop") data object StopTalking : PhoneMsg

@Serializable @SerialName("context")
data class Context(
    val lat: Double,
    val lng: Double,
    @SerialName("speed_kmh") val speedKmh: Double,
    val heading: Double = 0.0,
    @SerialName("is_parked") val isParked: Boolean = false,
) : PhoneMsg

@Serializable @SerialName("debug.text") data class DebugText(val text: String) : PhoneMsg
@Serializable @SerialName("mode.set") data class SetMode(val mode: String) : PhoneMsg

/** What the phone's media app is playing, sent when it changes. */
@Serializable @SerialName("now_playing")
data class NowPlaying(val title: String, val artist: String = "", val app: String = "", val playing: Boolean = true) : PhoneMsg

/** A contact's number, found on this phone, for the WhatsApp message the server holds under [id]. */
@Serializable @SerialName("whatsapp.to") data class WhatsAppTo(val id: String, val number: String) : PhoneMsg

/** A phone action that couldn't be done as asked (no_contact, several, no_permission, no_app, failed): Sam says so. */
@Serializable @SerialName("phone.result")
data class PhoneResult(val action: String, val reason: String, val who: String = "", val choices: List<String> = emptyList(),
                       val app: String = "") : PhoneMsg

/** A place tapped on the car screen, from the last places shown: the server starts the route there. */
@Serializable @SerialName("place.chosen")
data class PlaceChosen(@SerialName("place_id") val placeId: String) : PhoneMsg

/** A voice picked on the car screen: one the driver added (by name), or Sam's own (null). */
@Serializable @SerialName("voice.set") data class VoiceSet(val name: String? = null) : PhoneMsg

/** The driver changed the language Sam's words are shown in. */
@Serializable @SerialName("display.set") data class DisplaySet(val display: String) : PhoneMsg

@Serializable sealed interface ServerMsg

@Serializable @SerialName("utterance.start")
data class UtteranceStart(
    val id: String,
    val priority: String,
    @SerialName("expires_at") val expiresAt: Double? = null,
    val text: String,
    @SerialName("sample_rate") val sampleRate: Int,
) : ServerMsg

@Serializable @SerialName("utterance.end") data class UtteranceEnd(val id: String) : ServerMsg
/** Sam's answer is all said and its last line (id) asked something ("एक और सुनाऊँ?"): the reply needs no "Hey Sam". */
@Serializable @SerialName("listen.open") data class ListenOpen(val id: String) : ServerMsg
/** The screen's copy of a line Sam is saying, in the driver's reading language: replaces utterance.start's text. */
@Serializable @SerialName("utterance.text") data class UtteranceText(val id: String, val text: String) : ServerMsg
@Serializable data class NavPoint(val lat: Double, val lng: Double, val label: String)
@Serializable @SerialName("navigate") data class Navigate(val destination: NavPoint, val waypoints: List<NavPoint>) : ServerMsg
@Serializable @SerialName("mode.changed") data class ModeChanged(val mode: String) : ServerMsg
@Serializable
data class PlaceCard(
    @SerialName("place_id") val placeId: String,
    val name: String,
    val lat: Double,
    val lng: Double,
    val rating: Double? = null,
    val area: String? = null,
    @SerialName("open_now") val openNow: Boolean? = null,
    val km: Double? = null,
)
/** What a search found, for the car screen: Sam names one or two, the screen shows them all to tap. */
@Serializable @SerialName("places") data class Places(val title: String = "", val places: List<PlaceCard>) : ServerMsg
/** "Hey Sam, suit up": the trip at a glance while Sam says it. */
@Serializable @SerialName("briefing")
data class Briefing(
    val destination: String? = null,
    val km: Int? = null,
    @SerialName("eta_minutes") val etaMinutes: Int? = null,
    val weather: String? = null,
    val stop: PlaceCard? = null,
) : ServerMsg
/** Whose voice Sam speaks in (null: his own), and the voices this account added. */
@Serializable @SerialName("voice.changed") data class VoiceChanged(val name: String? = null, val voices: List<String> = emptyList()) : ServerMsg
/** The driver asked for help by voice: start the cancellable SOS countdown. */
@Serializable @SerialName("sos.request") data object SosRequest : ServerMsg
@Serializable @SerialName("error") data class ErrorMsg(val message: String) : ServerMsg

/** Do it with the phone itself: call (who), play (query), pause / resume / next / previous, alarm (hour, minute),
 *  timer (seconds), calendar (start, minutes), note, open_link (url, text: a notification to tap, e.g. a hotel's
 *  booking page). */
@Serializable @SerialName("phone.action")
data class PhoneAction(
    val action: String,
    val text: String = "",
    val hour: Int? = null,
    val minute: Int? = null,
    val seconds: Int? = null,
    val start: String? = null,
    val minutes: Int? = null,
    val who: String? = null,
    val query: String? = null,
    val url: String? = null,
    val app: String? = null,       // play: the music app they named, if they did
    val items: List<String> = emptyList(),   // shopping: the whole list after the change
    // whatsapp to a contact through Sam's own WhatsApp: answer with their number under this id, write nothing
    @SerialName("send_id") val sendId: String? = null,
    val subject: String? = null,   // email: written in their mail app for a tap on Send
) : ServerMsg
@Serializable @SerialName("debug.transcript") data class Transcript(val text: String) : ServerMsg
@Serializable @SerialName("debug.latency") data class Latency(val stages: Map<String, Int>) : ServerMsg

object Codec {
    private val json = Json {
        ignoreUnknownKeys = true
        classDiscriminator = "type"
        encodeDefaults = true
    }

    fun encode(msg: PhoneMsg): String = json.encodeToString(PhoneMsg.serializer(), msg)

    fun decode(raw: String): ServerMsg? =
        try { json.decodeFromString(ServerMsg.serializer(), raw) } catch (e: Exception) { null }
}
