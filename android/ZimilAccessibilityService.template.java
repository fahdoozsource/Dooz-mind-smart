// TEMPLATE (Record 32g, Java edition) — ZiMiL Accessibility lent-phone fence.
// Opt-in only, never auto-enabled. Automatically skips password fields.
// The generated Capacitor project has no Kotlin plugin, so this is Java
// (the previous .kt template was silently never compiled).
//
// Record 17 (the owner): lent-phone restriction («وضع الضيف») at the ANDROID
// level. When the owner enables guest mode in ZiMiL, the app shell writes two
// SharedPreferences into the "zimil_guest" file:
//   guest_active           (Boolean)  — the restriction is ON
//   guest_allowed_packages (StringSet) — packages the holder may use
//     (always implicitly allowed: ZiMiL itself, the system UI/launcher,
//      dialer/emergency, settings for the Accessibility toggle itself).
// While active, opening any other package immediately returns HOME.
// The SERVER-side guest gate remains the source of truth for ZiMiL's own
// surfaces; this service only fences OTHER apps on a lent phone.
package ai.zimil.app;

import android.accessibilityservice.AccessibilityService;
import android.content.Context;
import android.content.SharedPreferences;
import android.view.accessibility.AccessibilityEvent;

import java.util.Arrays;
import java.util.HashSet;
import java.util.Set;

public class ZimilAccessibilityService extends AccessibilityService {

    private final Set<String> alwaysAllowed = new HashSet<>(Arrays.asList(
            "ai.zimil.app",
            "com.android.systemui",
            "com.android.settings",
            "com.google.android.dialer",
            "com.android.dialer",
            "com.android.server.telecom",
            "com.android.phone"
    ));

    @Override
    public void onAccessibilityEvent(AccessibilityEvent event) {
        // Opt-in only: never capture passwords (event.isPassword()), never run
        // silently in background beyond the guest fence below.
        if (event == null || event.isPassword()) {
            return;
        }
        if (event.getEventType() != AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED) {
            return;
        }
        SharedPreferences prefs = getSharedPreferences("zimil_guest", Context.MODE_PRIVATE);
        if (!prefs.getBoolean("guest_active", false)) {
            return;
        }
        CharSequence pkgSeq = event.getPackageName();
        if (pkgSeq == null) {
            return;
        }
        String pkg = pkgSeq.toString();
        if (alwaysAllowed.contains(pkg)) {
            return;
        }
        Set<String> allowed = prefs.getStringSet("guest_allowed_packages", new HashSet<String>());
        if (allowed != null && allowed.contains(pkg)) {
            return;
        }
        // Lent-phone fence: bounce straight back to the home screen.
        performGlobalAction(GLOBAL_ACTION_HOME);
    }

    @Override
    public void onInterrupt() {
        // Safe immediate stop when the user interrupts or revokes permission.
    }
}
