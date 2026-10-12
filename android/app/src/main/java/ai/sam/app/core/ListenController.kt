package ai.sam.app.core

import ai.sam.app.audio.EndpointDetector

sealed interface Command {
    data object StopPlayback : Command
    data object Earcon : Command
    data object SendWake : Command
    class SendAudio(val pcm: ByteArray) : Command
    data object SendAudioEnd : Command
}

/** Mic-thread state machine: idle (wake word only) → streaming (until end of speech) → idle. */
class ListenController(private val endpoint: EndpointDetector) {
    enum class State { IDLE, STREAMING }

    var state = State.IDLE
        private set
    private var noiseFloor = 0.0

    /** [wakeScore] is the detector's score when "Hey Sam" fired on this frame, else null. */
    fun onFrame(frame: ShortArray, wakeScore: Float?, playerBusy: Boolean): List<Command> = when (state) {
        State.IDLE -> {
            trackNoiseFloor(EndpointDetector.rms(frame))
            when {
                wakeScore == null -> emptyList()
                !playerBusy -> listen(listOf(Command.Earcon, Command.SendWake))
                // a clear "Hey Sam" interrupts Sam; a borderline one is likely his own voice
                wakeScore >= BARGE_IN_SCORE -> listen(listOf(Command.StopPlayback, Command.Earcon, Command.SendWake))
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

    private fun listen(commands: List<Command>): List<Command> {
        state = State.STREAMING
        endpoint.reset(noiseFloor)
        return commands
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
