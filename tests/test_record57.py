"""Record 57 (owner): text self-edit password (set/unlock-once-per-
session/pending/lock/reset-by-code + unified gate), streaming TTS
segments emitted before the chunk iterator drains, pre-arrival
compression (files/text/images), all-languages runner, comment
audit (propose-only), monthly digest from git history."""
from __future__ import annotations

import shutil
import struct
import tempfile
import unittest
from pathlib import Path


def _mini_png(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR"
                     + struct.pack(">II", 800, 600) + b"\x08\x02\x00\x00\x00" + b"\x00\x00\x00\x00")


class _PwPatch(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.root = Path(self._td.name)
        from zimil.ops import selfedit_unlock as su

        self.su = su
        self._old_pw, self._old_st = su._PW_FILE, su._STATE_FILE
        su._PW_FILE = self.root / "pw.json"
        su._STATE_FILE = self.root / "unlocks.json"

    def tearDown(self):
        self.su._PW_FILE, self.su._STATE_FILE = self._old_pw, self._old_st
        self._td.cleanup()


class TestSelfEditPassword(_PwPatch):
    def test_set_verify_unlock_lock_cycle(self):
        su = self.su
        self.assertFalse(su.has_password())
        self.assertFalse(su.set_password("short")["ok"])  # <8 rejected
        self.assertTrue(su.set_password("correct horse 57")["ok"])
        self.assertTrue(su.has_password())
        key = su.key_of("session-token-A", "owner")
        self.assertFalse(su.is_unlocked(key))
        self.assertFalse(su.verify_password("wrong-password", key)["ok"])
        self.assertFalse(su.is_unlocked(key))
        self.assertTrue(su.verify_password("correct horse 57", key)["ok"])
        self.assertTrue(su.is_unlocked(key))
        # a different session stays locked (asked again next login)
        self.assertFalse(su.is_unlocked(su.key_of("session-token-B", "owner")))
        su.lock(key)
        self.assertFalse(su.is_unlocked(key))

    def test_change_password_needs_current(self):
        su = self.su
        su.set_password("first-password")
        self.assertFalse(su.set_password("second-password")["ok"])  # no current
        self.assertTrue(su.set_password("second-password", current="first-password")["ok"])
        key = su.key_of("s1", "owner")
        self.assertFalse(su.verify_password("first-password", key)["ok"])
        self.assertTrue(su.verify_password("second-password", key)["ok"])

    def test_pending_command_consumed_once(self):
        su = self.su
        key = su.key_of("s1", "owner")
        su.set_pending(key, "ضيف قاعدة: اختبار ٥٧")
        self.assertEqual(su.pop_pending(key), "ضيف قاعدة: اختبار ٥٧")
        self.assertEqual(su.pop_pending(key), "")

    def test_reset_code_flow_via_captured_delivery(self):
        su = self.su
        su.set_password("forgotten-password")
        captured: dict[str, str] = {}
        orig = su._deliver_code
        su._deliver_code = lambda code: (captured.__setitem__("code", code), "email")[1]
        try:
            r = su.request_reset_code()
            self.assertTrue(r["ok"], r)
            code = captured["code"]
            self.assertEqual(len(code), 6)
            self.assertFalse(su.confirm_reset("000000", "brand-new-password")["ok"])
            self.assertTrue(su.confirm_reset(code, "brand-new-password")["ok"])
        finally:
            su._deliver_code = orig
        key = su.key_of("s9", "owner")
        self.assertTrue(su.verify_password("brand-new-password", key)["ok"])

    def test_unified_gate_holds_then_executes_after_unlock(self):
        su = self.su
        su.set_password("gate-password-57")
        from zimil.web.rules_guard import RulesStore
        from zimil.web.unified_commands import handle_unified_command

        db = self.root / "rules.db"
        store = RulesStore(db)
        try:
            store.ensure_defaults()
        except Exception:
            pass
        cmd_text = "ضيف قاعدة جديدة: دايمًا جرّب قبل ما تقول خلصت"
        held = handle_unified_command(cmd_text, db_path=db, channel="web",
                                      user_id="owner", is_owner=True,
                                      voice_verified=None, session_key="sess-gate-1")
        self.assertIn("🔐", held["reply"])
        titles = " ".join(str(r.get("body") or "") for r in store.list_rules())
        self.assertNotIn("قبل ما تقول خلصت", titles)  # NOT executed yet
        key = su.key_of("sess-gate-1", "owner")
        self.assertTrue(su.verify_password("gate-password-57", key)["ok"])
        done_res = handle_unified_command(cmd_text, db_path=db, channel="web",
                                          user_id="owner", is_owner=True,
                                          voice_verified=None, session_key="sess-gate-1")
        titles2 = " ".join(str(r.get("body") or "") for r in store.list_rules())
        self.assertIn("قبل ما تقول خلصت", titles2)
        self.assertNotIn("🔐", done_res["reply"])


class TestStreamTts(unittest.TestCase):
    def test_first_audio_before_iterator_drains(self):
        from zimil.voice.stream_tts import stream_synthesize

        consumed = {"n": 0}
        chunks = ["أهلا بك يا صديقي العزيز. ", "النهارده عندنا شغل كتير. ",
                  "وهنخلصه خطوة خطوة. ", "يلا بينا نبدأ."]

        def gen():
            for c in chunks:
                consumed["n"] += 1
                yield c

        calls: list[str] = []

        def fake_synth(t: str):
            calls.append(t)
            return (b"AUDIO:" + t[:4].encode(), "audio/mpeg")

        it = stream_synthesize(gen(), fake_synth)
        first = next(it)
        self.assertTrue(first["audio"].startswith(b"AUDIO:"))
        self.assertLess(consumed["n"], len(chunks))  # not drained first
        rest = list(it)
        self.assertGreaterEqual(len(rest), 1)
        self.assertTrue(calls)


class TestCompression(unittest.TestCase):
    def test_text_file_sidecar_shrinks_original_kept(self):
        from zimil.ops.media_compress import compress_file

        with tempfile.TemporaryDirectory() as td:
            f = Path(td) / "big.txt"
            f.write_text("أهلا بالعالم. " * 500, encoding="utf-8")
            r = compress_file(f)
            self.assertTrue(r["ok"], r)
            self.assertTrue(r["compressed"], r)
            self.assertLess(r["dst_bytes"], r["src_bytes"])
            self.assertTrue(f.exists())  # original never deleted here
            self.assertTrue(Path(r["dst_path"]).exists())

    def test_compress_text_blob_and_gist(self):
        from zimil.ops import media_compress as mc

        with tempfile.TemporaryDirectory() as td:
            mc._INBOX_TEXT = Path(td) / "inbox"
            r = mc.compress_text("رسالة طويلة. " * 300)
            self.assertLess(r["dst_bytes"], r["src_bytes"])
            self.assertTrue(list(mc._INBOX_TEXT.glob("*.zz")))

    def test_see_image_externally_gist_only(self):
        from zimil.ops.media_compress import see_image_externally

        with tempfile.TemporaryDirectory() as td:
            f = Path(td) / "shot.png"
            _mini_png(f)
            r = see_image_externally(f)
            self.assertTrue(r["ok"], r)
            self.assertIn("800", r["gist_ar"])
            self.assertTrue(f.exists())  # viewing externally keeps vault rules

    def test_see_non_image_rejected(self):
        from zimil.ops.media_compress import see_image_externally

        with tempfile.TemporaryDirectory() as td:
            f = Path(td) / "doc.txt"
            f.write_text("x", encoding="utf-8")
            self.assertFalse(see_image_externally(f)["ok"])


class TestLangRunner(unittest.TestCase):
    def test_python_runs(self):
        from zimil.ops.lang_runner import run_source

        r = run_source("python", "print(21 * 2)")
        self.assertTrue(r["ok"], r)
        self.assertIn("42", r["stdout"])

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_javascript_runs(self):
        from zimil.ops.lang_runner import run_source

        r = run_source("javascript", "console.log(6 * 7)")
        self.assertTrue(r["ok"], r)
        self.assertIn("42", r["stdout"])

    def test_missing_runtime_reported_honestly(self):
        from zimil.ops.lang_runner import available_languages, run_source

        missing = [i for i in available_languages()["items"] if not i["available"]]
        if not missing:
            self.skipTest("all runtimes present")
        r = run_source(missing[0]["key"], "whatever")
        self.assertFalse(r["ok"])
        self.assertIn("مش مثبت", r["error_ar"])

    def test_unknown_language_rejected(self):
        from zimil.ops.lang_runner import run_source

        self.assertFalse(run_source("brainfuck57", "+++")["ok"])


class TestCommentAudit(unittest.TestCase):
    def test_counts_and_propose_only(self):
        from zimil.ops.comment_audit import audit, propose_cleanup

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "a.py").write_text("# Record 57: marker\n# شرح عادي\nx = 1  # inline ignored\n", encoding="utf-8")
            (root / "b.js").write_text("// تعليق\nconsole.log(1);\n/* block\n*/\n", encoding="utf-8")
            r = audit(root)
            self.assertGreaterEqual(r["total"], 3)
            self.assertGreaterEqual(r["record_tagged"], 1)
            prop = propose_cleanup(root)
            self.assertIn("ما اتمسحش", prop["proposal_ar"])


class TestMonthlyDigest(unittest.TestCase):
    def test_builds_from_git_with_five_rounds(self):
        from zimil.ops.monthly_digest import build_monthly_digest

        r = build_monthly_digest(year=2026, month=12)
        self.assertTrue(r["ok"], r)
        self.assertIn("التقرير الشهري", r["report_ar"])
        self.assertIn("فحص الخمس جولات", r["report_ar"])
        total = sum(r["counts"].values())
        self.assertEqual(total, r["files_touched"])
        self.assertEqual(len(r["rounds"]), 5)

    def test_run_if_due_builds_once(self):
        from zimil.ops import monthly_digest as md

        with tempfile.TemporaryDirectory() as td:
            old = md._STATE
            md._STATE = Path(td) / "md.json"
            try:
                first = md.run_if_due()
                self.assertTrue(first["built"], first)
                second = md.run_if_due()
                self.assertFalse(second["built"])
            finally:
                md._STATE = old


if __name__ == "__main__":
    unittest.main()
