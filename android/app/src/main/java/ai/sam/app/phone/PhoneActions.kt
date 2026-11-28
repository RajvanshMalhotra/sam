package ai.sam.app.phone

import ai.sam.app.core.SamState
import ai.sam.app.media.MusicPlayer
import ai.sam.app.net.PhoneAction
import ai.sam.app.net.PhoneMsg
import ai.sam.app.net.PhoneResult
import ai.sam.app.net.WhatsAppTo
import ai.sam.app.safety.CallAudio
import android.Manifest
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.ContentValues
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.media.AudioManager
import android.net.Uri
import android.os.Bundle
import android.provider.AlarmClock
import android.provider.CalendarContract
import android.provider.ContactsContract
import android.telecom.TelecomManager
import android.view.KeyEvent
import androidx.core.app.NotificationCompat
import androidx.core.content.ContextCompat
import java.net.URLEncoder
import java.time.LocalDateTime
import java.time.ZoneId

/**
 * Sam asked the phone itself to do something: the dialer calls a contact (looked up here; contacts never leave the
 * phone), their music app plays, the media keys pause or skip, the clock app rings the alarm even if Sam is closed, the
 * calendar keeps the event, and notes stay on this phone (the server keeps nothing). What can't be done as asked
 * comes back as a PhoneResult, for Sam to say.
 */
object PhoneActions {
    private val WHATSAPPS = listOf("com.whatsapp", "com.whatsapp.w4b")   // WhatsApp, WhatsApp Business
    private const val LINKS = "links"

    /** [later]: what turned out not to work after all, e.g. a song that never started. */
    fun run(context: Context, a: PhoneAction, later: (PhoneMsg) -> Unit = {}): PhoneResult? {
        try {
            when (a.action) {
                "call" -> return call(context, a.who.orEmpty())
                "play" -> return MusicPlayer.play(context, a.query.orEmpty(), a.app) { later(it) }
                "pause", "resume", "next", "previous" -> mediaKey(context, a.action)
                "alarm" -> start(context, Intent(AlarmClock.ACTION_SET_ALARM)
                    .putExtra(AlarmClock.EXTRA_HOUR, a.hour ?: return null)
                    .putExtra(AlarmClock.EXTRA_MINUTES, a.minute ?: 0)
                    .putExtra(AlarmClock.EXTRA_MESSAGE, a.text.ifBlank { "Sam" })
                    .putExtra(AlarmClock.EXTRA_SKIP_UI, true))
                "timer" -> start(context, Intent(AlarmClock.ACTION_SET_TIMER)
                    .putExtra(AlarmClock.EXTRA_LENGTH, a.seconds ?: return null)
                    .putExtra(AlarmClock.EXTRA_MESSAGE, a.text.ifBlank { "Sam" })
                    .putExtra(AlarmClock.EXTRA_SKIP_UI, true))
                "calendar" -> addEvent(context, a.text, startMillis(a.start ?: return null), (a.minutes ?: 60) * 60_000L)
                "note" -> Notes.add(context, a.text)
                "open_link" -> linkToTap(context, a.url ?: return null, a.text)
                "whatsapp" -> return whatsapp(context, a.who, a.text, a.sendId, later)
                "email" -> return email(context, a.who, a.subject.orEmpty(), a.text)
                "shopping" -> ShoppingList.show(context, a.items)
            }
            SamState.log("phone: ${a.action} ${a.text}${a.who ?: ""}${a.query ?: ""}")
        } catch (e: Exception) {
            SamState.log("phone: couldn't ${a.action}: ${e.message}")
            return PhoneResult(a.action, "failed", a.who.orEmpty())
        }
        return null
    }

    private fun granted(context: Context, permission: String) =
        ContextCompat.checkSelfPermission(context, permission) == PackageManager.PERMISSION_GRANTED

    private fun call(context: Context, who: String): PhoneResult? {
        val canRead = granted(context, Manifest.permission.READ_CONTACTS)
        return when (val pick = ContactMatch.pick(who, if (canRead) contacts(context) else emptyList())) {
            is Pick.One -> { dial(context, pick.contact); null }
            is Pick.Several -> PhoneResult("call", "several", who, pick.names)
            Pick.None -> PhoneResult("call", if (canRead) "no_contact" else "no_permission", who)
        }
    }

