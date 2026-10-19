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
 * Mic-thread state machine: idle (wake word only) → streaming (until the VAD hears the end) → idle.
 * When Sam finishes talking nothing is heard until the next "Hey Sam": a few seconds of open mic after
 * every answer made Sam reply to "theek hai" and to talk not meant for him (2026-10-19).
 */
class ListenController(private val endpoint: EndpointDetector) {
    enum class State { IDLE, STREAMING }

    var state = State.IDLE
        private set

    /**
     * [speechProb] is the VAD's probability that this frame is speech; [wakeScore] is the
     * detector's score when "Hey Sam" fired on this frame, else null.
     */
    fun onFrame(frame: ShortArray, speechProb: Float, wakeScore: Float?, playerBusy: Boolean): List<Command> {
        return when (state) {
            State.IDLE -> when {
                wakeScore != null && !playerBusy -> listen(listOf(Command.Earcon, Command.SendWake))
                // a clear "Hey Sam" interrupts Sam; a borderline one is likely his own voice
                wakeScore != null && wakeScore >= BARGE_IN_SCORE ->
                    listen(listOf(Command.StopPlayback, Command.Earcon, Command.SendWake))
                else -> emptyList()
            }
            State.STREAMING -> {
                val commands = mutableListOf<Command>(Command.SendAudio(toBytes(frame)))
                if (endpoint.feed(speechProb) != EndpointDetector.Result.CONTINUE) {
                    commands += Command.SendAudioEnd
                    state = State.IDLE
                }
                commands
            }
        }
    }

    /**
     * Back to waiting for "Hey Sam" (a phone call took the mic). True if a turn was mid-stream, so the
     * caller can end it on the server instead of leaving it waiting.
     */
    fun reset(): Boolean {
        val wasStreaming = state == State.STREAMING
        state = State.IDLE
        return wasStreaming
    }

    private fun listen(commands: List<Command>): MutableList<Command> {
        state = State.STREAMING
        endpoint.reset()
        return commands.toMutableList()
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
