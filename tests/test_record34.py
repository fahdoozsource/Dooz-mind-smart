"""Record 34 tests: think-first plan announcement (owner-only internals),
per-lesson memory evaluation, 120-minute voiceprint lifecycle + weekly
prune + notify action, hunter potential assessment + contact links +
country-scoped discovery, strict rules #14/#15, Drive-latest UI hooks,
photo-chat prompt readiness."""
import tempfile
import unittest
from pathlib import Path


class TestPlanAnnouncement34(unittest.TestCase):
    def test_owner_sees_agent_and_model(self) -> None:
        from zimil.memory.router_memory import build_plan_announcement

        plan = build_plan_announcement(
            "صلّح خطأ التيرمكس",
            {"manager": {"name": "القبطان"}, "specialist": {"name": "خوارزمي"}, "reviewer": {"name": "مرصاد"}},
            first_model="gemini-4-hydrogen", thinking_level="medium", is_owner=True,
        )
        self.assertIn("فهمت منك", plan["text"])
        self.assertIn("هعمل إيه", plan["text"])
        self.assertIn("خوارزمي", plan["text"])
        self.assertIn("gemini-4-hydrogen", plan["text"])
        self.assertIn("تصحيحك", plan["text"])  # stop/correct invitation

    def test_user_never_sees_internals(self) -> None:
        from zimil.memory.router_memory import build_plan_announcement

        plan = build_plan_announcement(
            "اشرحلي درس فيزياء",
            {"manager": {"name": "القبطان"}, "specialist": {"name": "خوارزمي"}, "reviewer": {}},
            first_model="gemini-4-hydrogen", thinking_level="high", is_owner=False,
        )
        self.assertNotIn("خوارزمي", plan["text"])
        self.assertNotIn("gemini-4-hydrogen", plan["text"])
        self.assertIn("أحلّل الطلب", plan["text"])


class TestLessonEvaluation34(unittest.TestCase):
    def test_verified_good_lesson_scores(self) -> None:
        from zimil.memory.router_memory import evaluate_lesson_quality

        ev = evaluate_lesson_quality({
            "kind": "bug", "status": "verified", "confidence": 0.95,
            "title": "إصلاح بورت التيرمكس", "fix": "شغّل dooz stop ثم dooz وشيّك على المنفذ 8080 بعناية كاملة",
            "root_cause": "البورت كان محجوزاً بعملية قديمة عالقة", "plain_summary": "ببساطة: وقّف وشغّل تاني",
            "tags": "termux,port",
        })
        self.assertEqual(ev["role"], "خطأ وإصلاح")
        self.assertGreaterEqual(ev["clarity_pct"], 80)
        self.assertGreaterEqual(ev["usefulness_pct"], 70)
        self.assertIn("يُحتفظ به", ev["recommendation"])

    def test_candidate_needs_owner_decision(self) -> None:
        from zimil.memory.router_memory import evaluate_lesson_quality

        ev = evaluate_lesson_quality({
            "kind": "knowledge", "status": "candidate", "confidence": 0.4,
            "title": "معلومة جديدة", "fix": "قصيرة", "root_cause": "", "plain_summary": "", "tags": "",
        })
        self.assertTrue(ev["problems"])
        self.assertIn("قرارك", ev["recommendation"])
        for key in ("importance_pct", "usefulness_pct", "clarity_pct"):
            self.assertTrue(0 <= ev[key] <= 100)


