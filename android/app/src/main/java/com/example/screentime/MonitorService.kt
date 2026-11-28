package com.example.screentime

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.app.usage.UsageEvents
import android.app.usage.UsageStatsManager
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.os.Build
import android.os.Handler
import android.os.HandlerThread
import android.os.IBinder

/** 前台服务：轮询前台应用事件，按屏幕亮灭与安全桌面状态切分会话。 */
class MonitorService : Service() {
    private lateinit var db: Db
    private lateinit var usage: UsageStatsManager
    private var worker: HandlerThread? = null
    private var handler: Handler? = null
    private var screenOn = true
    private var lastCheck = 0L
    private var currentKey: String? = null
    private var currentLabel: String? = null
    private var currentDay: String? = null
    private var sessionStart = 0L

    @Volatile
    var paused = false
        private set

    private val screenReceiver = object : BroadcastReceiver() {
        override fun onReceive(context: Context, intent: Intent) {
            when (intent.action) {
                Intent.ACTION_SCREEN_ON -> screenOn = true
                Intent.ACTION_SCREEN_OFF -> screenOn = false
            }
        }
    }

    companion object {
        const val CHANNEL_ID = "screen_time_monitor"
        const val ACTION_TOGGLE = "com.example.screentime.TOGGLE_PAUSE"

        @Volatile
        var instance: MonitorService? = null

        fun start(context: Context) {
            val intent = Intent(context, MonitorService::class.java)
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) context.startForegroundService(intent)
            else context.startService(intent)
        }
    }

    override fun onCreate() {
        super.onCreate()
        instance = this
        db = Db(this)
        db.recover()
        usage = getSystemService(Context.USAGE_STATS_SERVICE) as UsageStatsManager
        db.openSession()?.let { (key, label, start) ->
            currentKey = key
            currentLabel = label
            sessionStart = start
            currentDay = db.dayOf(start)
        }
        createChannel()
        startForeground(1, buildNotification())
        registerReceiver(screenReceiver, IntentFilter(Intent.ACTION_SCREEN_ON).apply {
            addAction(Intent.ACTION_SCREEN_OFF)
        })
        worker = HandlerThread("screen-time-worker").apply { start() }
        handler = Handler(worker!!.looper)
        lastCheck = System.currentTimeMillis() / 1000L - 60L
        handler?.post(tick)
    }

    private fun createChannel() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return
        val channel = NotificationChannel(CHANNEL_ID, "使用时长记录", NotificationManager.IMPORTANCE_LOW)
        channel.description = "后台持续记录前台应用使用时长"
        (getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager)
            .createNotificationChannel(channel)
    }

    private fun buildNotification(): Notification {
        val builder = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            Notification.Builder(this, CHANNEL_ID)
        } else {
            @Suppress("DEPRECATION")
            Notification.Builder(this)
        }
        return builder
            .setSmallIcon(R.drawable.ic_stat_clock)
            .setContentTitle("屏幕使用时长监视器")
            .setContentText(if (paused) "已暂停记录" else "正在记录前台应用使用时长")
            .setOngoing(true)
            .setContentIntent(PendingIntent.getActivity(
                this, 0, Intent(this, MainActivity::class.java),
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
            ))
            .build()
    }

    private val tick = object : Runnable {
        override fun run() {
            try { step() } catch (_: Exception) {}
            val interval = db.setting("poll_interval_ms", "5000").toLong().coerceAtLeast(1000L)
            handler?.postDelayed(this, interval)
        }
    }

    private fun labelFor(pkg: String): String = try {
        val info = packageManager.getApplicationInfo(pkg, 0)
        packageManager.getApplicationLabel(info).toString()
    } catch (_: Exception) {
        pkg.substringAfterLast('.').replaceFirstChar { it.uppercase() }
    }

    private fun step() {
        val now = System.currentTimeMillis() / 1000L
        val day = db.today()

        if (paused || !screenOn) {
            if (currentKey != null) {
                db.closeSession(now)
                currentKey = null
            }
            currentDay = day
            lastCheck = now
            return
        }

        var resumedPackage: String? = null
        val events = usage.queryEvents(lastCheck * 1000L, now * 1000L)
        val event = UsageEvents.Event()
        while (events.hasNextEvent()) {
            events.getNextEvent(event)
            when (event.eventType) {
                UsageEvents.Event.ACTIVITY_RESUMED -> resumedPackage = event.packageName
                UsageEvents.Event.SCREEN_INTERACTIVE -> screenOn = true
                UsageEvents.Event.SCREEN_NON_INTERACTIVE -> screenOn = false
            }
        }
        lastCheck = now

        val appKey = resumedPackage ?: currentKey ?: "unknown"
        val label = if (appKey == currentKey) currentLabel ?: labelFor(appKey) else labelFor(appKey)

        // 跨零点切分：上一天闭合到 23:59:59
        if (currentDay != null && day != currentDay) {
            db.closeSession(db.dayEnd(currentDay!!))
            currentKey = null
            currentDay = day
        }

        val maxHours = db.setting("max_session_hours", "8").toIntOrNull() ?: 8
        if (currentKey != null && now - sessionStart >= maxHours * 3600L) {
            db.closeSession(now)
            currentKey = null
        }

        if (appKey != currentKey) {
            db.switchSession(appKey, label, now)
            currentKey = appKey
            currentLabel = label
            sessionStart = now
            currentDay = day
        } else {
            db.heartbeat(now)
        }
    }

    fun togglePause(): Boolean {
        paused = !paused
        if (paused && currentKey != null) {
            db.closeSession(System.currentTimeMillis() / 1000L)
            currentKey = null
        }
        (getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager)
            .notify(1, buildNotification())
        return paused
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_TOGGLE) togglePause()
        return START_STICKY
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onDestroy() {
        db.closeSession(System.currentTimeMillis() / 1000L)
        try { unregisterReceiver(screenReceiver) } catch (_: Exception) {}
        handler?.removeCallbacksAndMessages(null)
        worker?.quit()
        instance = null
        super.onDestroy()
    }
}
