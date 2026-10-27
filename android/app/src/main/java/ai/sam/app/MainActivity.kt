package ai.sam.app

import ai.sam.app.core.SamState
import ai.sam.app.safety.SafetySection
import ai.sam.app.voice.VoiceSection
import android.Manifest
import android.annotation.SuppressLint
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.PowerManager
import android.provider.Settings
import android.view.View
import android.widget.*
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import androidx.lifecycle.lifecycleScope
import kotlinx.coroutines.launch

/** Settings: the connection, voices, SOS contacts and phone permissions, opened from the gear on Sam's main screen
 *  (CarActivity, the app's only icon). "Save and start Sam" asks for what Sam needs, starts him and goes back. */
class MainActivity : AppCompatActivity() {
    companion object {
        /** Kept for callers that opened setup from the car screen; settings always goes back to it now. */
        const val EXTRA_FROM_CAR = "from_car"
    }

    private val prefs by lazy { getSharedPreferences("sam", MODE_PRIVATE) }
    private lateinit var url: EditText
    private lateinit var token: EditText
    private lateinit var user: EditText
    private val safety = SafetySection(this)
    private val voices = VoiceSection(this) {
        Triple(url.text.toString(), token.text.toString(), user.text.toString().trim())
    }

    private val permissions = registerForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { granted ->
        if (granted.values.all { it }) startSam()
        else findViewById<TextView>(R.id.status).text = "Sam needs the microphone and location"
    }
    private val pickWallpaper = registerForActivityResult(ActivityResultContracts.PickVisualMedia()) { uri ->
        if (uri != null) lifecycleScope.launch {
            val ok = kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) { ai.sam.app.car.Wallpaper.save(this@MainActivity, uri) }
            showWallpaper(if (ok) "Your picture is the wallpaper now. At night Sam dims it." else "That picture couldn't be opened. Try another one.")
        }
    }
    private val calendar = registerForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) {
        // music next: Android shows media sessions only to an app allowed in notification access
        if (!NotificationManagerCompat.getEnabledListenerPackages(this).contains(packageName))
            startActivity(Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS))
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)
        url = findViewById(R.id.serverUrl)
        token = findViewById(R.id.accessToken)
        user = findViewById(R.id.userId)
        ai.sam.app.core.Defaults.seed(prefs)
        url.setText(prefs.getString("url", BuildConfig.DEFAULT_URL))
        token.setText(prefs.getString("token", ""))
        user.setText(ai.sam.app.core.UserId.of(prefs))

        findViewById<View>(R.id.back).setOnClickListener { save(); finish() }
        findViewById<Button>(R.id.endTrip).setOnClickListener { TripStarter.stop(this) }
        val start = findViewById<Button>(R.id.start)
        start.setOnClickListener { requestAndStart() }
        lifecycleScope.launch {
            SamState.running.collect { running ->
                findViewById<View>(R.id.endTrip).visibility = if (running) View.VISIBLE else View.GONE
                start.text = if (running) "Save and go back" else "Save and start Sam"
                findViewById<TextView>(R.id.status).text = if (running) "Sam is on" else "Sam is off"
            }
        }
        safety.bind()
        voices.bind()
        // the look of this screen: the driver's pick of three, applied at once and to rows added later
        val looks = mapOf(R.id.lookHome to "home", R.id.lookLight to "light", R.id.lookDark to "dark")
        val lookGroup = findViewById<RadioGroup>(R.id.lookGroup)
        val root = findViewById<View>(R.id.settingsRoot)
        fun showLook(look: String) {
            root.background = SettingsLook.background(this, look)
            SettingsLook.apply(root, look)
        }
        lookGroup.check(looks.entries.first { it.value == SettingsLook.current(this) }.key)
        lookGroup.setOnCheckedChangeListener { _, id ->
            val chosen = looks[id] ?: return@setOnCheckedChangeListener
            prefs.edit().putString(SettingsLook.KEY, chosen).apply()
            showLook(chosen)
        }
        showLook(SettingsLook.current(this))
        root.viewTreeObserver.addOnGlobalLayoutListener { SettingsLook.apply(root, SettingsLook.current(this)) }

        // the reading language: saved, and sent to Sam's server at once if a trip is running
        val langs = mapOf(R.id.displayHinglish to "hinglish", R.id.displayHindi to "hindi", R.id.displayEnglish to "english")
        val group = findViewById<RadioGroup>(R.id.displayGroup)
        SamState.display.value = prefs.getString("display", "hinglish") ?: "hinglish"
        group.check(langs.entries.first { it.value == SamState.display.value }.key)
        group.setOnCheckedChangeListener { _, id ->
            val chosen = langs[id] ?: return@setOnCheckedChangeListener
            prefs.edit().putString("display", chosen).apply()
            SamState.display.value = chosen
        }
        findViewById<Button>(R.id.wallpaperPick).setOnClickListener {
            pickWallpaper.launch(androidx.activity.result.PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly))
        }
        findViewById<Button>(R.id.wallpaperTurn).setOnClickListener {
            lifecycleScope.launch {
                kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) { ai.sam.app.car.Wallpaper.turn(this@MainActivity) }
                showWallpaper("Turned a quarter. Tap again to keep turning.")
            }
        }
        findViewById<Button>(R.id.wallpaperReset).setOnClickListener {
            ai.sam.app.car.Wallpaper.clear(this); showWallpaper("Back to Sam's own wallpaper.")
        }
        showWallpaper(null)
        findViewById<Button>(R.id.phoneApps).setOnClickListener {
            calendar.launch(arrayOf(Manifest.permission.READ_CALENDAR, Manifest.permission.WRITE_CALENDAR,
                Manifest.permission.READ_CONTACTS, Manifest.permission.CALL_PHONE))   // "Mummy ko call karo"
        }

        // for testing only: typed requests and the service's log, folded away
        val dev = findViewById<View>(R.id.devSection)
        val devToggle = findViewById<TextView>(R.id.devToggle)
        devToggle.setOnClickListener {
            val open = dev.visibility != View.VISIBLE
            dev.visibility = if (open) View.VISIBLE else View.GONE
            devToggle.text = if (open) "Developer ▾" else "Developer ▸"
        }
        val debug = findViewById<EditText>(R.id.debugText)
        findViewById<Button>(R.id.send).setOnClickListener {
            debug.text.toString().takeIf { it.isNotBlank() }?.let { SamState.debugText.tryEmit(it) }
            debug.setText("")
        }
        val log = findViewById<TextView>(R.id.log)
        lifecycleScope.launch { SamState.log.collect { log.text = it.asReversed().joinToString("\n") } }
    }

    private fun showWallpaper(done: String?) {
        if (SettingsLook.current(this) == "home")             // the page shows the wallpaper: follow a new one
            findViewById<View>(R.id.settingsRoot).background = SettingsLook.background(this, "home")
        val custom = ai.sam.app.car.Wallpaper.custom(this) != null
        findViewById<TextView>(R.id.wallpaperStatus).text = done
            ?: if (custom) "Your own picture, dimmed after sunset so it never glares." else "Sam's own, darker after sunset. Or choose any picture from your phone: it stays on this phone."
        findViewById<Button>(R.id.wallpaperReset).visibility = if (custom) View.VISIBLE else View.GONE
        findViewById<Button>(R.id.wallpaperTurn).visibility = if (custom) View.VISIBLE else View.GONE
    }

    override fun onResume() {
        super.onResume()
        safety.refresh()   // permissions may have changed in Settings meanwhile
    }

    private fun save() {
        prefs.edit().putString("url", url.text.toString().trim()).putString("token", token.text.toString().trim())
            .putString("user", user.text.toString().trim().ifBlank { ai.sam.app.core.UserId.of(prefs) }).apply()
    }

    private fun requestAndStart() {
        save()
        if (SamState.running.value) return finish()
        if (url.text.isBlank() || token.text.isBlank()) {
            findViewById<TextView>(R.id.status).text = "Add the server and token first"
            url.requestFocus()
            return
        }
        val needed = mutableListOf(Manifest.permission.RECORD_AUDIO, Manifest.permission.ACCESS_FINE_LOCATION)
        if (Build.VERSION.SDK_INT >= 33) needed += Manifest.permission.POST_NOTIFICATIONS
        permissions.launch(needed.toTypedArray())
    }

    @SuppressLint("BatteryLife")
    private fun startSam() {
        if (!Settings.canDrawOverlays(this)) {
            findViewById<TextView>(R.id.status).text = "Allow “Display over other apps”, then tap Start again"
            startActivity(Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, Uri.parse("package:$packageName")))
            return
        }
        val power = getSystemService(PowerManager::class.java)
        if (!power.isIgnoringBatteryOptimizations(packageName)) {
            startActivity(Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, Uri.parse("package:$packageName")))
        }
        TripStarter.start(this)
        finish()                     // back to Sam's main screen
    }
}
