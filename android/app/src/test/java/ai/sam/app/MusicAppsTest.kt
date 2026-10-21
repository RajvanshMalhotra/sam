package ai.sam.app

import ai.sam.app.media.MusicApps
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class MusicAppsTest {
    private val spotify = "com.spotify.music"
    private val ytMusic = "com.google.android.apps.youtube.music"
    private val both = setOf(spotify, ytMusic)

    @Test fun theAppTheyListenToMostPlaysIt() {
        assertEquals(ytMusic, MusicApps.choose(null, both, mapOf(spotify to 120_000L, ytMusic to 3_600_000L), emptyList()))
        // one song Sam started elsewhere doesn't make it their app
        assertEquals(spotify, MusicApps.choose(null, both, mapOf(ytMusic to 30_000L), emptyList()))
        // an app since uninstalled doesn't count
        assertEquals(spotify, MusicApps.choose(null, setOf(spotify), mapOf(ytMusic to 9_000_000L), emptyList()))
    }

    @Test fun anAppTheyNameWinsElseTheLastOneUsed() {
        assertEquals(ytMusic, MusicApps.choose("YouTube Music", both, mapOf(spotify to 9_000_000L), emptyList()))
        assertEquals(ytMusic, MusicApps.choose(null, both, emptyMap(), listOf(ytMusic)))
        assertEquals("x.player", MusicApps.choose(null, setOf("x.player"), emptyMap(), emptyList()))
        assertNull(MusicApps.choose(null, emptySet(), emptyMap(), emptyList()))
    }

    @Test fun gaanaAloneIsASongNotTheApp() {
        assertNull(MusicApps.named("gaana"))
        assertEquals("Gaana", MusicApps.named("Gaana app")?.name)
        assertEquals("JioSaavn", MusicApps.named("saavn")?.name)
        assertEquals("Spotify", MusicApps.named("spotify")?.name)
    }

    @Test fun listeningTimeIsKeptAsText() {
        val listened = mapOf(spotify to 3_600_000L, ytMusic to 60_000L)
        assertEquals(listened, MusicApps.parse(MusicApps.join(listened)))
        assertEquals(emptyMap<String, Long>(), MusicApps.parse(null))
        assertEquals(mapOf(spotify to 5L), MusicApps.parse("$spotify=5,broken,x=y"))
    }
}
