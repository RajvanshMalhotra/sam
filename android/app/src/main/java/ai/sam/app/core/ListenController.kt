package ai.sam.app.core

import ai.sam.app.audio.EndpointDetector

sealed interface Command {
    data object StopPlayback : Command
    data object Earcon : Command
    data object SendWake : Command
    class SendAudio(val pcm: ByteArray) : Command
    data object SendAudioEnd : Command
}

/**
 * Mic-thread state machine: idle (wake word only) → streaming (until end of speech) → idle.
 * Right after Sam finishes talking there is a short follow-up window in which simply speaking
 * starts the next turn, so "cancel that" or a follow-up needs no "Hey Sam".
 */
class ListenController(private val endpoint: EndpointDetector) {
    enum class State { IDLE, FOLLOW_UP, STREAMING }

    var state = State.IDLE
        private set
    private var noiseFloor = 0.0
    private var wasBusy = false
    private var followUpMs = 0
    private val preRoll = ArrayDeque<ShortArray>()

    /** [wakeScore] is the detector's score when "Hey Sam" fired on this frame, else null. */
    fun onFrame(frame: ShortArray, wakeScore: Float?, playerBusy: Boolean): List<Command> {
        val samJustStopped = wasBusy && !playerBusy
        wasBusy = playerBusy
        return when (state) {
            State.IDLE, State.FOLLOW_UP -> {
                trackNoiseFloor(EndpointDetector.rms(frame))
                when {
                    wakeScore != null && !playerBusy -> listen(listOf(Command.Earcon, Command.SendWake))
                    // a clear "Hey Sam" interrupts Sam; a borderline one is likely his own voice
                    wakeScore != null && wakeScore >= BARGE_IN_SCORE ->
                        listen(listOf(Command.StopPlayback, Command.Earcon, Command.SendWake))
                    playerBusy -> { state = State.IDLE; emptyList() }
                    samJustStopped -> { state = State.FOLLOW_UP; followUpMs = 0; preRoll.clear(); emptyList() }
                    state == State.FOLLOW_UP -> followUp(frame)
                    else -> emptyList()
                }
            }
            State.STREAMING -> {
                val commands = mutableListOf<Command>(Command.SendAudio(toBytes(frame)))
                if (endpoint.feed(frame) != EndpointDetector.Result.CONTINUE) {
                    commands += Command.SendAudioEnd
                    state = State.IDLE
                }
                commands
            }
        }
    }

    /** Nothing is sent (or paid for) until ~100 ms of speech; then those frames lead the stream. */
    private fun followUp(frame: ShortArray): List<Command> {
        followUpMs += FRAME_MS
        if (EndpointDetector.rms(frame) > endpoint.thresholdFor(noiseFloor)) preRoll.addLast(frame) else preRoll.clear()
        if (preRoll.size >= SPEECH_FRAMES) {
            val commands = listen(listOf(Command.SendWake))
            for (f in preRoll) {
                endpoint.feed(f)
                commands += Command.SendAudio(toBytes(f))
            }
            preRoll.clear()
            return commands
        }
        if (followUpMs >= FOLLOW_UP_MS) state = State.IDLE
        return emptyList()
    }

    private fun listen(commands: List<Command>): MutableList<Command> {
        state = State.STREAMING
        endpoint.reset(noiseFloor)
        return commands.toMutableList()
    }

    /** Falls fast and rises slowly, so speech (including "Hey Sam" itself) doesn't count as cabin noise. */
    private fun trackNoiseFloor(level: Double) {
        noiseFloor = when {
            noiseFloor == 0.0 -> level
            level < noiseFloor -> 0.7 * noiseFloor + 0.3 * level
            else -> 0.995 * noiseFloor + 0.005 * level
        }
    }

    companion object {
        /** Wake score needed to interrupt Sam while he is speaking (normal wake: WakeWord.THRESHOLD). */
        const val BARGE_IN_SCORE = 0.8f
        const val FOLLOW_UP_MS = 5000
        private const val FRAME_MS = 32
        private const val SPEECH_FRAMES = 3

        fun toBytes(frame: ShortArray): ByteArray {
            val out = ByteArray(frame.size * 2)
            for (i in frame.indices) {
                val v = frame[i].toInt()
                out[2 * i] = (v and 0xFF).toByte()
                out[2 * i + 1] = ((v shr 8) and 0xFF).toByte()
            }
            return out
        }
    }
}
