package ai.sam.app

import ai.sam.app.net.*
import org.junit.Assert.*
import org.junit.Test

class ProtocolTest {
    @Test fun encodesTripStartWithServerFieldNames() {
        val json = Codec.encode(TripStart(userId = "u1", mode = "trip"))
        assertTrue(json, json.contains("\"type\":\"trip.start\""))
        assertTrue(json, json.contains("\"user_id\":\"u1\""))
        assertTrue(json, json.contains("\"mode\":\"trip\""))
    }

    @Test fun encodesObjectsAndContext() {
        assertEquals("{\"type\":\"event.wake\",\"follow_up\":false}", Codec.encode(Wake()))
        assertEquals("{\"type\":\"event.wake\",\"follow_up\":true}", Codec.encode(Wake(followUp = true)))
        assertEquals("{\"type\":\"event.stop\"}", Codec.encode(StopTalking))
        assertEquals("{\"type\":\"whatsapp.to\",\"id\":\"a1\",\"number\":\"+91 98765 00000\"}",
            Codec.encode(WhatsAppTo("a1", "+91 98765 00000")))
        // Sam's WhatsApp sends it to a contact: the phone is asked only for their number
        val wa = Codec.decode("{\"type\":\"phone.action\",\"action\":\"whatsapp\",\"who\":\"Priya\",\"text\":\"hi\",\"send_id\":\"a1\"}")
        assertEquals("a1", (wa as PhoneAction).sendId)
        val mail = Codec.decode("{\"type\":\"phone.action\",\"action\":\"email\",\"text\":\"hi\",\"subject\":\"Vrindavan hotel\"}")
        assertEquals("Vrindavan hotel", (mail as PhoneAction).subject)
        val ctx = Codec.encode(Context(lat = 12.9, lng = 77.5, speedKmh = 40.0))
        assertTrue(ctx, ctx.contains("\"speed_kmh\":40.0") && ctx.contains("\"is_parked\":false"))
    }

    @Test fun decodesUtteranceStart() {
        val msg = Codec.decode("""{"type":"utterance.start","id":"a1","priority":"answer",
            "expires_at":1030.0,"text":"6 km.","sample_rate":16000}""")
        assertEquals(UtteranceStart("a1", "answer", 1030.0, "6 km.", 16000), msg)
    }

    @Test fun decodesNavigate() {
        val msg = Codec.decode("""{"type":"navigate","destination":{"lat":15.36,"lng":75.12,"label":"Hubli"},
            "waypoints":[{"lat":15.0,"lng":75.5,"label":"HP Pump"}]}""") as Navigate
        assertEquals("Hubli", msg.destination.label)
        assertEquals("HP Pump", msg.waypoints.single().label)
    }

    @Test fun unknownOrBrokenMessagesDecodeToNull() {
        assertNull(Codec.decode("""{"type":"future.thing","x":1}"""))
        assertNull(Codec.decode("not json"))
    }

    @Test fun decodesSosRequest() {
        assertEquals(SosRequest, Codec.decode("""{"type":"sos.request"}"""))
    }

    @Test fun decodesTranscript() {
        assertEquals(Transcript("Mysuru kitna door hai"),
            Codec.decode("""{"type":"debug.transcript","text":"Mysuru kitna door hai"}"""))
    }
}
