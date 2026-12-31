// TEMPLATE (Record 51, Java edition) — ZiMiL Boot Receiver.
// Owner directive: the secret-word wake («بقولك يا زميل» / «يا زميل»)
// listens WITHOUT any button or toggle — the microphone service starts
// by itself at BOOT_COMPLETED, after an app update, at QUICKBOOT, and
// every time the owner unlocks the phone (USER_PRESENT). The service
// itself re-checks the RECORD_AUDIO permission and every transcript is
// judged by the local server's strict filter (/api/wake/check), so
// casual talk stays completely silent. Honest Android limit: since
// Android 12 a BACKGROUND microphone foreground-service start can be
// refused — startFromApp catches that and the service begins at the
// next foreground moment (app open / bubble / unlock). In practice:
// open ZiMiL once after install/reboot and it listens on its own from
// then on — app closed, screen locked, zero touching.
package ai.zimil.app;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

public class ZimilBootReceiver extends BroadcastReceiver {
    @Override
    public void onReceive(Context context, Intent intent) {
        if (context == null) {
            return;
        }
        try {
            ZimilWakeService.startFromApp(context);
        } catch (Exception ignored) {
        }
    }
}
