package ai.sam.app.core

import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.update
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/** A song from the phone's media apps. */
data class Song(val title: String, val artist: String, val app: String, val playing: Boolean)

/** Shared between MainActivity and SamService (same process). */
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
    /** Latest GPS fix while a trip runs, for the SOS message. */
    @Volatile var lastLocation: android.location.Location? = null
    private val clock = SimpleDateFormat("HH:mm:ss", Locale.US)

    fun log(line: String) = _log.update { (it + "${clock.format(Date())}  $line").takeLast(100) }
}
