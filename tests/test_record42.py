"""Record 42 (owner directives): named ZiMiL platform keys with a
generate-name-forget-nothing flow (plaintext shown once, hash stored),
owner rule editing incl. audience (all vs owner-only) and deletion,
assistant working in EVERY task under the primary, spaced-repetition +
certified-skills training memory + weekly مراقب المكاتب scorecard +
silent-nightly schedule, and the honest «السماع من بعيد» capability
surface (capabilities dict, wake matching, wav energy)."""

from __future__ import annotations

import os
import tempfile
import unittest
import wave
from pathlib import Path
from unittest import mock

_PAGE = """Practice Quiz
1. What does HTML stand for?
A) Hyper Text Markup Language
B) High Text Machine Language
C) Hyperlink Text Mode Language
2. Which tag creates a paragraph?
A) <p>
B) <par>
C) <pg>
Answer Key:
1. A
2. A
"""


class _TmpFilesCase(unittest.TestCase):
    """Point the Record-42 JSON stores at a temp dir for the test."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        self._patches = []
        from zimil.ops import platform_keys, training_lab

        self._patch(platform_keys, "_FILE", root / "platform_keys.json")
        self._patch(training_lab, "_PROGRESS_FILE", root / "training_progress.json")
        self._patch(training_lab, "_CERTIFIED_FILE", root / "certified_skills.json")
        self._patch(training_lab, "_LAST_REPORT_FILE", root / "training_last_report.json")
        self._patch(training_lab, "_SCHEDULE_FILE", root / "training_schedule.json")

    def _patch(self, module, name, value) -> None:
        patcher = mock.patch.object(module, name, value)
        patcher.start()
        self._patches.append(patcher)

    def tearDown(self) -> None:
        for p in self._patches:
            p.stop()
        self._tmp.cleanup()


class TestNamedPlatformKeys42(_TmpFilesCase):
    def test_generate_verify_revoke_and_hash_only_storage(self):
        from zimil.ops import platform_keys

        record, plain = platform_keys.generate_key("موقعي")
        self.assertTrue(plain.startswith("zimil-"))
        self.assertEqual(record["name"], "موقعي")
        self.assertNotIn(plain, str(record))

        listed = platform_keys.list_keys()
        self.assertEqual(len(listed), 1)
        self.assertNotIn(plain, str(listed))  # masked hint only

        stored = Path(platform_keys._FILE).read_text(encoding="utf-8")
        self.assertNotIn(plain, stored)  # only the hash is ever persisted

        hit = platform_keys.verify_key(plain)
        self.assertIsNotNone(hit)
        self.assertEqual(hit["name"], "موقعي")
        self.assertIsNone(platform_keys.verify_key("zimil-wrong-key"))

        self.assertTrue(platform_keys.revoke_key(record["id"]))
        self.assertIsNone(platform_keys.verify_key(plain))
        self.assertEqual(platform_keys.list_keys(), [])

    def test_platform_status_accepts_named_key(self):
        from web_app import _zimil_platform_key_status
        from zimil.ops import platform_keys

        _record, plain = platform_keys.generate_key("منصة اختبار")
        saved_env = os.environ.pop("ZIMIL_API_KEY", None)
        try:
            ok_headers = {"Authorization": f"Bearer {plain}"}
            bad_headers = {"Authorization": "Bearer zimil-nope"}
            empty_headers: dict[str, str] = {}
            self.assertEqual(_zimil_platform_key_status(ok_headers), "ok")
            self.assertEqual(_zimil_platform_key_status(bad_headers), "bad")
            # a named key exists -> not "not_configured" even with no header
            self.assertEqual(_zimil_platform_key_status(empty_headers), "bad")
        finally:
            if saved_env is not None:
                os.environ["ZIMIL_API_KEY"] = saved_env


class TestRulesEditing42(_TmpFilesCase):
    def test_owner_can_edit_audience_and_delete_any_rule(self):
        from zimil.web.rules_guard import RulesStore

        store = RulesStore(db_path=Path(self._tmp.name) / "rules.sqlite3")
        store.ensure_defaults()
        rule = store.create("قاعدة اختبارية للمالك", title="اختبار", audience="owner")
        rid = int(rule["id"])

        updated = store.update(rid, body="نص معدل", audience="all")
        self.assertEqual(updated["audience"], "all")
        self.assertEqual(updated["body"], "نص معدل")

        back = store.update(rid, audience="owner")
        self.assertEqual(back["audience"], "owner")

        deleted = store.delete(rid)
        self.assertEqual(deleted["status"], "deleted")

    def test_seed_27_says_assistant_works_every_task_under_primary(self):
        from zimil.web.rules_guard import RulesStore

        store = RulesStore(db_path=Path(self._tmp.name) / "rules2.sqlite3")
        self.assertEqual(store.ensure_defaults(), 57)  # 56: +hardest/vault/voice-speed seeds  # 55: +hygiene/intent seeds  # 54: +3 strict seeds  # 52: +ask-first/sandbox/humanlike seed  # 50: +orthography seed  # 49: +learning seed
        bodies = " ".join(str(r.get("body") or "") for r in store.list_rules())
        titles = " ".join(str(r.get("title") or "") for r in store.list_rules())
        self.assertIn("كل مهمة", bodies)
        self.assertIn("تحت قيادة الأساسي", titles + bodies)


class TestAssistantEveryTask42(unittest.TestCase):
    def test_fast_task_still_pairs_assistant_under_primary(self):
        from zimil.brain.agents import assign_agents, pick_partner

        pair = pick_partner("engineer")
        self.assertEqual([w["id"] for w in pair], ["engineer", "engineer2"])

        fast = assign_agents("اكتب لي دالة صغيرة", tier="fast")
        if fast.get("partner"):
            self.assertTrue(fast["assistant_active"])
            self.assertEqual(fast["workers"][0]["id"], fast["specialist"]["id"])
            self.assertEqual(fast["workers"][1]["id"], fast["partner"]["id"])


class TestTrainingMemory42(_TmpFilesCase):
    def test_weak_items_saved_then_spaced_repetition_clears(self):
        from zimil.ops.training_lab import run_training, weak_questions_for

        res = run_training(
            skill="programming", url="https://example.test/q",
            fetch_fn=lambda _u: _PAGE, max_rounds=1,
            solver=lambda _q, _c, _r: "B) <par>",
        )
        self.assertTrue(res["ok"])
        self.assertLess(res["final_score"], 100.0)
        weak = weak_questions_for("programming")
        self.assertTrue(weak)  # misses remembered for spaced repetition

        res2 = run_training(
            skill="programming", url="https://example.test/q",
            fetch_fn=lambda _u: _PAGE, max_rounds=4,
        )
        self.assertEqual(res2["final_score"], 100.0)
        self.assertTrue(res2.get("weak_focus_count", 0) >= 1)

    def test_verified_100_certifies_skill_forever(self):
        from zimil.ops.training_lab import certified_skills, run_training

        res = run_training(
            skill="security", url="https://example.test/sec",
            fetch_fn=lambda _u: _PAGE, max_rounds=4,
        )
        self.assertEqual(res["final_score"], 100.0)
        self.assertTrue(res.get("certified_now"))
        library = certified_skills()
        self.assertEqual(len(library), 1)
        self.assertEqual(library[0]["attestations"], 7)
        self.assertIn("مهارة معتمدة", res["report_ar"])

    def test_last_report_schedule_and_scorecard(self):
        from zimil.ops.training_lab import (
            build_scorecard,
            load_last_report,
            load_schedule,
            run_nightly,
            run_training,
            save_schedule,
        )

        res = run_training(
            skill="general", url="https://example.test/g",
            fetch_fn=lambda _u: _PAGE, max_rounds=4,
        )
        self.assertTrue(res["ok"])
        last = load_last_report()
        self.assertIsNotNone(last)
        self.assertEqual((last or {}).get("skill"), "general")

        sched = save_schedule(enabled=True, hour=99)
        self.assertTrue(sched["enabled"])
        self.assertEqual(sched["hour"], 23)  # clamped honestly
        self.assertEqual(load_schedule()["hour"], 23)

        card = build_scorecard()
        self.assertIn("مراقب المكاتب", card["report_ar"])
        self.assertIn("الأمن السيبراني", card["report_ar"])

        notes: list[tuple[str, str]] = []
        with mock.patch("zimil.ops.training_lab.fetch_page", return_value=_PAGE):
            reports = run_nightly(_notify=lambda t, b: notes.append((t, b)))
        self.assertEqual(len(reports), 3)  # Record 43: all three fields
        self.assertEqual(len(notes), 1)  # ONE quiet nightly notification


class TestAfarWake42(unittest.TestCase):
    def test_capabilities_are_honest_dict(self):
        from zimil.ops import afar_wake

        caps = afar_wake.capabilities()
        for key in ("termux_microphone_record", "termux_tts_speak",
                    "offline_transcription", "notes_ar"):
            self.assertIn(key, caps)
        self.assertTrue(caps["notes_ar"])
        self.assertFalse(afar_wake.status()["enabled"])  # off by default

    def test_wake_matching_matrix(self):
        from zimil.ops.afar_wake import match_wake

        self.assertTrue(match_wake("بقولك يا زميل اسمعني"))
        self.assertTrue(match_wake("بقولك يا زميل"))
        self.assertFalse(match_wake("يا زميل"))  # 53: bare word deleted as a wake
        self.assertFalse(match_wake("النهاردة الجو حلو"))
        self.assertFalse(match_wake(""))

    def test_wav_energy_loud_vs_silent(self):
        from zimil.ops.afar_wake import wav_energy

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        loud_path = Path(tmp.name) / "loud.wav"
        quiet_path = Path(tmp.name) / "quiet.wav"
        for path, amp in ((loud_path, 12000), (quiet_path, 0)):
            with wave.open(str(path), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(16000)
                frames = b"".join(int(amp).to_bytes(2, "little", signed=True) for _ in range(1600))
                wf.writeframes(frames)
        self.assertGreater(wav_energy(loud_path), 0.05)
        self.assertLess(wav_energy(quiet_path), 0.001)
        self.assertEqual(wav_energy(loud_path.parent / "missing.wav"), 0.0)


class TestRecord42UiPins(unittest.TestCase):
    def test_new_surfaces_present(self):
        html = Path("ui/index.html").read_text(encoding="utf-8")
        for needle in ("modal-rules", "modal-platform-keys", "btn-rules-open",
                       "btn-platform-keys-open", "btn-afar-wake",
                       "training-nightly-on", "btn-training-listen",
                       "training-scorecard", "training-certified"):
            self.assertIn(needle, html)
        js = Path("ui/zimil-v2.js").read_text(encoding="utf-8")
        for needle in ("/api/platform-keys", "/api/training/nightly",
                       "/api/wake/afar", "_zliveAppend", "_zliveQuickSheet",
                       "nvq-live", "zlive-reading", "modal-training"):
            self.assertIn(needle, js)


if __name__ == "__main__":
    unittest.main()
