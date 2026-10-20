package ai.sam.app.car

import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.ColorFilter
import android.graphics.LinearGradient
import android.graphics.Outline
import android.graphics.Paint
import android.graphics.Path
import android.graphics.PixelFormat
import android.graphics.RectF
import android.graphics.Shader
import android.graphics.drawable.Drawable
import android.view.View
import android.widget.ImageView

/** The wallpaper as frosted glass sees it: a small blurred copy, and the wallpaper view whose crop it follows. */
class GlassSource(val blurred: Bitmap, val scale: Float, val wallpaper: ImageView, val dim: ColorFilter?)

/**
 * Frosted white glass, like the panels on Apple's latest devices: the part of the wallpaper behind the panel, blurred,
 * under a white veil, with a bright edge that catches the light along the top. It reads the same over clouds or
 * night: the veil is strong enough for dark ink text on anything. Without a wallpaper behind it (over Maps), it is a
 * plain near-white panel.
 */
class GlassBackground(
    private val host: View,
    private val source: () -> GlassSource?,
    private val radius: Float,
    private val veil: Int = 0xA6FFFFFF.toInt(),
) : Drawable() {
    private val d = host.resources.displayMetrics.density
    private val image = Paint(Paint.FILTER_BITMAP_FLAG or Paint.ANTI_ALIAS_FLAG)
    private val fill = Paint(Paint.ANTI_ALIAS_FLAG)
    private val edge = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.STROKE; strokeWidth = 1.2f * host.resources.displayMetrics.density }
    private val path = Path()
    private val rect = RectF()
    private val here = IntArray(2)
    private val there = IntArray(2)

    override fun draw(canvas: Canvas) {
        val b = bounds
        rect.set(b.left.toFloat(), b.top.toFloat(), b.right.toFloat(), b.bottom.toFloat())
        val r = minOf(radius, rect.height() / 2)
        path.reset(); path.addRoundRect(rect, r, r, Path.Direction.CW)
        canvas.save()
        canvas.clipPath(path)
        val src = source()
        if (src != null && src.wallpaper.drawable != null) {
            // the wallpaper behind exactly this panel: same crop as the wallpaper view, from the blurred copy
            host.getLocationInWindow(here); src.wallpaper.getLocationInWindow(there)
            canvas.save()
            canvas.translate((there[0] - here[0]).toFloat(), (there[1] - here[1]).toFloat())
            canvas.concat(src.wallpaper.imageMatrix)
            canvas.scale(1 / src.scale, 1 / src.scale)
            image.colorFilter = src.dim
            canvas.drawBitmap(src.blurred, 0f, 0f, image)
            canvas.restore()
            fill.shader = LinearGradient(0f, rect.top, 0f, rect.bottom, veil or 0x14000000, veil, Shader.TileMode.CLAMP)
        } else {
            fill.shader = null; fill.color = 0xF5FFFFFF.toInt()
        }
        canvas.drawRoundRect(rect, r, r, fill)
        canvas.restore()
        // the lit edge: bright along the top, fading down the sides
        edge.shader = LinearGradient(0f, rect.top, 0f, rect.bottom, 0xE6FFFFFF.toInt(), 0x33FFFFFF, Shader.TileMode.CLAMP)
        rect.inset(edge.strokeWidth / 2, edge.strokeWidth / 2)
        canvas.drawRoundRect(rect, r, r, edge)
    }

    override fun getOutline(outline: Outline) { outline.setRoundRect(bounds, minOf(radius, bounds.height() / 2f)) }
    override fun setAlpha(alpha: Int) {}
    override fun setColorFilter(colorFilter: ColorFilter?) {}
    @Deprecated("Deprecated in Java") override fun getOpacity() = PixelFormat.TRANSLUCENT

    companion object {
        /** A small, soft copy of the wallpaper (about 120 px wide, three box-blur passes): enough for frosted glass. */
        fun blur(src: Bitmap): Pair<Bitmap, Float> {
            val scale = 120f / src.width
            val w = 120; val h = maxOf(1, (src.height * scale).toInt())
            val small = Bitmap.createScaledBitmap(src, w, h, true)
            val px = IntArray(w * h); small.getPixels(px, 0, w, 0, 0, w, h)
            repeat(3) { boxBlur(px, w, h, 4) }
            val out = Bitmap.createBitmap(px, w, h, Bitmap.Config.ARGB_8888)
            if (small !== src) small.recycle()
            return out to scale
        }

        private fun boxBlur(px: IntArray, w: Int, h: Int, r: Int) {
            val tmp = IntArray(px.size)
            pass(px, tmp, w, h, r, horizontal = true)
            pass(tmp, px, w, h, r, horizontal = false)
        }

        private fun pass(src: IntArray, dst: IntArray, w: Int, h: Int, r: Int, horizontal: Boolean) {
            val lines = if (horizontal) h else w
            val len = if (horizontal) w else h
            for (line in 0 until lines) {
                for (i in 0 until len) {
                    var rs = 0; var gs = 0; var bs = 0; var n = 0
                    for (k in maxOf(0, i - r)..minOf(len - 1, i + r)) {
                        val p = if (horizontal) src[line * w + k] else src[k * w + line]
                        rs += (p shr 16) and 0xFF; gs += (p shr 8) and 0xFF; bs += p and 0xFF; n++
                    }
                    val o = if (horizontal) line * w + i else i * w + line
                    dst[o] = (0xFF shl 24) or ((rs / n) shl 16) or ((gs / n) shl 8) or (bs / n)
                }
            }
        }
    }
}
