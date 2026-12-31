// TEMPLATE — ZiMiL boot receiver.
// Android does not guarantee permission to start a microphone foreground
// service from a background boot/unlock broadcast (especially on newer
// Android releases). Record a resume hint only; opening ZiMiL in the
// foreground starts the on-device wake service after runtime permission
// checks. Never bypass the platform's microphone-start restrictions.
package ai.zimil.app;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

public class ZimilBootReceiver extends BroadcastReceiver {
    @Override
    public void onReceive(Context context, Intent intent) {
        if (context == null || intent == null) {
            return;
        }
        try {
            context.getSharedPreferences("zimil_prefs", Context.MODE_PRIVATE)
                    .edit()
                    .putBoolean("resume_after_boot", true)
                    .apply();
        } catch (Exception ignored) {
        }
    }
}
