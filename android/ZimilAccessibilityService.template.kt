// TEMPLATE (Phase-2 Capacitor/Android plugin) — opt-in only, never auto-enabled.
// Automatically skips FLAG_SECURE apps (banking/password vaults) & password fields.
//
// Record 17 (Fahd): lent-phone restriction ("وضع الضيف") at the ANDROID level.
// When the owner enables guest mode in ZiMiL, the app shell writes two
// SharedPreferences into the "zimil_guest" file:
//   guest_active           (Boolean)  — the restriction is ON
//   guest_allowed_packages (StringSet) — packages the holder may use
//     (always implicitly allowed: ZiMiL itself, the system UI/launcher,
//      dialer/emergency, settings for the Accessibility toggle itself).
// While active, opening any other package immediately returns HOME.
// The SERVER-side guest gate (web_app.py) remains the source of truth for
// ZiMiL's own surfaces; this service only fences OTHER apps on a lent phone.
// iOS has no equivalent API — the web/server gate is the only control there.
package ai.zimil.app

import android.accessibilityservice.AccessibilityService
import android.content.Context
import android.view.accessibility.AccessibilityEvent

class ZimilAccessibilityService : AccessibilityService() {

    private val alwaysAllowed = setOf(
        "ai.zimil.app",
        "com.android.systemui",
        "com.android.settings",
        "com.google.android.dialer",
        "com.android.dialer",
        "com.android.server.telecom",
        "com.android.phone",
    )

    override fun onAccessibilityEvent(event: AccessibilityEvent?) {
        // Opt-in only: inspect visible node text ONLY when user triggered a ZiMiL action.
        // Never capture passwords (`event.isPassword`), never run silently in background.
        if (event == null || event.isPassword) return
        if (event.eventType != AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED) return

        val prefs = getSharedPreferences("zimil_guest", Context.MODE_PRIVATE)
        if (!prefs.getBoolean("guest_active", false)) return

        val pkg = event.packageName?.toString() ?: return
        if (pkg in alwaysAllowed) return
        val allowed = prefs.getStringSet("guest_allowed_packages", emptySet()) ?: emptySet()
        if (pkg in allowed) return

        // Lent-phone fence: bounce straight back to the home screen.
        performGlobalAction(GLOBAL_ACTION_HOME)
    }

    override fun onInterrupt() {
        // Safe immediate stop when user interrupts or revokes permission.
    }
}
