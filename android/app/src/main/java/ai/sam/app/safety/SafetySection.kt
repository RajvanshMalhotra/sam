package ai.sam.app.safety

import ai.sam.app.R
import ai.sam.app.core.SamState
import android.app.Activity
import android.content.ActivityNotFoundException
import android.content.Intent
import android.provider.ContactsContract
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.TextView
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatActivity

/**
 * The main screen's SOS part: the SOS button, the emergency-contact list (add from the contacts picker
 * or by typing, remove) and the permission prompt. Create it as a field of the activity so its result
 * launchers are registered before the activity starts.
 */
class SafetySection(private val activity: AppCompatActivity) {
    private val contacts by lazy { EmergencyContacts.of(activity) }
    private lateinit var list: LinearLayout
    private lateinit var status: TextView

    private val permissions = activity.registerForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) {
        refresh()
    }

    // The picker hands back one phone row with a temporary read grant: no READ_CONTACTS needed
    private val picker = activity.registerForActivityResult(ActivityResultContracts.StartActivityForResult()) { result ->
        val uri = result.data?.data
        if (result.resultCode != Activity.RESULT_OK || uri == null) return@registerForActivityResult
        val cols = arrayOf(ContactsContract.CommonDataKinds.Phone.DISPLAY_NAME, ContactsContract.CommonDataKinds.Phone.NUMBER)
        try {
            activity.contentResolver.query(uri, cols, null, null, null)?.use {
                if (it.moveToFirst()) add(it.getString(0).orEmpty(), it.getString(1).orEmpty())
            }
        } catch (e: Exception) {
            SamState.log("couldn't read the picked contact: ${e.message}")
        }
    }

    fun bind() {
        list = activity.findViewById(R.id.contactsList)
        status = activity.findViewById(R.id.safetyStatus)
        activity.findViewById<Button>(R.id.sos).setOnClickListener { Sos.trigger(activity, "button") }
        val number = activity.findViewById<EditText>(R.id.contactNumber)
        activity.findViewById<Button>(R.id.addNumber).setOnClickListener {
            add("", number.text.toString())
            number.setText("")
        }
        activity.findViewById<Button>(R.id.pickContact).setOnClickListener {
            try {
                picker.launch(Intent(Intent.ACTION_PICK, ContactsContract.CommonDataKinds.Phone.CONTENT_URI))
            } catch (e: ActivityNotFoundException) {
                status.text = "No contacts app found: type the number instead."
            }
        }
        activity.findViewById<Button>(R.id.safetyPermissions).setOnClickListener { askForPermissions() }
        val prefs = SafetyPrefs(activity)
        val language = activity.findViewById<Button>(R.id.familyLanguage)
        fun showLanguage() {
            language.text = "Family's language: " + (SosText.LANGUAGES.firstOrNull { it.first == prefs.familyLanguage }?.second ?: "हिन्दी")
        }
        showLanguage()
        language.setOnClickListener {          // one tap: the next language
            val codes = SosText.LANGUAGES.map { it.first }
            prefs.familyLanguage = codes[(codes.indexOf(prefs.familyLanguage) + 1) % codes.size]
            showLanguage()
        }
        val blood = activity.findViewById<EditText>(R.id.bloodGroup)
        blood.setText(prefs.bloodGroup)
        blood.setOnFocusChangeListener { _, focused -> if (!focused) prefs.bloodGroup = blood.text.toString() }
        // the demo and a first try: the real voice check, as after a crash; "I'm OK" or a voice stops it
        activity.findViewById<Button>(R.id.testCrash).setOnClickListener {
            prefs.bloodGroup = blood.text.toString()
            Sos.crashCheck(activity)
        }
        refresh()
    }

    fun refresh() {
        list.removeAllViews()
        for (c in contacts.all()) {
            val row = LinearLayout(activity).apply { orientation = LinearLayout.HORIZONTAL }
            row.addView(TextView(activity).apply {
                text = if (c.name == c.number) c.number else "${c.name}  ${c.number}"
                layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
            })
            row.addView(Button(activity).apply {
                text = "Remove"
                setOnClickListener { contacts.remove(c.number); refresh() }
            })
            list.addView(row)
        }
        val saved = contacts.all().size
        val lines = mutableListOf(
            if (saved == 0) "Add at least one emergency contact for SOS."
            else "SOS ready for $saved contact(s). During a trip, their calls are answered for you.")
        lines += SafetyPermissions.gaps(activity)
        status.text = lines.joinToString("\n")
        activity.findViewById<Button>(R.id.safetyPermissions).isEnabled = SafetyPermissions.missing(activity).isNotEmpty()
    }

    private fun add(name: String, number: String) {
        val first = contacts.all().isEmpty()
        if (!contacts.add(EmergencyContact(name, number))) {
            status.text = "That number is empty or already saved."
            return
        }
        refresh()
        if (first) askForPermissions()   // the first contact is when SOS starts to matter
    }

    /** One plain sentence per permission, then Android's own prompt. Refusing is fine: SOS falls back to one-tap screens. */
    private fun askForPermissions() {
        val missing = SafetyPermissions.missing(activity)
        if (missing.isEmpty()) return
        AlertDialog.Builder(activity)
            .setTitle("Permissions for SOS")
            .setMessage(missing.joinToString("\n\n") { SafetyPermissions.WHY.getValue(it) })
            .setPositiveButton("Continue") { _, _ -> permissions.launch(missing.toTypedArray()) }
            .setNegativeButton("Not now") { _, _ -> refresh() }
            .show()
    }
}
