# Zimil Ai Android Scaffold (`android/`)

Isolated **Phase-1** Android wrapper structure aligned with `docs/ANDROID_APP_ROADMAP.md`:
- `capacitor.config.json`: WebView app metadata (`appId: ai.zimil.app`, `appName: Zimil Ai`).
- `AndroidManifest.template.xml`: includes **optional `<activity-alias>` for «زميلك» launcher icon/label**, plus `FOREGROUND_SERVICE_MICROPHONE` & `RECORD_AUDIO` permissions ready for Phase-2 locked-screen **«يا زميل»** wake-word service (`ZimilVoiceService`).
- Built at **$0** via GitHub Actions (`.github/workflows/build-apk.yml`) — zero local Android Studio or laptop needed!

Keep all Android files inside `android/` so changes here can NEVER break Python server or Web UI files.
