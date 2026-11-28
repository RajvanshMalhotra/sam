package ai.sam.app.car

import ai.sam.app.core.SamState
import ai.sam.app.core.SamStatus
import android.animation.ValueAnimator
import android.content.Context
import android.content.Intent
import android.graphics.PixelFormat
import android.graphics.drawable.GradientDrawable
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import android.view.Gravity
import android.view.MotionEvent
import android.view.View
import android.view.WindowManager
import android.widget.FrameLayout

/**
 * Over Google Maps (or any app), while Sam runs: a slim handle on the left edge. Tap it and the dock slides out, the
 * same dock as on Sam's desktop; it tucks away again after a few seconds or a tap elsewhere. While Sam listens or
 * talks, the handle becomes his face, so the driver sees he's there without leaving the map.
 * Needs "Display over other apps", which Sam already asks for to open Maps from the background.
 */
class EdgeDock(private val context: Context) {
    private val wm = context.getSystemService(WindowManager::class.java)
    private val d = context.resources.displayMetrics.density
    private val main = Handler(Looper.getMainLooper())
    private val motion get() = ValueAnimator.areAnimatorsEnabled()
    private var root: FrameLayout? = null
    private var params: WindowManager.LayoutParams? = null
    private var dock: Dock? = null
    private var expanded = false
    private val collapseLater = Runnable { collapse() }

    private val handle = View(context).apply {
        background = GradientDrawable().apply { setColor(0xF2FFFFFF.toInt()); cornerRadius = 8 * d; setStroke((1 * d).toInt(), 0x33000000) }
        contentDescription = "Sam and your apps"
        isClickable = true; isFocusable = true
        setOnClickListener { expand() }
    }
    private val face = SamAtom(context, disc = 0xF5FFFFFF.toInt()).apply {
        visibility = View.GONE
        contentDescription = "Sam. Double tap for your apps."
        setOnClickListener { expand() }
    }

    /** Shown only while Sam runs, his home isn't in front, and the phone lets Sam draw over other apps. */
    fun update(visible: Boolean, status: SamStatus, voice: String?) = main.post {
        if (!visible || !Settings.canDrawOverlays(context)) { remove(); return@post }
        if (root == null) add()
        val active = status == SamStatus.LISTENING || status == SamStatus.THINKING || status == SamStatus.SPEAKING
        face.status = status; face.voiceName = voice
        if (!expanded) {
            face.visibility = if (active) View.VISIBLE else View.GONE
            handle.visibility = if (active) View.GONE else View.VISIBLE
        }
    }

    private fun add() {
        val box = FrameLayout(context).apply {
            setOnTouchListener { _, e -> if (e.action == MotionEvent.ACTION_OUTSIDE) collapse(); false }
        }
        // the handle and face outlive a removed window: detach them first, or showing again crashes (2026-10-21)
        (handle.parent as? android.view.ViewGroup)?.removeView(handle)
        (face.parent as? android.view.ViewGroup)?.removeView(face)
        box.addView(handle, FrameLayout.LayoutParams((14 * d).toInt(), (96 * d).toInt(), Gravity.START or Gravity.CENTER_VERTICAL).apply { marginStart = (4 * d).toInt() })
        box.addView(face, FrameLayout.LayoutParams((52 * d).toInt(), (52 * d).toInt(), Gravity.START or Gravity.CENTER_VERTICAL).apply { marginStart = (6 * d).toInt() })
        val lp = WindowManager.LayoutParams(
            WindowManager.LayoutParams.WRAP_CONTENT, WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or WindowManager.LayoutParams.FLAG_WATCH_OUTSIDE_TOUCH or
                WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS,
            PixelFormat.TRANSLUCENT,
        ).apply { gravity = Gravity.START or Gravity.CENTER_VERTICAL }
        try {
            wm.addView(box, lp)
            root = box; params = lp
        } catch (e: Exception) {
            SamState.log("couldn't show the edge dock: ${e.message}")
        }
    }

    private fun expand() {
        val box = root ?: return
        main.removeCallbacks(collapseLater)
        if (!expanded) {
            expanded = true
            handle.visibility = View.GONE; face.visibility = View.GONE
            val dk = Dock(context, editable = false, onSam = { openHome() }, onOpened = { collapse() }, onMaps = { openHome() })
            dock = dk
            box.addView(dk, FrameLayout.LayoutParams(FrameLayout.LayoutParams.WRAP_CONTENT, FrameLayout.LayoutParams.WRAP_CONTENT,
                Gravity.START or Gravity.CENTER_VERTICAL).apply { marginStart = (10 * d).toInt() })
            dk.sam.status = SamState.status.value; dk.sam.voiceName = SamState.voice.value
            dk.elevation = 16 * d
            dk.sam.contentDescription = "Sam's home"
            if (motion) { dk.translationX = -120 * d; dk.alpha = 0f; dk.animate().translationX(0f).alpha(1f).setDuration(220).start() }
        }
        main.postDelayed(collapseLater, 6_000)
    }

    private fun collapse() {
        val box = root ?: return
        main.removeCallbacks(collapseLater)
        if (!expanded) return
        expanded = false
        dock?.let { box.removeView(it) }
        dock = null
        update(true, SamState.status.value, SamState.voice.value)
    }

    private fun openHome() {
        collapse()
        context.startActivity(Intent(context, CarActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_REORDER_TO_FRONT))
    }

    fun remove() {
        main.removeCallbacks(collapseLater)
        root?.let { try { wm.removeView(it) } catch (e: Exception) { } }
        root = null; dock = null; expanded = false
    }
}
