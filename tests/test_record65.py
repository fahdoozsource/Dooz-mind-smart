"""Record 65 — mainline voice correction and interim analysis wiring."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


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
    unittest.main(verbosity=2)
