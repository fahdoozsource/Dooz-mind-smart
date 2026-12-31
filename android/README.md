# ZiMiL Android wrapper (Capacitor scaffold)

This directory contains the native Android templates and Capacitor configuration. The GitHub Actions APK workflow generates the Gradle project, injects these templates, and compiles the APK; the generated Gradle project is not checked into this repository.

## Native components

- `ZimilWakeService`: foreground microphone service for the Arabic wake phrase; it starts from the app and boot/unlock entry points when microphone permission is granted.
- `ZimilLiveOverlay`: in-app floating live voice overlay with transcript/TTS controls, screen capture, and file-picker support.
- `ZimilBubbleService` / `ZimilBubbleShortcutActivity`: floating controls and launcher shortcut.
- `ZimilBootReceiver`: wake-service restart entry point.
- `ZimilShareActivity`: system file picker and local-server upload.
- `ZimilAccessibilityService`: optional Android accessibility integration, enabled by the user in Android Settings.

## Privacy and platform limits

Both voice services use Android's system `SpeechRecognizer` and request offline recognition where configured. `EXTRA_PREFER_OFFLINE` is only a preference: the installed Android recognition provider may still use a network service when on-device recognition is unavailable. The services require microphone permission and display foreground-service notifications. The live overlay additionally requires the special “display over other apps” permission; it now checks that permission before starting.

The current APK workflow starts both `ZimilWakeService` and `ZimilLiveOverlay` from `MainActivity` when their permissions are available. The wake service also retries from the boot/unlock receiver. Running two system recognizers together may compete for microphone access and increase battery use; this combination has not yet been validated on a physical Android device.

Screen sharing uses Android's MediaProjection consent flow and requires fresh system approval; selected frames are sent to the loopback server. File sharing uses the Android picker and uploads to the local ZiMiL server. If the server is configured to use an external AI provider, content subsequently sent for processing may leave the device.

The live overlay sends recognized transcript text—not raw microphone audio—to `/api/command` on `127.0.0.1`. The server permits this unauthenticated native path only from loopback when `channel=live` and `voice_command=true`, and always processes it as a non-owner actor. Owner-only actions and voice-gated self-edits remain blocked on this path.

## Build

Run `.github/workflows/build-apk.yml` manually or create a `v*-apk` tag. The workflow validates the templates, generates the Capacitor Android project, builds a debug APK, and optionally signs a release APK when the `ZIMIL_KEYSTORE_*` GitHub Secrets are configured. Without those signing secrets, the artifact is debug-signed and is not a Play Store release build.
