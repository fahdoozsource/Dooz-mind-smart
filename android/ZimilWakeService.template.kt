// TEMPLATE (Phase-2 Android Foreground Service) — Locked-Screen "يا زميل" Voice Trigger.
package ai.zimil.app

import android.app.Service
import android.content.Intent
import android.os.IBinder

class ZimilWakeService : Service() {
    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        // Phase-2: persistent low-power notification + optional on-device wake word ("يا زميل")
        // Opens voice capture or runs approved Intents (camera/app/search) with user consent.
        return START_STICKY
    }

    override fun onBind(intent: Intent?): IBinder? = null
}
