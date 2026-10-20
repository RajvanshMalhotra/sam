package ai.sam.app

import ai.sam.app.car.CarText
import ai.sam.app.net.Briefing
import ai.sam.app.net.Codec
import ai.sam.app.net.PlaceCard
import ai.sam.app.net.VoiceChanged
import ai.sam.app.net.VoiceSet
import ai.sam.app.voice.AddResult
import ai.sam.app.voice.VoiceApi
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class VoiceTest {
    @Test fun theVoiceSwitchGoesThroughEveryVoiceAndBack() {
        assertEquals("Papa", CarText.nextVoice(null, listOf("Papa", "Mummy")))
        assertEquals("Mummy", CarText.nextVoice("Papa", listOf("Papa", "Mummy")))
        assertEquals("", CarText.nextVoice("Mummy", listOf("Papa", "Mummy")))
        assertEquals("", CarText.nextVoice("Deleted", emptyList()))
        assertEquals("Voice: Papa", CarText.voiceLabel("Papa"))
        assertEquals("Voice: Sam's own", CarText.voiceLabel(null))
    }

    @Test fun theStatusSaysWhoseVoiceSamSpeaksIn() {
        assertEquals("Speaking as Papa", CarText.status(ai.sam.app.core.SamStatus.SPEAKING, false, true, "Papa"))
        assertEquals("Speaking", CarText.status(ai.sam.app.core.SamStatus.SPEAKING, false))
        assertEquals("Listening…", CarText.status(ai.sam.app.core.SamStatus.LISTENING, false, true, "Papa"))
    }

    @Test fun aStoneShowsTheDistanceBigAndTheFactsBelow() {
        assertEquals("48" to "km", CarText.stoneDistance(48.6))
        assertEquals("3.4" to "km", CarText.stoneDistance(3.4))
        assertEquals("350" to "m", CarText.stoneDistance(0.37))
        assertEquals("50" to "m", CarText.stoneDistance(0.01))
        assertNull(CarText.stoneDistance(null))
        assertEquals(listOf("★ 4.4", "Open now"), CarText.stoneFacts(PlaceCard("p", "Kamat", 0.0, 0.0, rating = 4.4, openNow = true)))
    }

    @Test fun aBriefingSaysWhereAndHowLong() {
        assertEquals("Mysuru · 145 km · 3 h 10 min", CarText.briefingRoute(Briefing("Mysuru", 145, 190)))
        assertEquals("Agra · 2 h", CarText.briefingRoute(Briefing("Agra", null, 120)))
        assertNull(CarText.briefingRoute(Briefing()))
        assertEquals("45 min", CarText.duration(45))
    }

    @Test fun voiceAndBriefingMessagesMatchTheServer() {
        assertEquals("""{"type":"voice.set","name":"Papa"}""", Codec.encode(VoiceSet("Papa")))
        assertEquals("""{"type":"voice.set","name":null}""", Codec.encode(VoiceSet(null)))
        assertEquals(VoiceChanged("Papa", listOf("Papa")), Codec.decode("""{"type":"voice.changed","name":"Papa","voices":["Papa"]}"""))
        val b = Codec.decode("""{"type":"briefing","destination":"Mysuru","km":145,"eta_minutes":190,"weather":"24°C · Rain",
            "stop":{"place_id":"p1","name":"Kamat","lat":12.5,"lng":76.9,"km":33.4}}""") as Briefing
        assertEquals(190, b.etaMinutes)
        assertEquals(PlaceCard("p1", "Kamat", 12.5, 76.9, km = 33.4), b.stop)
    }

    @Test fun theVoicesAddressIsTheSameServerOverHttp() {
        assertEquals("https://x.trycloudflare.com", VoiceApi.httpBase("wss://x.trycloudflare.com/ws"))
        assertEquals("http://10.0.2.2:8080", VoiceApi.httpBase("ws://10.0.2.2:8080/ws"))
        assertNull(VoiceApi.httpBase("not a url"))
    }

    @Test fun pcmIsLittleEndian() {
        assertEquals(listOf<Byte>(1, 0, -1, -1), VoiceApi.pcmBytes(shortArrayOf(1, -1)).toList())
    }

    @Test fun addingAVoiceSaysWhatHappened() {
        MockWebServer().use { server ->
            server.enqueue(MockResponse().setResponseCode(201).setBody("""{"name":"Papa","heard":"..."}"""))
            server.enqueue(MockResponse().setResponseCode(422).setBody("""{"detail":{"reason":"consent_not_heard","heard":"aaj late uthe"}}"""))
            server.enqueue(MockResponse().setResponseCode(401))
            val api = VoiceApi(server.url("/ws").toString().replace("http", "ws"), "tok", "u1")
            assertEquals(AddResult.Added("Papa"), api.add("Papa", "papa", false, ShortArray(10)))
            assertEquals(AddResult.NotTheLine("aaj late uthe"), api.add("Papa", "papa", false, ShortArray(10)))
            assertTrue(api.add("Papa", "papa", false, ShortArray(10)) is AddResult.Failed)
            val sent = server.takeRequest()
            assertEquals("/voices", sent.path)
            assertEquals("Bearer tok", sent.getHeader("Authorization"))
            assertTrue(sent.body.readUtf8().contains("\"relation\":\"papa\""))
        }
    }
}