    /** Straight through, on speaker unless a car kit or headset is connected, as SOS calls do. */
    fun dial(context: Context, contact: Contact) {
        val uri = Uri.fromParts("tel", contact.number, null)
        if (!granted(context, Manifest.permission.CALL_PHONE)) {
            start(context, Intent(Intent.ACTION_DIAL, uri))     // the dialer, filled in: one tap
            return
        }
        val speaker = !CallAudio.handsFreeConnected(context)
        context.getSystemService(TelecomManager::class.java).placeCall(
            uri, Bundle().apply { putBoolean(TelecomManager.EXTRA_START_CALL_WITH_SPEAKERPHONE, speaker) })
        SamState.log("calling ${contact.name}")
    }

    /** Who a driver calls: their starred contacts, then whoever they called or who called them lately. Empty without
     *  permission to read contacts. */
    fun favourites(context: Context, max: Int = 8): List<Contact> {
        if (!granted(context, Manifest.permission.READ_CONTACTS)) return emptyList()
        val starred = context.contentResolver.query(
            ContactsContract.CommonDataKinds.Phone.CONTENT_URI,
            arrayOf(ContactsContract.CommonDataKinds.Phone.DISPLAY_NAME, ContactsContract.CommonDataKinds.Phone.NUMBER),
            "${ContactsContract.CommonDataKinds.Phone.STARRED} = 1", null, null,
        )?.use { c -> buildList { while (c.moveToNext()) add(Contact(c.getString(0).orEmpty(), c.getString(1).orEmpty())) } }.orEmpty()
        val recent = if (!granted(context, Manifest.permission.READ_CALL_LOG)) emptyList() else runCatching {
            context.contentResolver.query(
                android.provider.CallLog.Calls.CONTENT_URI,
                arrayOf(android.provider.CallLog.Calls.CACHED_NAME, android.provider.CallLog.Calls.NUMBER),
                null, null, "${android.provider.CallLog.Calls.DATE} DESC",
            )?.use { c -> buildList { while (c.moveToNext() && size < 40) add(Contact(c.getString(0) ?: c.getString(1).orEmpty(), c.getString(1).orEmpty())) } }
        }.getOrNull().orEmpty()
        return (starred + recent).filter { it.number.isNotBlank() }
            .distinctBy { it.number.filter(Char::isDigit).takeLast(10) }.take(max)
    }

    private fun contacts(context: Context): List<Contact> = context.contentResolver.query(
        ContactsContract.CommonDataKinds.Phone.CONTENT_URI,
        arrayOf(ContactsContract.CommonDataKinds.Phone.DISPLAY_NAME, ContactsContract.CommonDataKinds.Phone.NUMBER),
        null, null, null,
    )?.use { c ->
        buildList { while (c.moveToNext()) add(Contact(c.getString(0).orEmpty(), c.getString(1).orEmpty())) }
    } ?: emptyList()

    /**
     * A page for later, e.g. a hotel's booking page with the dates filled in: a notification they tap when they are
     * ready, never a page thrown on the screen while they drive. They pick the room and pay there.
     */
    /**
     * Written in the phone's own WhatsApp, for them to tap Send: a notification opens the chat (or, for themselves,
     * WhatsApp's chat picker) with the message filled in. No business account; the contact is found on the phone.
     */
    private fun whatsapp(context: Context, who: String?, text: String, sendId: String? = null,
                         later: (PhoneMsg) -> Unit = {}): PhoneResult? {
        val pm = context.packageManager
        // Sam's own WhatsApp sends it: only the number is needed from here, and their WhatsApp app isn't
        if (sendId == null && WHATSAPPS.none { pm.getLaunchIntentForPackage(it) != null })
            return PhoneResult("whatsapp", "no_app", who.orEmpty())
        var name = ""
        val number = if (who.isNullOrBlank()) null else {
            val canRead = granted(context, Manifest.permission.READ_CONTACTS)
            when (val pick = ContactMatch.pick(who, if (canRead) contacts(context) else emptyList())) {
                is Pick.One -> { name = pick.contact.name; pick.contact.number }
                is Pick.Several -> return PhoneResult("whatsapp", "several", who, pick.names)
                Pick.None -> return PhoneResult("whatsapp", if (canRead) "no_contact" else "no_permission", who)
            }
        }
        if (sendId != null && number != null) {
            later(WhatsAppTo(sendId, number))
            SamState.log("whatsapp: number for $name sent to Sam")
            return null
        }
        linkToTap(context, waLink(number, text), if (number == null) "Your WhatsApp message from Sam" else "WhatsApp message for $name",
            "Tap to open it in WhatsApp, then tap Send")
        return null
    }

