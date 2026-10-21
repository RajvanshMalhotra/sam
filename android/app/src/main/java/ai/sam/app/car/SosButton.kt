package ai.sam.app.car

import android.animation.ValueAnimator
import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.RectF
import android.graphics.Typeface
import android.view.MotionEvent
import android.view.View
import android.view.accessibility.AccessibilityNodeInfo
import android.view.animation.LinearInterpolator

/**
 * SOS, away from everyday taps: a round red button in its own corner that starts only when held for a moment, a ring
 * filling around it as it's held. A quick tap does nothing but say how to use it, so a hand reaching for mute or the
 * dock can't set it off. (Screen readers get a plain double-tap; saying "Hey Sam, help" also works.)
 */
@SuppressLint("ViewConstructor")
class SosButton(context: Context, private val onSos: () -> Unit, private val onTooShort: () -> Unit) : View(context) {
    private val d = resources.displayMetrics.density
    private val disc = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = RED }
    private val ring = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.STROKE; strokeWidth = 4 * resources.displayMetrics.density; color = Color.WHITE; strokeCap = Paint.Cap.ROUND }
    private val label = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = Color.WHITE; textAlign = Paint.Align.CENTER; textSize = 17 * resources.displayMetrics.scaledDensity }
    private val oval = RectF()
    private var progress = 0f
    private var hold: ValueAnimator? = null

    init {
        isClickable = true; isFocusable = true
        contentDescription = "SOS: hold for a second; a countdown you can cancel, then your emergency contacts are alerted"
        elevation = 10 * d
    }

    fun typeface(t: Typeface) { label.typeface = t }

    @SuppressLint("ClickableViewAccessibility")
    override fun onTouchEvent(e: MotionEvent): Boolean {
        when (e.actionMasked) {
            MotionEvent.ACTION_DOWN -> {
                hold?.cancel()
                hold = ValueAnimator.ofFloat(0f, 1f).apply {
                    duration = HOLD_MS; interpolator = LinearInterpolator()
                    addUpdateListener { progress = it.animatedValue as Float; invalidate() }
                    addListener(object : android.animation.AnimatorListenerAdapter() {
                        override fun onAnimationEnd(a: android.animation.Animator) {
                            if (progress >= 1f) { hold = null; performHapticFeedback(android.view.HapticFeedbackConstants.LONG_PRESS); onSos() }
                            progress = 0f; invalidate()
                        }
                    })
                    start()
                }
                return true
            }
            MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> {
                val early = hold != null && progress < 0.999f          // a quick tap may not have drawn a frame yet
                hold?.cancel(); hold = null
                if (early && e.actionMasked == MotionEvent.ACTION_UP) onTooShort()
                progress = 0f; invalidate()
                return true
            }
        }
        return true
    }

    // with a screen reader on, double-tap is the deliberate act
    override fun performClick(): Boolean { super.performClick(); onSos(); return true }
    override fun onInitializeAccessibilityNodeInfo(info: AccessibilityNodeInfo) {
        super.onInitializeAccessibilityNodeInfo(info); info.isClickable = true
    }

    override fun onDraw(c: Canvas) {
        val cx = width / 2f; val cy = height / 2f; val r = minOf(cx, cy)
        c.drawCircle(cx, cy, r, disc)
        if (progress > 0f) {
            oval.set(cx - r + 5 * d, cy - r + 5 * d, cx + r - 5 * d, cy + r - 5 * d)
            c.drawArc(oval, -90f, 360f * progress, false, ring)
        }
        c.drawText("SOS", cx, cy - (label.descent() + label.ascent()) / 2, label)
    }

    companion object {
        const val HOLD_MS = 900L
        val RED = 0xFFE5484D.toInt()
    }
}
