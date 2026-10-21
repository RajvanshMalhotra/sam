package ai.sam.app

import ai.sam.app.car.CarText
import ai.sam.app.car.RailApps
import ai.sam.app.car.scene.Loudness
import ai.sam.app.car.scene.Sky
import ai.sam.app.car.scene.SunClock
import ai.sam.app.core.SamStatus
import ai.sam.app.net.PlaceCard
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.ZonedDateTime

class DesktopTest {
    private fun ist(iso: String) = ZonedDateTime.parse("$iso+05:30[Asia/Kolkata]").toInstant().toEpochMilli()

    @Test fun theLightFollowsTheRealSunInBengaluru() {
        val noon = SunClock.at(12.97, 77.59, ist("2026-06-21T12:20:00"))
        assertTrue("high at midday: ${noon.elevation}", noon.elevation > 75)
        val midnight = SunClock.at(12.97, 77.59, ist("2026-06-21T00:20:00"))
        assertTrue("below at midnight: ${midnight.elevation}", midnight.elevation < -50)
        val morning = SunClock.at(12.97, 77.59, ist("2026-10-21T07:30:00"))
        assertTrue(morning.morning && morning.elevation in 5.0..30.0)
        assertEquals("golden", Sky.name(SunClock.Sun(8.0, false)))
        assertEquals("dusk", Sky.name(SunClock.Sun(-2.0, false)))
        assertEquals("dawn", Sky.name(SunClock.Sun(-2.0, true)))
        assertEquals("night", Sky.name(midnight))
    }

    @Test fun theSkyBlendsBetweenItsKeysAndHoldsBeyondThem() {
        assertEquals(Sky.at(-40.0), Sky.at(-12.0))
        assertEquals(Sky.at(80.0), Sky.at(35.0))
        assertEquals(1f, Sky.at(-20.0).stars)
        assertEquals(0f, Sky.at(20.0).stars)
        assertTrue(Sky.at(-8.0).stars in 0.35f..1f)
        assertEquals(0xFF7F7F7F.toInt(), Sky.mix(0xFF000000.toInt(), 0xFFFFFFFF.toInt(), 0.5f))
    }

    @Test fun loudnessIsZeroForSilenceAndHighForShouting() {
        assertEquals(0f, Loudness.of(ShortArray(512)))
        assertTrue(Loudness.of(ShortArray(512) { if (it % 2 == 0) 20000 else -20000 }) > 0.8f)
        val speech = Loudness.of(ShortArray(512) { if (it % 2 == 0) 1500 else -1500 })
        assertTrue("speech sits mid-scale: $speech", speech in 0.3f..0.75f)
        assertEquals(Loudness.of(shortArrayOf(1500, -1500)), Loudness.ofBytes(byteArrayOf(0xDC.toByte(), 0x05, 0x24, 0xFA.toByte())))
    }

    @Test fun theAppBarKeepsTheDriversOrderAndHasSensibleDefaults() {
        assertNull(RailApps.parse(null))
        assertEquals(listOf("a", "b"), RailApps.parse(" a, b ,a,,"))
        assertEquals("a,b", RailApps.join(listOf("a", "b", "a")))
        assertEquals(listOf("com.google.android.apps.maps", RailApps.DIALER, "com.spotify.music"),
            RailApps.defaults({ true }, { "x.music" }))
        assertEquals(listOf(RailApps.DIALER, "x.music"), RailApps.defaults({ false }, { "x.music" }))
    }

    @Test fun theTopBarAndNotificationSayWhatSamIsDoing() {
        assertEquals("Papa", CarText.topBarState(SamStatus.SPEAKING, false, true, true, "Papa"))
        assertEquals("Sam is ready", CarText.topBarState(SamStatus.WAITING, false, true, true, null))
        assertEquals("Muted", CarText.topBarState(SamStatus.LISTENING, true, true, true, null))
        assertEquals("Sam is off", CarText.topBarState(SamStatus.OFF, false, false, false, null))
        assertEquals("Papa", CarText.bannerTitle(SamStatus.SPEAKING, "Papa"))
        assertEquals("Listening…", CarText.bannerTitle(SamStatus.LISTENING, "Papa"))
        assertEquals("350 m", CarText.distance(0.37)); assertEquals("3.4 km", CarText.distance(3.4)); assertEquals("11 km", CarText.distance(10.7)); assertEquals("12 km", CarText.distance(12.4))
    }

    @Test fun theDesktopSpeaksTheDriversReadingLanguage() {
        assertEquals("Sam ready hai", CarText.topBarState(SamStatus.WAITING, false, true, true, null, "hinglish"))
        assertEquals("सुन रहे हैं…", CarText.topBarState(SamStatus.LISTENING, false, true, true, null, "hindi"))
        assertEquals("Papa", CarText.topBarState(SamStatus.SPEAKING, false, true, true, "Papa", "hindi"))
        assertEquals("Lagbhag 2 h baaki", ai.sam.app.car.Words.t("toGo", "hinglish").format("2 h"))
        assertEquals("Stop here", ai.sam.app.car.Words.t("stopHere", "english"))
        assertEquals("unknown", ai.sam.app.car.Words.t("unknown", "hindi"))
    }

    @Test fun aChosenPictureIsShrunkOnlyAsFarAsTheScreenNeeds() {
        assertEquals(1, ai.sam.app.car.Wallpaper.sampleSize(1080, 2400, 2400))
        assertEquals(2, ai.sam.app.car.Wallpaper.sampleSize(4000, 6000, 2400))
        assertEquals(4, ai.sam.app.car.Wallpaper.sampleSize(12000, 9000, 2400))
        assertEquals(1, ai.sam.app.car.Wallpaper.sampleSize(800, 600, 2400))
    }

    @Test fun theSpeakerTagSaysWhoIsTalking() {
        assertEquals("Papa", CarText.speakerTag(SamStatus.SPEAKING, false, true, true, "Papa"))
        assertEquals("Listening…", CarText.speakerTag(SamStatus.LISTENING, false, true, true, null))
        assertEquals("Reconnecting…", CarText.speakerTag(SamStatus.WAITING, false, true, false, null))
        assertEquals("", CarText.speakerTag(SamStatus.OFF, false, false, false, null))
        assertEquals("Tap Sam to interrupt", CarText.podHint(SamStatus.SPEAKING, false, true))
        assertEquals("10.7 km   ★ 4.5   Open now", CarText.placeFacts(PlaceCard("p", "Dhaba", 0.0, 0.0, rating = 4.5, openNow = true, km = 10.7)))
        assertEquals("12 km", CarText.placeFacts(PlaceCard("p", "Dhaba", 0.0, 0.0, km = 12.0)))
    }
}
