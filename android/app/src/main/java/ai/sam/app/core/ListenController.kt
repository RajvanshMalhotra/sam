package ai.sam.app.core

import ai.sam.app.audio.EndpointDetector

sealed interface Command {
    data object StopPlayback : Command
    data object Earcon : Command
    data class SendWake(val followUp: Boolean = false) : Command
    class SendAudio(val pcm: ByteArray) : Command
    data object SendAudioEnd : Command
}

/**
 * Mic-thread state machine: idle (wake word only) → streaming (until the VAD hears the end) → idle.
 * When Sam finishes talking nothing is heard until the next "Hey Sam": a few seconds of open mic after
 * every answer made Sam reply to "theek hai" and to talk not meant for him (2026-10-19).
 * Only when he asked something ("एक और सुनाऊँ?", "किसे call करूँ?") does the conversation carry on: for a few
 * seconds after he stops ([askedBack]), simply speaking is the reply, and the server judges whether it was for him.
 */
class ListenController(private val endpoint: EndpointDetector) {
    enum class State { IDLE, FOLLOW_UP, STREAMING }

    var state = State.IDLE
        private set
    @Volatile private var replyAwaited = false     // set from the socket thread, read on the mic thread
    private var followUpMs = 0
    private val preRoll = ArrayDeque<ShortArray>()

    /** Sam's line ended in a question: once he has finished saying it, listen for the reply. */
    fun askedBack() { replyAwaited = true }

    /** Sam has more to say after all: the reply waits for his last line. */
    fun saysMore() { replyAwaited = false }

    /**
     * [speechProb] is the VAD's probability that this frame is speech; [wakeScore] is the
     * detector's score when "Hey Sam" fired on this frame, else null.
     */
    fun onFrame(frame: ShortArray, speechProb: Float, wakeScore: Float?, playerBusy: Boolean): List<Command> {
        return when (state) {
            State.IDLE, State.FOLLOW_UP -> when {
                wakeScore != null && !playerBusy -> listen(listOf(Command.Earcon, Command.SendWake()))
                // a clear "Hey Sam" interrupts Sam; a borderline one is likely his own voice
                wakeScore != null && wakeScore >= BARGE_IN_SCORE ->
                    listen(listOf(Command.StopPlayback, Command.Earcon, Command.SendWake()))
                playerBusy -> { state = State.IDLE; emptyList() }
                replyAwaited -> {
                    replyAwaited = false; state = State.FOLLOW_UP; followUpMs = 0; preRoll.clear(); emptyList()
                }
                state == State.FOLLOW_UP -> followUp(frame, speechProb)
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
        replyAwaited = false
        followUpMs = 0
        preRoll.clear()
        return wasStreaming
    }

    /** Nothing is sent (or paid for) until ~100 ms of speech; then those frames lead the stream. */
    private fun followUp(frame: ShortArray, speechProb: Float): List<Command> {
        followUpMs += FRAME_MS
        if (speechProb >= EndpointDetector.SPEECH) preRoll.addLast(frame) else preRoll.clear()
        if (preRoll.size >= SPEECH_FRAMES) {
            val commands = listen(listOf(Command.SendWake(followUp = true)))
            for (f in preRoll) {
                endpoint.feed(EndpointDetector.SPEECH)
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
        endpoint.reset()
        return commands.toMutableList()
    }

    companion object {
        /** Wake score needed to interrupt Sam while he is speaking (normal wake: WakeWord.THRESHOLD). */
        const val BARGE_IN_SCORE = 0.8f
        /** How long Sam waits for the reply to his question: time to think of an answer, not to start another talk. */
        const val FOLLOW_UP_MS = 6000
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
