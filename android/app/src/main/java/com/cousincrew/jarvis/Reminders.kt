package com.cousincrew.jarvis

import android.app.AlarmManager
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent

/** Reminders are saved as "millis<TAB>text" so they can be rescheduled after a restart. */
class Reminders : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val entry = intent.getStringExtra("entry")
        if (entry == null) {  // the device restarted, or the app was updated
            saved(context).forEach { schedule(context, it) }
            return
        }
        val manager = context.getSystemService(NotificationManager::class.java)
        manager.createNotificationChannel(NotificationChannel("reminders", "Reminders", NotificationManager.IMPORTANCE_HIGH))
        val open = PendingIntent.getActivity(context, 0, Intent(context, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE)
        manager.notify(entry.hashCode(), Notification.Builder(context, "reminders")
            .setSmallIcon(R.drawable.ic_jarvis).setContentTitle("Jarvis reminder")
            .setContentText(entry.substringAfter('\t')).setContentIntent(open).setAutoCancel(true).build())
        save(context, saved(context) - entry)
    }

    companion object {
        private fun prefs(context: Context) = context.getSharedPreferences("jarvis", Context.MODE_PRIVATE)
        private fun saved(context: Context): Set<String> = prefs(context).getStringSet("reminders", emptySet())!!.toSet()
        private fun save(context: Context, all: Set<String>) = prefs(context).edit().putStringSet("reminders", all).apply()

        private fun schedule(context: Context, entry: String) {
            val intent = Intent(context, Reminders::class.java).setAction(entry).putExtra("entry", entry)
            val pending = PendingIntent.getBroadcast(context, 0, intent, PendingIntent.FLAG_IMMUTABLE)
            context.getSystemService(AlarmManager::class.java)
                .setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, entry.substringBefore('\t').toLong(), pending)
        }

        fun list(context: Context) = saved(context)
            .map { it.substringBefore('\t').toLong() to it.substringAfter('\t') }
            .filter { it.first > System.currentTimeMillis() }.sortedBy { it.first }

        fun cancel(context: Context, reminder: Pair<Long, String>) {
            val entry = "${reminder.first}\t${reminder.second}"
            val intent = Intent(context, Reminders::class.java).setAction(entry)
            val pending = PendingIntent.getBroadcast(context, 0, intent, PendingIntent.FLAG_IMMUTABLE)
            context.getSystemService(AlarmManager::class.java).cancel(pending)
            save(context, saved(context) - entry)
        }

        fun add(context: Context, time: Long, text: String) {
            val entry = "$time\t$text"
            save(context, saved(context) + entry)
            schedule(context, entry)
        }
    }
}
