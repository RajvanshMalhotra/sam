package ai.sam.app.car

import android.content.Context
import android.graphics.Typeface
import android.graphics.fonts.Font
import android.graphics.fonts.FontFamily

/** The Ubuntu face (Ubuntu Font Licence) for the desktop's voice; Hindi falls back to the phone's own Devanagari font,
 *  so Sam's Hinglish answers read in both scripts. */
object SamType {
    private val cache = mutableMapOf<String, Typeface>()

    private fun face(context: Context, weight: String): Typeface = cache.getOrPut(weight) {
        try {
            val font = Font.Builder(context.assets, "fonts/Ubuntu-$weight.ttf").build()
            Typeface.CustomFallbackBuilder(FontFamily.Builder(font).build()).setSystemFallback("sans-serif").build()
        } catch (e: Exception) {
            Typeface.create("sans-serif", if (weight == "Bold") Typeface.BOLD else Typeface.NORMAL)
        }
    }

    fun headline(c: Context) = face(c, "Bold")
    fun number(c: Context) = face(c, "Bold")
    fun title(c: Context) = face(c, "Medium")
    fun label(c: Context) = face(c, "Medium")
    fun subtitle(c: Context) = face(c, "Regular")
    fun body(c: Context) = face(c, "Regular")
}
