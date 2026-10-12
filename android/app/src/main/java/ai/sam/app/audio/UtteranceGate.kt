package ai.sam.app.audio

import ai.sam.app.net.UtteranceStart

/** Decides whether incoming utterance audio should be played; stale ones (e.g. after a reconnect) are skipped. */
class UtteranceGate(private val nowSeconds: () -> Double) {
    private var playingId: String? = null

    fun onStart(msg: UtteranceStart): Boolean {
        val fresh = msg.expiresAt == null || msg.expiresAt > nowSeconds()
        playingId = if (fresh) msg.id else null
        return fresh
    }

    fun shouldPlayAudio(): Boolean = playingId != null

    /** The user interrupted: the rest of the current utterance is not played. */
    fun cancel() {
        playingId = null
    }

    fun onEnd(id: String) {
        if (playingId == id) playingId = null
    }
}
