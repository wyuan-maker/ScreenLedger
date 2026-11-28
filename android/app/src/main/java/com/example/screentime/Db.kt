package com.example.screentime

import android.content.Context
import android.database.Cursor
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteOpenHelper
import android.graphics.Color
import org.json.JSONArray
import org.json.JSONObject
import java.security.MessageDigest
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/** Android 端本地存储：与 Windows 端共用相同语义与 JSON 契约。 */
class Db(context: Context) : SQLiteOpenHelper(context, "usage.db", null, 1) {
    private val dayFmt = SimpleDateFormat("yyyy-MM-dd", Locale.getDefault())

    fun dayOf(sec: Long): String = dayFmt.format(Date(sec * 1000L))
    fun today(): String = dayOf(System.currentTimeMillis() / 1000L)

    private fun bounds(day: String): Pair<Long, Long> {
        val start = dayFmt.parse(day)!!.time / 1000L
        return start to start + 86399L
    }

    fun dayEnd(day: String): Long = bounds(day).second

    override fun onCreate(db: SQLiteDatabase) {
        db.execSQL("""
            CREATE TABLE IF NOT EXISTS sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                day TEXT NOT NULL,
                app_key TEXT NOT NULL,
                app_label TEXT NOT NULL,
                start_ts REAL NOT NULL,
                end_ts REAL NOT NULL,
                duration_sec REAL NOT NULL,
                last_seen REAL NOT NULL,
                is_open INTEGER NOT NULL DEFAULT 0,
                source TEXT NOT NULL DEFAULT 'android'
            )
        """.trimIndent())
        db.execSQL("CREATE INDEX IF NOT EXISTS idx_sessions_day ON sessions(day)")
        db.execSQL("CREATE INDEX IF NOT EXISTS idx_sessions_app ON sessions(app_key, day)")
        db.execSQL("CREATE INDEX IF NOT EXISTS idx_sessions_open ON sessions(is_open)")
        db.execSQL("""
            CREATE TABLE IF NOT EXISTS app_catalog (
                app_key TEXT PRIMARY KEY, label TEXT NOT NULL, color TEXT, first_seen REAL NOT NULL
            )
        """.trimIndent())
        db.execSQL("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        defaults.forEach { (k, v) ->
            db.execSQL("INSERT OR IGNORE INTO settings(key, value) VALUES (?, ?)", arrayOf(k, v))
        }
    }

    override fun onUpgrade(db: SQLiteDatabase, oldVersion: Int, newVersion: Int) {}

    companion object {
        private val defaults = mapOf(
            "retention_days" to "90",
            "autostart" to "false",
            "poll_interval_ms" to "5000",
            "max_session_hours" to "8"
        )
    }

    private fun query(sql: String, vararg args: String): Cursor =
        readableDatabase.rawQuery(sql, args)

    private fun colorFor(key: String): String {
        val digest = MessageDigest.getInstance("SHA-1").digest(key.toByteArray())
        val hue = ((digest[0].toInt() and 0xff) * 360 / 256 + ((digest[1].toInt() and 0xff) / 8)) % 360
        val argb = Color.HSVToColor(floatArrayOf(hue.toFloat(), 0.62f, 0.88f))
        return "#%02x%02x%02x".format(Color.red(argb), Color.green(argb), Color.blue(argb))
    }

    // ---------- 设置 ----------
    fun setting(key: String, default: String = ""): String =
        query("SELECT value FROM settings WHERE key=?", key).use { c ->
            if (c.moveToFirst()) c.getString(0) else default
        }

    fun setSetting(key: String, value: String) {
        writableDatabase.execSQL(
            "INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            arrayOf(key, value)
        )
    }

    fun allSettings(): JSONObject = JSONObject().apply {
        query("SELECT key, value FROM settings").use { c ->
            while (c.moveToNext()) put(c.getString(0), c.getString(1))
        }
    }

    // ---------- 采集写入 ----------
    fun recover() {
        writableDatabase.execSQL(
            "UPDATE sessions SET is_open=0, end_ts=last_seen, duration_sec=MAX(0, last_seen-start_ts) WHERE is_open=1"
        )
    }

    fun openSession(): Triple<String, String, Long>? =
        query("SELECT app_key, app_label, start_ts FROM sessions WHERE is_open=1 ORDER BY id DESC LIMIT 1").use { c ->
            if (c.moveToFirst()) Triple(c.getString(0), c.getString(1), c.getDouble(2).toLong()) else null
        }

    fun switchSession(key: String, label: String, ts: Long) {
        val db = writableDatabase
        val t = ts.toDouble()
        db.execSQL("UPDATE sessions SET is_open=0, end_ts=?, duration_sec=MAX(0, ?-start_ts) WHERE is_open=1", arrayOf(t, t))
        db.execSQL(
            "INSERT INTO app_catalog(app_key,label,color,first_seen) VALUES(?,?,?,?) " +
                "ON CONFLICT(app_key) DO UPDATE SET label=excluded.label",
            arrayOf(key, label, colorFor(key), t)
        )
        db.execSQL(
            "INSERT INTO sessions(day,app_key,app_label,start_ts,end_ts,duration_sec,last_seen,is_open,source) " +
                "VALUES(?,?,?,?,?,0,?,1,'android')",
            arrayOf(dayOf(ts), key, label, t, t, t)
        )
    }

