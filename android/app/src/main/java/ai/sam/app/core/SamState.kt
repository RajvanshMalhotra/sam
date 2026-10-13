package ai.sam.app.core

import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.update
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/** Shared between MainActivity and SamService (same process). */
object SamState {
    private val _log = MutableStateFlow<List<String>>(emptyList())
    val log: StateFlow<List<String>> = _log
    val mode = MutableStateFlow("simple")
    val running = MutableStateFlow(false)
    val debugText = MutableSharedFlow<String>(extraBufferCapacity = 8)
    val modeRequests = MutableSharedFlow<String>(extraBufferCapacity = 8)
    /** TelephonyManager's EXTRA_STATE ("IDLE" / "RINGING" / "OFFHOOK"), kept by CallReceiver. */
    val callState = MutableStateFlow("IDLE")
    /** Latest GPS fix while a trip runs, for the SOS message. */
    @Volatile var lastLocation: android.location.Location? = null
    private val clock = SimpleDateFormat("HH:mm:ss", Locale.US)

    fun log(line: String) = _log.update { (it + "${clock.format(Date())}  $line").takeLast(100) }
}
