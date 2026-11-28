package ai.sam.app

import ai.sam.app.audio.EndpointDetector
import ai.sam.app.audio.SileroVad
import ai.sam.app.audio.MicLoop
import ai.sam.app.audio.Player
import ai.sam.app.audio.UtteranceGate
import ai.sam.app.core.Command
import ai.sam.app.core.ListenController
import ai.sam.app.core.SamState
import ai.sam.app.core.SamStatus
import ai.sam.app.car.CarText
import ai.sam.app.car.SaidSoFar
import ai.sam.app.media.MusicPlayer
import ai.sam.app.phone.PhoneActions
import ai.sam.app.net.*
import ai.sam.app.safety.CallGuard
import ai.sam.app.safety.CrashDetector
import ai.sam.app.safety.Sos
import android.hardware.Sensor
import android.hardware.SensorEvent
import android.hardware.SensorEventListener
import android.hardware.SensorManager
import ai.sam.app.wake.WakeWord
import android.annotation.SuppressLint
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Intent
import android.content.pm.ServiceInfo
import android.location.Location
import android.location.LocationListener
import android.location.LocationManager
import android.media.AudioManager
import android.media.ToneGenerator
import android.os.IBinder
import android.os.Looper
import androidx.core.app.NotificationCompat
import kotlinx.coroutines.*
import kotlinx.coroutines.flow.drop
import okhttp3.OkHttpClient
import java.util.concurrent.TimeUnit

