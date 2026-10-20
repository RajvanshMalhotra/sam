package ai.sam.app

import ai.sam.app.car.CarText
import ai.sam.app.core.SamStatus
import ai.sam.app.net.Codec
import ai.sam.app.net.PlaceCard
import ai.sam.app.net.PlaceChosen
import ai.sam.app.net.Places
import org.junit.Assert.assertEquals
import org.junit.Test

class CarTextTest {
    @Test fun statusSaysWhatSamIsDoing() {
        assertEquals("Say “Hey Sam”", CarText.status(SamStatus.WAITING, muted = false))
        assertEquals("Listening…", CarText.status(SamStatus.LISTENING, muted = false))
        assertEquals("Muted: Sam isn't listening", CarText.status(SamStatus.SPEAKING, muted = true))
        assertEquals("Reconnecting…", CarText.status(SamStatus.WAITING, muted = false, connected = false))
        assertEquals("Sam is off", CarText.status(SamStatus.OFF, muted = true))
    }

    @Test fun aPlaceLineHasWhatHelpsChoose() {
        val p = PlaceCard("p1", "Big Chill", 28.6, 77.2, rating = 4.46, area = "Khan Market, New Delhi, India", openNow = true)
        assertEquals("★ 4.5 · Open now · Khan Market, New Delhi", CarText.placeLine(p))
        assertEquals("", CarText.placeLine(p.copy(rating = null, area = null, openNow = null)))
        assertEquals("★ 4.5 · 1.2 km · Open now · Khan Market, New Delhi", CarText.placeLine(p.copy(km = 1.24)))
        assertEquals("350 m", CarText.placeLine(PlaceCard("p2", "Chai", 0.0, 0.0, km = 0.37)))
        assertEquals("Shilpgram, Udaipur", CarText.placeLine(PlaceCard("p3", "Shilpgram", 0.0, 0.0, area = "JM66+9JP, Shilpgram, Udaipur")))
        assertEquals("Cafe · 3 found", CarText.placesTitle("cafe", 3))
    }

    @Test fun placesFromTheServerAndATapBackAreUnderstood() {
        val msg = Codec.decode("""{"type":"places","title":"cafe","places":[{"place_id":"p1","name":"Big Chill",
            "lat":28.6,"lng":77.2,"rating":4.4,"area":"Khan Market","open_now":true}]}""") as Places
        assertEquals("Big Chill", msg.places.single().name)
        assertEquals("""{"type":"place.chosen","place_id":"p1"}""", Codec.encode(PlaceChosen("p1")))
    }

    @Test fun theMainButtonSaysWhatTappingDoes() {
        assertEquals("Start Sam", CarText.talkLabel(SamStatus.OFF, muted = false, running = false))
        assertEquals("Interrupt", CarText.talkLabel(SamStatus.SPEAKING, muted = false, running = true))
        assertEquals("Unmute and talk", CarText.talkLabel(SamStatus.WAITING, muted = true, running = true))
        assertEquals("Talk to Sam", CarText.talkLabel(SamStatus.WAITING, muted = false, running = true))
    }

    @Test fun whatSamDidIsSaidAsDoneAndFailuresSayWhy() {
        val nav = ai.sam.app.net.Navigate(ai.sam.app.net.NavPoint(1.0, 2.0, "Big Chill"), emptyList())
        assertEquals("Route to Big Chill opened in Maps", CarText.routeLine(nav))
        assertEquals("Calling Mummy", CarText.actionLine(ai.sam.app.net.PhoneAction("call", who = "Mummy"), null))
        assertEquals("Couldn't call Rahul: more than one match", CarText.actionLine(
            ai.sam.app.net.PhoneAction("call", who = "Rahul"), ai.sam.app.net.PhoneResult("call", "several")))
        assertEquals("WhatsApp message ready for Rahul: tap the notification to send",
            CarText.actionLine(ai.sam.app.net.PhoneAction("whatsapp", "plan", who = "Rahul"), null))
        assertEquals("Alarm set for 06:05", CarText.actionLine(ai.sam.app.net.PhoneAction("alarm", hour = 6, minute = 5), null))
    }

    @Test fun theWholeAnswerStaysOnScreenButNotTheFiller() {
        var shown = ai.sam.app.car.SaidSoFar.next("old answer", "हम्म…", newAnswer = true, sinceLastMs = 100)
        assertEquals("हम्म…", shown)
        shown = ai.sam.app.car.SaidSoFar.next(shown, "Diggin 4.4 hai.", newAnswer = false, sinceLastMs = 800)
        shown = ai.sam.app.car.SaidSoFar.next(shown, "Tree House Cafe bhi.", newAnswer = false, sinceLastMs = 900)
        assertEquals("Diggin 4.4 hai. Tree House Cafe bhi.", shown)
        assertEquals("Reminder", ai.sam.app.car.SaidSoFar.next(shown, "Reminder", newAnswer = false, sinceLastMs = 60_000))
    }
}
