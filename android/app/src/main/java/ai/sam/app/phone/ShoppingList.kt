package ai.sam.app.phone

import ai.sam.app.BuildConfig
import ai.sam.app.R
import ai.sam.app.SettingsLook
import ai.sam.app.core.UserId
import ai.sam.app.voice.VoiceApi
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Bundle
import android.view.Gravity
import android.widget.Button
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import androidx.appcompat.app.AppCompatActivity
import androidx.core.app.NotificationCompat
import androidx.lifecycle.lifecycleScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.OkHttpClient
import okhttp3.Request
import java.net.URLEncoder
import java.util.concurrent.TimeUnit

/**
 * The shopping list Sam keeps while they drive ("doodh, bread aur 6 ande mangwana hai"): a quiet notification that
 * follows every change, and, tapped once they're parked, a list where each item opens in Blinkit's or Zepto's own
 * search. Nothing is ordered for them: neither takes orders from other apps.
 */
object ShoppingList {
    private const val CHANNEL = "shopping"
    private const val ID = 7301
    private const val KEY = "shopping_list"

    fun blinkit(item: String) = "https://blinkit.com/s/?q=${q(item)}"
    fun zepto(item: String) = "https://www.zeptonow.com/search?query=${q(item)}"   // opens the Zepto app when it's there
    private fun q(item: String) = URLEncoder.encode(item.trim(), "UTF-8").replace("+", "%20")

    fun items(context: Context): List<String> = prefs(context).getString(KEY, "").orEmpty().lines().filter { it.isNotBlank() }

    /** The whole list after a change; an empty one takes the notification away. */
    fun show(context: Context, items: List<String>) {
        prefs(context).edit().putString(KEY, items.joinToString("\n")).apply()
        val nm = context.getSystemService(NotificationManager::class.java)
        if (items.isEmpty()) { nm.cancel(ID); return }
        // low importance: no sound or pop-up while they drive; it's there when they look
        nm.createNotificationChannel(NotificationChannel(CHANNEL, "Shopping list", NotificationManager.IMPORTANCE_LOW))
        val open = PendingIntent.getActivity(context, ID, Intent(context, ShoppingActivity::class.java)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK), PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        val lines = NotificationCompat.InboxStyle().also { s -> items.take(6).forEach { s.addLine(it) } }
        if (items.size > 6) lines.setSummaryText("and ${items.size - 6} more")
        nm.notify(ID, NotificationCompat.Builder(context, CHANNEL)
            .setSmallIcon(android.R.drawable.ic_menu_agenda)
            .setContentTitle("Shopping list: ${items.size} ${if (items.size == 1) "thing" else "things"}")
            .setContentText("Tap to order in Blinkit or Zepto")
            .setStyle(lines)
            .setContentIntent(open)
            .setOnlyAlertOnce(true)
            // its own group: bundled with "Sam is riding with you", a tap opened Sam's screen, not the list
            .setGroup(CHANNEL)
            .build())
    }

    /** Bought: off the phone and off Sam's server, so "list mein kya hai" doesn't bring it back. */
    fun clear(context: Context): Boolean {
        show(context, emptyList())
        val p = prefs(context)
        val base = VoiceApi.httpBase(p.getString("url", BuildConfig.DEFAULT_URL).orEmpty()) ?: return false
        val url = "$base/shopping".toHttpUrlOrNull()?.newBuilder()?.addQueryParameter("user_id", UserId.of(p))?.build()
            ?: return false
        return try {
            OkHttpClient.Builder().callTimeout(15, TimeUnit.SECONDS).build().newCall(Request.Builder().url(url)
                .header("Authorization", "Bearer ${p.getString("token", "").orEmpty().trim()}").delete().build())
                .execute().use { it.isSuccessful }
        } catch (e: java.io.IOException) { false }
    }

    private fun prefs(context: Context) = context.getSharedPreferences("sam", Context.MODE_PRIVATE)
}

/** The list, opened from its notification once they're parked: each thing one tap from Blinkit or Zepto. */
class ShoppingActivity : AppCompatActivity() {
    private val d by lazy { resources.displayMetrics.density }
    private lateinit var root: LinearLayout

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(px(16), px(24), px(16), px(24))
        }
        setContentView(ScrollView(this).apply { addView(root); isFillViewport = true })
        render()
    }

    override fun onResume() { super.onResume(); render() }

    private fun render() {
        root.removeAllViews()
        val items = ShoppingList.items(this)
        root.addView(TextView(this).apply {
            text = "Shopping list"; textSize = 26f; tag = "header"
            typeface = ai.sam.app.car.SamType.title(this@ShoppingActivity)
        })
        root.addView(TextView(this).apply {
            text = if (items.isEmpty()) "Nothing on it. While you drive, say “Hey Sam, doodh aur bread mangwana hai”."
                   else "Tap a shop to find each thing there and add it to your cart."
            textSize = 15f; tag = "header"; alpha = 0.9f; setPadding(0, px(6), 0, px(14))   // on the page, like the title
        })
        for (item in items) root.addView(row(item))
        if (items.isNotEmpty()) root.addView(Button(this, null, 0, R.style.SamButton_Quiet).apply {
            text = "Bought everything: clear the list"; tag = "quiet"; gravity = Gravity.CENTER
            setOnClickListener {
                isEnabled = false
                lifecycleScope.launch {
                    withContext(Dispatchers.IO) { ShoppingList.clear(this@ShoppingActivity) }
                    render()
                }
            }
        }, LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, px(54)).apply { topMargin = px(18) })
        val look = SettingsLook.current(this)
        (root.parent as? android.view.View)?.background = SettingsLook.background(this, look)
        SettingsLook.apply(root, look)
    }

    private fun row(item: String) = LinearLayout(this).apply {
        orientation = LinearLayout.VERTICAL; tag = "card"
        setPadding(px(16), px(12), px(16), px(12))
        addView(TextView(context).apply { text = item; textSize = 19f; tag = "title" })
        val shops = LinearLayout(context).apply { gravity = Gravity.START }
        for ((name, link) in listOf("Blinkit" to ShoppingList.blinkit(item), "Zepto" to ShoppingList.zepto(item))) {
            shops.addView(Button(context, null, 0, R.style.SamButton_Quiet).apply {
                text = name; tag = "quiet"; gravity = Gravity.CENTER
                setOnClickListener { startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(link))) }
            }, LinearLayout.LayoutParams(0, px(48), 1f).apply { marginEnd = px(8); topMargin = px(8) })
        }
        addView(shops)
        layoutParams = LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT)
            .apply { bottomMargin = px(10) }
    }

    private fun px(v: Int) = (v * d).toInt()
}
