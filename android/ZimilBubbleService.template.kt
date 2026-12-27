// TEMPLATE (Record 32f) — ZiMiL Floating Bubble (الكرة العائمة).
// A draggable ZiMiL-identity bubble; tap expands a quick-action panel:
// live voice chat / camera+video / live screen / stop / hide.
// UI actions are queued on the local server (POST /api/bubble/action,
// loopback-only) and consumed by the owner UI, which opens the matching
// live mode. Own design (sky identity) — not a copy of any other assistant.
// Enable: long-press the ZiMiL app icon -> «الكرة العائمة» shortcut
// (ZimilBubbleShortcutActivity handles the overlay permission once).
package ai.zimil.app

import android.app.Service
import android.content.Context
import android.content.Intent
import android.graphics.PixelFormat
import android.graphics.drawable.GradientDrawable
import android.os.Build
import android.os.IBinder
import android.provider.Settings
import android.view.Gravity
import android.view.MotionEvent
import android.view.View
import android.view.WindowManager
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL

class ZimilBubbleService : Service() {

    private var wm: WindowManager? = null
    private var root: LinearLayout? = null
    private var panel: LinearLayout? = null
    private var bubbleView: TextView? = null
    private var params: WindowManager.LayoutParams? = null
    private var expanded = false

    override fun onBind(intent: Intent?): IBinder? = null

    private fun dp(v: Int): Int = (v * resources.displayMetrics.density).toInt()

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (root != null) return START_STICKY
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M && !Settings.canDrawOverlays(this)) {
            stopSelf()
            return START_NOT_STICKY
        }
        wm = getSystemService(Context.WINDOW_SERVICE) as WindowManager

        val sky = GradientDrawable(
            GradientDrawable.Orientation.TOP_BOTTOM,
            intArrayOf(0xFF339EC9.toInt(), 0xFF247FA5.toInt())
        ).apply {
            shape = GradientDrawable.OVAL
            setStroke(dp(1), 0x66FFFFFF)
        }
        bubbleView = TextView(this).apply {
            text = "ز"
            textSize = 24f
            setTextColor(0xFFFFFFFF.toInt())
            gravity = Gravity.CENTER
            background = sky
            layoutParams = LinearLayout.LayoutParams(dp(58), dp(58))
            elevation = dp(6).toFloat()
        }

        panel = buildPanel()
        panel?.visibility = View.GONE

        root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            addView(bubbleView)
            addView(panel)
        }

        val type = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O)
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY
        else
            @Suppress("DEPRECATION") WindowManager.LayoutParams.TYPE_PHONE
        params = WindowManager.LayoutParams(
            WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.WRAP_CONTENT,
            type,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE,
            PixelFormat.TRANSLUCENT
        ).apply {
            gravity = Gravity.TOP or Gravity.START
            x = dp(16)
            y = dp(140)
        }
        attachDrag(bubbleView!!)
        try {
            wm?.addView(root, params)
        } catch (e: Exception) {
            Toast.makeText(this, "تعذر إظهار الكرة العائمة", Toast.LENGTH_SHORT).show()
            stopSelf()
        }
        return START_STICKY
    }

    private fun actionRow(label: String, onClick: () -> Unit): TextView {
        return TextView(this).apply {
            text = label
            textSize = 15f
            setTextColor(0xFFF0F9FF.toInt())
            setPadding(dp(14), dp(10), dp(14), dp(10))
            setOnClickListener { onClick() }
        }
    }

    private fun buildPanel(): LinearLayout {
        val card = GradientDrawable().apply {
            shape = GradientDrawable.RECTANGLE
            cornerRadius = dp(18).toFloat()
            setColor(0xF008131D.toInt())
            setStroke(dp(1), 0xFF339EC9.toInt())
        }
        val box = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            background = card
            elevation = dp(8).toFloat()
            val head = TextView(context).apply {
                text = "زميل معاك 🫧"
                textSize = 14f
                setTextColor(0xFF7DD3FC.toInt())
                setPadding(dp(14), dp(10), dp(14), dp(6))
            }
            addView(head)
            addView(actionRow("🎙️ محادثة صوتية حية") { act("live", launch = true) })
            addView(actionRow("📷 كاميرا وفيديو") { act("camera", launch = true) })
            addView(actionRow("🖥️ شاشة مباشرة لزميل") { act("screen", launch = true) })
            addView(actionRow("⏹ إيقاف الشغل الحالي") { act("stop", launch = false) })
            addView(actionRow("✖ إخفاء الكرة") { shutdown() })
            val lp = LinearLayout.LayoutParams(dp(210), LinearLayout.LayoutParams.WRAP_CONTENT)
            lp.topMargin = dp(8)
            layoutParams = lp
        }
        return box
    }

    private fun togglePanel() {
        expanded = !expanded
        panel?.visibility = if (expanded) View.VISIBLE else View.GONE
        try {
            root?.let { wm?.updateViewLayout(it, params) }
        } catch (_: Exception) {
        }
    }

    private fun attachDrag(v: View) {
        var downX = 0
        var downY = 0
        var startX = 0
        var startY = 0
        var moved = false
        v.setOnTouchListener { _, ev ->
            when (ev.action) {
                MotionEvent.ACTION_DOWN -> {
                    downX = ev.rawX.toInt()
                    downY = ev.rawY.toInt()
                    startX = params?.x ?: 0
                    startY = params?.y ?: 0
                    moved = false
                    true
                }
                MotionEvent.ACTION_MOVE -> {
                    val dx = ev.rawX.toInt() - downX
                    val dy = ev.rawY.toInt() - downY
                    if (kotlin.math.abs(dx) > dp(8) || kotlin.math.abs(dy) > dp(8)) moved = true
                    params?.x = startX + dx
                    params?.y = startY + dy
                    try {
                        root?.let { wm?.updateViewLayout(it, params) }
                    } catch (_: Exception) {
                    }
                    true
                }
                MotionEvent.ACTION_UP -> {
                    if (!moved) togglePanel()
                    true
                }
                else -> false
            }
        }
    }

    private fun act(action: String, launch: Boolean) {
        Thread {
            try {
                val conn = (URL("http://127.0.0.1:8080/api/bubble/action").openConnection() as HttpURLConnection).apply {
                    requestMethod = "POST"
                    connectTimeout = 4000
                    readTimeout = 4000
                    doOutput = true
                    setRequestProperty("Content-Type", "application/json")
                }
                val payload = JSONObject().put("action", action).toString()
                conn.outputStream.use { it.write(payload.toByteArray(Charsets.UTF_8)) }
                conn.responseCode
                conn.disconnect()
            } catch (_: Exception) {
            }
        }.start()
        if (launch) {
            try {
                val i = packageManager.getLaunchIntentForPackage(packageName)
                i?.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP)
                if (i != null) startActivity(i)
            } catch (_: Exception) {
            }
        } else if (action == "stop") {
            Toast.makeText(this, "⏹ اتبعت أمر الإيقاف لزميل", Toast.LENGTH_SHORT).show()
        }
    }

    private fun shutdown() {
        try {
            root?.let { wm?.removeView(it) }
        } catch (_: Exception) {
        }
        root = null
        stopSelf()
    }

    override fun onDestroy() {
        try {
            root?.let { wm?.removeView(it) }
        } catch (_: Exception) {
        }
        root = null
        super.onDestroy()
    }
}
