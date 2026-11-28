package ai.sam.app.car

import ai.sam.app.R
import ai.sam.app.core.Song
import android.content.Context
import android.content.Intent
import android.content.res.ColorStateList
import android.graphics.Bitmap
import android.graphics.Outline
import android.graphics.drawable.Drawable
import android.graphics.drawable.GradientDrawable
import android.media.AudioManager
import android.os.SystemClock
import android.text.TextUtils
import android.view.Gravity
import android.view.KeyEvent
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.view.ViewOutlineProvider
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView

/**
 * What's playing, as Android Auto shows it beside the map: the cover, the song and who sings it, and the three
 * buttons a driver needs. The buttons go to whichever app is playing (media keys), so Spotify, YouTube Music or the
 * phone's own player all answer; a tap on the song opens its app. Nothing playing: one tap opens the music.
 */
class MusicCard(context: Context, background: (View) -> Drawable, compact: Boolean) : LinearLayout(context) {
    private val d = resources.displayMetrics.density
    private val art = ImageView(context)
    private val title: TextView
    private val artist: TextView
    private val play: ImageView
    private var song: Song? = null

    init {
        // upright it's one row; beside the map the column is narrow, so the song sits over its buttons
        orientation = VERTICAL
        this.background = background(this)
        setPadding(dp(12), dp(12), dp(12), dp(if (compact) 12 else 8))
        art.apply {
            scaleType = ImageView.ScaleType.CENTER_CROP
            outlineProvider = object : ViewOutlineProvider() {
                override fun getOutline(v: View, o: Outline) { o.setRoundRect(0, 0, v.width, v.height, 14 * d) }
            }
            clipToOutline = true
            importantForAccessibility = IMPORTANT_FOR_ACCESSIBILITY_NO
        }
        title = TextView(context).apply {
            textSize = if (compact) 16f else 18f; setTextColor(TEXT); typeface = SamType.title(context)
            maxLines = 1; ellipsize = TextUtils.TruncateAt.END
        }
        artist = TextView(context).apply {
            textSize = 14f; setTextColor(TEXT_DIM); typeface = SamType.body(context)
            maxLines = 1; ellipsize = TextUtils.TruncateAt.END
        }
        val row = LinearLayout(context).apply {
            gravity = Gravity.CENTER_VERTICAL
            addView(art, LayoutParams(dp(56), dp(56)).apply { marginEnd = dp(12) })
            addView(LinearLayout(context).apply {
                orientation = VERTICAL
                addView(title); addView(artist)
            }, LayoutParams(0, WRAP_CONTENT, 1f))
            isClickable = true; isFocusable = true
            setOnClickListener { openApp() }
        }
        play = button(R.drawable.ic_play, "Play", KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE, accent = true)
        val prev = button(R.drawable.ic_prev, "Previous song", KeyEvent.KEYCODE_MEDIA_PREVIOUS, accent = false)
        val next = button(R.drawable.ic_next, "Next song", KeyEvent.KEYCODE_MEDIA_NEXT, accent = false)
        if (compact) {
            addView(LinearLayout(context).apply {
                gravity = Gravity.CENTER_VERTICAL
                addView(row, LayoutParams(0, WRAP_CONTENT, 1f))
                addView(prev); addView(play); addView(next)
            })
        } else {
            addView(row)
            addView(LinearLayout(context).apply {
                gravity = Gravity.CENTER
                addView(prev, LayoutParams(0, dp(48), 1f))
                addView(play, LayoutParams(0, dp(48), 1.4f).apply { marginStart = dp(8); marginEnd = dp(8) })
                addView(next, LayoutParams(0, dp(48), 1f))
            }, LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = dp(8) })
        }
        bind(null, null)
    }

    fun bind(now: Song?, cover: Bitmap?) {
        song = now
        if (now == null || now.title.isBlank()) {
            // without notification access Sam can't see or start the music: it never played, it only opened Spotify
            val allowed = ai.sam.app.media.MusicPlayer.allowed(context)
            title.text = if (allowed) "Nothing playing" else "Let Sam play your music"
            artist.text = if (allowed) "Tap to open your music" else "Tap, then allow Sam in the list"
            art.setImageResource(R.drawable.ic_music)
            art.imageTintList = ColorStateList.valueOf(TEXT)
            art.background = GradientDrawable().apply { setColor(0x26FFFFFF); cornerRadius = 14 * d }
            art.setPadding(dp(14), dp(14), dp(14), dp(14))
        } else {
            title.text = now.title
            artist.text = listOf(now.artist, now.app).filter { it.isNotBlank() }.joinToString("  ·  ")
            if (cover != null) {
                art.imageTintList = null; art.background = null; art.setPadding(0, 0, 0, 0)
                art.setImageBitmap(cover)
            } else {
                art.setImageResource(R.drawable.ic_music)
                art.imageTintList = ColorStateList.valueOf(TEXT)
                art.background = GradientDrawable().apply { setColor(0x26FFFFFF); cornerRadius = 14 * d }
                art.setPadding(dp(14), dp(14), dp(14), dp(14))
            }
        }
        val playing = now?.playing == true
        play.setImageResource(if (playing) R.drawable.ic_pause else R.drawable.ic_play)
        play.contentDescription = if (playing) "Pause" else "Play"
    }

    private fun openApp() {
        if (!ai.sam.app.media.MusicPlayer.allowed(context)) {
            runCatching { context.startActivity(Intent(android.provider.Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }
            return
        }
        val pm = context.packageManager
        val intent = song?.pkg?.takeIf { it.isNotBlank() }?.let { pm.getLaunchIntentForPackage(it) }
            ?: Intent.makeMainSelectorActivity(Intent.ACTION_MAIN, Intent.CATEGORY_APP_MUSIC)
        runCatching { context.startActivity(intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }
    }

    /** A media key, as a car's steering-wheel buttons send it: the app playing now answers. */
    private fun press(code: Int) {
        val audio = context.getSystemService(AudioManager::class.java) ?: return
        val t = SystemClock.uptimeMillis()
        audio.dispatchMediaKeyEvent(KeyEvent(t, t, KeyEvent.ACTION_DOWN, code, 0))
        audio.dispatchMediaKeyEvent(KeyEvent(t, t, KeyEvent.ACTION_UP, code, 0))
    }

    private fun button(icon: Int, description: String, code: Int, accent: Boolean) = ImageView(context).apply {
        setImageResource(icon)
        imageTintList = ColorStateList.valueOf(if (accent) INK else TEXT)
        background = GradientDrawable().apply {
            if (accent) { setColor(ACCENT); cornerRadius = 18 * d } else { setColor(0) }
        }
        val pad = dp(if (accent) 12 else 10)
        setPadding(pad, pad, pad, pad)
        contentDescription = description
        isClickable = true; isFocusable = true
        setOnClickListener { press(code) }
        layoutParams = LayoutParams(dp(if (accent) 60 else 48), dp(48)).apply { marginStart = dp(4) }
    }

    private fun dp(v: Int) = (v * d).toInt()

    private companion object {
        val TEXT = 0xFFF4F6FB.toInt()          // light, on Sam's dark glass
        val TEXT_DIM = 0xFFB8C1D9.toInt()
        val INK = 0xFF1A0E08.toInt()
        val ACCENT = 0xFFF58A3A.toInt()        // Sam's warm orange
    }
}
