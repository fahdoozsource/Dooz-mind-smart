"""Record 39: privacy firewall, sandbox profiles + ephemeral credentials,
audience toggles, 7x attestation, merge advice, wake-only UI, knowledge
base, router tool, specialist agents, voice policy.
"""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from zimil.core import config as config
from zimil.core.audit5 import five_round_audit
from zimil.core.privacy_firewall import args_contain_secret, scrub_outbound
from zimil.core.router_text_utils import detect_user_correction
from zimil.ops import voice_lab as voice_lab_mod


def _fake_key() -> str:
    return "sk-" + "proj-" + ("Ab9" * 8)


class TestPrivacyFirewall39(unittest.TestCase):
    def test_scrub_blocks_secrets_paths_emails_internal(self):
        text = f"المفتاح {_fake_key()} والمسار /home/doozsecretuser/x وبريد someone@example.com وملف data/memory.sqlite3 ونص عادي"
        clean, found = scrub_outbound(text)
        self.assertNotIn("sk-", clean)
        self.assertNotIn("doozsecretuser", clean)
        self.assertNotIn("someone@example.com", clean)
        self.assertNotIn("memory.sqlite3", clean)
        self.assertIn("نص عادي", clean)
        self.assertTrue(found)

    def test_args_contain_secret_deep(self):
        self.assertTrue(args_contain_secret({"a": {"b": [_fake_key()]}}))
        self.assertFalse(args_contain_secret({"q": "ما هو الطقس غداً في القاهرة"}))

    def test_provider_scrub_applied(self):
        from zimil.providers.router_providers import _privacy_scrub

        msgs, system = _privacy_scrub(
            [{"role": "user", "content": f"المفتاح {_fake_key()}"}],
            "system " + _fake_key(),
        )
        self.assertNotIn("sk-", msgs[0]["content"])
        self.assertNotIn("sk-", system)

    def test_findings_log_has_no_content(self):
        from zimil.core.privacy_firewall import record_findings

        with tempfile.TemporaryDirectory() as td:
            target = Path(td) / "privacy_findings.jsonl"
            with mock.patch.object(config, "DATA_DIR", Path(td)):
                record_findings({"managed_key": 1, "email": 3}, context="unit")
                lines = target.read_text(encoding="utf-8").strip().splitlines()
                self.assertEqual(len(lines), 1)
                rec = json.loads(lines[0])
                blob = json.dumps(rec, ensure_ascii=False)
                self.assertNotIn("sk-", blob)
                self.assertNotIn("@", blob)
                self.assertEqual(rec["findings"]["email"], 3)


class TestRegistryGates39(unittest.TestCase):
    def _registry(self):
        from tools.builtin import register_builtin_tools
        from tools.registry import ToolRegistry

        reg = ToolRegistry()
        register_builtin_tools(reg)
        return reg

    def test_tools_62_and_new_present(self):
        reg = self._registry()
        self.assertEqual(len(reg._tools), 62)
        for name in ("knowledge_lookup", "router_admin", "sandbox_profiles", "sandbox_credential_request"):
            self.assertIn(name, reg._tools)

    def test_owner_audience_blocked_for_user(self):
        from tools.registry import ToolContext

        reg = self._registry()
        ctx = ToolContext(source="web", user_role="user", user_id="u1")
        res = reg.execute("sandbox_profiles", {}, ctx)
        self.assertFalse(res["ok"])
        ctx_owner = ToolContext(source="web", user_role="owner", user_id="owner")
        res2 = reg.execute("sandbox_profiles", {}, ctx_owner)
        self.assertTrue(res2["ok"])

    def test_secret_args_blocked_before_handler(self):
        from tools.registry import ToolContext

        reg = self._registry()
        ctx = ToolContext(source="web", user_role="owner", user_id="owner")
        res = reg.execute("memory_search", {"query": _fake_key()}, ctx)
        self.assertFalse(res["ok"])
        self.assertIn("حجب", res["error"])

    def test_tool_result_scrubbed(self):
        from tools.registry import ToolContext

        reg = self._registry()

        class _FakeMemory:
            def search_lessons(self, query="", limit=5, audience=None):
                return [{"title": "x", "fix": _fake_key()}]

        ctx = ToolContext(source="web", user_role="owner", user_id="owner", memory_api=_FakeMemory())
        res = reg.execute("memory_search", {"query": "anything"}, ctx)
        self.assertTrue(res["ok"])
        self.assertNotIn("sk-", json.dumps(res, ensure_ascii=False))