    /** wa.me with the number in international form (an Indian 10-digit number gets 91) and the text filled in. */
    fun waLink(number: String?, text: String): String {
        val digits = number.orEmpty().filter(Char::isDigit).trimStart('0')
        val intl = if (digits.length == 10) "91$digits" else digits
        return "https://wa.me/$intl?text=" + URLEncoder.encode(text, "UTF-8").replace("+", "%20")
    }

    /**
     * Written in their mail app, for them to tap Send: a notification opens it with the address, subject and message
     * filled in. A contact's address is found on the phone; for themselves the "To" is left for their mail app.
     */
    private fun email(context: Context, who: String?, subject: String, text: String): PhoneResult? {
        var name = ""
        val address = if (who.isNullOrBlank()) "" else {
            val canRead = granted(context, Manifest.permission.READ_CONTACTS)
            when (val pick = ContactMatch.pick(who, if (canRead) emails(context) else emptyList())) {
                is Pick.One -> { name = pick.contact.name; pick.contact.number }
                is Pick.Several -> return PhoneResult("email", "several", who, pick.names)
                Pick.None -> return PhoneResult("email", if (canRead) "no_contact" else "no_permission", who)
            }
        }
        val compose = Intent(Intent.ACTION_SENDTO, Uri.parse("mailto:" + Uri.encode(address)))
            .putExtra(Intent.EXTRA_SUBJECT, subject).putExtra(Intent.EXTRA_TEXT, text)
        if (compose.resolveActivity(context.packageManager) == null) return PhoneResult("email", "no_app", who.orEmpty())
        tapToOpen(context, compose, ("email:$address$subject").hashCode(),
            if (name.isEmpty()) "Your email from Sam" else "Email for $name", "Tap to open it, then tap Send")
        return null
    }

    /** Contacts with an email address, the address in place of the number. */
    private fun emails(context: Context): List<Contact> = context.contentResolver.query(
        ContactsContract.CommonDataKinds.Email.CONTENT_URI,
        arrayOf(ContactsContract.CommonDataKinds.Email.DISPLAY_NAME_PRIMARY, ContactsContract.CommonDataKinds.Email.ADDRESS),
        null, null, null,
    )?.use { c ->
        buildList { while (c.moveToNext()) add(Contact(c.getString(0).orEmpty(), c.getString(1).orEmpty())) }
    } ?: emptyList()

    private fun linkToTap(context: Context, url: String, title: String, detail: String = "Tap to open, check and pay") {
        if (!url.startsWith("https://")) return
        tapToOpen(context, Intent(Intent.ACTION_VIEW, Uri.parse(url)), url.hashCode(), title, detail)
    }

    /** A notification that opens [intent] when tapped: nothing is thrown on the screen while they drive. */
    private fun tapToOpen(context: Context, intent: Intent, id: Int, title: String, detail: String) {
        val nm = context.getSystemService(NotificationManager::class.java)
        nm.createNotificationChannel(NotificationChannel(LINKS, "Pages from Sam", NotificationManager.IMPORTANCE_DEFAULT))
        val open = PendingIntent.getActivity(context, id, intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        nm.notify(id, NotificationCompat.Builder(context, LINKS)
            .setSmallIcon(android.R.drawable.ic_menu_agenda)
            .setContentTitle(title.ifBlank { "From Sam" })
            .setContentText(detail)
            .setContentIntent(open)
            .setAutoCancel(true)
            .build())
    }

    /** To whichever app is playing (or played last), like the buttons on a headset. */
    private fun mediaKey(context: Context, action: String) {
        val code = when (action) {
            "pause" -> KeyEvent.KEYCODE_MEDIA_PAUSE
            "resume" -> KeyEvent.KEYCODE_MEDIA_PLAY
            "next" -> KeyEvent.KEYCODE_MEDIA_NEXT
            else -> KeyEvent.KEYCODE_MEDIA_PREVIOUS
        }
        val audio = context.getSystemService(AudioManager::class.java)
        audio.dispatchMediaKeyEvent(KeyEvent(KeyEvent.ACTION_DOWN, code))
        audio.dispatchMediaKeyEvent(KeyEvent(KeyEvent.ACTION_UP, code))
    }

    /** "2026-10-17T18:00" in the phone's own time zone. */
    fun startMillis(start: String, zone: ZoneId = ZoneId.systemDefault()): Long =
        LocalDateTime.parse(start).atZone(zone).toInstant().toEpochMilli()

    private fun start(context: Context, intent: Intent) =
        context.startActivity(intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))

