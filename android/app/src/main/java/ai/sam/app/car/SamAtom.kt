package ai.sam.app.car

import ai.sam.app.core.SamStatus
import android.animation.ValueAnimator
import android.content.Context
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.RectF
import android.os.SystemClock
import android.view.View
import kotlin.math.cos
import kotlin.math.sin

/**
 * Sam's mark: an atom, a nucleus with three orbits. The electrons revolve only while Sam is busy (blue while he
 * listens, ink while he thinks, his orange while he talks, a touch faster as his voice rises); idle, the atom is
 * still, so nothing on the screen moves for nothing. Off, it's grey. Tapping it talks to Sam.
 */
class SamAtom(context: Context, private val disc: Int = 0) : View(context) {
    var status = SamStatus.OFF
        set(v) { if (field != v) { field = v; invalidate() } }
    var muted = false
        set(v) { field = v; invalidate() }
    /** Whose voice Sam speaks in: the title says it; kept here so every Sam view takes the same state. */
    var voiceName: String? = null
    /** Voice loudness 0..1 while Sam speaks: the electrons quicken with it. */
    var level = 0f
    /** On Sam's dark glass the atom is drawn light. */
    var onDark = false
        set(v) { field = v; invalidate() }

    private val d = resources.displayMetrics.density
    private val motion = ValueAnimator.areAnimatorsEnabled()
    private val orbit = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.STROKE }
    private val fill = Paint(Paint.ANTI_ALIAS_FLAG)
    private val oval = RectF()
    private var phase = 0.0
    private var last = 0L

    init { isClickable = true; isFocusable = true }

    private val active get() = !muted && (status == SamStatus.LISTENING || status == SamStatus.THINKING || status == SamStatus.SPEAKING)

    override fun onDraw(c: Canvas) {
        val w = width.toFloat(); val h = height.toFloat()
        val cx = w / 2; val cy = h / 2
        val r = minOf(w, h) / 2
        if (disc != 0) { fill.color = disc; c.drawCircle(cx, cy, r, fill) }

        val now = SystemClock.uptimeMillis()
        val dt = if (last == 0L) 0.0 else (now - last) / 1000.0
        last = now
        if (active && motion) {
            val speed = when (status) { SamStatus.LISTENING -> 2.4; SamStatus.THINKING -> 1.4; else -> 1.8 + 2.2 * level }
            phase += dt * speed
        }
        val bright = if (onDark) LIGHT else INK
        val grey = if (onDark) LIGHT_GREY else GREY
        val ink = when {
            status == SamStatus.OFF -> grey
            muted -> grey
            else -> bright
        }
        val electron = when {
            status == SamStatus.OFF || muted -> grey
            status == SamStatus.LISTENING -> if (onDark) COOL_LIGHT else COOL
            status == SamStatus.SPEAKING -> WARM
            else -> bright
        }
        val rx = r * 0.86f; val ry = r * 0.33f
        orbit.strokeWidth = maxOf(1.2f * d, r * 0.055f)
        orbit.color = (ink and 0x00FFFFFF) or 0xB3000000.toInt()
        for (k in 0 until 3) {                                  // the three orbits, 60 degrees apart
            c.save(); c.rotate(k * 60f, cx, cy)
            oval.set(cx - rx, cy - ry, cx + rx, cy + ry)
            c.drawOval(oval, orbit)
            c.restore()
        }
        fill.color = if (status == SamStatus.SPEAKING && !muted) WARM else ink      // the nucleus
        c.drawCircle(cx, cy, r * 0.15f, fill)
        fill.color = electron
        for (k in 0 until 3) {                                  // one electron on each orbit, a third of a turn apart
            val a = phase * 2 * Math.PI + k * 2.1
            val ex = rx * cos(a); val ey = ry * sin(a)
            val rot = Math.toRadians(k * 60.0)
            val x = cx + (ex * cos(rot) - ey * sin(rot)).toFloat()
            val y = cy + (ex * sin(rot) + ey * cos(rot)).toFloat()
            c.drawCircle(x, y, r * 0.1f, fill)
        }
        if (active && motion) postInvalidateOnAnimation() else last = 0L
    }

    companion object {
        val INK = 0xFF15121A.toInt()
        val GREY = 0xFF8C8592.toInt()
        val WARM = 0xFFF58A3A.toInt()
        val COOL = 0xFF2F8CFF.toInt()
        val LIGHT = 0xFFF4F6FB.toInt()
        val LIGHT_GREY = 0xFFA3ACC4.toInt()
        val COOL_LIGHT = 0xFF7CC0FF.toInt()
    }
}
