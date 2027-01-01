"""Record 58 (owner corrections): text self-edit surface rule (HQ /
owner-private room only; public chat = innocent deflection), unlock
once per app OPENING + 30-min idle auto-lock, Termux-only local password
reset, rules summarized to 1-2 sentences with OPEN cap + 10k-crossing
alerts, safe comment deletion (tokenizer-exact for Python, directives/
docstrings kept), and the phase-1 voice module split."""
from __future__ import annotations

import tempfile
import time
import unittest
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

    def test_no_email_or_sms_recovery_code_path_exists(self):
        import inspect

        from zimil.ops import selfedit_unlock as su

        src = inspect.getsource(su).lower()
        self.assertNotIn("smtplib", src)
        self.assertNotIn("smtp_", src)
        self.assertFalse(hasattr(su, "_send_email"))
        self.assertFalse(hasattr(su, "_send_sms"))
        request = su.request_reset_code()
        confirm = su.confirm_reset("123456", "not-a-valid-web-reset")
        self.assertFalse(request["ok"])
        self.assertFalse(confirm["ok"])
        self.assertIn("Termux فقط", request["error_ar"])
        root = Path(__file__).resolve().parents[1]
        routes = (root / "zimil" / "web" / "v260_routes.py").read_text(encoding="utf-8")
        hq = (root / "ui" / "hq.html").read_text(encoding="utf-8")
        self.assertNotIn("_seu.set_password(", routes)
        self.assertNotIn("_seu.request_reset_code()", routes)
        self.assertNotIn("_seu.confirm_reset(", routes)
        self.assertNotIn("/api/selfedit/set", hq)
        self.assertNotIn("/api/selfedit/reset-request", hq)
        self.assertNotIn("/api/selfedit/reset-confirm", hq)
        self.assertNotIn("seSetBtn", hq)

    def test_termux_cli_resets_with_hidden_password_prompts(self):
        from unittest import mock

        key = self.su.key_of("open58", "owner")
        self.assertTrue(self.su.verify_password("gatepass58", key)["ok"])
        self.su.set_pending(key, "ضيف قاعدة معلّقة لا يجب تنفيذها بعد إعادة الضبط")
        with mock.patch(
            "zimil.ops.selfedit_unlock.getpass.getpass",
            side_effect=["cli-new-password", "cli-new-password"],
        ) as prompt:
            rc = self.su.cli_main(
                server_running_fn=lambda: False,
                input_fn=lambda _prompt: "OWNER",
                tty_check_fn=lambda: True,
            )
        self.assertEqual(rc, 0)
        self.assertEqual(prompt.call_count, 2)
        self.assertFalse(self.su.is_unlocked(key))
        self.assertEqual(self.su.pop_pending(key), "")
        self.assertTrue(self.su.verify_password("cli-new-password", key)["ok"])

    def test_cli_refuses_password_input_without_interactive_terminal(self):
        from unittest import mock

        with mock.patch(
            "zimil.ops.selfedit_unlock.getpass.getpass",
            side_effect=["should-not-be-read", "should-not-be-read"],
        ) as prompt:
            rc = self.su.cli_main(
                server_running_fn=lambda: False,
                input_fn=lambda _prompt: "OWNER",
                tty_check_fn=lambda: False,
            )
        self.assertEqual(rc, 2)
        prompt.assert_not_called()

    def test_cli_refuses_reset_while_server_is_running(self):
        from unittest import mock

        with mock.patch(
            "zimil.ops.selfedit_unlock.getpass.getpass",
            side_effect=["should-not-be-read", "should-not-be-read"],
        ) as prompt:
            rc = self.su.cli_main(
                server_running_fn=lambda: True,
                input_fn=lambda _prompt: "OWNER",
                tty_check_fn=lambda: True,
            )
        self.assertEqual(rc, 2)
        prompt.assert_not_called()
        key = self.su.key_of("open58", "owner")
        self.assertTrue(self.su.verify_password("gatepass58", key)["ok"])

    def test_corrupt_password_file_requires_local_reset(self):
        from unittest import mock

        self.su._PW_FILE.write_text("{broken", encoding="utf-8")
        self.assertTrue(self.su.has_password())
        self.assertFalse(self.su.set_password("web-password-123")["ok"])
        with mock.patch(
            "zimil.ops.selfedit_unlock.getpass.getpass",
            side_effect=["local-password-123", "local-password-123"],
        ):
            self.assertEqual(
                self.su.cli_main(
                    server_running_fn=lambda: False,
                    input_fn=lambda _prompt: "OWNER",
                    tty_check_fn=lambda: True,
                ),
                0,
            )
        key = self.su.key_of("open58", "owner")
        self.assertTrue(self.su.verify_password("local-password-123", key)["ok"])

    def test_failed_atomic_state_write_does_not_report_password_change(self):
        from unittest import mock

        self.assertTrue(self.su.set_password("original-password-58", current="gatepass58")["ok"])
        with mock.patch("zimil.ops.selfedit_unlock.os.replace", side_effect=OSError("disk full")):
            result = self.su.set_password("replacement-password-58", current="original-password-58")
        self.assertFalse(result["ok"])
        key = self.su.key_of("open58", "owner")
        self.assertTrue(self.su.verify_password("original-password-58", key)["ok"])
        self.assertFalse(self.su.verify_password("replacement-password-58", key)["ok"])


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
