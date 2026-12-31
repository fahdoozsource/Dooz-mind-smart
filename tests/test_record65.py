"""Record 65 — owner report: 'the voice still sounds like an old
model, and sometimes two voices at once'. Roots found + fixed:
(1) the server TTS payload used an undocumented shape
    (speechConfig.voiceConfig.voice) so Google rejected every call
    and the UI silently fell back to the robotic browser voice —
    now the documented generateContent shape (flat voiceName +
    languageCode) with the Interactions API as second path, and the
    fallback is announced once per session instead of silently;
(2) overlapping voices: the segmented-chat browser fallback guessed
    timing with a heuristic sleep (next segment played over the
    still-speaking utterance), urgent alerts and the training-listen
    button only cancelled speechSynthesis (never the playing Audio
    elements), and the Android live overlay spoke with the device
    TTS instead of the server neural voice — every surface now goes
    through ONE sequential speaker (server voice first)."""
import base64
import os
import pathlib
import tempfile
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
os.environ.setdefault("DOOZ_DATA_DIR", tempfile.mkdtemp(prefix="dooz-r65-"))

FAKE_WAV = b"RIFF\x24\x00\x00\x00WAVEfmt FAKE"


def _read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def _gc_response():
    return {
        "candidates": [
            {
                "content": {
                    "parts": [
                        {
                            "inlineData": {
                                "mimeType": "audio/wav",
                                "data": base64.b64encode(FAKE_WAV).decode(),
                            }
                        }
                    ]
                }
            }
        ]
    }


class TestRecord65ServerTtsShape(unittest.TestCase):
    def test_generatecontent_documented_shape(self):
        from zimil.providers import router_providers as _rp

        calls = []

        def fake(url, payload, headers, timeout):
            calls.append((url, payload))
            return _gc_response()

        with mock.patch.object(_rp, "_http_post_json", fake):
            audio, mime, meta = _rp._synthesize_tts_gemini_with_key(
                "test-key", "مرحبا يا زميل", None, None, "zimil_voice"
            )
        self.assertEqual(audio, FAKE_WAV)
        self.assertEqual(mime, "audio/wav")
        self.assertEqual(meta["voice"], "Charon")
        self.assertEqual(meta["model"], "gemini-3.8-flash-tts")
        self.assertEqual(len(calls), 1)
        url, payload = calls[0]
        self.assertTrue(url.endswith(":generateContent"), url)
        speech = payload["generationConfig"]["speechConfig"]
        self.assertEqual(speech, {"voiceName": "Charon", "languageCode": "ar-EG"})
        # the old undocumented shape must never come back
        self.assertNotIn("voiceConfig", str(payload))
        part = payload["contents"][0]["parts"][0]
        self.assertEqual(part["speech_metadata"]["style"].count("ZiMiL") >= 1, True)

    def test_interactions_fallback_shape(self):
        from zimil.providers import router_providers as _rp

        calls = []

        def fake(url, payload, headers, timeout):
            calls.append((url, payload))
            if url.endswith(":generateContent"):
                raise RuntimeError("HTTP 400: bad shape")
            return {
                "steps": [
                    {
                        "content": [
                            {
                                "type": "audio",
                                "data": base64.b64encode(FAKE_WAV).decode(),
                            }
                        ]
                    }
                ]
            }

        with mock.patch.object(_rp, "_http_post_json", fake):
            audio, mime, meta = _rp._synthesize_tts_gemini_with_key(
                "test-key", "أهلا بيك", None, None, "zimil_voice"
            )
        self.assertEqual(audio, FAKE_WAV)
        self.assertEqual(len(calls), 2)
        url, payload = calls[1]
        self.assertTrue(url.endswith("/interactions"), url)
        self.assertEqual(payload["model"], "gemini-3.8-flash-tts")
        self.assertEqual(
            payload["generation_config"]["speech_config"][0]["voice"], "Charon"
        )
        ann = payload["input"][0]["content"][0]["annotations"][0]
        self.assertEqual(ann["type"], "speech_metadata")
        self.assertIn("ZiMiL", ann["style"])

    def test_both_paths_dead_raises_clear_error(self):
        from zimil.providers import router_providers as _rp

        def fake(url, payload, headers, timeout):
            raise RuntimeError("HTTP 503: down")

        with mock.patch.object(_rp, "_http_post_json", fake):
            with self.assertRaises(RuntimeError) as ctx:
                _rp._synthesize_tts_gemini_with_key("k", "نص", None, None)
        self.assertIn("تعذر توليد الصوت العصبي", str(ctx.exception))

    def test_no_key_still_clear(self):
        from zimil.providers import router_providers as _rp

        with self.assertRaises(RuntimeError):
            _rp._synthesize_tts_gemini_with_key("", "نص", None, None)

    def test_response_parsers_tolerate_variants(self):
        from zimil.providers import router_providers as _rp

        b64 = base64.b64encode(FAKE_WAV).decode()
        # snake_case inline_data (protojson alternate spelling)
        snake = {"candidates": [{"content": {"parts": [{"inline_data": {"data": b64}}]}}]}
        self.assertEqual(_rp._tts_audio_from_generate_content(snake), FAKE_WAV)
        # Interactions convenience shape
        self.assertEqual(
            _rp._tts_audio_from_interactions({"output_audio": {"data": b64}}), FAKE_WAV
        )
        self.assertIsNone(_rp._tts_audio_from_generate_content({}))
        self.assertIsNone(_rp._tts_audio_from_interactions({}))


