package ai.sam.app.car

import ai.sam.app.core.SamStatus
import android.animation.ValueAnimator
import android.content.Context
import android.graphics.BlurMaskFilter
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.RectF
import android.os.SystemClock
import android.view.View
import kotlin.math.sin

/**
 * Sam's face: a small dark disc with two warm eyes. They widen and cool while he listens, glance up and aside to
 * think, squint now and then while he talks, and close when he's off; idle, he is still. Speaking in someone's voice,
 * he wears their specs. Tapping him talks to him.
 */
class SamPod(context: Context) : View(context) {
    var status = SamStatus.OFF
        set(v) { if (field != v) { field = v; settle() } }
    var muted = false
        set(v) { field = v; invalidate() }
    var voiceName: String? = null
        set(v) { field = v; invalidate() }

    private val d = resources.displayMetrics.density
    private val motion = ValueAnimator.areAnimatorsEnabled()
    private val body = Paint(Paint.ANTI_ALIAS_FLAG)
    private val rim = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.STROKE; strokeWidth = 1f * resources.displayMetrics.density }
    private val eye = Paint(Paint.ANTI_ALIAS_FLAG)
    private val glow = Paint(Paint.ANTI_ALIAS_FLAG).apply { maskFilter = BlurMaskFilter(9f * resources.displayMetrics.density, BlurMaskFilter.Blur.NORMAL) }
    private val specs = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.STROKE; strokeWidth = 1.6f * resources.displayMetrics.density }
    private val rect = RectF()
    private var lookX = 0f; private var lookY = 0f; private var open = 1f      // eased towards their targets

    init {
        setLayerType(LAYER_TYPE_SOFTWARE, null)        // the eyes' glow is a blur mask
        isClickable = true; isFocusable = true
    }

    private fun settle() { invalidate() }

    override fun onDraw(c: Canvas) {
        val w = width.toFloat(); val h = height.toFloat()
        val now = SystemClock.uptimeMillis()
        // the pod
        rect.set(d * 2, d * 2, w - d * 2, h - d * 2)
        body.color = POD
        c.drawRoundRect(rect, rect.height() / 2, rect.height() / 2, body)
        rim.color = if (status == SamStatus.LISTENING && !muted) 0x806FB7FF.toInt() else 0x22FFFFFF
        c.drawRoundRect(rect, rect.height() / 2, rect.height() / 2, rim)

        // where the eyes look, and how open they are
        val (tx, ty) = when {
            status == SamStatus.THINKING -> 0.18f to -0.16f
            else -> 0f to 0f
        }
        var targetOpen = when {
            status == SamStatus.OFF -> 0.08f
            muted -> 0.35f
            status == SamStatus.LISTENING -> 1.12f
            status == SamStatus.THINKING -> 0.8f
            status == SamStatus.SPEAKING && motion && sin(now / 950.0) > 0.62 -> 0.42f      // a happy squint
            else -> 1f
        }
        val k = if (motion) 0.25f else 1f
        lookX += (tx - lookX) * k; lookY += (ty - lookY) * k; open += (targetOpen - open) * k

        val ew = h * 0.20f; val eh = h * 0.40f * open.coerceAtLeast(0.08f)
        val gap = w * 0.17f
        val cy = h / 2 + lookY * h; val cx = w / 2 + lookX * w * 0.4f
        val color = when {
            status == SamStatus.LISTENING && !muted -> COOL
            muted || status == SamStatus.OFF -> DIM
            else -> WARM
        }
        for (s in listOf(-1, 1)) {
            val x = cx + s * gap
            rect.set(x - ew / 2, cy - eh / 2, x + ew / 2, cy + eh / 2)
            if (status != SamStatus.OFF && !muted) { glow.color = color and 0x99FFFFFF.toInt(); c.drawRoundRect(rect, ew / 2, ew / 2, glow) }
            eye.color = color
            c.drawRoundRect(rect, ew / 2, ew / 2, eye)
        }
        if (voiceName != null && status != SamStatus.OFF) {                 // Papa's specs
            specs.color = 0x99FFE9C7.toInt()
            val fw = ew * 2.3f; val fh = h * 0.5f
            for (s in listOf(-1, 1)) {
                val x = cx + s * gap
                rect.set(x - fw / 2, h / 2 - fh / 2, x + fw / 2, h / 2 + fh / 2)
                c.drawRoundRect(rect, fh * 0.35f, fh * 0.35f, specs)
            }
            c.drawLine(cx - gap + fw / 2, h / 2 - fh * 0.1f, cx + gap - fw / 2, h / 2 - fh * 0.1f, specs)
        }
        // moves only while a state change settles or Sam is speaking: an idle Sam is still, nothing catches the eye
        val moving = motion && status != SamStatus.OFF &&
            (status == SamStatus.SPEAKING || kotlin.math.abs(open - targetOpen) > 0.01f ||
                kotlin.math.abs(lookX - tx) > 0.005f || kotlin.math.abs(lookY - ty) > 0.005f)
        if (moving) postInvalidateOnAnimation()
    }

    companion object {
        val POD = 0xFF0B0C10.toInt()
        val WARM = 0xFFFFE9C7.toInt()
        val COOL = 0xFFE4F2FF.toInt()
        val DIM = 0xFF5C5F68.toInt()
    }
}
