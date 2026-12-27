// TEMPLATE (Record 32f, Java edition) — ZiMiL Floating Bubble launcher.
// Reached from the «كرة زميل العائمة» drawer icon (activity-alias in the
// manifest). First run: Android asks for the «Display over other apps»
// permission; afterwards the icon simply shows the bubble and closes.
package ai.zimil.app;

import android.Manifest;
import android.app.Activity;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.provider.Settings;
import android.widget.Toast;

public class ZimilBubbleShortcutActivity extends Activity {
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M && !Settings.canDrawOverlays(this)) {
            Intent i = new Intent(
                    Settings.ACTION_MANAGE_OVERLAY_PERMISSION,
                    Uri.parse("package:" + getPackageName()));
            i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            try {
                startActivity(i);
            } catch (Exception ignored) {
            }
            Toast.makeText(
                    this,
                    "فعّل «العرض فوق التطبيقات» لزميل، وبعدين دوس أيقونة الكرة تاني",
                    Toast.LENGTH_LONG).show();
        } else {
            try {
                startService(new Intent(this, ZimilBubbleService.class));
            } catch (Exception ignored) {
            }
            // Record 32g: if voice wake was left on, resume listening too —
            // calling «رد يا زميل» then works even before touching the bubble.
            try {
                boolean wakeOn = getSharedPreferences("zimil_prefs", MODE_PRIVATE)
                        .getBoolean("wake_enabled", false);
                boolean mic = Build.VERSION.SDK_INT < Build.VERSION_CODES.M
                        || checkSelfPermission(Manifest.permission.RECORD_AUDIO)
                                == PackageManager.PERMISSION_GRANTED;
                if (wakeOn && mic) {
                    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                        startForegroundService(new Intent(this, ZimilWakeService.class));
                    } else {
                        startService(new Intent(this, ZimilWakeService.class));
                    }
                }
            } catch (Exception ignored) {
            }
            Toast.makeText(
                    this,
                    "🫧 كرة زميل ظهرت — اسحبها لأي مكان ودوس عليها",
                    Toast.LENGTH_SHORT).show();
        }
        finish();
    }
}
