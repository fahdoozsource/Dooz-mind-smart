"""Record 58 (owner corrections): text self-edit surface rule (HQ /
owner-private room only; public chat = innocent deflection), unlock
once per app OPENING + 30-min idle auto-lock, reset code via email/
SMS/Termux command only (never Telegram), rules summarized to 1-2
sentences with OPEN cap + 10k-crossing alerts, safe comment deletion
(tokenizer-exact for Python, directives/docstrings kept), and the
phase-1 file split (split_tts_segments moved to voice/stream_tts)."""
from __future__ import annotations

import io
import re
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path


class _PwPatch58(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.root = Path(self._td.name)
        from zimil.ops import selfedit_unlock as su

        self.su = su
        self._old_pw, self._old_st = su._PW_FILE, su._STATE_FILE
        su._PW_FILE = self.root / "pw.json"
        su._STATE_FILE = self.root / "u.json"
        su.set_password("gatepass58")

    def tearDown(self):
        self.su._PW_FILE, self.su._STATE_FILE = self._old_pw, self._old_st
        self._td.cleanup()

    def _unified(self, surface: str, db: Path, text: str = "ضيف قاعدة جديدة: بوابة السطح ٥٨", **kw):
        from zimil.web.unified_commands import handle_unified_command

        return handle_unified_command(
            text, db_path=db, channel="web", user_id="owner", is_owner=True,
            voice_verified=None, session_key="open58", surface=surface, **kw)


class TestSurfaceRule(_PwPatch58):
    def test_public_surface_deflects_innocently_and_never_executes(self):
        from zimil.web.rules_guard import RulesStore

        db = self.root / "r.db"
        store = RulesStore(db)
        store.ensure_defaults()
        res = self._unified("web", db)
        self.assertIn("😄", res["reply"])
        self.assertNotIn("كلمة سر", res["reply"])  # never reveals the system
        bodies = " ".join(str(r.get("body") or "") for r in store.list_rules())
        self.assertNotIn("بوابة السطح", bodies)

    def test_ownerchat_surface_holds_for_password_then_executes(self):
        from zimil.web.rules_guard import RulesStore

        db = self.root / "r.db"
        store = RulesStore(db)
        store.ensure_defaults()
        held = self._unified("ownerchat", db)
        self.assertIn("🔐", held["reply"])
        key = self.su.key_of("open58", "owner")
        self.assertTrue(self.su.verify_password("gatepass58", key)["ok"])
        done_res = self._unified("ownerchat", db)
        self.assertIn("✅", done_res["reply"])
        self.assertNotIn("🔐", done_res["reply"])
        bodies = " ".join(str(r.get("body") or "") for r in store.list_rules())
        self.assertIn("بوابه السطح", bodies)

    def test_probe_classifies_writes_only(self):
        from zimil.web.unified_commands import looks_like_rules_write

        self.assertTrue(looks_like_rules_write("ضيف قاعدة جديدة: كذا"))
        self.assertTrue(looks_like_rules_write("عدّل القاعدة دي وخليها كذا"))
        self.assertTrue(looks_like_rules_write("احذف القاعدة دي"))
        self.assertTrue(looks_like_rules_write("القاعدة دي تبقى للمستخدمين بس"))
        self.assertFalse(looks_like_rules_write("ازيك عامل ايه النهارده"))
        self.assertFalse(looks_like_rules_write("فيه قاعدة عن كذا؟"))


class TestIdleLockAndReset(_PwPatch58):
    def test_idle_expiry_locks_and_touch_refreshes(self):
        key = self.su.key_of("open58", "owner")
        self.assertTrue(self.su.verify_password("gatepass58", key)["ok"])
        self.assertTrue(self.su.is_unlocked(key))
        st = self.su._read(self.su._STATE_FILE)
        st["unlocks"][key]["expires_at"] = time.time() - 1
        self.su._write(self.su._STATE_FILE, st)
        self.assertFalse(self.su.is_unlocked(key))  # idle-expired
        self.assertTrue(self.su.verify_password("gatepass58", key)["ok"])
        st = self.su._read(self.su._STATE_FILE)
        st["unlocks"][key]["expires_at"] = time.time() + 5
        self.su._write(self.su._STATE_FILE, st)
        self.su.touch(key)
        st2 = self.su._read(self.su._STATE_FILE)
        self.assertGreater(st2["unlocks"][key]["expires_at"], time.time() + 600)

    def test_no_telegram_in_delivery(self):
        import inspect

        from zimil.ops import selfedit_unlock as su

        src = inspect.getsource(su._send_email) + inspect.getsource(su._deliver_code)
        low = src.lower()
        self.assertNotIn("api.telegram.org", low)
        self.assertNotIn("telegram_bot_token", low)
        self.assertNotIn("telegram_owner_chat_id", low)

    def test_delivery_unconfigured_is_honest(self):
        r = self.su.request_reset_code()
        self.assertFalse(r["ok"])
        self.assertIn("dooz rest edit chat", r["error_ar"])

    def test_email_path_when_configured(self):
        # Record 62 (owner): both SMS providers are GONE — reset codes
        # go by email only (SMTP), or print on the Termux screen.
        orig_e = self.su._send_email
        self.assertFalse(hasattr(self.su, "_send_sms"))
        self.su._send_email = lambda code: True
        try:
            r = self.su.request_reset_code()
            self.assertTrue(r["ok"], r)
            self.assertEqual(r["sent_via"], "email")
        finally:
            self.su._send_email = orig_e

    def test_termux_cli_prints_working_code(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = self.su.cli_main()
        self.assertEqual(rc, 0)
        m = re.search(r"\b(\d{6})\b", buf.getvalue())
        self.assertIsNotNone(m)
        # the printed code really resets (hash-only storage path)
        r = self.su.confirm_reset(m.group(1), "cli-new-password")
        self.assertTrue(r["ok"], r)
        key = self.su.key_of("open58", "owner")
        self.assertTrue(self.su.verify_password("cli-new-password", key)["ok"])


class TestRulesSummarizedOpenCap(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.root = Path(self._td.name)
        from zimil.web.rules_guard import RulesStore

        self.RS = RulesStore
        self._old_state = None
        import zimil.web.rules_guard as rg

        self.rg = rg
        self._old_state = rg._SIZE_STATE
        rg._SIZE_STATE = self.root / "size_state.json"

    def tearDown(self):
        self.rg._SIZE_STATE = self._old_state
        self._td.cleanup()

    def test_62_summarized_seeds_and_open_cap(self):
        store = self.RS(self.root / "m.db")
        self.assertEqual(store.ensure_defaults(), 64)
        block = store.active_prompt_block()
        self.assertLess(len(block), 16000)  # summarized (was ~23k)
        self.assertIn("بكلمة سر التعديل مرة واحدة لكل فتح", block)
        self.assertIn("التقرير الشهري", block)
        self.assertIn("هتضر المشروع وزميل ولا لأ", block)
        # open cap: explicit None = full block, no truncation
        self.assertEqual(store.active_prompt_block(max_chars=None), block)
        self.assertEqual(len(store.active_prompt_block(max_chars=50)), 50)

    def test_sync_refreshes_old_long_bodies(self):
        store = self.RS(self.root / "m.db")
        store.ensure_defaults()
        # simulate an old long body on a seed row, then re-run defaults
        row = next(r for r in store.list_rules()
                   if r["title"] == "قاعدة صارمة: التوثيق الفوري في زميل")
        store.update(int(row["id"]), body="نسخة قديمة طويلة جدًا " * 10)
        store.ensure_defaults()
        row2 = next(r for r in store.list_rules()
                    if r["title"] == "قاعدة صارمة: التوثيق الفوري في زميل")
        self.assertNotIn("قديمة طويلة", row2["body"])
        self.assertLess(len(row2["body"]), 250)

    def test_size_alert_crossing_10k(self):
        store = self.RS(self.root / "m.db")
        store.ensure_defaults()
        cur = len(store.active_prompt_block())
        # prime the state just below the next threshold, then grow past it
        nxt = ((cur // 10000) + 1) * 10000
        self.rg._SIZE_STATE.write_text(
            '{"last_alerted": %d}' % (nxt - 10000), encoding="utf-8")
        need = (nxt - cur) + 50
        row = store.create("قاعدة حجم اختبار " + ("x" * need), title="اختبار حجم ٥٨")
        self.assertIn("size_alert_ar", row)
        state = self.rg._SIZE_STATE.read_text(encoding="utf-8")
        self.assertIn(str(nxt), state)


    def test_size_alert_50k_special_reminder(self):
        store = self.RS(self.root / "m.db")
        store.ensure_defaults()
        cur = len(store.active_prompt_block())
        self.rg._SIZE_STATE.write_text(
            '{"last_alerted": 40000}', encoding="utf-8")
        need = (50000 - cur) + 30
        row = store.create("قاعدة تذكير " + ("z" * need), title="اختبار خمسين")
        self.assertIn("الخمسين ألف", row["size_alert_ar"])


class TestCommentDeletion(unittest.TestCase):
    def test_python_tokenizer_exact_and_directives_kept(self):
        from zimil.ops.comment_audit import _py_strip_comments

        src = (
            "# Record 57: شرح تاريخي\n"
            "# noqa: F401  توجيه مهم\n"
            "x = 1  # تعليق عادي\n"
            "s = '# مش تعليق جوه نص'\n"
            "'''docstring\n# مش تعليق\n'''\n"
            "y = 2\n"
        )
        out = _py_strip_comments(src)
        self.assertIsNotNone(out)
        new, deleted, kept = out
        self.assertEqual(deleted, 2)
        self.assertEqual(kept, 1)
        self.assertIn("# noqa", new)
        self.assertIn("'# مش تعليق جوه نص'", new)
        self.assertIn("# مش تعليق\n", new)  # inside docstring untouched
        self.assertNotIn("شرح تاريخي", new)
        self.assertNotIn("تعليق عادي", new)
        compile(new, "<test>", "exec")  # still valid python

    def test_js_line_rules_and_directives_kept(self):
        from zimil.ops.comment_audit import _line_strip_comments

        src = (
            "// تعليق عادي\n"
            "// eslint-disable-next-line\n"
            "const a = 1; // inline يبقى\n"
            "/* block\n"
            "   more */\n"
            "const t = `سطر\n"
            "// جوه قالب — ممنوع المسح\n"
            "`;\n"
        )
        new, deleted, kept_dir, kept_mixed = _line_strip_comments(src, "js")
        self.assertIn("eslint-disable-next-line", new)
        self.assertIn("inline يبقى", new)
        self.assertIn("// جوه قالب — ممنوع المسح", new)
        self.assertNotIn("تعليق عادي", new)
        self.assertGreaterEqual(deleted, 3)


class TestSplitPhase1(unittest.TestCase):
    def test_split_tts_segments_lives_in_stream_tts(self):
        import web_app
        from zimil.voice.stream_tts import split_tts_segments

        text = "أهلا بك يا صديقي العزيز. " * 6
        self.assertEqual(web_app.split_tts_segments(text), split_tts_segments(text))
        self.assertTrue(split_tts_segments(text))


if __name__ == "__main__":
    unittest.main()
