"""Record 35 tests (owner corrections on Batch 34): step narration visible
to everyone with model/agent/thinking-level owner-only, memory+rules
old/new split wiring, per-rule audit + re-memorize, Drive two-button full
replace, hunter as an on-demand service for every user, photo prompt moved
to Drive (never inside the project), github_pr_checks tool, voice quality
line in digest facts."""
import tempfile
import unittest
from pathlib import Path


class TestStepPrivacy35(unittest.TestCase):
    def test_user_sees_steps_without_internals(self) -> None:
        from zimil.memory.router_memory import model_step_detail, route_step_detail

        user_route = route_step_detail(False, "gemini-secret-model", "high", "سبب داخلي")
        self.assertNotIn("gemini-secret-model", user_route)
        self.assertNotIn("high", user_route)
        self.assertNotIn("سبب داخلي", user_route)
        user_model = model_step_detail(False, "gemini-secret-model", 2)
        self.assertNotIn("gemini-secret-model", user_model)
        self.assertIn("خطوة 3", user_model)

    def test_owner_sees_full_detail(self) -> None:
        from zimil.memory.router_memory import model_step_detail, route_step_detail

        owner_route = route_step_detail(True, "gemini-x", "medium", "سبب")
        self.assertIn("gemini-x", owner_route)
        self.assertIn("medium", owner_route)
        self.assertIn("gemini-x", model_step_detail(True, "gemini-x", 0))


class TestReplaceMemory35(unittest.TestCase):
    def test_full_replace_preserves_status_and_dates(self) -> None:
        from zimil.memory.router_memory import MemoryStore

        with tempfile.TemporaryDirectory() as td:
            mem = MemoryStore(Path(td) / "m.sqlite3")
            mem.save_lesson(kind="lesson", title="درس قديم سيتستبدل", root_cause="س", fix="حل قديم كامل التفاصيل هنا",
                            status="verified", tags="old")
            payload = {
                "verified": [{
                    "kind": "bug", "title": "خطأ الدرايف المستبدل", "root_cause": "سبب",
                    "fix": "الإصلاح الكامل: أعد الاستبدال من النسخة الأحدث", "status": "verified",
                    "confidence": 0.9, "tags": "drive", "plain_summary": "ببساطة: استبدلنا بالنسخة الأحدث",
                    "created_at": 1700000000.0,
                }],
                "candidates": [{
                    "kind": "lesson", "title": "مرشح من النسخة", "root_cause": "",
                    "fix": "محتوى المرشح المستورد من النسخة الاحتياطية", "status": "candidate",
                    "confidence": 0.7, "tags": "", "created_at": 1700000100.0,
                }],
            }
            counts = mem.replace_memory(payload)
            self.assertEqual(counts["verified"], 1)
            self.assertEqual(counts["candidate"], 1)
            self.assertEqual(counts["deleted"], 1)  # the old verified lesson
            verified = mem.list_lessons(status="verified")
            self.assertEqual([v["title"] for v in verified], ["خطأ الدرايف المستبدل"])
            self.assertEqual(float(verified[0].get("created_at") or 0), 1700000000.0)
            # second replace wipes the first copy entirely (new<->old both ways)
            mem.replace_memory({"verified": [], "candidates": payload["candidates"]})
            self.assertEqual(mem.list_lessons(status="verified"), [])


class TestRuleAudit35(unittest.TestCase):
    def test_seed16_and_evaluation(self) -> None:
        from zimil.web.rules_guard import RulesStore, evaluate_rule_quality

        with tempfile.TemporaryDirectory() as td:
            rules = RulesStore(db_path=str(Path(td) / "m.sqlite3"))
            self.assertEqual(rules.ensure_defaults(), 57)  # 56: +hardest/vault/voice-speed seeds  # 55: +hygiene/intent seeds  # 54: +3 strict seeds  # 52: +ask-first/sandbox/humanlike seed  # 50: +orthography seed  # 49: +learning seed  # 39: +privacy/audience/7x seed  # 38: +5 strict seeds (five-rounds/digits/free-chat/branch-drive/app-link)
            titles = [r.get("title") or "" for r in rules.list_rules()]
            self.assertTrue(any("جسر التطوير" in t for t in titles))

        good = evaluate_rule_quality({
            "title": "قاعدة صارمة: ممنوع المسح", "category": "الأمان", "audience": "owner",
            "applies_to": "all",
            "body": "ممنوع منعاً باتاً مسح أي محادثة من غير إذن المالك الصريح، ولازم التأكيد قبل أي حذف دايماً.",
        })
        self.assertEqual(good["problems"], [])
        self.assertGreaterEqual(good["clarity_pct"], 70)

        poor = evaluate_rule_quality({"title": "", "body": "قصير", "category": "", "audience": "", "applies_to": ""})
        self.assertTrue(poor["problems"])

    def test_notify_second_action_roundtrip(self) -> None:
        from zimil.web.rules_guard import OwnerNotifyStore

        with tempfile.TemporaryDirectory() as td:
            store = OwnerNotifyStore(Path(td) / "n.sqlite3")
            n = store.create(title="🎙️ بصمة صوتك خلصت", body="فعّلها", kind="voiceprint",
                             chat_id="owner-digest", action_url="#voiceprint-settings",
                             action_url_2="#owner-device-card", action_label_2="🎙️ بصمة وضع المالك (من أي جهاز)")
            got = store.get(int(n["id"]))
            self.assertEqual(got.get("action_url"), "#voiceprint-settings")
            self.assertEqual(got.get("action_url_2"), "#owner-device-card")
            self.assertIn("وضع المالك", got.get("action_label_2") or "")


