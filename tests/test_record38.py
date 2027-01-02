"""Record 38 acceptance tests: digits, five-round audit, rules seeds,
correction protocol, Drive branches, cleanup, faults place, new tools."""

import tempfile
import unittest
from pathlib import Path

from zimil.core import config as config
from zimil.core.audit5 import five_round_audit
from zimil.core.puzzle import break_puzzle
from zimil.core.router_text_utils import (
    detect_user_correction,
    extract_correction_marker,
    normalize_digits,
    sanitize_output,
)
from zimil.core.style_check import analyze_ai_patterns
from zimil.ops import faults as faults_mod
from zimil.ops.backup import create_memory_branch, list_memory_branches, memory_branches_dir
from zimil.ops.inspect_security import run_cleanup
from zimil.ops.voice_lab import VOICE_POLICY, prepare_manifest, voice_lab_dir, voice_lab_status
from zimil.web.rules_guard import RulesStore, evaluate_rule_quality


class TestRecord38Digits(unittest.TestCase):
    def test_normalize_digits(self):
        self.assertEqual(normalize_digits("السعر ١٢٣٤٥ والكمية ٦٧٨٩٠"), "السعر 12345 والكمية 67890")
        self.assertEqual(normalize_digits("۱۲۳"), "123")

    def test_sanitize_output_western_only(self):
        out = sanitize_output("النتيجة ٤٢ من ١٠٠")
        self.assertIn("42", out)
        self.assertIn("100", out)
        self.assertFalse(any("٠" <= ch <= "٩" or "۰" <= ch <= "۹" for ch in out))


class TestRecord38Correction(unittest.TestCase):
    def test_detect_phrases(self):
        self.assertTrue(detect_user_correction("انت غلطت في الرد اللي فات"))
        self.assertTrue(detect_user_correction("you made a mistake above"))
        self.assertFalse(detect_user_correction("شكرا على المساعدة"))
        self.assertFalse(detect_user_correction(""))

    def test_marker_roundtrip(self):
        text, marker = extract_correction_marker("آسف، تقصد «بورصة» [[CORRECTION: بورصه => بورصة]]")
        self.assertNotIn("[[CORRECTION", text)
        self.assertIsNotNone(marker)
        self.assertEqual(marker["wrong"], "بورصه")
        self.assertEqual(marker["right"], "بورصة")

        clean, none_marker = extract_correction_marker("رد عادي من غير تصحيح")
        self.assertEqual(none_marker, None)
        self.assertIn("رد عادي", clean)


class TestRecord38FiveRounds(unittest.TestCase):
    def test_good_vs_bad(self):
        good = five_round_audit(
            "rule",
            "حفظ نسخة احتياطية قبل أي تعديل",
            "قبل تعديل أي ملف مهم لازم نحفظ نسخة احتياطية كاملة ونرجع لها عند الحاجة، لأن التعديل ممكن يكسر الشغل. "
            "وفق مرجع 2025: يُراجع كل أسبوع.",
            audience="owner",
        )
        self.assertEqual(len(good["rounds"]), 5)
        self.assertGreaterEqual(good["accuracy_pct"], 60)
        bad = five_round_audit("rule", "x", "y")
        self.assertLess(bad["accuracy_pct"], good["accuracy_pct"])

    def test_completeness_is_not_factual_accuracy(self):
        res = five_round_audit(
            "research", "ادعاء تجريبي",
            "هذا نص طويل نسبيًا يصف ادعاءً يحتاج إلى تحقق من مصدر مستقل.",
            sources="https://example.org",
        )
        self.assertEqual(res["audit_completeness_pct"], 100)
        self.assertEqual(res["factual_reliability_status"], "unresolved")
        self.assertIsNone(res["confidence_pct"])
        self.assertTrue(res["accuracy_metric_deprecated"])

    def test_structured_evidence_and_explicit_verification(self):
        res = five_round_audit(
            "research", "ادعاء تجريبي",
            "هذا نص طويل يصف ادعاءً تم التحقق منه من مصدر موثق ومراجعة المقطع الداعم.",
            evidence=[{
                "source": "https://example.org/article",
                "accessed_at": "2027-01-01T10:00:00Z",
                "passage": "النص الذي يدعم الادعاء بصورة مباشرة.",
            }],
            verification_status="verified",
            reviewer="owner-test",
        )
        self.assertEqual(res["factual_reliability_status"], "verified")
        self.assertEqual(res["evidence_records_count"], 1)
        self.assertEqual(len(res["rounds"]), 5)
        self.assertTrue(all(r["completed"] for r in res["rounds"]))

    def test_secret_rejected(self):
        fake = "sk-" + "proj-" + ("A1" * 10)
        res = five_round_audit("lesson", "مفتاحي", f"المفتاح هو {fake} احفظه", audience="owner")
        self.assertEqual(res["verdict"], "reject")

    def test_duplicate_conflict(self):
        existing = [{"id": 1, "title": "قاعدة الحفظ", "body": "احفظ نسخة احتياطية قبل أي تعديل على الملفات المهمة دايما"}]
        res = five_round_audit(
            "rule",
            "قاعدة الحفظ",
            "احفظ نسخة احتياطية قبل أي تعديل على الملفات المهمة دايما",
            existing=existing,
            audience="owner",
        )
        self.assertTrue(res["conflicts"] or res["verdict"] != "approve")

    def test_wired_into_rule_quality(self):
        ev = evaluate_rule_quality(
            {"title": "حفظ نسخة", "body": "احفظ نسخة احتياطية كاملة قبل تعديل أي ملف مهم لأن التعديل ممكن يكسر الشغل", "category": "safety"}
        )
        self.assertIn("five_rounds", ev)
        self.assertEqual(len(ev["five_rounds"]["rounds"]), 5)