class TestSandboxProfiles39(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self._store = Path(self._td.name) / "creds.json"
        self._data_dir = config.DATA_DIR
        config.DATA_DIR = Path(self._td.name)
        import zimil.ops.sandbox_profiles as sp

        self._sp = sp
        sp._STORE = self._store

    def tearDown(self):
        self._sp._STORE = self._data_dir / "sandbox_credentials.json"
        config.DATA_DIR = self._data_dir
        self._td.cleanup()

    def test_profiles_isolated_dirs(self):
        self.assertNotEqual(self._sp.profile_dir("work"), self._sp.profile_dir("experiments"))
        d = self._sp.ensure_profile("media")
        self.assertTrue((d / "runs").exists())
        self.assertEqual({p["id"] for p in self._sp.list_profiles()}, {"work", "experiments", "media", "web"})

    def test_ephemeral_lifecycle_wipes(self):
        req = self._sp.request_credential("router password", "work")
        rid = req["request_id"]
        self.assertTrue(self._sp.set_credential(rid, "s3cr3t-value"))
        self.assertIn("s3cr3t-value", self._store.read_text(encoding="utf-8"))
        spent = self._sp.consume_credential(rid, profile="work")
        self.assertEqual(spent["secret"], "s3cr3t-value")
        self.assertNotIn("s3cr3t-value", self._store.read_text(encoding="utf-8"))
        self.assertIsNone(self._sp.consume_credential(rid, profile="work"))
        pub = self._sp.public_requests()
        self.assertNotIn("secret", pub[0])
        self.assertFalse(pub[0]["has_secret"])

    def test_expired_credential_wiped(self):
        req = self._sp.request_credential("old key", "web")
        self.assertTrue(self._sp.set_credential(req["request_id"], "stale-secret", ttl_sec=60))
        store = json.loads(self._store.read_text(encoding="utf-8"))
        store[req["request_id"]]["expires_at"] = 0
        self._store.write_text(json.dumps(store), encoding="utf-8")
        self.assertIsNone(self._sp.consume_credential(req["request_id"]))
        self.assertNotIn("stale-secret", self._store.read_text(encoding="utf-8"))


class TestAudienceAndAttest39(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        root = Path(self._td.name)
        from zimil.memory.router_memory import MemoryStore
        from zimil.web.rules_guard import RulesStore

        self.memory = MemoryStore(db_path=root / "m.sqlite3", md_log_path=root / "log.md")
        self.rules = RulesStore(root / "r.sqlite3")

    def tearDown(self):
        self._td.cleanup()

    def test_lesson_audience_filter_and_attest_reset(self):
        # An asserted "verified" flag without reviewable evidence must remain private.
        ok = self.memory.save_lesson(
            kind="knowledge",
            title="سر مالك خاص بالحساب",
            root_cause="حساسيه",
            fix="خاص بالمالك فقط ولا يظهر للمستخدمين العاديين أبداً هنا",
            status="verified",
            audience="all",
            tags="private39",
        )
        self.assertTrue(ok)
        self.assertEqual(self.memory.search_lessons("سر مالك خاص", audience="all"), [])
        owner_hits = self.memory.search_lessons("سر مالك خاص", status=None, audience="owner")
        self.assertEqual(len(owner_hits), 1)
        self.assertEqual(owner_hits[0]["status"], "candidate")
        with self.assertRaises(ValueError):
            self.memory.set_lesson_audience(owner_hits[0]["id"], "all")

        shared = self.memory.save_lesson(
            kind="knowledge",
            title="مرجع علمي موثق للمشاركة",
            root_cause="مراجعة مصدر مستقل",
            fix="يُستخدم النص الداعم بعد التحقق من المصدر وتاريخ الوصول.",
            status="verified",
            audience="owner",
            evidence=[{
                "source": "https://example.org/article",
                "accessed_at": "2027-01-01T10:00:00Z",
                "passage": "النص الداعم الذي تمت مراجعته بصورة مباشرة.",
            }],
            tags="public39",
        )
        self.assertTrue(shared)
        self.memory.set_lesson_audience(int(self.memory.list_lessons(status="verified", limit=1)[0]["id"]), "all")
        hits = self.memory.search_lessons("مرجع علمي موثق", audience="all")
        self.assertEqual(len(hits), 1)
        lid = hits[0]["id"]
        for _ in range(7):
            row = self.memory.attest_lesson(lid)
        self.assertEqual(row["attest_done"], 1)
        self.memory.set_lesson_audience(lid, "owner")
        row = self.memory.get_lesson(lid)
        self.assertEqual(row["audience"], "owner")
        self.assertEqual(row["attest_count"], 0)
        self.assertEqual(self.memory.search_lessons("مرجع علمي موثق", audience="all"), [])

    def test_rules_seed25_and_sevenfold(self):
        self.rules.ensure_defaults()
        rules = self.rules.list_rules()
        self.assertEqual(len(rules), 64)
        seed = [r for r in rules if "التأكيد السباعي" in str(r.get("title") or "")]
        self.assertEqual(len(seed), 1)
        self.assertEqual(seed[0]["audience"], "owner")
        rid = int(seed[0]["id"])
        for _ in range(3):
            row = self.rules.reaffirm(rid)
        self.assertEqual(int(row["attest_count"]), 3)
        self.rules.update(rid, body=str(seed[0]["body"]) + " تعديل جديد.")
        self.assertEqual(int(self.rules.get(rid)["attest_count"]), 0)
        for _ in range(7):
            row = self.rules.reaffirm(rid)
        self.assertEqual(int(row["attest_done"]), 1)

    def test_merge_advice_multi_method(self):
        shared = " ".join(["شحن", "البطارية", "حل", "مشكلة", "كاملة", "تفاصيل", "خطوات", "شرح"] * 6)
        a = five_round_audit(
            title="طريقة حل مشكلة الشحن خطوات كاملة",
            body=f"طريقة بديلة أيضاً كمان. {shared}",
            kind="lesson",
            existing=[{"title": "طريقة حل مشكلة الشحن خطوات كاملة", "body": f"أيضاً طريقة أخرى. {shared}"}],
        )
        self.assertEqual(a["merge_advice"]["relation"], "multi_method")
        self.assertIn("الطريقة 1", a["merge_advice"]["advice"])

    def test_correction_phrases_expanded(self):
        for phrase in ("مش عاجبني الشغل ده", "ردك مش حلو خالص", "مش مرضي من شغلك", "لا مش صح", "انت غلط"):
            self.assertTrue(detect_user_correction(phrase), phrase)
        self.assertFalse(detect_user_correction("صباح الخير يا زميل"))


class TestKnowledgeBase39(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        import zimil.ops.knowledge_base as kb

        self._kb = kb
        self._old_dir = kb._DIR
        self._old_store = kb._STORE
        kb._DIR = Path(self._td.name)
        kb._STORE = Path(self._td.name) / "entries.jsonl"

    def tearDown(self):
        self._kb._DIR = self._old_dir
        self._kb._STORE = self._old_store
        self._td.cleanup()

    def test_seed_lookup_with_sources(self):
        n = self._kb.seed_if_empty()
        self.assertGreaterEqual(n, 20)
        hits = self._kb.lookup("ميكلسون مورلي الأثير", audience=None)
        self.assertTrue(hits)
        self.assertIn("أثير", hits[0]["title"])
        self.assertTrue(hits[0].get("source"))
        self.assertEqual(hits[0]["knowledge_status"], "legacy_review_required")
        self.assertEqual(self._kb.lookup("ميكلسون مورلي الأثير", audience="all"), [])

    def test_pending_audience_then_attest(self):
        self._kb.seed_if_empty()
        entry = self._kb.add_entry(
            title="حقيقة جديدة للاختبار",
            body="معلومة موثقة للاختبار مع شرح كامل ومفصل يفيد المستخدم بوضوح تام هنا الآن.",
            source="documented source 2024",
            audience=None,
        )
        self.assertTrue(entry["needs_owner_audience_decision"])
        self.assertEqual(entry["audience"], "owner")
        self.assertEqual(entry["knowledge_status"], "candidate_unverified")
        self.assertEqual(self._kb.lookup("حقيقة جديدة للاختبار", audience="all"), [])
        with self.assertRaises(ValueError):
            self._kb.set_audience(entry["id"], "all")
        verified = self._kb.verify_entry(
            entry["id"],
            reviewer="owner",
            evidence=[{
                "source": "https://example.org/fact",
                "accessed_at": "2027-01-01T10:00:00Z",
                "passage": "مقطع داعم مباشر للمعلومة الجديدة.",
            }],
        )
        self.assertEqual(verified["knowledge_status"], "verified")
        self._kb.set_audience(entry["id"], "all")
        self.assertTrue(self._kb.lookup("حقيقة جديدة للاختبار", audience="all"))
        for _ in range(7):
            row = self._kb.attest(entry["id"])
        self.assertEqual(row["attest_done"], 1)

    def test_shared_knowledge_requires_fresh_evidence_and_owner_approval(self):
        from zimil.core.change_policy import memory_admission
        import time

        recent = [{
            "source": "https://example.org/fact",
            "accessed_at": time.time(),
            "passage": "مقطع يدعم الادعاء بصورة مباشرة.",
        }]
        base = {
            "source": "https://example.org/fact",
            "captured_at": time.time(),
            "category": "science",
            "access": "all",
            "review_status": "verified",
            "reviewer": "owner",
            "evidence": recent,
        }
        self.assertEqual(memory_admission(base)["tier"], "candidate_incomplete")
        approved = {**base, "owner_approved": True}
        self.assertEqual(memory_admission(approved)["tier"], "verified_reusable")
        stale = [{**recent[0], "accessed_at": time.time() - 500 * 86400}]
        result = memory_admission({**approved, "evidence": stale})
        self.assertFalse(result["reusable_without_fresh_search"])
        self.assertEqual(result["freshness_status"], "stale")

    def test_lookup_rejects_single_token_false_positive(self):
        self._kb.seed_if_empty()
        self.assertEqual(self._kb.lookup("معلومة غير مثبتة", audience="all"), [])
        owner_hits = self._kb.lookup("ميكلسون مورلي الأثير", audience=None)
        self.assertTrue(owner_hits)
        self.assertEqual(owner_hits[0]["knowledge_status"], "legacy_review_required")
        self.assertEqual(self._kb.lookup("ميكلسون مورلي الأثير", audience="all"), [])

    def test_shared_candidate_stays_private_without_evidence(self):
        self._kb.seed_if_empty()
        entry = self._kb.add_entry(
            title="معلومة غير مثبتة",
            body="ادعاء جديد لم يرفق معه دليل مستقل بعد.",
            source="https://example.org",
            audience="all",
        )
        self.assertEqual(entry["audience"], "owner")
        self.assertTrue(entry["pending_verification"])
        self.assertEqual(self._kb.lookup("معلومة غير مثبتة", audience="all"), [])


class TestAgentsVoiceRouter39(unittest.TestCase):
    def test_roster_20_and_dispatch(self):
        from zimil.brain.agents import AGENT_ROSTER, assign_agents

        self.assertEqual(len(AGENT_ROSTER), 25)
        self.assertEqual(assign_agents("اعمل لعبة بمراحل وتحكم كويس")["specialist"]["id"], "gamedesigner")
        self.assertEqual(assign_agents("تقييم أداء الوكلاء ومساءلة المخطئ")["specialist"]["id"], "hrevaluator")

    def test_voice_policy_no_impersonation(self):
        self.assertIn("ممنوع منعاً باتاً تقليد", voice_lab_mod.VOICE_POLICY)
        self.assertIn("لا يشبه أي شخص", voice_lab_mod.VOICE_POLICY)
        with tempfile.TemporaryDirectory() as td:
            status = voice_lab_mod.voice_lab_status(Path(td))
            self.assertIn("voice_policy", status)

    def test_router_host_cleaning_and_probe_shape(self):
        from zimil.ops.router_admin import _clean_host, probe_gateway

        self.assertEqual(_clean_host("http://192.168.1.1:8080/admin"), "192.168.1.1")
        out = probe_gateway("127.0.0.1:9", timeout=2)
        self.assertIn("reachable", out)
        self.assertEqual(out["host"], "127.0.0.1")


class TestWakeOnlyUi39(unittest.TestCase):
    def _read(self, rel):
        return (config.BASE_DIR / rel).read_text(encoding="utf-8")

    def test_no_call_button_wake_word_only(self):
        idx = self._read("ui/index.html")
        self.assertNotIn('id="btn-live-voice-open"', idx)
        self.assertIn("كلمني", idx)
        self.assertIn("بقولك يا زميل", idx)

    def test_verdict_panel_and_urgent_and_fade(self):
        app_js = self._read("ui/app.js")
        self.assertIn("هل نجحت المهمة؟", app_js)
        v2 = self._read("ui/zimil-v2.js")
        self.assertIn("urgent_voice", v2)
        self.assertIn("ZIMIL_FADE_SHEET", v2)
        self.assertIn("مثبّتة 7/7", v2)
        css = self._read("ui/app.css")
        self.assertIn("zimil-fading", css)

    def test_version_current(self):
        self.assertEqual(config.APP_VERSION, "2.9.4")


if __name__ == "__main__":
    unittest.main()
