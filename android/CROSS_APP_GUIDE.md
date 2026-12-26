# ZiMiL Android APK — Cross-App Control, Locked Screen & Camera Architecture

All permissions are strictly **opt-in** and consent-gated (ask once per scope; destructive actions always confirm).

1. **Open Any App / Game / Camera / Link (`Intents`):** Works natively on Android 8–15 once granted.
2. **Locked-Screen Voice Wake (`"رد يا زميل"`):** Uses `ZimilWakeService.template.kt` (`FOREGROUND_SERVICE_MICROPHONE`).
3. **Cross-App Reading & Writing (`ZimilAccessibilityService.template.kt`):**
   - Strictly opt-in via Android Settings → Accessibility → ZiMiL.
   - Reads visible screen text and taps/types ONLY after user confirmation.
   - **Hard OS Limits (Honest Disclosure):** Banking/wallet/password apps apply `FLAG_SECURE` and block accessibility reading for your financial safety. ZiMiL explains the block and suggests official alternatives (Share Sheet, Export, or official OAuth/API).
4. **Official APIs & Share Sheet:** Google Drive, Telegram, Calendar `.ics`, and Webhooks are always preferred over screen automation because they are faster, safer, and save battery.