class TestRecord38RulesSeeds(unittest.TestCase):
    def test_seeds_24_and_branch_rule(self):
        with tempfile.TemporaryDirectory() as td:
            store = RulesStore(Path(td) / "rules.sqlite3")
            store.ensure_defaults()
            rules = store.list_rules()
            self.assertEqual(len(rules), 64)
            bodies = " ".join(r.get("body") or "" for r in rules)
            titles = " ".join(r.get("title") or "" for r in rules)
            self.assertIn("فرعاً معزولاً", titles + bodies)
            self.assertIn("1234567890", bodies)


class TestRecord38DriveBranch(unittest.TestCase):
    def test_branch_isolated_main_untouched(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            main_dir = base / "memory"
            main_dir.mkdir(parents=True)
            marker = main_dir / "memory.sqlite3"
            marker.write_bytes(b"MAIN-DB-BYTES")
            branch = create_memory_branch(
                {"verified": [{"title": "درس الفرع التجريبي", "body": "نص درس تجريبي داخل الفرع المعزول تماما عن الذاكرة الرئيسية"}]},
                name="تجربة فرع",
                file_id="drive-file-1",
                base_dir=base / "data",
            )
            self.assertTrue(branch["ok"], branch)
            self.assertEqual(marker.read_bytes(), b"MAIN-DB-BYTES")
            listed = list_memory_branches(base_dir=base / "data")
            self.assertEqual(len(listed), 1)
            self.assertEqual(listed[0]["branch_id"], branch["branch_id"])
            self.assertTrue((memory_branches_dir(base / "data") / branch["branch_id"]).is_dir())


class TestRecord38Cleanup(unittest.TestCase):
    def test_cleanup_removes_only_caches(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "__pycache__").mkdir()
            (root / "__pycache__" / "x.pyc").write_bytes(b"junk" * 10)
            (root / "keep.py").write_text("print('keep')\n", encoding="utf-8")
            preview = run_cleanup(root=root, apply=False)
            self.assertTrue(preview["items_found"] >= 1)
            self.assertTrue((root / "__pycache__").exists())
            done = run_cleanup(root=root, apply=True)
            self.assertTrue(done["removed_count"] >= 1)
            self.assertFalse((root / "__pycache__").exists())
            self.assertTrue((root / "keep.py").exists())


class TestRecord38Faults(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._old = config.DATA_DIR
        config.DATA_DIR = Path(self._tmp.name)

    def tearDown(self):
        config.DATA_DIR = self._old
        self._tmp.cleanup()

    def test_approval_gated_lifecycle(self):
        rec = faults_mod.add_fault(
            "tool", "أداة الصور تفشل عند الحجم الكبير", "انتهاء المهلة", "تقسيم الصورة",
            problem_pct=70, benefit_pct=85, method="retry مجزأ", links=["https://example.com/x"],
        )
        self.assertEqual(rec["status"], "open")
        self.assertIsNone(faults_mod.mark_fixed(rec["id"]))
        prop = faults_mod.propose_fix(rec["id"], "تقسيم الصورة لقطع")
        self.assertEqual(prop["status"], "pending_approval")
        self.assertIsNone(faults_mod.mark_fixed(rec["id"]))
        self.assertEqual(faults_mod.approve_fault(rec["id"])["status"], "approved")
        self.assertEqual(faults_mod.mark_fixed(rec["id"])["status"], "fixed")
        grouped = faults_mod.grouped_faults()
        self.assertEqual(grouped["total"], 1)
        self.assertTrue(any(rec["id"] == f["id"] for g in grouped["groups"].values() for f in g))


class TestRecord38NewTools(unittest.TestCase):
    def test_registry_has_new_tools(self):
        from tools.registry import ToolContext, build_default_registry

        reg = build_default_registry()
        raw_tools = reg.list_tools()
        names = {
            (t.get("name") if isinstance(t, dict) else getattr(t, "name", None))
            for t in (raw_tools.values() if isinstance(raw_tools, dict) else raw_tools)
        }
        for expected in ("puzzle_solver", "ai_pattern_check", "voice_lab", "firecrawl_mcp", "faults_log", "camera_motion_video"):
            self.assertIn(expected, names)
        self.assertEqual(len(names), 62)

        guest = ToolContext(user_id="g1", user_role="guest")
        td = reg.get("faults_log")
        res = td.handler({"action": "approve", "fault_id": "fault-00000000"}, guest)
        self.assertFalse(res["ok"])

    def test_puzzle_and_style(self):
        res = break_puzzle("ما هو ناتج 2 + 3 × 4؟")
        self.assertTrue(res.get("ok"))
        self.assertTrue(res.get("decomposition_steps"))
        human = analyze_ai_patterns("بص يا صاحبي، النهاردة الصبح رحت السوق اشتريت طماطم وبطاطس ورجعت البيت تعبان على الآخر. عملت شاي وقعدت اريح شوية قبل ما اكمل شغل.")
        robot = analyze_ai_patterns("Furthermore, it is important to note that in today's fast-paced world, leveraging synergies is essential. In conclusion, at the end of the day, this is a game-changer.")
        self.assertGreater(human["naturalness_pct"], robot["naturalness_pct"])


class TestRecord38VoiceLab(unittest.TestCase):
    def test_original_tts_identity_is_separate_from_owner_voiceprint(self):
        self.assertIn("هوية صوتية اصطناعية مستقلة", VOICE_POLICY)
        self.assertIn("مسار أمني منفصل", VOICE_POLICY)
        self.assertIn("بيانات متعددة المتحدثين", VOICE_POLICY)
        self.assertIn("لا تُرسل بيانات التدريب إلى مزود خارجي", VOICE_POLICY)

    def test_manifest_records_consent_and_measures_real_wav_duration(self):
        import wave

        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            lab = voice_lab_dir(base)
            lab.mkdir(parents=True, exist_ok=True)
            wav_path = lab / "licensed_fixture.wav"
            import json
            import math
            import struct

            with wave.open(str(wav_path), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(8000)
                samples = [int(7000 * math.sin(2 * math.pi * 180 * i / 8000)) for i in range(8000)]
                wf.writeframes(struct.pack("<" + "h" * len(samples), *samples))
            result = prepare_manifest([{
                "audio": "licensed_fixture.wav", "text": "صباح الخير",
                "source": "licensed-multispeaker-test-fixture", "license": "test-only synthetic fixture; not production training data",
                "consent": True, "rights_verified": True,
                "quality_approved": True, "transcript_verified": True,
                "reviewer": "owner"
            }], base_dir=base)
            self.assertEqual(result["added"], 1)
            status = voice_lab_status(base_dir=base)
            self.assertEqual(status["manifest_audio_seconds"], 1.0)
            self.assertEqual(status["licensed_consent_audio_seconds"], 1.0)
            self.assertEqual(status["manifest_valid_audio_files"], 1)
            manifest = json.loads((lab / "manifest.jsonl").read_text(encoding="utf-8").splitlines()[0])
            self.assertTrue(manifest["quality_screen"]["passed"])
            self.assertTrue(manifest["training_eligible"])
            self.assertTrue(manifest["quality_approved"])

    def test_silence_is_not_training_eligible_even_with_rights_and_consent(self):
        import wave

        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            lab = voice_lab_dir(base)
            lab.mkdir(parents=True, exist_ok=True)
            wav_path = lab / "silent.wav"
            with wave.open(str(wav_path), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(8000)
                wf.writeframes(bytes(2) * 8000)
            result = prepare_manifest([{
                "audio": "silent.wav", "text": "صباح الخير",
                "source": "owner-recorded", "license": "owner consent",
                "consent": True, "rights_verified": True,
                "quality_approved": True, "transcript_verified": True,
                "reviewer": "owner",
            }], base_dir=base)
            self.assertEqual(result["added"], 1)
            import json
            manifest = json.loads((lab / "manifest.jsonl").read_text(encoding="utf-8").splitlines()[0])
            self.assertFalse(manifest["quality_screen"]["passed"])
            self.assertFalse(manifest["training_eligible"])
            status = voice_lab_status(base_dir=base)
            self.assertEqual(status["licensed_consent_audio_seconds"], 0.0)
            self.assertEqual(status["quality_rejected_audio_files"], 1)

    def test_status_and_manifest_guard(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            status = voice_lab_status(base_dir=base)
            self.assertIn("readiness_pct", status)
            self.assertIn("local_inference_ready", status)
            self.assertFalse(status["custom_voice_training_ready"])
            self.assertIn("local_piper", status)
            lab = voice_lab_dir(base)
            lab.mkdir(parents=True, exist_ok=True)
            (lab / "ok.wav").write_bytes(b"RIFFfake")
            outside = base / "outside.wav"
            outside.write_bytes(b"RIFFfake")
            res = prepare_manifest(
                [
                    {"audio": "ok.wav", "text": "صباح الخير يا مصر"},
                    {"audio": str(outside), "text": "بره المعمل"},
                ],
                base_dir=base,
            )
            self.assertEqual(res.get("added"), 1)
            self.assertTrue(res.get("skipped"))


if __name__ == "__main__":
    unittest.main()
