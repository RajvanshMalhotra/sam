package ai.sam.app.nav

import ai.sam.app.voice.VoiceApi
import kotlinx.serialization.json.Json
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.OkHttpClient
import okhttp3.Request
import java.io.IOException
import java.util.concurrent.TimeUnit

/** Sam's server's /route: the drive turn by turn, for the map on Sam's screen. Blocking: call off the main thread. */
class RouteApi(wsUrl: String, private val token: String,
               private val http: OkHttpClient = OkHttpClient.Builder().callTimeout(20, TimeUnit.SECONDS).build()) {
    private val base = VoiceApi.httpBase(wsUrl)

    fun drive(fromLat: Double, fromLng: Double, to: Pair<Double, Double>, via: List<Pair<Double, Double>> = emptyList()): DriveRoute {
        val url = "$base/route".toHttpUrlOrNull()?.newBuilder()?.apply {
            addQueryParameter("start", "$fromLat,$fromLng")
            addQueryParameter("end", "${to.first},${to.second}")
            via.forEach { addQueryParameter("via", "${it.first},${it.second}") }
        }?.build() ?: throw IOException("bad server address")
        http.newCall(Request.Builder().url(url).header("Authorization", "Bearer $token").build()).execute().use {
            if (!it.isSuccessful) throw IOException("server said ${it.code}")
            return json.decodeFromString(DriveRoute.serializer(), it.body!!.string())
        }
    }

    private companion object { val json = Json { ignoreUnknownKeys = true } }
}
