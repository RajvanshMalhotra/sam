package ai.sam.app.core

import ai.sam.app.audio.EndpointDetector

sealed interface Command {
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

    fun onFrame(frame: ShortArray, wakeDetected: Boolean, playerBusy: Boolean): List<Command> = when (state) {
        State.IDLE -> {
            val level = EndpointDetector.rms(frame)
            noiseFloor = if (noiseFloor == 0.0) level else 0.95 * noiseFloor + 0.05 * level
            if (wakeDetected && !playerBusy) {
                state = State.STREAMING
                endpoint.reset(noiseFloor)
                listOf(Command.Earcon, Command.SendWake)
            } else {
                emptyList()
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

    companion object {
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
