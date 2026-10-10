package ai.sam.app.net

import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import okio.ByteString
import okio.ByteString.Companion.toByteString
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import kotlin.math.min

class SamSocket(
    private val client: OkHttpClient,
    private val listener: Listener,
    private val firstRetryDelayMs: Long = 1000,
) {
    interface Listener {
        fun onOpen()
        fun onMessage(msg: ServerMsg)
        fun onAudio(pcm: ByteArray)
        fun onClosed()
    }

    @Volatile private var ws: WebSocket? = null
    @Volatile private var wanted = false
    @Volatile private var url = ""
    private var attempt = 0
    private val scheduler = Executors.newSingleThreadScheduledExecutor()

    fun connect(url: String) {
        this.url = url
        wanted = true
        open()
    }

    private fun open() {
        ws = client.newWebSocket(Request.Builder().url(url).build(), object : WebSocketListener() {
            override fun onOpen(webSocket: WebSocket, response: Response) {
                attempt = 0
                listener.onOpen()
            }
            override fun onMessage(webSocket: WebSocket, text: String) {
                Codec.decode(text)?.let(listener::onMessage)
            }
            override fun onMessage(webSocket: WebSocket, bytes: ByteString) {
                listener.onAudio(bytes.toByteArray())
            }
            override fun onClosing(webSocket: WebSocket, code: Int, reason: String) {
                webSocket.close(1000, null)
            }
            override fun onClosed(webSocket: WebSocket, code: Int, reason: String) = retry(webSocket)
            override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) = retry(webSocket)
        })
    }

    private fun retry(dead: WebSocket) {
        if (ws !== dead) return
        ws = null
        listener.onClosed()
        if (!wanted) return
        val delay = min(30_000L, firstRetryDelayMs shl min(attempt, 5))
        attempt++
        scheduler.schedule({ if (wanted) open() }, delay, TimeUnit.MILLISECONDS)
    }

    fun send(msg: PhoneMsg): Boolean = ws?.send(Codec.encode(msg)) ?: false

    fun sendAudio(pcm: ByteArray): Boolean = ws?.send(pcm.toByteString()) ?: false

    fun close() {
        wanted = false
        ws?.close(1000, "bye")
        ws = null
        scheduler.shutdownNow()
    }
}
