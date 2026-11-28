package com.example.screentime

import org.json.JSONArray
import org.json.JSONObject
import java.text.SimpleDateFormat
import java.util.Calendar
import java.util.Date
import java.util.Locale

/** 供 WebView 调用的 JS Bridge，与 Windows 端 HTTP API 保持同一契约。 */
class Api(private val db: Db) {
    private val fmt = SimpleDateFormat("yyyy-MM-dd", Locale.getDefault())

    private fun shift(day: String, delta: Int): String =
        fmt.format(Date(fmt.parse(day)!!.time + delta * 86400000L))

    private fun weekStart(day: String): String {
        val cal = Calendar.getInstance().apply {
            time = fmt.parse(day)!!
            set(Calendar.DAY_OF_WEEK, Calendar.SUNDAY)
        }
        return fmt.format(cal.time)
    }

    private fun monthEnd(month: String): String {
        val cal = Calendar.getInstance().apply {
            time = fmt.parse("$month-01")!!
            set(Calendar.DAY_OF_MONTH, getActualMaximum(Calendar.DAY_OF_MONTH))
        }
        return fmt.format(cal.time)
    }

    private fun status(): JSONObject = JSONObject().apply {
        put("running", MonitorService.instance != null)
        put("paused", MonitorService.instance?.paused ?: false)
    }

    fun getData(endpoint: String, paramsJson: String): String {
        val p = try { JSONObject(paramsJson) } catch (_: Exception) { JSONObject() }
        return try {
            when (endpoint) {
                "bootstrap" -> JSONObject().apply {
                    put("settings", db.allSettings())
                    put("range", db.dataRange())
                    put("today", db.today())
                    put("status", status())
                }.toString()
                "day" -> db.dayDetail(p.optString("date", db.today())).toString()
                "trend" -> {
                    val days = p.optInt("days", 30).coerceIn(1, 365)
                    val end = p.optString("end", db.today())
                    val start = p.optString("start", shift(end, -(days - 1)))
                    JSONObject().apply {
                        put("days", db.dailyTotals(start, end))
                        put("start", start)
                        put("end", end)
                    }.toString()
                }
                "apps" -> {
                    val end = p.optString("end", db.today())
                    val start = p.optString("start", shift(end, -6))
                    JSONObject().apply {
                        put("apps", db.appTotals(start, end))
                        put("start", start)
                        put("end", end)
                    }.toString()
                }
                "calendar" -> {
                    val month = p.optString("month", db.today().substring(0, 7))
                    JSONObject().apply {
                        put("month", month)
                        put("days", db.dailyTotals("$month-01", monthEnd(month)))
                    }.toString()
                }
                "report/day" -> db.reportDay(p.optString("date", db.today())).toString()
                "report/week" -> db.reportWeek(p.optString("start", weekStart(db.today()))).toString()
                "status" -> status().toString()
                else -> JSONObject().put("error", "unknown endpoint").toString()
            }
        } catch (e: Exception) {
            JSONObject().put("error", e.message ?: "unknown error").toString()
        }
    }

    fun postData(endpoint: String, bodyJson: String): String {
        val body = try { JSONObject(bodyJson) } catch (_: Exception) { JSONObject() }
        return try {
            when (endpoint) {
                "settings" -> {
                    val allowed = setOf("retention_days", "autostart", "poll_interval_ms", "max_session_hours")
                    body.keys().forEach { key ->
                        if (key in allowed) db.setSetting(key, body.get(key).toString())
                    }
                    if (body.has("retention_days")) db.cleanup()
                    JSONObject().put("ok", true).put("settings", db.allSettings()).toString()
                }
                "pause" -> {
                    val paused = MonitorService.instance?.togglePause() ?: false
                    JSONObject().put("ok", true).put("paused", paused).toString()
                }
                "cleanup" -> JSONObject().put("ok", true).put("removed", db.cleanup()).toString()
                else -> JSONObject().put("error", "unknown endpoint").toString()
            }
        } catch (e: Exception) {
            JSONObject().put("error", e.message ?: "unknown error").toString()
        }
    }
}