class SamService : Service(), SamSocket.Listener {
    companion object {
        /** After Stop, lines already sent before the server heard it are dropped for this long. */
        private const val HUSH_GRACE_MS = 1_500L
        const val EXTRA_URL = "url"
        const val EXTRA_TOKEN = "token"
        const val EXTRA_USER = "user"
        const val EXTRA_MODE = "mode"
        const val ACTION_MUTE = "ai.sam.app.MUTE"     // from the notification: mute or unmute
        private const val CHANNEL = "sam"
    }

    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
    private val edgeDock by lazy { ai.sam.app.car.EdgeDock(this) }
    private lateinit var socket: SamSocket
    private lateinit var player: Player
    private lateinit var mic: MicLoop
    private var wake: WakeWord? = null
    private var vad: SileroVad? = null
    private val controller = ListenController(EndpointDetector())
    private val gate = UtteranceGate { System.currentTimeMillis() / 1000.0 }
    private val tone = ToneGenerator(AudioManager.STREAM_MUSIC, 80)
    private var locationManager: LocationManager? = null
    @Volatile private var lastLocation: Location? = null
    private val locationListener = LocationListener {
        lastLocation = it; SamState.lastLocation = it
        SamState.speedKmh.value = if (it.hasSpeed()) it.speed * 3.6f else 0f
        crashes.onSpeed(SamState.speedKmh.value, android.os.SystemClock.elapsedRealtime())
    }
    // crash check (spec §6.5): an impact at speed, then a stop; then Sos.crashCheck asks before anyone is alerted
    private val crashes = CrashDetector()
    private var sensors: SensorManager? = null
    private val accel = object : SensorEventListener {
        override fun onSensorChanged(e: SensorEvent) {
            val (x, y, z) = e.values
            crashes.onAccel(kotlin.math.sqrt(x * x + y * y + z * z), android.os.SystemClock.elapsedRealtime())
        }
        override fun onAccuracyChanged(sensor: Sensor?, accuracy: Int) {}
    }
    @Volatile private var speechFrames = 0    // a voice during the crash check is a sign of life
    private val callGuard = CallGuard()
    @Volatile private var onCall = false
    private lateinit var audioManager: AudioManager
    private var userId = "driver"
    @Volatile private var mode = "simple"

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_MUTE) {
            SamState.muted.value = !SamState.muted.value
            return START_NOT_STICKY
        }
        startForeground(1, notification(),
            ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE or ServiceInfo.FOREGROUND_SERVICE_TYPE_LOCATION)
        val url = intent?.getStringExtra(EXTRA_URL)
        if (SamState.running.value) return START_NOT_STICKY
        if (url.isNullOrBlank()) {
            stopSelf()
            return START_NOT_STICKY
        }
        userId = intent.getStringExtra(EXTRA_USER) ?: userId
        mode = intent.getStringExtra(EXTRA_MODE) ?: mode

        player = Player(this)
        wake = try {
            WakeWord(this)
        } catch (e: Exception) {
            SamState.log("wake word unavailable: ${e.message}")
            null
        }
        vad = SileroVad(assets.open("vad/silero_vad.onnx").use { it.readBytes() })
        socket = SamSocket(OkHttpClient.Builder().pingInterval(15, TimeUnit.SECONDS).build(), this)
        socket.connect(url, intent.getStringExtra(EXTRA_TOKEN) ?: "")
        mic = MicLoop(512, ::onFrame).also { it.start() }
        startLocation()
        sensors = getSystemService(SensorManager::class.java)?.also { sm ->
            sm.getDefaultSensor(Sensor.TYPE_ACCELEROMETER)?.let { sm.registerListener(accel, it, SensorManager.SENSOR_DELAY_GAME) }
        }
        scope.launch { SamState.debugText.collect { socket.send(DebugText(it)) } }
        scope.launch { SamState.modeRequests.collect { socket.send(SetMode(it)) } }
        scope.launch { SamState.nowPlaying.collect { sendSong() } }
        scope.launch {
            SamState.muted.collect { muted ->
                getSystemService(NotificationManager::class.java).notify(1, notification())
                SamState.log(if (muted) "mic muted: Sam isn't listening" else "mic on")
            }
        }
        scope.launch {
            while (isActive) {
                delay(2000)
                sendContext()
                if (crashes.crashed(android.os.SystemClock.elapsedRealtime())) {
                    SamState.log("impact at speed, then a stop: asking if they're OK")
                    Sos.crashCheck(this@SamService)
                }
            }
        }
        audioManager = getSystemService(AudioManager::class.java)
        scope.launch {
            while (isActive) {
                delay(300)
                watchCalls()
            }
        }
        scope.launch { SamState.chosen.collect { socket.send(PlaceChosen(it)) } }
        scope.launch { SamState.voiceRequests.collect { socket.send(VoiceSet(it.ifBlank { null })) } }
        scope.launch { SamState.display.drop(1).collect { socket.send(DisplaySet(it)) } }   // the first goes in trip.start
        // over Maps and other apps: the edge dock, and Sam's face on it while he listens or talks
        scope.launch {
            kotlinx.coroutines.flow.combine(SamState.homeVisible, SamState.running, SamState.status, SamState.voice) { home, on, s, v ->
                Triple(on && !home, s, v)
            }.collect { (show, s, v) -> edgeDock.update(show, s, v) }
        }
        SamState.running.value = true
        SamState.status.value = SamStatus.WAITING
        SamState.log("service started")
        return START_REDELIVER_INTENT
    }

    /** Mic thread. */
    private fun onFrame(frame: ShortArray) {
        if (SamState.hush.getAndSet(false)) {          // Stop tapped: quiet now, no reply awaited, nothing more said
            hushedAt = System.currentTimeMillis()
            gate.cancel(); player.stop(); controller.reset()
            socket.send(StopTalking)
            SamState.status.value = SamStatus.WAITING
            SamState.log("stopped by a tap")
        }
        val talked = SamState.talk.getAndSet(false)   // "Talk to Sam" tapped on a screen: same as "Hey Sam"
        if (talked && SamState.muted.value) SamState.muted.value = false
        if (SamState.muted.value) {                  // nothing heard; a request half-said when muted is closed
            if (controller.reset()) socket.send(AudioEnd)
            return
        }
        val detected = wake?.detected(frame)  // fed every frame; the controller decides what a wake means
        val wakeScore = if (talked) 1f else detected
        val speech = vad?.prob(frame) ?: 0f
        if (Sos.checking) {                       // ~1 s of voice in the car answers "आप ठीक हैं?"
            speechFrames = if (speech > 0.6f) speechFrames + 1 else maxOf(0, speechFrames - 1)
            if (speechFrames >= 30) { speechFrames = 0; Sos.cancel("a voice answered") }
        }
        val wasAwaiting = controller.state == ListenController.State.FOLLOW_UP
        for (cmd in controller.onFrame(frame, speech, wakeScore, player.isBusy)) when (cmd) {
            Command.StopPlayback -> { gate.cancel(); player.stop(); SamState.log("interrupted Sam") }
            Command.Earcon -> tone.startTone(ToneGenerator.TONE_PROP_BEEP, 120)
            is Command.SendWake -> {
                socket.send(Wake(followUp = cmd.followUp))
                SamState.log(if (cmd.followUp) "reply heard" else if (talked) "Talk tapped" else "Hey Sam heard")
                newAnswer = true
                SamState.status.value = SamStatus.LISTENING
            }
            is Command.SendAudio -> socket.sendAudio(cmd.pcm)
            Command.SendAudioEnd -> {
                socket.send(AudioEnd)
                SamState.status.value = SamStatus.THINKING
                thinkingSince = System.currentTimeMillis()
            }
        }
        showStatus()
        // waiting for the reply to Sam's question shows as listening; no reply in time, back to "Hey Sam"
        val awaiting = controller.state == ListenController.State.FOLLOW_UP
        if (awaiting && SamState.status.value == SamStatus.WAITING) SamState.status.value = SamStatus.LISTENING
        if (wasAwaiting && controller.state == ListenController.State.IDLE &&
            SamState.status.value == SamStatus.LISTENING) SamState.status.value = SamStatus.WAITING
        when (SamState.status.value) {           // the driver's voice while Sam listens; quiet otherwise unless he speaks
            SamStatus.LISTENING -> SamState.level.value = ai.sam.app.car.scene.Loudness.of(frame)
            SamStatus.SPEAKING -> if (!player.isBusy) SamState.level.value = 0f
            else -> if (SamState.level.value != 0f) SamState.level.value = 0f
        }
    }

    @Volatile private var thinkingSince = 0L
    private val answer = mutableListOf<Pair<String, String>>()   // (utterance id, text) of the answer on screen
    @Volatile private var newAnswer = true       // the next line Sam says starts a new answer on the screens
    @Volatile private var lastSpokeAt = 0L
    @Volatile private var playing: String? = null   // the utterance Sam is saying (not one dropped as stale)
    @Volatile private var hushedAt = 0L             // when Stop was last tapped

    /** Speaking ends when the player goes quiet; a turn Sam doesn't answer stops showing "thinking" after 20 s. */
    private fun showStatus() {
        val now = SamState.status.value
        if (now == SamStatus.SPEAKING && !player.isBusy ||
            now == SamStatus.THINKING && System.currentTimeMillis() - thinkingSince > 20_000) {
            SamState.status.value = SamStatus.WAITING
        }
    }

    /**
     * A call is on when the phone says so (CallReceiver, needs READ_PHONE_STATE) or the audio system is in
     * a call mode, which needs no permission and also catches WhatsApp-style internet calls.
     */
    private fun watchCalls() {
        val mode = audioManager.mode
        val active = SamState.callState.value != "IDLE" || mode == AudioManager.MODE_RINGTONE ||
            mode == AudioManager.MODE_IN_CALL || mode == AudioManager.MODE_IN_COMMUNICATION ||
            mode == AudioManager.MODE_CALL_SCREENING
        when (callGuard.update(active, System.currentTimeMillis())) {
            CallGuard.Change.PAUSE -> {
                onCall = true
                mic.stop()                                   // the call needs the mic
                if (controller.reset()) socket.send(AudioEnd) // close a half-heard turn instead of leaving it open
                gate.cancel()
                player.stop()                                // and Sam must not talk over it
                SamState.log("on a call: Sam paused")
            }
            CallGuard.Change.RESUME -> {
                mic = MicLoop(512, ::onFrame).also { it.start() }
                onCall = false
                SamState.log("call over: Sam listening again")
            }
            null -> {}
        }
    }

    private fun sendSong() {
        val song = SamState.nowPlaying.value ?: return
        socket.send(NowPlaying(song.title, song.artist, song.app, song.playing))
    }

    override fun onOpen() {
        socket.send(TripStart(userId = userId, mode = mode, display = SamState.display.value))
        sendSong()
        SamState.connected.value = true
        SamState.log("connected")
    }

    override fun onMessage(msg: ServerMsg) {
        when (msg) {
            is UtteranceStart -> if (onCall) {
                gate.cancel()
                SamState.log("held back (on a call): ${msg.text}")
            } else if (System.currentTimeMillis() - hushedAt < HUSH_GRACE_MS) {
                gate.cancel()                                  // already on its way when Stop was tapped
                SamState.log("dropped after stop: ${msg.text}")
            } else if (gate.onStart(msg)) {
                controller.saysMore()
                playing = msg.id
                player.begin(msg.sampleRate)
                SamState.log("Sam: ${msg.text}")
                // the answer on screen, line by line; a line's text may be replaced by its reading-language copy
                val fresh = newAnswer || System.currentTimeMillis() - lastSpokeAt > 5000 || answer.isEmpty() ||
                    answer.all { SaidSoFar.isFiller(it.second) }
                if (fresh) answer.clear()
                answer += msg.id to msg.text
                SamState.said.value = answer.joinToString(" ") { it.second }
                newAnswer = false
                lastSpokeAt = System.currentTimeMillis()
                SamState.status.value = SamStatus.SPEAKING
            } else {
                SamState.log("dropped stale: ${msg.text}")
            }
            is UtteranceEnd -> gate.onEnd(msg.id)
            is ListenOpen -> if (msg.id == playing) controller.askedBack()   // a question: the reply needs no "Hey Sam"
            is UtteranceText -> {
                val i = answer.indexOfFirst { it.first == msg.id }
                if (i >= 0) { answer[i] = msg.id to msg.text; SamState.said.value = answer.joinToString(" ") { it.second } }
            }
            is Navigate -> {
                // the route goes on the map on Sam's own screen, brought to the front, as Android Auto keeps the
                // drive on one screen; Google Maps is a tap away there for its voice guidance
                // a new destination brings Sam's screen up; the same one again (the server resuming the trip after a
                // reconnect) just goes on the map, never over whatever app they're in
                val fresh = SamState.drive.value?.destination != msg.destination
                SamState.drive.value = msg
                if (fresh && !SamState.homeVisible.value) startActivity(Intent(this, ai.sam.app.car.CarActivity::class.java)
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_REORDER_TO_FRONT))
                SamState.lastAction.value = CarText.routeLine(msg, SamState.display.value)
            }
            is PhoneAction -> {
                val failed = PhoneActions.run(this, msg) { socket.send(it) }   // "do Rahul hain: kaunsa?"
                failed?.let { socket.send(it) }
                SamState.lastAction.value = CarText.actionLine(msg, failed, MusicPlayer.lastApp.takeIf { msg.action == "play" })
            }
            SosRequest -> Sos.trigger(this, "voice")
            is ModeChanged -> { mode = msg.mode; SamState.mode.value = msg.mode }
            is ErrorMsg -> SamState.log("server error: ${msg.message}")
            is Transcript -> { SamState.log("You: ${msg.text}"); SamState.heard.value = msg.text }
            is Places -> { SamState.places.value = msg; SamState.briefing.value = null }   // the newest one is shown
            is Briefing -> { SamState.briefing.value = msg; SamState.places.value = null }
            is VoiceChanged -> { SamState.voice.value = msg.name; SamState.voices.value = msg.voices }
            is Latency -> SamState.log("latency ms ${msg.stages}")
        }
    }

    override fun onAudio(pcm: ByteArray) {
        if (gate.shouldPlayAudio()) player.write(pcm)
    }

    override fun onClosed() {
        SamState.connected.value = false
        SamState.log("disconnected — retrying")
    }

    @SuppressLint("MissingPermission") // location permission is granted before the service starts
    private fun startLocation() {
        val lm = getSystemService(LocationManager::class.java)
        locationManager = lm
        try {
            lm.requestLocationUpdates(LocationManager.GPS_PROVIDER, 2000L, 0f, locationListener, Looper.getMainLooper())
        } catch (e: Exception) {
            SamState.log("GPS unavailable: ${e.message}")
        }
    }

    private fun sendContext() {
        val loc = lastLocation ?: return
        val speedKmh = if (loc.hasSpeed()) loc.speed * 3.6 else 0.0
        socket.send(Context(lat = loc.latitude, lng = loc.longitude, speedKmh = speedKmh,
            heading = if (loc.hasBearing()) loc.bearing.toDouble() else 0.0, isParked = speedKmh < 2.0))
    }

    private fun notification(): Notification {
        val nm = getSystemService(NotificationManager::class.java)
        nm.createNotificationChannel(NotificationChannel(CHANNEL, "Sam", NotificationManager.IMPORTANCE_LOW))
        val muted = SamState.muted.value
        val toggle = PendingIntent.getService(this, 1, Intent(this, SamService::class.java).setAction(ACTION_MUTE),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        return NotificationCompat.Builder(this, CHANNEL)
            .setSmallIcon(if (muted) android.R.drawable.ic_lock_silent_mode else android.R.drawable.ic_btn_speak_now)
            .setContentTitle(if (muted) "Sam is muted" else "Sam is riding with you")
            .setContentText(if (muted) "Not listening. Tap Unmute to talk again." else "Say \"Hey Sam\"")
            .addAction(0, if (muted) "Unmute" else "Mute", toggle)
            .setOngoing(true)
            .build()
    }

    override fun onDestroy() {
        edgeDock.remove()
        if (SamState.running.value) {
            socket.send(TripEnd)
            socket.close()
            mic.stop()
            wake?.close()
            vad?.close()
            player.release()
            locationManager?.removeUpdates(locationListener)
            sensors?.unregisterListener(accel)
        }
        scope.cancel()
        tone.release()
        SamState.running.value = false
        SamState.status.value = SamStatus.OFF
        SamState.connected.value = false
        SamState.log("service stopped")
        super.onDestroy()
    }
}
