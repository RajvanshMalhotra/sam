package ai.sam.app

import ai.sam.app.car.GlassBackground
import ai.sam.app.car.Wallpaper
import android.content.Context
import android.content.res.ColorStateList
import android.graphics.BitmapFactory
import android.graphics.Color
import android.graphics.drawable.BitmapDrawable
import android.graphics.drawable.ColorDrawable
import android.graphics.drawable.Drawable
import android.graphics.drawable.GradientDrawable
import android.view.View
import android.view.ViewGroup
import android.widget.Button
import android.widget.CompoundButton
import android.widget.EditText
import android.widget.ImageView
import android.widget.TextView

/**
 * The settings screen's three looks, the driver's choice: "home" (their wallpaper, blurred, under frosted white
 * cards, like the home screen), "light" (an off-white page, white cards) and "dark" (near-black, dark grey cards).
 * Views carry a role in their tag (card, title, note, body, input, primary, quiet, save, header, keep); [apply]
 * paints every one of them, including rows added later, and skips views already painted for this look.
 */
object SettingsLook {
    const val KEY = "settings_look"
    val LOOKS = listOf("home", "light", "dark")

    private class Palette(
        val card: Int, val stroke: Int, val text: Int, val note: Int, val input: Int, val quiet: Int, val quietText: Int,
        val save: Int, val saveText: Int, val header: Int,
    )

    private val LIGHT = Palette(0xFFFFFFFF.toInt(), 0, 0xFF15121A.toInt(), 0xFF6B6573.toInt(), 0xFFF2F1F6.toInt(),
        0xFFEFEDF3.toInt(), 0xFF15121A.toInt(), 0xFF15121A.toInt(), Color.WHITE, 0xFF15121A.toInt())
    private val DARK = Palette(0xFF1B1B21.toInt(), 0, 0xFFF4F2F6.toInt(), 0xFFA39EAB.toInt(), 0xFF26252C.toInt(),
        0xFF2A2930.toInt(), 0xFFF4F2F6.toInt(), 0xFFF58A3A.toInt(), 0xFF1A0E08.toInt(), 0xFFF4F2F6.toInt())
    private val HOME = Palette(0xBFFFFFFF.toInt(), 0xE6FFFFFF.toInt(), 0xFF15121A.toInt(), 0xFF4E4856.toInt(),
        0xA6FFFFFF.toInt(), 0xCCFFFFFF.toInt(), 0xFF15121A.toInt(), 0xFF15121A.toInt(), Color.WHITE, Color.WHITE)

    fun current(context: Context): String =
        context.getSharedPreferences("sam", Context.MODE_PRIVATE).getString(KEY, "home")?.takeIf { it in LOOKS } ?: "home"

    /** The page behind everything: a blurred copy of the home wallpaper, or a plain colour. */
    fun background(context: Context, look: String): Drawable = when (look) {
        "light" -> ColorDrawable(0xFFF2F1F6.toInt())
        "dark" -> ColorDrawable(0xFF0E0E12.toInt())
        else -> {
            val bitmap = Wallpaper.load(context) ?: BitmapFactory.decodeResource(context.resources, R.drawable.wallpaper_star)
            val (blurred, _) = GlassBackground.blur(bitmap)
            BitmapDrawable(context.resources, blurred).apply { isFilterBitmap = true; setGravity(android.view.Gravity.FILL) }
                .let { CenterCrop(it) }
        }
    }

    fun apply(root: View, look: String) {
        val p = when (look) { "light" -> LIGHT; "dark" -> DARK; else -> HOME }
        paint(root, p, look)
    }

    private fun paint(v: View, p: Palette, look: String) {
        if (v.getTag(R.id.look_applied) != look) {
            v.setTag(R.id.look_applied, look)
            val d = v.resources.displayMetrics.density
            fun rounded(color: Int, r: Float, stroke: Int = 0) = GradientDrawable().apply {
                setColor(color); cornerRadius = r * d; if (stroke != 0) setStroke((1 * d).toInt(), stroke)
            }
            when (v.tag) {
                "keep" -> {}
                "card" -> v.background = rounded(p.card, 22f, p.stroke)
                "title" -> (v as? TextView)?.setTextColor(p.text)
                "note" -> (v as? TextView)?.setTextColor(p.note)
                "header" -> (v as? TextView)?.setTextColor(p.header)
                "input" -> (v as? EditText)?.apply {
                    background = rounded(p.input, 12f); setTextColor(p.text); setHintTextColor(p.note)
                }
                "script" -> (v as? TextView)?.apply { background = rounded(p.input, 16f); setTextColor(p.text) }
                "primary" -> (v as? Button)?.apply { background = rounded(0xFFF58A3A.toInt(), 16f); setTextColor(0xFF1A0E08.toInt()) }
                "save" -> (v as? Button)?.apply { background = rounded(p.save, 18f); setTextColor(p.saveText) }
                "quiet" -> (v as? Button)?.apply { background = rounded(p.quiet, 16f); setTextColor(p.quietText) }
                else -> when (v) {
                    is CompoundButton -> { v.setTextColor(p.text); v.buttonTintList = ColorStateList.valueOf(0xFFF58A3A.toInt()) }
                    is Button -> { v.background = rounded(p.quiet, 16f); v.setTextColor(p.quietText) }
                    is EditText -> { v.setTextColor(p.text); v.setHintTextColor(p.note) }
                    is TextView -> v.setTextColor(p.text)
                    is ImageView -> if (v.id == R.id.back) v.imageTintList = ColorStateList.valueOf(p.header)
                }
            }
        }
        if (v is ViewGroup) for (i in 0 until v.childCount) paint(v.getChildAt(i), p, look)
    }

    /** A bitmap drawable that fills its bounds like centerCrop. */
    private class CenterCrop(private val inner: BitmapDrawable) : Drawable() {
        override fun draw(canvas: android.graphics.Canvas) {
            val b = bounds; val bw = inner.bitmap.width.toFloat(); val bh = inner.bitmap.height.toFloat()
            val s = maxOf(b.width() / bw, b.height() / bh)
            canvas.save(); canvas.clipRect(b)
            canvas.translate(b.left + (b.width() - bw * s) / 2, b.top + (b.height() - bh * s) / 2); canvas.scale(s, s)
            inner.setBounds(0, 0, bw.toInt(), bh.toInt()); inner.draw(canvas)
            canvas.restore()
        }
        override fun setAlpha(alpha: Int) {}
        override fun setColorFilter(colorFilter: android.graphics.ColorFilter?) {}
        @Deprecated("Deprecated in Java") override fun getOpacity() = android.graphics.PixelFormat.OPAQUE
    }
}
