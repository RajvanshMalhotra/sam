package ai.sam.app.voice

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.io.IOException
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.Base64
import java.util.concurrent.TimeUnit

@Serializable data class SavedVoice(val name: String, val relation: String)
@Serializable data class VoiceList(
    val voices: List<SavedVoice> = emptyList(),
    val selected: String? = null,
    @SerialName("consent_line") val consentLine: String = VoiceApi.CONSENT_LINE,
    @SerialName("consent_line_f") val consentLineF: String = VoiceApi.CONSENT_LINE_F,
)

/** What adding a voice came to, in words the screen can show as they are. */
sealed interface AddResult {
    data class Added(val name: String) : AddResult
    data class NotTheLine(val heard: String) : AddResult
    data class Failed(val why: String) : AddResult
}

/** Sam's server's /voices: list, add (the recording of the consent line) and delete. Blocking: call off the main thread. */
class VoiceApi(private val wsUrl: String, private val token: String, private val user: String,
               private val http: OkHttpClient = OkHttpClient.Builder().callTimeout(60, TimeUnit.SECONDS).build()) {
    companion object {
        // the server's own lines (sam/voices.py), shown before the server has answered
        const val CONSENT_LINE = "Hi Sam! Tum meri awaaz use kar sakte ho. Chalo, aaj Mysuru chalte hain aur raaste mein chai peeyenge."
        val CONSENT_LINE_F = CONSENT_LINE
        val RELATIONS = listOf("papa" to "Papa", "mummy" to "Mummy", "bhai" to "Brother", "didi" to "Sister",
            "dost" to "Friend", "me" to "Me", "other" to "Someone else")
        private val json = Json { ignoreUnknownKeys = true }

        /** "wss://host/ws" → "https://host": the same server, over HTTP. */
        fun httpBase(wsUrl: String): String? {
            val u = wsUrl.trim().replaceFirst(Regex("^wss://", RegexOption.IGNORE_CASE), "https://")
                .replaceFirst(Regex("^ws://", RegexOption.IGNORE_CASE), "http://")
            val parsed = u.toHttpUrlOrNull() ?: return null
            return parsed.newBuilder().encodedPath("/").build().toString().trimEnd('/')
        }

        fun pcmBytes(samples: ShortArray): ByteArray =
            ByteBuffer.allocate(samples.size * 2).order(ByteOrder.LITTLE_ENDIAN).apply { asShortBuffer().put(samples) }.array()
    }

    private val base = httpBase(wsUrl)

    private fun request(path: String, query: Map<String, String> = emptyMap()): Request.Builder {
        val url = "$base$path".toHttpUrlOrNull()!!.newBuilder().apply { query.forEach { (k, v) -> addQueryParameter(k, v) } }.build()
        return Request.Builder().url(url).header("Authorization", "Bearer $token")
    }

    fun list(): VoiceList {
        if (base == null) throw IOException("bad server address")
        http.newCall(request("/voices", mapOf("user_id" to user)).get().build()).execute().use {
            if (!it.isSuccessful) throw IOException("server said ${it.code}")
            return json.decodeFromString(VoiceList.serializer(), it.body!!.string())
        }
    }

    fun add(name: String, relation: String, female: Boolean, samples: ShortArray): AddResult {
        if (base == null) return AddResult.Failed("The server address in setup isn't right.")
        val body = buildString {
            append("{\"user_id\":").append(JsonPrimitive(user).toString())
            append(",\"name\":").append(JsonPrimitive(name).toString())
            append(",\"relation\":\"").append(relation).append('"')
            append(",\"gender\":\"").append(if (female) "female" else "male").append('"')
            append(",\"pcm\":\"").append(Base64.getEncoder().encodeToString(pcmBytes(samples))).append("\"}")
        }.toRequestBody("application/json".toMediaType())
        return try {
            http.newCall(request("/voices").post(body).build()).execute().use { r ->
                val text = r.body?.string().orEmpty()
                when (r.code) {
                    201 -> AddResult.Added(name)
                    422 -> AddResult.NotTheLine(heardIn(text))
                    401 -> AddResult.Failed("The access token in setup isn't right.")
                    503 -> AddResult.Failed("Voices aren't set up on this server yet.")
                    400 -> AddResult.Failed("Record at least 5 seconds, and give the voice a name other than Sam.")
                    else -> AddResult.Failed("Gnani couldn't take the voice just now (${r.code}). Try again.")
                }
            }
        } catch (e: IOException) {
            AddResult.Failed("Couldn't reach Sam's server. Check the internet and try again.")
        }
    }

    /** Sam's voice from the next trip on (a running trip switches over the socket instead); null is his own. */
    fun select(name: String?): Boolean {
        if (base == null) return false
        val body = buildString {
            append("{\"user_id\":").append(JsonPrimitive(user).toString())
            append(",\"name\":").append(if (name == null) "null" else JsonPrimitive(name).toString()).append('}')
        }.toRequestBody("application/json".toMediaType())
        return try {
            http.newCall(request("/voices/selected").put(body).build()).execute().use { it.isSuccessful }
        } catch (e: IOException) { false }
    }

    fun delete(name: String): Boolean =
        http.newCall(request("/voices", mapOf("user_id" to user, "name" to name)).delete().build()).execute().use { it.isSuccessful }

    private fun heardIn(body: String): String = try {
        json.parseToJsonElement(body).jsonObject["detail"]?.jsonObject?.get("heard")?.jsonPrimitive?.content.orEmpty()
    } catch (e: Exception) { "" }
}
