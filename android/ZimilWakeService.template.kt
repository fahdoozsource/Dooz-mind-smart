// TEMPLATE (Phase-2 Android Foreground Service) — Smart Locked-Screen Wake Trigger for ZiMiL.
// Supports ONLY: "رد يا زميل" and "بقولك يا زميل" (Fahd batch 4; wake_intent.py is the single source of truth).
// IMPORTANT: Always gate transcripts through `wake_intent.py` (POST /api/wake/check or offline mirror)
// so casual friend conversations ("إنت فين يا زميلي", "عامل إيه يا زميلي", "واحد زميلي قالي") stay SILENT!
package ai.zimil.app

import android.app.Service
import android.content.Intent
import android.os.IBinder

class ZimilWakeService : Service() {
    // Varied short Egyptian Arabic acknowledgments (mirrors wake_intent.py WAKE_REPLIES_AR).
    private val wakeReplies = listOf(
        "معاك يا سيدي، قولي عايز إيه؟",
        "سامعك، أمرك؟",
        "ها، إيه الجديد؟",
        "عيوني ليك، اتفضل.",
        "موجود أهو، احكي."
    )
    private var lastReplyIdx = -1

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        // Phase-2 flow:
        // 1) Keep persistent low-power notification (FOREGROUND_SERVICE_MICROPHONE).
        // 2) On STT snippet containing wake variant, verify with owner voiceprint (if enabled)
        //    AND send transcript to POST /api/wake/check { "text": snippet, "in_followup_window": ... }.
        // 3) ONLY if response.should_reply == true: speak response.ack_reply (no immediate repeats)
        //    and either execute approved Intent (mode == "execute") or listen for task (mode == "listen").
        // 4) If ambiguous or friend-talk -> stay completely silent!
        return START_STICKY
    }

    private fun nextReply(): String {
        lastReplyIdx = (lastReplyIdx + 1) % wakeReplies.size
        return wakeReplies[lastReplyIdx]
    }

    override fun onBind(intent: Intent?): IBinder? = null
}