class TestRecord65OneSpeakerEverywhere(unittest.TestCase):
    def test_shared_speaker_exposed(self):
        app = _read("ui/app.js")
        self.assertIn("window.zimilSpeakText", app)
        self.assertIn("window.zimilPickBrowserVoice", app)
        self.assertIn("speakEgyptian(t, true, null)", app)

    def test_segment_fallback_waits_for_real_end(self):
        app = _read("ui/app.js")
        # the heuristic sleep that caused overlap is gone
        self.assertNotIn("350 + clean.split", app)
        # waits on utterance events with the pinned session voice
        self.assertIn("u.onend = done", app)
        self.assertIn("pickBrowserVoice(state.ttsStyle", app)
        self.assertIn("window.speechSynthesis.cancel();\n                const u = new SpeechSynthesisUtterance(clean.slice(0, 700));", app)

    def test_fallback_announced_once(self):
        app = _read("ui/app.js")
        self.assertIn("__zimilTtsFallbackToasted", app)
        self.assertIn("الصوت العصبي مش متاح حاليًا", app)

    def test_urgent_and_training_use_shared_speaker(self):
        v2 = _read("ui/zimil-v2.js")
        self.assertIn("window.zimilSpeakText(clean)", v2)
        self.assertIn("window.zimilSpeakText(_zLastTrainingText", v2)

    def test_live_fallback_pins_voice(self):
        v2 = _read("ui/zimil-v2.js")
        self.assertIn("async function speakInSentences", v2)
        self.assertIn("window.zimilPickBrowserVoice(false)", v2)


class TestRecord65AndroidOverlayVoice(unittest.TestCase):
    def test_overlay_prefers_server_neural_audio(self):
        ov = _read("android/ZimilLiveOverlay.template.java")
        self.assertIn('"/api/tts"', ov)
        self.assertIn("postBytes", ov)
        self.assertIn("MediaPlayer.create", ov)
        self.assertIn("segServerDown", ov)
        self.assertIn("drainSegsNatively", ov)
        self.assertIn("TextToSpeech.QUEUE_ADD", ov)

    def test_one_speaker_queue_discipline(self):
        ov = _read("android/ZimilLiveOverlay.template.java")
        self.assertIn("stopAllSegs", ov)
        self.assertIn("segGen", ov)
        self.assertIn("scheduleRelisten", ov)
        # every new reply stops the previous speech first
        self.assertGreaterEqual(ov.count("stopAllSegs();"), 2)
        # no nonexistent Android constant (R64 regression guard)
        self.assertNotIn("Color.TRANSLUCENT", ov)


    def test_native_fallback_waits_for_every_utterance_and_ignores_stale_generations(self):
        ov = _read("android/ZimilLiveOverlay.template.java")
        self.assertIn("private void finishSeg(final int gen)", ov)
        self.assertIn("if (gen != segGen)", ov)
        self.assertIn("nativeFallbackPendingIds.remove(utteranceId)", ov)
        self.assertIn("nativeFallbackPendingIds.isEmpty()", ov)
        self.assertIn("finishNativeFallback(id)", ov)
        self.assertIn('"zimil-live-fallback-" + gen + "-" + i', ov)
        self.assertIn("finishSeg(gen);", ov)
        self.assertNotIn("private void finishSeg()", ov)

    def test_android_does_not_reopen_microphone_while_fallback_speech_is_busy(self):
        ov = _read("android/ZimilLiveOverlay.template.java")
        relisten = ov[ov.index("private void scheduleRelisten"):
                      ov.index("private int lastSentenceEnd")]
        self.assertIn("if (busy)", relisten)
        self.assertNotIn("tries < 10", relisten)
        self.assertIn("segPlaying || !segQueue.isEmpty()", relisten)

    def test_neural_tts_download_is_bounded_and_keeps_device_identity(self):
        ov = _read("android/ZimilLiveOverlay.template.java")
        tts = ov[ov.index("private byte[] postBytes"):
                 ov.index("private void scheduleRelisten")]
        self.assertIn('setRequestProperty("User-Agent", ua)', tts)
        self.assertIn("CookieManager.getInstance().getCookie(BASE)", tts)
        self.assertIn("8 * 1024 * 1024", tts)
        self.assertIn("try (InputStream in", tts)


