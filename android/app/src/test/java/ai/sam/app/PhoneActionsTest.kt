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
        assertEquals(PhoneAction("play", query = "Kesariya", app = "YouTube Music"),
            Codec.decode("""{"type":"phone.action","action":"play","text":"","query":"Kesariya","app":"YouTube Music"}"""))
        assertEquals(PhoneAction("open_link", "Nidhivan: 18 Oct to 19 Oct, 2 guests", url = "https://www.booking.com/x"),
            Codec.decode("""{"type":"phone.action","action":"open_link","text":"Nidhivan: 18 Oct to 19 Oct, 2 guests","url":"https://www.booking.com/x"}"""))
        assertEquals("""{"type":"phone.result","action":"call","reason":"several","who":"Rahul","choices":["Rahul Gupta","Rahul Sharma"],"app":""}""",
            Codec.encode(PhoneResult("call", "several", "Rahul", listOf("Rahul Gupta", "Rahul Sharma"))))
    }

    @Test fun theShoppingListOpensEachThingInTheShopsSearch() {
        assertEquals(PhoneAction("shopping", items = listOf("doodh", "6 ande")),
            Codec.decode("""{"type":"phone.action","action":"shopping","text":"","items":["doodh","6 ande"]}"""))
        assertEquals("https://blinkit.com/s/?q=6%20ande", ai.sam.app.phone.ShoppingList.blinkit("6 ande"))
        assertEquals("https://www.zeptonow.com/search?query=Maggi%20%26%20bread", ai.sam.app.phone.ShoppingList.zepto(" Maggi & bread"))
    }

    @Test fun aWhatsAppMessageOpensWrittenForTheRightNumber() {
        assertEquals("https://wa.me/919876543210?text=Udaipur%20plan%0ADin%201%3A%20City%20Palace",
            PhoneActions.waLink("098765 43210", "Udaipur plan\nDin 1: City Palace"))
        assertEquals("https://wa.me/919876543210?text=hi", PhoneActions.waLink("+91 98765-43210", "hi"))
        assertEquals("https://wa.me/?text=hi", PhoneActions.waLink(null, "hi"))   // to themselves: WhatsApp's picker
        assertEquals(PhoneAction("whatsapp", "plan", who = "Rahul"),
            Codec.decode("""{"type":"phone.action","action":"whatsapp","text":"plan","who":"Rahul"}"""))
    }
}