class TestHunterForEveryone35(unittest.TestCase):
    def test_hunter_auto_allowed_for_users(self) -> None:
        src = Path("zimil/memory/router_memory.py").read_text(encoding="utf-8")
        self.assertIn('tool_name in ("hunter_search", "hunter_prepare")', src)

    def test_hunter_descriptions_any_user(self) -> None:
        src = Path("tools/builtin.py").read_text(encoding="utf-8") + Path("tools/builtin_register.py").read_text(encoding="utf-8")  # 53 split
        self.assertIn("خدمة جاهزة لأي مستخدم أو المالك", src)


class TestGithubChecksTool35(unittest.TestCase):
    def test_registered_and_validates_repo(self) -> None:
        from tools.builtin import _tool_github_pr_checks, register_builtin_tools
        from tools.registry import ToolRegistry

        reg = ToolRegistry()
        register_builtin_tools(reg)
        self.assertIn("github_pr_checks", [(x.get("name") if isinstance(x, dict) else x.name) for x in reg.list_tools()])
        res = _tool_github_pr_checks({}, None)
        self.assertFalse(res.get("ok"))


class TestDigestQuality35(unittest.TestCase):
    def test_voice_quality_fact(self) -> None:
        import time

        from zimil.memory.router_memory import MemoryStore
        from zimil.studio.tool_catalog import ToolProposalsStore
        from zimil.voice.voice_guard import VoiceProfileStore
        from zimil.web.digest_reports import collect_digest_facts
        from zimil.web.rules_guard import OwnerNotifyStore, ReportsStore, RulesStore

        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "m.sqlite3"
            mem = MemoryStore(db)
            vs = VoiceProfileStore(db)
            vs.enroll({"bands": [1, 2, 3, 4], "duration_s": 30.0, "f0_hz": 110}, mood="normal", owner_id="owner")
            now = time.time()
            facts = collect_digest_facts(
                memory=mem,
                rules=RulesStore(db_path=str(db)),
                reports=ReportsStore(db_path=db, reports_dir=Path(td) / "reports"),
                notify=OwnerNotifyStore(db),
                proposals=ToolProposalsStore(db),
                since=now - 86400, until=now,
            )
            vq = facts.get("voiceprint_quality") or {}
            self.assertGreaterEqual(int(vq.get("count") or 0), 1)
            self.assertTrue(any("جودة بصمة" in str(i) for i in (vq.get("items") or [])))


class TestDriveAndPromptWiring35(unittest.TestCase):
    def test_drive_replace_wiring(self) -> None:
        self.assertIn("/api/backups/drive/replace-latest",
                      Path("web_app.py").read_text(encoding="utf-8"))
        self.assertIn("drive_replace_latest",
                      Path("zimil/ops/backup.py").read_text(encoding="utf-8"))
        idx = Path("ui/index.html").read_text(encoding="utf-8")
        self.assertIn("احفظ نسخة السيرفر الحالي على Drive", idx)
        self.assertIn("اسحب نسخة من Drive (كل النسخ المرقّمة)", idx)  # 36: versions list button
        v2 = Path("ui/zimil-v2.js").read_text(encoding="utf-8")
        for needle in ("data-znotvoice2", "data-zruleaudit", "data-zrulereaffirm",
                       "قديم — الأرشيف الموثّق", "جديد — لسه واصل", "open-version"):  # 38: branch pull (backend replace route kept)
            self.assertIn(needle, v2)

    def test_prompt_lives_on_drive_not_repo(self) -> None:
        self.assertFalse(Path("PHOTO_CHAT_PROMPT.md").exists())
        self.assertNotIn("PHOTO_CHAT_PROMPT",
                         Path("scripts/zimil_tree.py").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
