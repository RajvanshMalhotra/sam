package ai.sam.app.car

import android.content.Context
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.Path
import android.view.View
import kotlin.math.cos
import kotlin.math.sin

/** The arrow on the next-turn sign, drawn from the manoeuvre (RouteGuide.turn): a turn of any sharpness, a U-turn,
 *  or a roundabout exit. White on the sign's green, thick enough to read at a glance. */
class TurnArrow(context: Context) : View(context) {
    var angle = 0f
        set(v) { field = v; invalidate() }
    var kind = "turn"
        set(v) { field = v; invalidate() }

    private val stroke = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        style = Paint.Style.STROKE; strokeCap = Paint.Cap.ROUND; strokeJoin = Paint.Join.ROUND; color = 0xFFFFFFFF.toInt()
    }
    private val head = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = 0xFFFFFFFF.toInt() }
    private val path = Path()

    override fun onDraw(canvas: Canvas) {
        val s = minOf(width, height).toFloat()
        val cx = width / 2f; val cy = height / 2f
        stroke.strokeWidth = s * 0.12f
        path.reset()
        val dir = (if (angle < 0) -1 else 1)
        when (kind) {
            "uturn" -> {
                val off = s * 0.17f * dir
                path.moveTo(cx + off, cy + s * 0.4f); path.lineTo(cx + off, cy - s * 0.08f)
                path.cubicTo(cx + off, cy - s * 0.42f, cx - off, cy - s * 0.42f, cx - off, cy - s * 0.08f)
                path.lineTo(cx - off, cy + s * 0.05f)
                canvas.drawPath(path, stroke)
                arrowHead(canvas, cx - off, cy + s * 0.2f, 180f, s)
            }
            "roundabout" -> {
                val r = s * 0.16f
                canvas.drawCircle(cx, cy, r, stroke)
                canvas.drawLine(cx, cy + s * 0.42f, cx, cy + r, stroke)
                val a = Math.toRadians(angle.toDouble())
                val ex = cx + (r * sin(a)).toFloat(); val ey = cy - (r * cos(a)).toFloat()
                val tx = cx + (s * 0.33f * sin(a)).toFloat(); val ty = cy - (s * 0.33f * cos(a)).toFloat()
                canvas.drawLine(ex, ey, tx, ty, stroke)
                arrowHead(canvas, tx, ty, angle, s)
            }
            else -> {
                // up from the foot, then off at the turn's angle
                val a = Math.toRadians(angle.toDouble())
                val mx = cx - (s * 0.12f * sin(a)).toFloat()
                val my = cy + s * 0.06f
                val len = s * 0.34f
                val tx = mx + (len * sin(a)).toFloat(); val ty = my - (len * cos(a)).toFloat()
                path.moveTo(mx, cy + s * 0.42f); path.lineTo(mx, my)
                path.lineTo(tx - (s * 0.1f * sin(a)).toFloat(), ty + (s * 0.1f * cos(a)).toFloat())
                canvas.drawPath(path, stroke)
                arrowHead(canvas, tx, ty, angle, s)
            }
        }
    }

    private fun arrowHead(c: Canvas, x: Float, y: Float, deg: Float, s: Float) {
        c.save()
        c.translate(x, y); c.rotate(deg)
        path.reset()
        path.moveTo(0f, -s * 0.13f); path.lineTo(s * 0.15f, s * 0.07f); path.lineTo(-s * 0.15f, s * 0.07f); path.close()
        c.drawPath(path, head)
        c.restore()
    }
}
