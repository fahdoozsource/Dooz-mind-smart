# ZiMiL Android APK — Offline Voice & Wake-Word Blueprint (Phase 2, CI Only)

> **Why CI-only?** Compiling native C++ audio engines (`Vosk`, `whisper.cpp`, `openWakeWord`) inside **Termux** burns battery, fills storage, and hangs on ARM64 Python builds. Building them **on GitHub Actions (`ubuntu-latest`)** keeps Termux ultra-light and outputs a single ready-to-install **`ZiMiL.apk`**!

## Planned Verified Open-Source Engines (All $0 Free)
1. **openWakeWord** (`dscripka/openWakeWord`, Apache-2.0)
   - Ultra-low-power on-device wake detection (~2% CPU).
   - Pairs directly with **`wake_intent.py`** to filter *"يا زميلي"* (assistant) vs. casual human friend talk!
2. **Vosk Arabic small model** (`alphacep/vosk-api`, Apache-2.0, ~40–50 MB)
   - Fast offline Arabic speech-to-text inside **`ZimilWakeService.kt`** when internet is off.
3. **whisper.cpp tiny/base (quantized Q5)** (`ggerganov/whisper.cpp`, MIT)
   - Optional high-accuracy offline transcription for long voice notes on mid/strong phones (hidden automatically on lite/weak phones!).

## Safe Adaptive Rollout Rule
- **Weak phones (< 3 GB RAM):** use built-in Android `SpeechRecognizer` (zero extra APK bloat!).
- **Mid / Strong phones:** download optional offline voice pack **only after explicit user tap** (never force huge APKs on everyone!).
- Always require explicit Android `RECORD_AUDIO` + foreground microphone notification (`FOREGROUND_SERVICE_MICROPHONE`).
