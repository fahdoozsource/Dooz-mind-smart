"""Record 32d — owner screenshot directives:
1) README fully rewritten with every change (features + benefits, public-safe).
2) Personal name + internal-structure names scrubbed from every visible surface
   (docs, UI strings, prompts, step labels).
3) Voice+text word-for-word sync: server emits tts_segment events with exact
   offsets; client plays each segment as its words appear.
4) Three new strict rules seeded into ZiMiL's rules store.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

CODENAMES = ("الظابط", "مرصاد", "القبطان", "خوارزمي", "فتّاش", "ذات نفسي", "رسّام", "حارس", "مرايا", "غربال", "مختبرجي", "بنّاء", "موزّع", "المِستر", "HR أفندي")


class TestDocsScrubbedAndCurrent(unittest.TestCase):
    def test_readme_public_safe_and_current(self) -> None:
        readme = Path("README.md").read_text(encoding="utf-8")
        self.assertNotIn("فهد", readme)
        for banned in CODENAMES:
            self.assertNotIn(banned, readme)
        self.assertNotIn("HANDOFF_PROMPT", readme)
        self.assertNotIn(".py", readme)
        # current features described for users (full-rewrite strict rule)
        self.assertIn("كلمة بكلمة", readme)
        self.assertIn("كمّل", readme)
        self.assertIn("يفكّر من نفسه", readme)
        self.assertIn("إيقاف", readme)

    def test_workflow_has_new_strict_rules(self) -> None:
        # Record 56: DOOZ_WORKFLOW.md moved to the owner's Drive (code-only
        # repo); its rules now live as strict seeds in rules_guard. The
        # seed titles carry the same commitments:
        from zimil.web.rules_guard import RulesStore as _RS56

        import tempfile as _tf56

        with _tf56.TemporaryDirectory() as _td56:
            _store56 = _RS56(Path(_td56) / "m.db")
            _store56.ensure_defaults()
            _titles56 = " ".join((r.get("title") or "") + " " + (r.get("body") or "")
                                 for r in _store56.list_rules())
        w = _titles56
        self.assertNotIn("فهد", w)
        self.assertIn("يُعاد كتابته كاملاً مع كل تعديل", w)
        self.assertIn("أي قاعدة جديدة بموافقة المالك أولاً", w)
        self.assertIn("ممنوع ذكر اسم المالك أو البنية الداخلية", w)

    def test_system_directive_clean(self) -> None:
        directive = Path("system_directive.txt").read_text(encoding="utf-8")
        self.assertNotIn("فهد", directive)
        for banned in CODENAMES:
            self.assertNotIn(f"`{banned}`", directive)
        self.assertNotIn("وكيلاً ذكياً", directive)
        self.assertIn("طبقات داخلية", directive)
        self.assertIn("البث أولًا بأول", directive)

    def test_handoff_regenerated_current_and_clean(self) -> None:
        hand = Path("HANDOFF_PROMPT.md").read_text(encoding="utf-8")
        self.assertNotIn("فهد", hand)
        self.assertNotIn("Fahd", hand)
        for banned in CODENAMES:
            self.assertNotIn(banned, hand)
        self.assertNotIn("وكيلاً", hand)
        self.assertIn("يُعاد كتابته كاملاً", hand)
        sw = Path("ui/sw.js").read_text(encoding="utf-8")
        import re as _re

        m = _re.search(r"zimil-v([\d.]+)", sw)
        self.assertIsNotNone(m)
        self.assertIn(f"zimil-v{m.group(1)}", hand)

    def test_ui_surfaces_have_no_codenames(self) -> None:
        for rel in ("ui/index.html", "ui/app.js", "ui/zimil-v2.js", "ui/v250-hub.html", "ui/v250-hub.js", "ui/analyze-me.html", "ui/coaches.html", "ui/logic-lab.html"):
            text = Path(rel).read_text(encoding="utf-8")
            for banned in CODENAMES:
                self.assertNotIn(banned, text, f"{banned} still in {rel}")


class TestTtsSegments(unittest.TestCase):
    def _split(self, text: str):
        import web_app

        return web_app.split_tts_segments(text)

    def test_offsets_exact_and_first_segment_short(self) -> None:
        txt = "تمام. أول جملة قصيرة هنا. وبعدين جملة تانية أطول شوية عشان تتجمع مع اللي بعدها في مقطع واحد واضح ومفهوم. سؤال تالت؟ نعم! واخيرا خاتمة قصيرة."
        segs = self._split(txt)
        self.assertGreaterEqual(len(segs), 2)
        for s in segs:
            self.assertEqual(txt[s["start"] : s["end"]], s["text"])
        self.assertLessEqual(segs[0]["end"] - segs[0]["start"], 60)
        starts = [s["start"] for s in segs]
        self.assertEqual(starts, sorted(starts))
        self.assertEqual(segs[-1]["end"], len(txt))

    def test_long_text_capped_and_complete(self) -> None:
        long_txt = ("جملة طويلة جدا تتكرر هنا وهناك بلا توقف. " * 40).strip()
        segs = self._split(long_txt)
        self.assertGreater(len(segs), 3)
        for s in segs:
            self.assertLessEqual(s["end"] - s["start"], 240)
            self.assertEqual(long_txt[s["start"] : s["end"]], s["text"])
        self.assertEqual(segs[-1]["end"], len(long_txt))

    def test_no_boundary_hard_cut(self) -> None:
        blob = " ".join(["كلمة"] * 300)
        segs = self._split(blob)
        self.assertGreater(len(segs), 1)
        for s in segs:
            self.assertLessEqual(s["end"] - s["start"], 240)
        self.assertEqual(segs[-1]["end"], len(blob))

    def test_empty(self) -> None:
        self.assertEqual(self._split(""), [])
        self.assertEqual(self._split("   "), [])


class TestNewStrictRuleSeeds(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        from zimil.web.rules_guard import RulesStore

        self.rules = RulesStore(db_path=str(Path(self.tmp.name) / "mem.sqlite3"))

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_four_seeds_idempotent_and_audience(self) -> None:
        self.assertEqual(self.rules.ensure_defaults(), 57)  # 56: +hardest/vault/voice-speed seeds  # 55: +hygiene/intent seeds  # 54: +no-notes-in-repo/five-rounds/secrets seeds  # 52: +ask-first/sandbox/humanlike seed  # 50: +orthography seed  # 49: +learning seed  # 39: +privacy/audience/7x seed  # 38: +5 strict seeds (five-rounds/digits/free-chat/branch-drive/app-link)  # 33: +ask-owner-first seed
        self.assertEqual(self.rules.ensure_defaults(), 0)
        titles = {str(r.get("title") or "") for r in self.rules.list_rules()}
        self.assertIn("قاعدة صارمة: الوصف العام يُعاد كتابته كاملاً مع كل تعديل", titles)
        self.assertIn("قاعدة صارمة: ممنوع ذكر اسم المالك أو البنية الداخلية", titles)
        self.assertIn("قاعدة صارمة: أي قاعدة جديدة بموافقة المالك أولاً", titles)
        by_title = {str(r.get("title") or ""): r for r in self.rules.list_rules()}
        self.assertEqual(by_title["قاعدة صارمة: الوصف العام يُعاد كتابته كاملاً مع كل تعديل"]["audience"], "all")
        self.assertEqual(by_title["قاعدة صارمة: أي قاعدة جديدة بموافقة المالك أولاً"]["audience"], "owner")

    def test_audience_filter_hides_owner_only_rule(self) -> None:
        self.rules.ensure_defaults()
        users_block = self.rules.active_prompt_block(audience="all")
        self.assertIn("يُعاد كتابته من أوله", users_block)
        self.assertNotIn("تُعرض عليه بصياغتها الدقيقة", users_block)
        owner_block = self.rules.active_prompt_block(audience="owner")
        self.assertIn("تُعرض عليه بصياغتها الدقيقة", owner_block)


class TestVoiceSyncWiring(unittest.TestCase):
    def test_server_emits_segments(self) -> None:
        src = Path("web_app.py").read_text(encoding="utf-8")
        self.assertIn('"tts_segment"', src)
        self.assertIn("def split_tts_segments", src)
        self.assertIn('body.get("voice")', src)

    def test_client_plays_segments_with_karaoke(self) -> None:
        js = Path("ui/app.js").read_text(encoding="utf-8")
        self.assertIn("tts_segment", js)
        self.assertIn("enqueueTtsSeg", js)
        self.assertIn("zimil-karaoke", js)
        self.assertIn("voice: Boolean(state.voiceOut)", js)
        css = Path("ui/app.css").read_text(encoding="utf-8")
        self.assertIn(".zimil-karaoke", css)


if __name__ == "__main__":
    unittest.main()