class TestStrictRules34(unittest.TestCase):
    def test_two_new_rules_seeded(self) -> None:
        from zimil.web.rules_guard import RulesStore

        with tempfile.TemporaryDirectory() as td:
            rules = RulesStore(db_path=str(Path(td) / "m.sqlite3"))
            self.assertEqual(rules.ensure_defaults(), 57)  # 56: +hardest/vault/voice-speed seeds  # 55: +hygiene/intent seeds  # 54: +3 strict seeds  # 52: +ask-first/sandbox/humanlike seed  # 50: +orthography seed  # 49: +learning seed  # 39: +privacy/audience/7x seed  # 38: +5 strict seeds (five-rounds/digits/free-chat/branch-drive/app-link)
            titles = [r.get("title") or "" for r in rules.list_rules()]
            self.assertTrue(any("يعلن خطته قبل الشغل" in t for t in titles))
            self.assertTrue(any("صفر أخطاء" in t for t in titles))


class TestVoiceLearning34(unittest.TestCase):
    def _feats(self, dur: float) -> dict:
        return {"bands": [1, 2, 3, 4, 5, 6], "duration_s": dur, "f0_hz": 120, "rms": 0.2}

    def test_learning_to_120_and_prune_keeps_target(self) -> None:
        from zimil.voice.voice_guard import VALID_MOODS, VoiceProfileStore

        with tempfile.TemporaryDirectory() as td:
            st = VoiceProfileStore(Path(td) / "v.sqlite3")
            st.enroll(self._feats(0.5), mood="normal", owner_id="u1")  # too short: never counts
            early = st.learning_status("u1")
            self.assertFalse(early["ready"])
            self.assertEqual(early["percent"], 0)
            for m in VALID_MOODS:
                for _ in range(48):
                    st.enroll(self._feats(30.0), mood=m, owner_id="u1")  # 5*48*30s = 120 min
            ready = st.learning_status("u1")
            self.assertTrue(ready["ready"])
            self.assertEqual(ready["minutes"], 120.0)
            self.assertEqual(ready["percent"], 100)
            pruned = st.prune_samples("u1", keep_per_mood=10)
            self.assertGreaterEqual(pruned["deleted"], 1)  # the short blip at least
            after = st.learning_status("u1")
            self.assertGreaterEqual(after["minutes"], 120.0)  # never below target once ready
            self.assertTrue(after["ready"])


class TestNotifyAction34(unittest.TestCase):
    def test_action_url_roundtrip(self) -> None:
        from zimil.web.rules_guard import OwnerNotifyStore

        with tempfile.TemporaryDirectory() as td:
            store = OwnerNotifyStore(Path(td) / "n.sqlite3")
            n = store.create(title="🎙️ بصمة صوتك خلصت", body="فعّلها", kind="voiceprint",
                             chat_id="owner-digest", action_url="#voiceprint-settings")
            got = store.get(int(n["id"]))
            self.assertEqual(got.get("action_url"), "#voiceprint-settings")
            items = store.list_items(pending_only=True)
            self.assertTrue(any(i.get("action_url") == "#voiceprint-settings" for i in items))
            self.assertIsNotNone(store.resolve(int(n["id"])))


