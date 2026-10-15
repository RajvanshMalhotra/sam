package ai.sam.app.phone

import ai.sam.app.core.SamState
import ai.sam.app.net.PhoneAction
import android.Manifest
import android.content.ContentValues
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.provider.AlarmClock
import android.provider.CalendarContract
import androidx.core.content.ContextCompat
import java.time.LocalDateTime
import java.time.ZoneId

/**
 * Sam asked the phone's own apps to do something: the clock app rings the alarm even if Sam is closed, the
 * calendar keeps the event, and notes stay on this phone (the server keeps nothing).
 */
object PhoneActions {
    fun run(context: Context, a: PhoneAction) {
        try {
            when (a.action) {
                "alarm" -> start(context, Intent(AlarmClock.ACTION_SET_ALARM)
                    .putExtra(AlarmClock.EXTRA_HOUR, a.hour ?: return)
                    .putExtra(AlarmClock.EXTRA_MINUTES, a.minute ?: 0)
                    .putExtra(AlarmClock.EXTRA_MESSAGE, a.text.ifBlank { "Sam" })
                    .putExtra(AlarmClock.EXTRA_SKIP_UI, true))
                "timer" -> start(context, Intent(AlarmClock.ACTION_SET_TIMER)
                    .putExtra(AlarmClock.EXTRA_LENGTH, a.seconds ?: return)
                    .putExtra(AlarmClock.EXTRA_MESSAGE, a.text.ifBlank { "Sam" })
                    .putExtra(AlarmClock.EXTRA_SKIP_UI, true))
                "calendar" -> addEvent(context, a.text, startMillis(a.start ?: return), (a.minutes ?: 60) * 60_000L)
                "note" -> Notes.add(context, a.text)
            }
            SamState.log("phone: ${a.action} ${a.text}")
        } catch (e: Exception) {
            SamState.log("phone: couldn't ${a.action}: ${e.message}")
        }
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
