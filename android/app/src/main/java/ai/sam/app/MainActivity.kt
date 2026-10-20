package ai.sam.app

import ai.sam.app.car.CarActivity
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

class MainActivity : AppCompatActivity() {
    companion object {
        /** Opened from the car screen for the one-time setup: once Sam starts, go back to it. */
        const val EXTRA_FROM_CAR = "from_car"
    }

    private val modes = listOf("simple", "trip", "date")
    private val prefs by lazy { getSharedPreferences("sam", MODE_PRIVATE) }
    private lateinit var url: EditText
    private lateinit var token: EditText
    private lateinit var user: EditText
    private lateinit var mode: Spinner
    private val safety = SafetySection(this)
    private val voices = VoiceSection(this) {
        Triple(url.text.toString(), token.text.toString(), user.text.toString().trim())
    }

    private val permissions = registerForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { granted ->
        if (granted.values.all { it }) startSam() else SamState.log("permissions denied: $granted")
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
        mode = findViewById(R.id.mode)
        url.setText(prefs.getString("url", BuildConfig.DEFAULT_URL))
        token.setText(prefs.getString("token", ""))
        user.setText(prefs.getString("user", "driver"))
        mode.adapter = ArrayAdapter(this, android.R.layout.simple_spinner_dropdown_item, modes)
        mode.setSelection(modes.indexOf(prefs.getString("mode", "simple")).coerceAtLeast(0))
        mode.onItemSelectedListener = object : AdapterView.OnItemSelectedListener {
            override fun onItemSelected(p: AdapterView<*>?, v: View?, pos: Int, id: Long) {
                if (SamState.running.value && modes[pos] != SamState.mode.value) SamState.modeRequests.tryEmit(modes[pos])
            }
            override fun onNothingSelected(p: AdapterView<*>?) {}
        }

        findViewById<Button>(R.id.start).setOnClickListener { requestAndStart() }
        findViewById<Button>(R.id.carScreen).setOnClickListener { startActivity(Intent(this, CarActivity::class.java)) }
        findViewById<Button>(R.id.stop).setOnClickListener { stopService(Intent(this, SamService::class.java)) }
        val mute = findViewById<Button>(R.id.mute)
        mute.setOnClickListener { SamState.muted.value = !SamState.muted.value }
        lifecycleScope.launch { SamState.muted.collect { mute.text = if (it) "Unmute" else "Mute" } }
        safety.bind()
        voices.bind()
        findViewById<Button>(R.id.phoneApps).setOnClickListener {
            calendar.launch(arrayOf(Manifest.permission.READ_CALENDAR, Manifest.permission.WRITE_CALENDAR,
                Manifest.permission.READ_CONTACTS, Manifest.permission.CALL_PHONE))   // "Mummy ko call karo"
        }
        val debug = findViewById<EditText>(R.id.debugText)
        findViewById<Button>(R.id.send).setOnClickListener {
            debug.text.toString().takeIf { it.isNotBlank() }?.let { SamState.debugText.tryEmit(it) }
            debug.setText("")
        }

        val status = findViewById<TextView>(R.id.status)
        val log = findViewById<TextView>(R.id.log)
        lifecycleScope.launch { SamState.log.collect { log.text = it.asReversed().joinToString("\n") } }
        lifecycleScope.launch {
            SamState.mode.collect { m ->
                status.text = "Mode: $m"
                mode.setSelection(modes.indexOf(m).coerceAtLeast(0))
            }
        }
    }

    override fun onResume() {
        super.onResume()
        safety.refresh()   // permissions may have changed in Settings meanwhile
    }

    private fun requestAndStart() {
        prefs.edit().putString("url", url.text.toString()).putString("token", token.text.toString())
            .putString("user", user.text.toString())
            .putString("mode", modes[mode.selectedItemPosition]).apply()
        val needed = mutableListOf(Manifest.permission.RECORD_AUDIO, Manifest.permission.ACCESS_FINE_LOCATION)
        if (Build.VERSION.SDK_INT >= 33) needed += Manifest.permission.POST_NOTIFICATIONS
        permissions.launch(needed.toTypedArray())
    }

    @SuppressLint("BatteryLife")
    private fun startSam() {
        if (!Settings.canDrawOverlays(this)) {
            SamState.log("allow 'Display over other apps' so Sam can open Maps, then tap Start again")
            startActivity(Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, Uri.parse("package:$packageName")))
            return
        }
        val power = getSystemService(PowerManager::class.java)
        if (!power.isIgnoringBatteryOptimizations(packageName)) {
            startActivity(Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, Uri.parse("package:$packageName")))
        }
        val intent = Intent(this, SamService::class.java)
            .putExtra(SamService.EXTRA_URL, url.text.toString().trim())
            .putExtra(SamService.EXTRA_TOKEN, token.text.toString().trim())
            .putExtra(SamService.EXTRA_USER, user.text.toString().trim().ifBlank { "driver" })
            .putExtra(SamService.EXTRA_MODE, modes[mode.selectedItemPosition])
        ContextCompat.startForegroundService(this, intent)
        if (getIntent().getBooleanExtra(EXTRA_FROM_CAR, false)) finish()
    }
}