class TestRecord65Version(unittest.TestCase):
    def test_version_2_9_3(self):
        from zimil.core import config

        self.assertEqual(config.APP_VERSION, "2.9.3")


class TestWakePhrase65(unittest.TestCase):
    def test_only_owner_phrase_and_asr_token_boundary(self):
        from zimil.voice.wake_intent import evaluate_wake_intent
        from zimil.ops.afar_wake import match_wake

        for text in ("بقولك يازميل", "بقولك يا زميل", "بقولك يازميل افتح الكاميرا"):
            self.assertTrue(evaluate_wake_intent(text)["should_reply"], text)
            self.assertTrue(match_wake(text), text)

        for text in ("بقول لك يا زميل", "يا زميل", "مساء الخير بقولك يازميل"):
            self.assertFalse(evaluate_wake_intent(text)["should_reply"], text)
            self.assertFalse(match_wake(text), text)


class TestInterimVoice65(unittest.TestCase):
    def test_partial_classifier_is_read_only_priming(self):
        from zimil.voice.voice_fast import classify_partial

        known = classify_partial("قولي الامتحانات الأعمى عملت ايه النهارده")
        self.assertIn("الامتحانات", known["intent_ar"])
        self.assertTrue(known["warms"])
        unknown = classify_partial("كلام غير مرتبط بأي أداة معروفة")
        self.assertEqual(unknown["intent_ar"], "")
        self.assertEqual(unknown["warms"], [])

    def test_primer_route_is_owner_only_and_bounded(self):
        source = (ROOT / "web_app.py").read_text(encoding="utf-8")
        route = source[source.index('if path == "/api/voice/primer":'):
                       source.index('if path == "/api/ui-snapshots/capture":')]
        self.assertIn("actor = self._resolve_actor()", route)
        self.assertIn('if not actor.get("is_owner")', route)
        self.assertIn("partial = partial[:1200]", route)
        self.assertIn("_prime56(partial, owner_id=", route)

    def test_explicit_research_prefetch_is_owner_scoped_and_reused(self):
        from unittest import mock
        from tools.builtin import _tool_web_search
        from tools.registry import ToolContext
        from zimil.voice import voice_fast

        voice_fast._clear_research_cache()
        phrase = "بقولك يازميل ابحث عن أحدث أخبار OpenAI ونماذج الذكاء الاصطناعي"
        query = voice_fast._extract_research_query(phrase)
        self.assertIn("OpenAI", query)
        self.assertGreaterEqual(len(query.split()), 3)

        with mock.patch(
            "zimil.providers.providers_extra.safe_web_search",
            return_value={"ok": True, "results": [{"title": "prefetched result"}]},
        ) as search:
            voice_fast._run_research_prefetch(query, "owner-record65")
            owner_result = _tool_web_search(
                {"query": query},
                ToolContext(user_id="owner-record65", user_role="owner"),
            )
            self.assertTrue(owner_result.get("prefetched"))
            search.assert_called_once()

            guest_result = _tool_web_search(
                {"query": query},
                ToolContext(user_id="guest-record65", user_role="user"),
            )
            self.assertFalse(guest_result.get("prefetched", False))
            self.assertEqual(search.call_count, 2)
        voice_fast._clear_research_cache()

    def test_visual_assets_are_whitelisted_by_the_static_server(self):
        source = (ROOT / "web_app.py").read_text(encoding="utf-8")
        for asset in ("zimil-design-v4.css", "zimil-aurora-v3.css",
                      "zimil-aurora-pages-v3.css", "hq-immersive.css",
                      "hq-immersive.js", "three.module.min.js"):
            self.assertIn(asset, source)

    def test_browser_and_android_send_interim_only_to_primer(self):
        app = (ROOT / "ui/app.js").read_text(encoding="utf-8")
        overlay = (ROOT / "android/ZimilLiveOverlay.template.java").read_text(encoding="utf-8")
        self.assertIn("recognition.interimResults = true", app)
        self.assertIn("state.isOwner && hasInterim", app)
        self.assertIn("/api/voice/primer", app)
        self.assertIn("EXTRA_PARTIAL_RESULTS, true", overlay)
        self.assertIn("primeVoicePartial(partial.get(0))", overlay)
        self.assertIn("/api/voice/primer", overlay)
        # Only the final Android result is sent to the command executor.
        self.assertIn("sendToZimil(text.trim())", overlay)

if __name__ == "__main__":
    unittest.main()
