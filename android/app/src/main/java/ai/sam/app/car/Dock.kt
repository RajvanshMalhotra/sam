package ai.sam.app.car

import ai.sam.app.R
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.content.res.ColorStateList
import android.graphics.drawable.Drawable
import android.graphics.drawable.GradientDrawable
import android.net.Uri
import android.view.Gravity
import android.view.View
import android.widget.ImageView
import android.widget.LinearLayout
import androidx.appcompat.app.AlertDialog

/** The driver's apps, in the order they chose: package names kept in the "sam" prefs, defaults filled from the phone. */
object RailApps {
    const val KEY = "rail_apps"
    const val DIALER = "@dialer"            // the phone's own dialer, whichever app that is
    const val MAX = 6

    fun parse(saved: String?): List<String>? =
        saved?.split(',')?.map { it.trim() }?.filter { it.isNotEmpty() }?.distinct()?.take(MAX)

    fun join(apps: List<String>): String = apps.distinct().take(MAX).joinToString(",")

    /** Maps first (where the drive happens), then the phone, then music: Spotify when it's there, else the phone's player. */
    fun defaults(installed: (String) -> Boolean, musicApp: () -> String?): List<String> = listOfNotNull(
        "com.google.android.apps.maps".takeIf(installed),
        DIALER,
        if (installed("com.spotify.music")) "com.spotify.music" else musicApp(),
    )
}

/**
 * The dock, as on a desktop: Sam at the top, the driver's own apps under him, and "Show apps" at the foot to add one.
 * The same dock sits on Sam's desktop and, over Google Maps or any app, behind a handle on the screen's edge.
 * On the desktop a long press takes an app off; over other apps it only opens them.
 */
