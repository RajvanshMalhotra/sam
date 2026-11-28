package ai.sam.app.core

import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.update
import ai.sam.app.net.Briefing
import ai.sam.app.net.Places
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.concurrent.atomic.AtomicBoolean

/** A song from the phone's media apps; `pkg` is the app's package, to open it from the music card. */
data class Song(val title: String, val artist: String, val app: String, val playing: Boolean, val pkg: String = "")

/** What Sam is doing, for the screens. */
enum class SamStatus { OFF, WAITING, LISTENING, THINKING, SPEAKING }

/** Shared between the screens (MainActivity, CarActivity, the Android Auto screen) and SamService (same process). */
object SamState {
    private val _log = MutableStateFlow<List<String>>(emptyList())
    val log: StateFlow<List<String>> = _log
    val mode = MutableStateFlow("simple")
    val running = MutableStateFlow(false)
    /** The mic is off for Sam: no "Hey Sam", no follow-up, nothing overheard. Sam can still speak (reminders, SOS). */
    val muted = MutableStateFlow(false)
    val debugText = MutableSharedFlow<String>(extraBufferCapacity = 8)
    val modeRequests = MutableSharedFlow<String>(extraBufferCapacity = 8)
    /** TelephonyManager's EXTRA_STATE ("IDLE" / "RINGING" / "OFFHOOK"), kept by CallReceiver. */
    val callState = MutableStateFlow("IDLE")
    /** What the phone is playing, kept by NowPlayingListener; Sam reads the mood of the drive from it. */
    val nowPlaying = MutableStateFlow<Song?>(null)
    /** The playing song's cover, when its app gives one. */
    val nowPlayingArt = MutableStateFlow<android.graphics.Bitmap?>(null)
    /** Where Sam is taking the driver: the map on Sam's own screen routes to it; null when there's no drive. */
    val drive = MutableStateFlow<ai.sam.app.net.Navigate?>(null)
    val status = MutableStateFlow(SamStatus.OFF)
    /** What the driver said last, and Sam's last line. */
    val heard = MutableStateFlow("")
    val said = MutableStateFlow("")
    /** The server connection: a screen never shows Sam as ready while it's down. */
    val connected = MutableStateFlow(false)
    /** The last thing Sam actually did on the phone ("Calling Mummy"), or why it couldn't. Suggestions aren't here. */
    val lastAction = MutableStateFlow("")
    /** What Sam's last search found, to show and tap. */
    val places = MutableStateFlow<Places?>(null)
    /** "Talk to Sam" on a screen: the next mic frame starts a turn as if "Hey Sam" was heard. */
    val talk = AtomicBoolean(false)
    /** Stop on a screen while Sam speaks: the next mic frame silences him and tells the server. */
    val hush = AtomicBoolean(false)
    /** A place tapped on a screen, for the service to send (the server starts the route). */
    val chosen = MutableSharedFlow<String>(extraBufferCapacity = 4)
    /** Whose voice Sam speaks in (null: his own) and the voices this account added. */
    val voice = MutableStateFlow<String?>(null)
    val voices = MutableStateFlow<List<String>>(emptyList())
    /** A voice picked on a screen ("" for Sam's own), for the service to send. */
    val voiceRequests = MutableSharedFlow<String>(extraBufferCapacity = 4)
    /** The language the screens show text in: "english", "hindi" or "hinglish"; a change goes to the server too. */
    val display = MutableStateFlow("hinglish")
    /** The last "suit up" briefing, shown on the car screen. */
    val briefing = MutableStateFlow<Briefing?>(null)
    /** How loud whoever is talking is, 0..1 (Sam while he speaks, the driver while Sam listens): the screens show it. */
    val level = MutableStateFlow(0f)
    /** Sam's home screen is in front: the edge dock over other apps steps aside. */
    val homeVisible = MutableStateFlow(false)
    /** The car's speed from GPS, km/h; the windscreen's road moves at it. */
    val speedKmh = MutableStateFlow(0f)
    /** Latest GPS fix while a trip runs, for the SOS message. */
    @Volatile var lastLocation: android.location.Location? = null
    private val clock = SimpleDateFormat("HH:mm:ss", Locale.US)

    fun log(line: String) = _log.update { (it + "${clock.format(Date())}  $line").takeLast(100) }
}
