// TEMPLATE (Record 32f) — ZiMiL Floating Bubble launcher shortcut target.
// Reached by long-pressing the ZiMiL app icon -> «الكرة العائمة».
// First run: Android asks for the «Display over other apps» permission;
// afterwards the shortcut simply shows the bubble and closes instantly.
package ai.zimil.app

import android.app.Activity
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import android.widget.Toast

class ZimilBubbleShortcutActivity : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M && !Settings.canDrawOverlays(this)) {
            val i = Intent(
                Settings.ACTION_MANAGE_OVERLAY_PERMISSION,
                Uri.parse("package:$packageName")
            )
            i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            try {
                startActivity(i)
            } catch (_: Exception) {
            }
            Toast.makeText(
                this,
                "فعّل «العرض فوق التطبيقات» لزميل، وبعدين دوس اختصار الكرة العائمة تاني",
                Toast.LENGTH_LONG
            ).show()
        } else {
            try {
                startService(Intent(this, ZimilBubbleService::class.java))
            } catch (_: Exception) {
            }
            Toast.makeText(
                this,
                "🫧 كرة زميل ظهرت — اسحبها لأي مكان ودوس عليها",
                Toast.LENGTH_SHORT
            ).show()
        }
        finish()
    }
}