class TestHunter34(unittest.TestCase):
    def _strong(self) -> dict:
        return {
            "name": "مخبز النور", "category": "مخابز وحلويات",
            "about": "نبحث عن محاسب وعميلنا بيطلب تطبيق حجز أونلاين",
            "phone": "+20 100 123 4567", "emails": ["info@bakery.example"],
            "website": "https://bakery.example",
            "socials": {"instagram": "@bakery.eg", "facebook": "https://facebook.com/bakery"},
            "signals": ["يبدو أنه يبحث عن موظفين/تعيينات", "فيه إشارات لاحتياج أو مشكلة قائمة"],
        }

    def test_assessment_and_links(self) -> None:
        from zimil.ops.hunter import assess_candidate, contact_links

        a = assess_candidate(self._strong(), "برنامج محاسبة للمخابز")
        self.assertGreaterEqual(a["potential_pct"], 45)
        self.assertIn("عميل محتمل", a["verdict"])
        self.assertGreater(a["contactability_pct"], 60)
        links = contact_links(self._strong())
        self.assertEqual(links.get("call"), "tel:+201001234567")
        self.assertTrue(str(links.get("whatsapp")).startswith("https://wa.me/201001234567"))
        self.assertEqual(links.get("email"), "mailto:info@bakery.example")
        self.assertEqual(links.get("instagram"), "https://www.instagram.com/bakery.eg")
        self.assertEqual(links.get("facebook"), "https://facebook.com/bakery")
        self.assertIn("maps/search", str(links.get("map")))

    def test_weak_candidate_flagged(self) -> None:
        from zimil.ops.hunter import assess_candidate

        a = assess_candidate({"name": "محل مجهول"}, "خدمة ما")
        self.assertLess(a["potential_pct"], 45)
        self.assertTrue(any("وسيلة تواصل" in r for r in a["risks"]))

    def test_country_scopes_discovery(self) -> None:
        from zimil.ops.hunter import discover_candidates

        seen: dict = {}

        def fake_places(area: str, osm_filter: str = "", limit: int = 12) -> list:
            seen["area"] = area
            c = self._strong()
            return [c]

        def fake_web(query: str, limit: int = 8) -> list:
            seen["query"] = query
            return []

        res = discover_candidates(
            service="برنامج محاسبة للمخابز", area="القاهرة", country="مصر",
            fetchers={"places": fake_places, "web": fake_web},
        )
        self.assertIn("مصر", seen["area"])
        self.assertIn("مصر", seen["query"])
        cand = res["candidates"][0]
        self.assertIn("assessment", cand)
        self.assertIn("whatsapp", cand["contact_links"])


class TestDigestVoiceFact34(unittest.TestCase):
    def test_ready_unactivated_voiceprint_in_facts(self) -> None:
        import time

        from zimil.memory.router_memory import MemoryStore
        from zimil.web.digest_reports import collect_digest_facts
        from zimil.studio.tool_catalog import ToolProposalsStore
        from zimil.web.rules_guard import OwnerNotifyStore, ReportsStore, RulesStore
        from zimil.voice.voice_guard import VALID_MOODS, VoiceProfileStore

        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "m.sqlite3"
            mem = MemoryStore(db)
            vs = VoiceProfileStore(db)
            feats = {"bands": [1, 2, 3, 4], "duration_s": 30.0, "f0_hz": 110}
            for m in VALID_MOODS:
                for _ in range(48):
                    vs.enroll(feats, mood=m, owner_id="owner")
            now = time.time()
            facts = collect_digest_facts(
                memory=mem,
                rules=RulesStore(db_path=str(db)),
                reports=ReportsStore(db_path=db, reports_dir=Path(td) / "reports"),
                notify=OwnerNotifyStore(db),
                proposals=ToolProposalsStore(db),
                since=now - 86400, until=now,
            )
            vp = facts.get("voiceprint_pending_activation") or {}
            self.assertGreaterEqual(int(vp.get("count") or 0), 1)


class TestDriveAndPrompt34(unittest.TestCase):
    def test_ui_hooks_present(self) -> None:
        idx = Path("ui/index.html").read_text(encoding="utf-8")
        self.assertIn("bak-drive-latest-btn", idx)
        self.assertIn("آخر نسخة Drive", idx)
        v2 = Path("ui/zimil-v2.js").read_text(encoding="utf-8")
        self.assertIn("zimilDriveLatest", v2)
        self.assertIn("data-zmemaudit", v2)
        self.assertIn("data-znotvoice", v2)
        self.assertIn("voice_learning", v2)

    def test_photo_prompt_not_in_repo(self) -> None:
        # Record 35 (owner strict rule #16): the photo-chat prompt lives on
        # the owner's linked Drive, never inside the project/ZiMiL.
        self.assertFalse(Path("PHOTO_CHAT_PROMPT.md").exists())

    def test_self_check_script_exists(self) -> None:
        s = Path("scripts/zimil_self_check.py")
        self.assertTrue(s.is_file())
        self.assertIn("OTHER", s.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