class Dock(
    context: Context,
    private val editable: Boolean,
    private val onSam: () -> Unit,
    private val onOpened: () -> Unit = {},
    /** Ends the trip; shown at the dock's foot only while Sam runs (Sam's own desktop, not over other apps). */
    private val onEndTrip: (() -> Unit)? = null,
    /** Along the foot of an upright screen instead of down its side. */
    private val horizontal: Boolean = false,
    /** On Sam's own screen the map is right there: its Maps icon shows it instead of leaving for Google Maps. */
    private val onMaps: (() -> Unit)? = null,
    /** On Sam's dark glass: light icons and dividers. */
    private val onDark: Boolean = false,
    /** Sam's own screen takes an app first (music plays behind it, calls open in Sam's card); true when it did. */
    private val inSam: ((app: String, pkg: String) -> Boolean)? = null,
) : LinearLayout(context) {
    private val prefs = context.getSharedPreferences("sam", Context.MODE_PRIVATE)
    private val pm = context.packageManager
    private val d = resources.displayMetrics.density
    val sam = SamAtom(context).apply { onDark = this@Dock.onDark }

    init {
        orientation = if (horizontal) HORIZONTAL else VERTICAL
        gravity = if (horizontal) Gravity.CENTER_VERTICAL else Gravity.CENTER_HORIZONTAL
        background = GradientDrawable().apply { setColor(SURFACE); cornerRadius = 28 * d; setStroke((1 * d).toInt(), 0x33000000) }
        setPadding((6 * d).toInt(), (8 * d).toInt(), (6 * d).toInt(), (8 * d).toInt())
        elevation = 12 * d
        contentDescription = "Dock"
        render()
    }

    private fun apps(): List<String> = RailApps.parse(prefs.getString(RailApps.KEY, null))
        ?: RailApps.defaults(::installed, ::musicApp).also { save(it) }

    private fun save(apps: List<String>) = prefs.edit().putString(RailApps.KEY, RailApps.join(apps)).apply()

    private fun installed(pkg: String) = try { pm.getPackageInfo(pkg, 0); true } catch (e: PackageManager.NameNotFoundException) { false }

    private fun musicApp(): String? = pm.resolveActivity(Intent.makeMainSelectorActivity(Intent.ACTION_MAIN, Intent.CATEGORY_APP_MUSIC), 0)
        ?.activityInfo?.packageName?.takeIf { it != "android" }

    private fun dialer(): String? = pm.resolveActivity(Intent(Intent.ACTION_DIAL, Uri.parse("tel:")), 0)?.activityInfo?.packageName

    fun render() {
        removeAllViews()
        sam.isClickable = true; sam.isFocusable = true
        sam.setOnClickListener { onSam() }
        (sam.parent as? LinearLayout)?.removeView(sam)
        addView(sam, LayoutParams((56 * d).toInt(), (56 * d).toInt()))
        addView(divider())
        for (app in apps()) {
            val pkg = if (app == RailApps.DIALER) dialer() ?: continue else app
            val (label, icon) = try { pm.getApplicationLabel(pm.getApplicationInfo(pkg, 0)).toString() to pm.getApplicationIcon(pkg) }
                catch (e: PackageManager.NameNotFoundException) { continue }
            val name = if (app == RailApps.DIALER) "Phone" else label
            addView(slot(icon, "Open $name") { launch(app, pkg) }.apply {
                if (editable) setOnLongClickListener { remove(app, name); true }
            })
        }
        if (editable && apps().size < RailApps.MAX) {
            addView(divider())
            addView(slot(null, "Show apps: add one to the dock") { pick() })
        }
        if (onEndTrip != null && ai.sam.app.core.SamState.running.value) {
            addView(divider())
            addView(slot(null, "End trip", icon2 = R.drawable.ic_stop) { onEndTrip.invoke() })
        }
    }

    private fun divider() = View(context).apply { setBackgroundColor(if (onDark) 0x33FFFFFF else 0x26000000) }.also {
        it.layoutParams = if (horizontal) LayoutParams((1 * d).toInt(), (28 * d).toInt()).apply { marginStart = (6 * d).toInt(); marginEnd = (6 * d).toInt() }
            else LayoutParams((28 * d).toInt(), (1 * d).toInt()).apply { topMargin = (6 * d).toInt(); bottomMargin = (6 * d).toInt() }
    }

    private fun slot(icon: Drawable?, description: String, icon2: Int = R.drawable.ic_apps, onTap: () -> Unit): View = ImageView(context).apply {
        if (icon != null) setImageDrawable(icon) else {
            setImageResource(icon2)
            imageTintList = ColorStateList.valueOf(if (onDark) 0xFFF4F6FB.toInt() else 0xFF15121A.toInt())
        }
        val pad = ((if (icon == null) 14 else 6) * d).toInt()
        setPadding(pad, pad, pad, pad)
        background = GradientDrawable().apply { cornerRadius = 16 * d; setColor(0) }
        contentDescription = description
        isClickable = true; isFocusable = true
        setOnClickListener { onTap() }
        layoutParams = LayoutParams((60 * d).toInt(), (60 * d).toInt()).apply {
            if (horizontal) { marginStart = (2 * d).toInt(); marginEnd = (2 * d).toInt() } else { topMargin = (2 * d).toInt(); bottomMargin = (2 * d).toInt() }
        }
    }

    private fun launch(app: String, pkg: String) {
        if (pkg == MAPS && onMaps != null) return onMaps.invoke()
        if (inSam?.invoke(app, pkg) == true) return
        val intent = if (app == RailApps.DIALER) Intent(Intent.ACTION_DIAL) else pm.getLaunchIntentForPackage(pkg) ?: return
        context.startActivity(intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        onOpened()
    }

    private fun remove(app: String, label: String) {
        AlertDialog.Builder(context).setTitle("Take $label off the dock?")
            .setMessage("It stays on your phone. Add it back with Show apps.")
            .setPositiveButton("Take it off") { _, _ -> save(apps() - app); render() }
            .setNegativeButton("Keep it", null).show()
    }

    /** Every app the phone can open, by name, to add one. */
    private fun pick() {
        val have = apps().toSet()
        val choices = pm.queryIntentActivities(Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER), 0)
            .map { it.activityInfo.packageName to it.loadLabel(pm).toString() }
            .filter { (pkg, _) -> pkg !in have && pkg != context.packageName }
            .distinctBy { it.first }.sortedBy { it.second.lowercase() }
        if (choices.isEmpty()) return
        AlertDialog.Builder(context).setTitle("Add an app to the dock")
            .setItems(choices.map { it.second }.toTypedArray()) { _, i -> save(apps() + choices[i].first); render() }
            .setNegativeButton("Cancel", null).show()
    }

    companion object {
        const val MAPS = "com.google.android.apps.maps"
        val SURFACE = 0xF5FFFFFF.toInt()      // over other apps there's no wallpaper to frost: near-white; on Sam's desktop it's glass
    }
}
