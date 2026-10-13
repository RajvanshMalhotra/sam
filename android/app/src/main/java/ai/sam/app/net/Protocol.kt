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
) : PhoneMsg

@Serializable @SerialName("trip.end") data object TripEnd : PhoneMsg
@Serializable @SerialName("event.wake") data object Wake : PhoneMsg
@Serializable @SerialName("audio.end") data object AudioEnd : PhoneMsg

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
@Serializable data class NavPoint(val lat: Double, val lng: Double, val label: String)
@Serializable @SerialName("navigate") data class Navigate(val destination: NavPoint, val waypoints: List<NavPoint>) : ServerMsg
@Serializable @SerialName("mode.changed") data class ModeChanged(val mode: String) : ServerMsg
/** The driver asked for help by voice: start the cancellable SOS countdown. */
@Serializable @SerialName("sos.request") data object SosRequest : ServerMsg
@Serializable @SerialName("error") data class ErrorMsg(val message: String) : ServerMsg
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
