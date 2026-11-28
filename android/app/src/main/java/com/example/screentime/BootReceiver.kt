package com.example.screentime

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent

/** 设备重启后恢复后台采集；仍需要用户已授予「使用情况访问权限」。 */
class BootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action == Intent.ACTION_BOOT_COMPLETED) MonitorService.start(context)
    }
}
