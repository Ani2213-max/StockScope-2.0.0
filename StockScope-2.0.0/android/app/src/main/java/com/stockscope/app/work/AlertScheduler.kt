package com.stockscope.app.work

import android.Manifest
import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.Context
import android.content.pm.PackageManager
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import androidx.work.*
import com.stockscope.app.MainActivity
import com.stockscope.app.R
import com.stockscope.app.data.*
import java.util.concurrent.TimeUnit

const val CHANNEL_ID = "stockscope_alerts"

object AlertScheduler {
    private const val NAME = "stockscope_alert_check"

    fun ensureChannel(ctx: Context) {
        if (Build.VERSION.SDK_INT >= 26) {
            val mgr = ctx.getSystemService(NotificationManager::class.java)
            mgr.createNotificationChannel(NotificationChannel(CHANNEL_ID, "Research alerts", NotificationManager.IMPORTANCE_DEFAULT).apply {
                description = "Signals and price alerts you created. Analytical signals only, not trade instructions."
            })
        }
    }

    /** Checks the server's alert rules about every hour (WorkManager's practical minimum is 15 minutes). */
    fun apply(ctx: Context, enabled: Boolean) {
        val wm = WorkManager.getInstance(ctx)
        if (!enabled) { wm.cancelUniqueWork(NAME); return }
        val req = PeriodicWorkRequestBuilder<AlertWorker>(1, TimeUnit.HOURS)
            .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
            .setBackoffCriteria(BackoffPolicy.EXPONENTIAL, 15, TimeUnit.MINUTES)
            .build()
        wm.enqueueUniquePeriodicWork(NAME, ExistingPeriodicWorkPolicy.UPDATE, req)
    }
}

class AlertWorker(private val ctx: Context, params: WorkerParameters) : CoroutineWorker(ctx, params) {
    override suspend fun doWork(): Result {
        val settings = SettingsStore(ctx)
        if (!settings.backgroundAlerts) return Result.success()
        return try {
            val api = ApiClient(settings, null)
            val triggered = api.post("api/alerts/check").obj.objs("triggered")
            notify(ctx, triggered.map { (it.str("title") ?: "StockScope alert") to (it.str("body") ?: "") })
            Result.success()
        } catch (e: ApiException) {
            if (e.code in 400..499 && e.code != 429) Result.failure() else Result.retry()
        } catch (e: Exception) {
            Result.retry()
        }
    }

    companion object {
        fun notify(ctx: Context, items: List<Pair<String, String>>) {
            if (items.isEmpty()) return
            if (Build.VERSION.SDK_INT >= 33 && ContextCompat.checkSelfPermission(ctx, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) return
            AlertScheduler.ensureChannel(ctx)
            val open = android.app.PendingIntent.getActivity(
                ctx, 0, android.content.Intent(ctx, MainActivity::class.java),
                android.app.PendingIntent.FLAG_IMMUTABLE or android.app.PendingIntent.FLAG_UPDATE_CURRENT,
            )
            items.take(5).forEachIndexed { i, (title, body) ->
                val n = NotificationCompat.Builder(ctx, CHANNEL_ID)
                    .setSmallIcon(R.drawable.ic_launcher_foreground)
                    .setContentTitle(title).setContentText(body)
                    .setStyle(NotificationCompat.BigTextStyle().bigText(body + "\nAnalytical signal, not financial advice."))
                    .setContentIntent(open).setAutoCancel(true).build()
                NotificationManagerCompat.from(ctx).notify((System.currentTimeMillis() % 100000).toInt() + i, n)
            }
        }
    }
}
