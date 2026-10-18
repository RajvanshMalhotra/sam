package ai.sam.app

import ai.sam.app.net.*
import okhttp3.OkHttpClient
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okio.ByteString
import okio.ByteString.Companion.toByteString
import org.junit.After
import org.junit.Assert.*
import org.junit.Test
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.TimeUnit

class SamSocketTest {
    private val server = MockWebServer()
    private val events = LinkedBlockingQueue<Any>()
    private val fromPhone = LinkedBlockingQueue<Any>()

    private val listener = object : SamSocket.Listener {
        override fun onOpen() { events.add("open") }
        override fun onMessage(msg: ServerMsg) { events.add(msg) }
        override fun onAudio(pcm: ByteArray) { events.add(pcm.toList()) }
        override fun onClosed() { events.add("closed") }
    }

    /** Server side of one connection; [onOpen] lets a test act once the phone is connected. */
    private fun upgrade(onOpen: (WebSocket) -> Unit = {}) = MockResponse().withWebSocketUpgrade(object : WebSocketListener() {
        override fun onOpen(webSocket: WebSocket, response: Response) = onOpen(webSocket)
        override fun onMessage(webSocket: WebSocket, text: String) { fromPhone.add(text) }
        override fun onMessage(webSocket: WebSocket, bytes: ByteString) { fromPhone.add(bytes.toByteArray().toList()) }
        // Complete the close handshake like a real server, or MockWebServer.shutdown() hangs.
        override fun onClosing(webSocket: WebSocket, code: Int, reason: String) { webSocket.close(1000, null) }
    })

    private fun next(q: LinkedBlockingQueue<Any>) = q.poll(5, TimeUnit.SECONDS)

    @After fun tearDown() = server.shutdown()

    @Test fun sendsAndReceivesTextAndAudio() {
        server.enqueue(upgrade { ws ->
            ws.send("""{"type":"mode.changed","mode":"trip"}""")
            ws.send(byteArrayOf(1, 2).toByteString())
        })
        val socket = SamSocket(OkHttpClient(), listener)
        socket.connect(server.url("/ws").toString(), "t0k")
        assertEquals("open", next(events))
        assertEquals("Bearer t0k", server.takeRequest().getHeader("Authorization"))
        assertEquals(ModeChanged("trip"), next(events))
        assertEquals(listOf<Byte>(1, 2), next(events))
        assertTrue(socket.send(Wake()))
        assertTrue(socket.sendAudio(byteArrayOf(3, 4)))
        assertEquals("""{"type":"event.wake","follow_up":false}""", next(fromPhone))
        assertEquals(listOf<Byte>(3, 4), next(fromPhone))
        socket.close()
    }

    @Test fun reconnectsAfterServerCloses() {
        server.enqueue(upgrade { ws -> ws.close(1001, "restart") })
        server.enqueue(upgrade())
        val socket = SamSocket(OkHttpClient(), listener, firstRetryDelayMs = 50)
        socket.connect(server.url("/ws").toString(), "t0k")
        assertEquals("open", next(events))
        assertEquals("closed", next(events))
        assertEquals("open", next(events))
        socket.close()
    }

    @Test fun sendWhileDisconnectedReturnsFalse() {
        val socket = SamSocket(OkHttpClient(), listener)
        assertFalse(socket.send(Wake()))
    }
}