    /** Straight into the main calendar when allowed; otherwise the calendar app opens with it filled in. */
    private fun addEvent(context: Context, title: String, begin: Long, length: Long) {
        val granted = ContextCompat.checkSelfPermission(context, Manifest.permission.WRITE_CALENDAR) ==
            PackageManager.PERMISSION_GRANTED
        val calendar = if (granted) primaryCalendar(context) else null
        if (calendar == null) {
            start(context, Intent(Intent.ACTION_INSERT, CalendarContract.Events.CONTENT_URI)
                .putExtra(CalendarContract.EXTRA_EVENT_BEGIN_TIME, begin)
                .putExtra(CalendarContract.EXTRA_EVENT_END_TIME, begin + length)
                .putExtra(CalendarContract.Events.TITLE, title))
            return
        }
        context.contentResolver.insert(CalendarContract.Events.CONTENT_URI, ContentValues().apply {
            put(CalendarContract.Events.CALENDAR_ID, calendar)
            put(CalendarContract.Events.TITLE, title)
            put(CalendarContract.Events.DTSTART, begin)
            put(CalendarContract.Events.DTEND, begin + length)
            put(CalendarContract.Events.EVENT_TIMEZONE, ZoneId.systemDefault().id)
        })
    }

    private fun primaryCalendar(context: Context): Long? = context.contentResolver.query(
        CalendarContract.Calendars.CONTENT_URI,
        arrayOf(CalendarContract.Calendars._ID, CalendarContract.Calendars.IS_PRIMARY),
        "${CalendarContract.Calendars.VISIBLE} = 1 AND ${CalendarContract.Calendars.CALENDAR_ACCESS_LEVEL} >= " +
            "${CalendarContract.Calendars.CAL_ACCESS_CONTRIBUTOR}", null, null,
    )?.use { c ->
        var first: Long? = null
        while (c.moveToNext()) {
            if (first == null) first = c.getLong(0)
            if (c.getInt(1) == 1) return@use c.getLong(0)
        }
        first
    }
}

/** Notes Sam was asked to keep: on this phone only, newest first, shown in the app. */
object Notes {
    private const val KEY = "notes"
    private const val CHANNEL = "sam_notes"   // default importance, posted silent: a low one was folded into an icon
    private const val ID = 4207

    fun add(context: Context, text: String) {
        val prefs = context.getSharedPreferences("sam", Context.MODE_PRIVATE)
        val all = listOf(text) + (prefs.getString(KEY, "") ?: "").split('\n').filter { it.isNotBlank() }
        prefs.edit().putString(KEY, all.take(100).joinToString("\n") { it.replace('\n', ' ') }).apply()
        show(context, all)
    }

    /** The latest notes in a notification, newest first: a note kept where nobody could see it was no use
     *  (2026-11-10). Silent: no sound or pop-up while they drive, but readable in full when they look. */
    private fun show(context: Context, notes: List<String>) {
        val nm = context.getSystemService(NotificationManager::class.java)
        nm.createNotificationChannel(NotificationChannel(CHANNEL, "Sam's notes", NotificationManager.IMPORTANCE_DEFAULT))
        val lines = NotificationCompat.InboxStyle().also { st -> notes.take(6).forEach { st.addLine(it) } }
        if (notes.size > 6) lines.setSummaryText("and ${notes.size - 6} more")
        nm.notify(ID, NotificationCompat.Builder(context, CHANNEL)
            .setSmallIcon(android.R.drawable.ic_menu_edit)
            .setContentTitle("Sam's notes: ${notes.size}")
            .setContentText(notes.first())
            .setStyle(lines)
            .setSilent(true)
            .setGroup(CHANNEL)
            .build())
    }

    fun all(context: Context): List<String> =
        (context.getSharedPreferences("sam", Context.MODE_PRIVATE).getString(KEY, "") ?: "")
            .split('\n').filter { it.isNotBlank() }
}
