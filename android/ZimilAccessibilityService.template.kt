// TEMPLATE (Phase-2 Capacitor/Android plugin) — opt-in only, never auto-enabled.
// Automatically skips FLAG_SECURE apps (banking/password vaults) & password fields.
package ai.zimil.app

import android.accessibilityservice.AccessibilityService
import android.view.accessibility.AccessibilityEvent

class ZimilAccessibilityService : AccessibilityService() {
    override fun onAccessibilityEvent(event: AccessibilityEvent?) {
        // Opt-in only: inspect visible node text ONLY when user triggered a ZiMiL action.
        // Never capture passwords (`event.isPassword`), never run silently in background.
    }

    override fun onInterrupt() {
        // Safe immediate stop when user interrupts or revokes permission.
    }
}
