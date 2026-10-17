package ai.sam.app

import ai.sam.app.net.Codec
import ai.sam.app.net.NowPlaying
import ai.sam.app.net.PhoneAction
import ai.sam.app.net.PhoneResult
import ai.sam.app.phone.PhoneActions
import org.junit.Assert.assertEquals
import org.junit.Test
import java.time.ZoneId

class PhoneActionsTest {
    @Test fun anEventStartsAtThatLocalTime() {
        val ist = ZoneId.of("Asia/Kolkata")
        assertEquals(1_792_240_200_000L, PhoneActions.startMillis("2026-10-17T18:00", ist))
    }

    @Test fun phoneActionsAndSongsMatchTheServer() {
        val msg = Codec.decode("""{"type":"phone.action","action":"alarm","text":"Mummy ko call","hour":6,"minute":30}""")
        assertEquals(PhoneAction("alarm", "Mummy ko call", hour = 6, minute = 30), msg)
        assertEquals("""{"type":"now_playing","title":"Brown Munde","artist":"AP Dhillon","app":"Spotify","playing":true}""",
            Codec.encode(NowPlaying("Brown Munde", "AP Dhillon", "Spotify")))
    }

    @Test fun callsMusicAndTheirResultsMatchTheServer() {
        assertEquals(PhoneAction("call", who = "Mummy"),
            Codec.decode("""{"type":"phone.action","action":"call","text":"","who":"Mummy"}"""))
        assertEquals(PhoneAction("play", query = "Arijit Singh"),
            Codec.decode("""{"type":"phone.action","action":"play","text":"","query":"Arijit Singh"}"""))
        assertEquals(PhoneAction("open_link", "Nidhivan: 18 Oct to 19 Oct, 2 guests", url = "https://www.booking.com/x"),
            Codec.decode("""{"type":"phone.action","action":"open_link","text":"Nidhivan: 18 Oct to 19 Oct, 2 guests","url":"https://www.booking.com/x"}"""))
        assertEquals("""{"type":"phone.result","action":"call","reason":"several","who":"Rahul","choices":["Rahul Gupta","Rahul Sharma"]}""",
            Codec.encode(PhoneResult("call", "several", "Rahul", listOf("Rahul Gupta", "Rahul Sharma"))))
    }
}