    fun heartbeat(ts: Long) {
        val t = ts.toDouble()
        writableDatabase.execSQL(
            "UPDATE sessions SET end_ts=?, last_seen=?, duration_sec=MAX(0, ?-start_ts) WHERE is_open=1",
            arrayOf(t, t, t)
        )
    }

    fun closeSession(ts: Long) {
        val t = ts.toDouble()
        writableDatabase.execSQL(
            "UPDATE sessions SET is_open=0, end_ts=?, duration_sec=MAX(0, ?-start_ts) WHERE is_open=1",
            arrayOf(t, t)
        )
    }

    fun cleanup(): Int {
        val retention = setting("retention_days", "90")
        if (retention == "permanent") return 0
        val cutoff = dayOf(System.currentTimeMillis() / 1000L - retention.toInt() * 86400L)
        return writableDatabase.delete("sessions", "day < ?", arrayOf(cutoff))
    }

    // ---------- 查询 ----------
    private fun sessionArray(day: String): JSONArray =
        query("SELECT app_key, app_label, start_ts, end_ts, duration_sec FROM sessions " +
            "WHERE day=? AND duration_sec>0 ORDER BY start_ts", day).use { c ->
            JSONArray().apply {
                while (c.moveToNext()) {
                    val key = c.getString(0)
                    put(JSONObject().apply {
                        put("app_key", key)
                        put("label", c.getString(1))
                        put("start", c.getDouble(2))
                        put("end", c.getDouble(3))
                        put("duration", c.getDouble(4))
                        put("color", colorFor(key))
                    })
                }
            }
        }

    fun dailyTotals(start: String, end: String): JSONArray =
        query("SELECT day, SUM(duration_sec) total FROM sessions WHERE day BETWEEN ? AND ? " +
            "GROUP BY day ORDER BY day", start, end).use { c ->
            JSONArray().apply {
                while (c.moveToNext()) put(JSONObject().apply {
                    put("day", c.getString(0)); put("total", c.getDouble(1))
                })
            }
        }

    fun appTotals(start: String, end: String): JSONArray =
        query("SELECT app_key, MAX(app_label) label, SUM(duration_sec) total FROM sessions " +
            "WHERE day BETWEEN ? AND ? GROUP BY app_key ORDER BY total DESC", start, end).use { c ->
            JSONArray().apply {
                while (c.moveToNext()) {
                    val key = c.getString(0)
                    put(JSONObject().apply {
                        put("app_key", key)
                        put("label", c.getString(1))
                        put("total", c.getDouble(2))
                        put("color", colorFor(key))
                    })
                }
            }
        }

    fun dayDetail(day: String): JSONObject {
        val total = query("SELECT COALESCE(SUM(duration_sec),0) FROM sessions WHERE day=?", day).use { c ->
            c.moveToFirst(); c.getDouble(0)
        }
        return JSONObject().apply {
            put("day", day)
            put("total", total)
            put("sessions", sessionArray(day))
            put("apps", appTotals(day, day))
        }
    }

    fun reportDay(day: String): JSONObject {
        val current = dayDetail(day)
        val prevDay = dayFmt.format(Date(bounds(day).first * 1000L - 86400000L))
        val prevTotal = dayDetail(prevDay).getDouble("total")
        current.put("prev_total", prevTotal)
        current.put("delta", current.getDouble("total") - prevTotal)
        return current
    }

    fun reportWeek(start: String): JSONObject {
        val startMs = dayFmt.parse(start)!!.time
        val end = dayFmt.format(Date(startMs + 6 * 86400000L))
        val prevStart = dayFmt.format(Date(startMs - 7 * 86400000L))
        val prevEnd = dayFmt.format(Date(startMs - 86400000L))
        val daily = dailyTotals(start, end)
        val prevDaily = dailyTotals(prevStart, prevEnd)
        var total = 0.0; var prevTotal = 0.0
        for (i in 0 until daily.length()) total += daily.getJSONObject(i).getDouble("total")
        for (i in 0 until prevDaily.length()) prevTotal += prevDaily.getJSONObject(i).getDouble("total")
        return JSONObject().apply {
            put("week_start", start)
            put("week_end", end)
            put("total", total)
            put("prev_total", prevTotal)
            put("delta", total - prevTotal)
            put("daily", daily)
            put("apps", appTotals(start, end))
        }
    }

    fun dataRange(): JSONObject {
        var first: String? = null; var last: String? = null
        query("SELECT MIN(day), MAX(day) FROM sessions").use { c ->
            if (c.moveToFirst()) { first = c.getString(0); last = c.getString(1) }
        }
        return JSONObject().apply {
            put("first_day", first ?: JSONObject.NULL)
            put("last_day", last ?: JSONObject.NULL)
        }
    }
}
