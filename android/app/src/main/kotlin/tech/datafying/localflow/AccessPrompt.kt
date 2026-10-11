package tech.datafying.localflow

import android.Manifest
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.provider.Settings as SysSettings
import android.util.Log
import androidx.core.app.NotificationCompat
import androidx.core.content.ContextCompat

/**
 * "LocalFlow cannot type for you": a notification whose tap (and button) opens the Accessibility
 * settings page. Shown when a result arrives while the service is off, and on app / dot start when
 * the service was on before and is off now (Samsung switches it off after updates and restarts).
 */
object AccessPrompt {
    private const val TAG = "LocalFlow.Access"
    private const val CHANNEL_ID = "localflow_typing"
    private const val NOTIF_ID = 2

    fun show(context: Context, text: String) {
        val app = context.applicationContext
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU &&
            ContextCompat.checkSelfPermission(app, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
        ) {
            Log.i(TAG, "notifications not allowed; cannot show the accessibility prompt")
            return
        }
        try {
            val nm = app.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
            nm.createNotificationChannel(
                NotificationChannel(CHANNEL_ID, app.getString(R.string.notif_typing_channel), NotificationManager.IMPORTANCE_DEFAULT),
            )
            val open = PendingIntent.getActivity(
                app, 2,
                Intent(SysSettings.ACTION_ACCESSIBILITY_SETTINGS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
            )
            val n = NotificationCompat.Builder(app, CHANNEL_ID)
                .setSmallIcon(R.drawable.ic_stat_dot)
                .setContentTitle(app.getString(R.string.notif_typing_title))
                .setContentText(text)
                .setStyle(NotificationCompat.BigTextStyle().bigText(text))
                .setContentIntent(open)
                .addAction(0, app.getString(R.string.notif_typing_action), open)
                .setAutoCancel(true)
                .setOnlyAlertOnce(true)
                .build()
            nm.notify(NOTIF_ID, n)
        } catch (e: Exception) {
            Log.w(TAG, "could not post the accessibility prompt", e)
        }
    }

    fun cancel(context: Context) {
        try {
            (context.applicationContext.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager).cancel(NOTIF_ID)
        } catch (e: Exception) {
            Log.d(TAG, "cancel", e)
        }
    }

    /**
     * App or dot start: the service was on at some point and is off now, which on Samsung usually
     * means an update or restart switched it off. Returns true when the prompt was shown.
     */
    fun checkOnStart(context: Context): Boolean {
        val settings = Settings(context)
        if (!settings.accessWasOn || InsertionService.isEnabled(context)) return false
        Log.i(TAG, "accessibility service was on before and is off now")
        show(context, context.getString(R.string.notif_typing_text_off_again))
        return true
    }
}
