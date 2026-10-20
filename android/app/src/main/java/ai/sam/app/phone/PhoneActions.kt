package ai.sam.app.phone

import ai.sam.app.core.SamState
import ai.sam.app.net.PhoneAction
import ai.sam.app.net.PhoneResult
import ai.sam.app.safety.CallAudio
import android.Manifest
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.SearchManager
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
import android.provider.MediaStore
import android.telecom.TelecomManager
import android.view.KeyEvent
import androidx.core.app.NotificationCompat
import androidx.core.content.ContextCompat
import java.net.URLEncoder
import java.time.LocalDateTime
import java.time.ZoneId

/**
 * Sam asked the phone itself to do something: the dialer calls a contact (looked up here; contacts never leave the
 * phone), Spotify plays, the media keys pause or skip, the clock app rings the alarm even if Sam is closed, the
 * calendar keeps the event, and notes stay on this phone (the server keeps nothing). What can't be done as asked
 * comes back as a PhoneResult, for Sam to say.
 */
object PhoneActions {
    private const val SPOTIFY = "com.spotify.music"
    private val WHATSAPPS = listOf("com.whatsapp", "com.whatsapp.w4b")   // WhatsApp, WhatsApp Business
    private const val LINKS = "links"

    fun run(context: Context, a: PhoneAction): PhoneResult? {
        try {
            when (a.action) {
                "call" -> return call(context, a.who.orEmpty())
                "play" -> return play(context, a.query.orEmpty())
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
                "whatsapp" -> return whatsapp(context, a.who, a.text)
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
    private fun dial(context: Context, contact: Contact) {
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

    private fun contacts(context: Context): List<Contact> = context.contentResolver.query(
        ContactsContract.CommonDataKinds.Phone.CONTENT_URI,
        arrayOf(ContactsContract.CommonDataKinds.Phone.DISPLAY_NAME, ContactsContract.CommonDataKinds.Phone.NUMBER),
        null, null, null,
    )?.use { c ->
        buildList { while (c.moveToNext()) add(Contact(c.getString(0).orEmpty(), c.getString(1).orEmpty())) }
    } ?: emptyList()

    /** Spotify plays the best match for what they said (Android's "play from search", as voice assistants use). */
    private fun play(context: Context, query: String): PhoneResult? {
        val search = Intent(MediaStore.INTENT_ACTION_MEDIA_PLAY_FROM_SEARCH)
            .putExtra(SearchManager.QUERY, query)
            .putExtra(MediaStore.EXTRA_MEDIA_FOCUS, "vnd.android.cursor.item/*")
        val spotify = Intent(search).setPackage(SPOTIFY)
        val intent = when {
            spotify.resolveActivity(context.packageManager) != null -> spotify
            search.resolveActivity(context.packageManager) != null -> search   // another music app
            else -> return PhoneResult("play", "no_app")
        }
        start(context, intent)
        return null
    }

    /**
     * A page for later, e.g. a hotel's booking page with the dates filled in: a notification they tap when they are
     * ready, never a page thrown on the screen while they drive. They pick the room and pay there.
     */
    /**
     * Written in the phone's own WhatsApp, for them to tap Send: a notification opens the chat (or, for themselves,
     * WhatsApp's chat picker) with the message filled in. No business account; the contact is found on the phone.
     */
    private fun whatsapp(context: Context, who: String?, text: String): PhoneResult? {
        val pm = context.packageManager
        if (WHATSAPPS.none { pm.getLaunchIntentForPackage(it) != null }) return PhoneResult("whatsapp", "no_app", who.orEmpty())
        var name = ""
        val number = if (who.isNullOrBlank()) null else {
            val canRead = granted(context, Manifest.permission.READ_CONTACTS)
            when (val pick = ContactMatch.pick(who, if (canRead) contacts(context) else emptyList())) {
                is Pick.One -> { name = pick.contact.name; pick.contact.number }
                is Pick.Several -> return PhoneResult("whatsapp", "several", who, pick.names)
                Pick.None -> return PhoneResult("whatsapp", if (canRead) "no_contact" else "no_permission", who)
            }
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

    private fun linkToTap(context: Context, url: String, title: String, detail: String = "Tap to open, check and pay") {
        if (!url.startsWith("https://")) return
        val nm = context.getSystemService(NotificationManager::class.java)
        nm.createNotificationChannel(NotificationChannel(LINKS, "Pages from Sam", NotificationManager.IMPORTANCE_DEFAULT))
        val open = PendingIntent.getActivity(context, url.hashCode(),
            Intent(Intent.ACTION_VIEW, Uri.parse(url)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        nm.notify(url.hashCode(), NotificationCompat.Builder(context, LINKS)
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

    fun add(context: Context, text: String) {
        val prefs = context.getSharedPreferences("sam", Context.MODE_PRIVATE)
        val all = listOf(text) + (prefs.getString(KEY, "") ?: "").split('\n').filter { it.isNotBlank() }
        prefs.edit().putString(KEY, all.take(100).joinToString("\n") { it.replace('\n', ' ') }).apply()
    }

    fun all(context: Context): List<String> =
        (context.getSharedPreferences("sam", Context.MODE_PRIVATE).getString(KEY, "") ?: "")
            .split('\n').filter { it.isNotBlank() }
}
