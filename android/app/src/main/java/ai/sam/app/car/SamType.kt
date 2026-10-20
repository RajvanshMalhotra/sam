package ai.sam.app.car

import android.content.Context
import android.graphics.Typeface

/** Anek Devanagari (Ek Type, OFL): one family for Latin and Devanagari, since Sam answers in both. Its width axis
 *  does the work a second typeface would: condensed for the status headline and the km on a stone, normal for reading. */
object SamType {
    private const val FILE = "fonts/AnekDevanagari.ttf"
    private val cache = mutableMapOf<String, Typeface>()

    private fun face(context: Context, width: Int, weight: Int): Typeface = cache.getOrPut("$width/$weight") {
        try {
            Typeface.Builder(context.assets, FILE).setFontVariationSettings("'wdth' $width, 'wght' $weight").build()
        } catch (e: Exception) {
            Typeface.create("sans-serif", if (weight >= 600) Typeface.BOLD else Typeface.NORMAL)
        }
    }

    fun headline(c: Context) = face(c, 75, 700)     // "Speaking as Papa"
    fun number(c: Context) = face(c, 75, 800)       // the km on a stone
    fun title(c: Context) = face(c, 88, 650)        // a place's name, the board's destination
    fun label(c: Context) = face(c, 100, 600)       // buttons
    fun body(c: Context) = face(c, 100, 450)        // what Sam said
}
