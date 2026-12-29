package tech.datafying.localflow

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import android.util.Log
import androidx.core.app.NotificationCompat
import androidx.core.content.ContextCompat

/** Keeps the app alive while a speech model is fetched, and shows how far it is. */
class ModelService : Service() {
    companion object {
        private const val TAG = "LocalFlow.Download"
        private const val CHANNEL = "localflow_download"
        private const val ID = 3
        private const val ACTION_STOP = "stop"

        fun start(ctx: Context, model: SpeechModel, mobileData: Boolean) = ContextCompat.startForegroundService(
            ctx, Intent(ctx, ModelService::class.java).putExtra("model", model.name).putExtra("mobile", mobileData),
        )

        fun stop(ctx: Context) {
            ctx.stopService(Intent(ctx, ModelService::class.java))
        }
    }

    /** The run under way; another start or the end of the service makes it stop. */
    @Volatile private var turn = 0
    private val nm get() = getSystemService(NotificationManager::class.java)

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        val model = intent?.getStringExtra("model")?.let(SpeechModel::valueOf)
        val download = ModelDownload(applicationContext)
        if (intent?.action == ACTION_STOP || model == null) {
            SpeechModel.entries.forEach(download::cancel)
            stopSelf()
            return START_NOT_STICKY
        }
        nm.createNotificationChannel(NotificationChannel(CHANNEL, getString(R.string.model_download_title), NotificationManager.IMPORTANCE_LOW))
        try {
            val first = notification(ModelDownload.State.Loading(0, model.bytes, false))
            if (Build.VERSION.SDK_INT >= 29) startForeground(ID, first, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC) else startForeground(ID, first)
        } catch (e: Exception) {
            Log.e(TAG, "not allowed to run in the background", e)
            download.cancel(model)
            stopSelf()
            return START_NOT_STICKY
        }
        val mine = ++turn
        val mobile = intent.getBooleanExtra("mobile", false)
        Thread({
            val end = try {
                download.run(model, mobile, { turn != mine }) { if (turn == mine) nm.notify(ID, notification(it)) }
            } catch (e: Exception) {
                Log.e(TAG, "download", e)
                ModelDownload.State.Missing
            }
            Log.i(TAG, "$model: $end")
            if (turn == mine) stopSelf()
        }, "localflow-download").start()
        return START_REDELIVER_INTENT                             // when Android ends the app it goes on afterwards
    }

    private fun notification(state: ModelDownload.State): Notification {
        val open = PendingIntent.getActivity(this, 0, Intent(this, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE)
        val stop = PendingIntent.getService(this, 2, Intent(this, ModelService::class.java).setAction(ACTION_STOP), PendingIntent.FLAG_IMMUTABLE)
        val loading = state as? ModelDownload.State.Loading
        return NotificationCompat.Builder(this, CHANNEL).setSmallIcon(R.drawable.ic_stat_dot)
            .setContentTitle(getString(R.string.model_download_title))
            .setContentText(
                if (loading == null) getString(R.string.model_checking) else getString(
                    if (loading.waiting) R.string.model_waiting else R.string.model_loading,
                    ModelDownload.gigabytes(loading.done), ModelDownload.gigabytes(loading.total),
                ),
            )
            .setProgress(1000, loading?.let { (1000 * it.done / maxOf(1, it.total)).toInt() } ?: 0, loading == null)
            .setContentIntent(open).addAction(0, getString(R.string.btn_cancel_download), stop)
            .setOngoing(true).setSilent(true).setOnlyAlertOnce(true).build()
    }

    override fun onDestroy() {
        turn++
        super.onDestroy()
    }
}
