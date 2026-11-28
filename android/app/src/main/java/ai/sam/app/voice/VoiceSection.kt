package ai.sam.app.voice

import ai.sam.app.R
import ai.sam.app.core.SamState
import android.Manifest
import android.annotation.SuppressLint
import android.content.pm.PackageManager
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import android.view.Gravity
import android.view.View
import android.widget.AdapterView
import android.widget.ArrayAdapter
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.RadioButton
import android.widget.RadioGroup
import android.widget.Spinner
import android.widget.TextView
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat
import androidx.lifecycle.lifecycleScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlin.math.max

/**
 * "Give Sam a voice": the person whose voice it is reads one line aloud for 12 seconds, on this phone, and Sam's
 * server checks it was that line before cloning it. Their voices are listed to use or delete. Create it as a field
 * of the activity (its permission launcher must be registered before the activity starts).
 */
class VoiceSection(
    private val activity: AppCompatActivity,
    /** The server, token and user as typed on the setup screen right now. */
    private val settings: () -> Triple<String, String, String>,
) {
    private lateinit var list: LinearLayout
    private lateinit var name: EditText
    private lateinit var relation: Spinner
    private lateinit var female: RadioButton
    private lateinit var line: TextView
    private lateinit var record: Button
    private lateinit var status: TextView
    private var lines = VoiceList()
    private var recording: Job? = null

    private val micPermission = activity.registerForActivityResult(ActivityResultContracts.RequestPermission()) { ok ->
        if (ok) startRecording() else say("Sam needs the microphone to record the voice.")
    }

    private fun api() = settings().let { (url, token, user) -> VoiceApi(url, token, user.ifBlank { ai.sam.app.core.UserId.of(activity.getSharedPreferences("sam", android.content.Context.MODE_PRIVATE)) }) }

    fun bind() {
        val root = activity.findViewById<LinearLayout>(R.id.voicesSection)
        val ctx = activity
        root.addView(TextView(ctx).apply {
            text = "Sam can talk in the voice of someone you love. They record it themselves, here: one short line, " +
                "then a few seconds of chatting. Only they can give their voice, and you can delete it any time."
            textSize = 14f; tag = "note"; setPadding(0, dp(4), 0, dp(12))
        })
        list = LinearLayout(ctx).apply { orientation = LinearLayout.VERTICAL }
        root.addView(list)
        name = EditText(ctx, null, 0, R.style.SamInput).apply {
            tag = "input"
            hint = "Whose voice? e.g. Papa"; setSingleLine(); gravity = Gravity.CENTER_VERTICAL
        }
        root.addView(name, LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, dp(56)).apply { bottomMargin = dp(10) })
        relation = Spinner(ctx).apply {
            adapter = ArrayAdapter(ctx, android.R.layout.simple_spinner_dropdown_item, VoiceApi.RELATIONS.map { "Who they are: ${it.second}" })
        }
        root.addView(relation)
        val male = RadioButton(ctx).apply { text = "He"; id = View.generateViewId(); isChecked = true }
        female = RadioButton(ctx).apply { text = "She"; id = View.generateViewId() }
        root.addView(RadioGroup(ctx).apply {
            orientation = RadioGroup.HORIZONTAL
            addView(male); addView(female)
            setOnCheckedChangeListener { _, _ -> showLine() }
        })
        relation.onItemSelectedListener = object : AdapterView.OnItemSelectedListener {
            override fun onItemSelected(p: AdapterView<*>?, v: View?, pos: Int, id: Long) {
                when (VoiceApi.RELATIONS[pos].first) {        // the obvious ones pick he/she for them
                    "papa", "bhai" -> male.isChecked = true
                    "mummy", "didi" -> female.isChecked = true
                }
                if (name.text.isBlank() && VoiceApi.RELATIONS[pos].first !in setOf("dost", "other"))
                    name.setText(VoiceApi.RELATIONS[pos].second)
            }
            override fun onNothingSelected(p: AdapterView<*>?) {}
        }
        root.addView(TextView(ctx).apply {
            text = "They read this aloud, in a quiet place:"; textSize = 14f; tag = "note"
            setPadding(0, dp(10), 0, dp(8))
        })
        // a reading card in the page's own colours (SettingsLook paints "script"): calm, roomy, easy to follow aloud
        line = TextView(ctx).apply {
            textSize = 19f
            tag = "script"
            typeface = ai.sam.app.car.SamType.body(ctx)
            setLineSpacing(dp(6).toFloat(), 1f)
            setPadding(dp(18), dp(16), dp(18), dp(16))
        }
        root.addView(line)
        record = Button(ctx, null, 0, R.style.SamButton_Accent).apply {
            tag = "primary"
            text = "Record their voice (12 s)"; gravity = Gravity.CENTER; setOnClickListener { onRecordTapped() }
        }
        root.addView(record, LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, dp(60)).apply { topMargin = dp(12) })
        status = TextView(ctx).apply {
            textSize = 15f; tag = "note"; setPadding(0, dp(10), 0, 0)
            accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE
        }
        root.addView(status)
        showLine()
        refresh()
    }

    /** Teleprompter: the words up to where a calm reader would be by now stay bright, the rest wait, dimmed. */
    private fun prompt(fraction: Float) {
        val text = line.text.toString()
        val words = Regex("\\S+").findAll(text).toList()
        if (words.isEmpty()) return
        val upTo = words[((words.size * fraction / READ_SHARE).toInt()).coerceIn(0, words.size - 1)].range.last + 1
        val dim = (line.currentTextColor and 0x00FFFFFF) or 0x59000000
        line.text = android.text.SpannableString(text).apply {
            setSpan(android.text.style.ForegroundColorSpan(dim), upTo, text.length, android.text.Spannable.SPAN_EXCLUSIVE_EXCLUSIVE)
        }
    }

    private fun showLine() {
        line.text = "“${if (female.isChecked) lines.consentLineF else lines.consentLine}”"
    }

    /** The voices this account has, from the server. */
    fun refresh() {
        activity.lifecycleScope.launch {
            val got = withContext(Dispatchers.IO) { runCatching { api().list() } }
            list.removeAllViews()
            got.onSuccess { l ->
                lines = l
                showLine()
                for (v in l.voices) list.addView(row(v, selected = l.selected == v.name.lowercase()))
            }
            // a failed list was silent, so a wrong address or token looked like "voices do nothing" (2026-11-08)
            got.onFailure { e ->
                say(when (e.message) {
                    "server said 401" -> "The access token in setup isn't right, so voices can't be added."
                    "server said 503" -> "Voices aren't set up on this server yet."
                    else -> "Couldn't reach Sam's server at ${settings().first.ifBlank { "(no address)" }}. Check the address above."
                })
            }
        }
    }

    private fun row(v: SavedVoice, selected: Boolean) = LinearLayout(activity).apply {
        orientation = LinearLayout.VERTICAL
        addView(TextView(activity).apply {
            text = v.name + if (selected) ": Sam speaks in this voice" else ""
            textSize = 18f
            tag = "body"
            typeface = ai.sam.app.car.SamType.title(activity)
        })
        val buttons = LinearLayout(activity)
        addView(buttons, LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT).apply {
            topMargin = dp(8); bottomMargin = dp(14)
        })
        setPadding(0, dp(4), 0, dp(4))
        buttons.addView(Button(activity, null, 0, R.style.SamButton_Quiet).apply {
            tag = "quiet"
            text = if (selected) "Use Sam's own voice" else "Use this voice"; gravity = Gravity.CENTER
            setOnClickListener {
                val pick = if (selected) null else v.name
                say(if (selected) "Sam speaks in his own voice again." else "Sam speaks as ${v.name} now.")
                // on a trip it switches at once; otherwise it's kept for the next one ("start a trip first" was a
                // dead end, and the voice never got picked: 2026-10-21)
                if (SamState.running.value) SamState.voiceRequests.tryEmit(pick.orEmpty())
                activity.lifecycleScope.launch {
                    val kept = withContext(Dispatchers.IO) { api().select(pick) }
                    if (!kept && !SamState.running.value) say("Couldn't reach Sam's server. Try again.")
                    delay(800); refresh()
                }
            }
        }, LinearLayout.LayoutParams(0, dp(52), 1.6f).apply { marginEnd = dp(10) })
        buttons.addView(Button(activity, null, 0, R.style.SamButton_Quiet).apply {
            tag = "quiet"
            text = "Delete"; gravity = Gravity.CENTER
            setOnClickListener {
                AlertDialog.Builder(activity).setTitle("Delete ${v.name}'s voice?")
                    .setMessage("Sam won't be able to speak in it any more. They can record it again later.")
                    .setPositiveButton("Delete") { _, _ ->
                        activity.lifecycleScope.launch {
                            val ok = withContext(Dispatchers.IO) { runCatching { api().delete(v.name) }.getOrDefault(false) }
                            say(if (ok) "${v.name}'s voice is deleted." else "Couldn't delete it just now. Try again.")
                            refresh()
                        }
                    }.setNegativeButton("Keep", null).show()
            }
        }, LinearLayout.LayoutParams(0, dp(52), 1f))
    }

    private fun onRecordTapped() {
        if (recording?.isActive == true) { recording?.cancel(); return }      // tapped again: stop early
        if (name.text.isBlank()) { say("First, whose voice is it? Type a name, like Papa."); return }
        if (SamState.running.value) { say("End the trip first: Sam is using the microphone."); return }
        if (ContextCompat.checkSelfPermission(activity, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED)
            startRecording() else micPermission.launch(Manifest.permission.RECORD_AUDIO)
    }

    @SuppressLint("MissingPermission")   // checked in onRecordTapped
    private fun startRecording() {
        val who = name.text.toString().trim()
        val rel = VoiceApi.RELATIONS[relation.selectedItemPosition].first
        val isFemale = female.isChecked
        captured = null
        recording = activity.lifecycleScope.launch {
            for (n in 3 downTo 1) { say("Get ready… $n"); record.text = "Cancel"; delay(1000) }
            val samples = ShortArray(SECONDS * RATE)
            var got = 0
            val rec = AudioRecord(MediaRecorder.AudioSource.VOICE_RECOGNITION, RATE, AudioFormat.CHANNEL_IN_MONO,
                AudioFormat.ENCODING_PCM_16BIT, max(AudioRecord.getMinBufferSize(RATE, AudioFormat.CHANNEL_IN_MONO,
                    AudioFormat.ENCODING_PCM_16BIT), RATE))
            if (rec.state != AudioRecord.STATE_INITIALIZED) {
                rec.release(); record.text = "Record their voice (12 s)"
                say("Sam couldn't open the microphone. Close any app using it, then try again.")
                return@launch                                     // captured stays null: nothing is sent
            }
            try {
                rec.startRecording()
                record.text = "Stop"
                withContext(Dispatchers.IO) {
                    while (isActive && got < samples.size) {
                        val n = rec.read(samples, got, minOf(RATE / 10, samples.size - got))
                        if (n < 0) break
                        got += n
                        val left = (samples.size - got) / RATE
                        withContext(Dispatchers.Main) {
                            val f = got.toFloat() / samples.size
                            say(if (f < READ_SHARE) "Recording… read the line. ${left + 1} s left"
                                else "Keep talking: say anything you like. ${left + 1} s left")
                            prompt(f)
                        }
                    }
                }
            } finally {
                showLine()                                            // bright again
                captured = samples.copyOf(got)
                runCatching { rec.stop() }; rec.release()
                record.text = "Record their voice (12 s)"
            }
        }
        recording?.invokeOnCompletion { upload(who, rel, isFemale) }
    }

    private var captured: ShortArray? = null

    /**
     * Every message lands under the Record button, which is often at the bottom edge of the screen: scrolled into
     * view, or recording looked like "nothing happens" (2026-10-22).
     */
    private fun say(text: CharSequence) {
        status.text = text
        status.post { status.requestRectangleOnScreen(android.graphics.Rect(0, 0, status.width, status.height), false) }
    }

    private fun upload(who: String, rel: String, isFemale: Boolean) {
        // invokeOnCompletion runs whether Stop was tapped or the 12 s ran out: what was heard so far is sent
        activity.lifecycleScope.launch {
            val samples = captured ?: return@launch      // cancelled before recording started
            if (samples.size < 5 * RATE) { say("That was too short: record at least 5 seconds."); return@launch }
            say("Checking it's the line, then making $who's voice… (about 10 s)")
            record.isEnabled = false; record.text = "Making $who's voice…"
            val result = withContext(Dispatchers.IO) { api().add(who, rel, isFemale, samples) }
            record.isEnabled = true; record.text = "Record their voice (12 s)"
            say(when (result) {
                is AddResult.Added -> "Sam speaks as $who now. Say “Hey Sam, apni awaaz mein bolo” for Sam's own voice."
                is AddResult.NotTheLine -> "Sam didn't hear the line, so nothing was kept. Read it again in a quiet place." +
                    if (result.heard.isNotBlank()) "\nHeard: “${result.heard}”" else ""
                is AddResult.Failed -> result.why
            })
            if (result is AddResult.Added) {
                // the server made it Sam's voice; a trip on now switches at once
                if (SamState.running.value) SamState.voiceRequests.tryEmit(result.name)
                name.setText(""); refresh()
            }
        }
    }

    private fun dp(v: Int) = (v * activity.resources.displayMetrics.density).toInt()

    private companion object {
        const val RATE = 16000
        const val SECONDS = 12        // Gnani refuses uploads over ~400 KB; 12 s at 16 kHz is 384 KB
        const val READ_SHARE = 0.55f  // the line is read in the first ~6.5 of the 12 seconds; then free talk
    }
}
