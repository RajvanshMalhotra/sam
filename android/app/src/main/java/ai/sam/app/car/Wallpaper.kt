package ai.sam.app.car

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.net.Uri
import java.io.File

/**
 * The driver's own wallpaper: a picture they chose from their phone, copied into Sam's private storage (so it stays
 * when the original is deleted), shrunk to what a screen needs. Nothing is uploaded. Without one, Sam's own day and
 * night wallpapers are used.
 */
object Wallpaper {
    private const val FILE = "wallpaper.jpg"
    private const val MAX_SIDE = 2400

    fun custom(context: Context): File? = File(context.filesDir, FILE).takeIf { it.exists() && it.length() > 0 }

    /** Copies and shrinks the picked picture; false when it couldn't be read as an image. */
    fun save(context: Context, uri: Uri): Boolean = try {
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        context.contentResolver.openInputStream(uri)?.use { BitmapFactory.decodeStream(it, null, bounds) }
        if (bounds.outWidth <= 0 || bounds.outHeight <= 0) false else {
            val opts = BitmapFactory.Options().apply { inSampleSize = sampleSize(bounds.outWidth, bounds.outHeight, MAX_SIDE) }
            val bitmap = context.contentResolver.openInputStream(uri)?.use { BitmapFactory.decodeStream(it, null, opts) }
            if (bitmap == null) false else {
                val tmp = File(context.filesDir, "$FILE.part")
                tmp.outputStream().use { bitmap.compress(Bitmap.CompressFormat.JPEG, 90, it) }
                bitmap.recycle()
                tmp.renameTo(File(context.filesDir, FILE))
            }
        }
    } catch (e: Exception) {
        false
    }

    fun clear(context: Context) { File(context.filesDir, FILE).delete() }

    /** The screen-sized bitmap to show, decoded small enough for this display. */
    fun load(context: Context): Bitmap? {
        val file = custom(context) ?: return null
        val dm = context.resources.displayMetrics
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeFile(file.path, bounds)
        val opts = BitmapFactory.Options().apply {
            inSampleSize = sampleSize(bounds.outWidth, bounds.outHeight, maxOf(dm.widthPixels, dm.heightPixels))
        }
        return BitmapFactory.decodeFile(file.path, opts)
    }

    /** The largest power of two that keeps the longer side at least `target` pixels. */
    fun sampleSize(width: Int, height: Int, target: Int): Int {
        var s = 1
        while (maxOf(width, height) / (s * 2) >= target) s *= 2
        return s
    }
}
