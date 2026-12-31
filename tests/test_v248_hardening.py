"""ZiMiL v2.4.8 hardening tests: strict wake phrases, login lockout, webhook fail-closed,
shell-injection rejection, version/brand pins, docs (16 agents), and secret-free handoff.
"""

from __future__ import annotations

import json
import subprocess
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

import zimil.brain.agents as agents
import zimil.core.config as config


class TestV248StrictWake(unittest.TestCase):
    """Only the exact wake phrase «بقولك يا زميل» is accepted."""

    def test_accepted_phrases(self) -> None:
        from zimil.voice.wake_intent import evaluate_wake_intent

        for good in (
            "بقولك يا زميل",
            "بقولك يا زميل",  # accepted joined spelling
            "بقولك يا زميل افتح الكاميرا",
            "بقولك يا زميل افتح الكاميرا",
        ):
            self.assertTrue(evaluate_wake_intent(good)["should_reply"], good)

        self.assertFalse(evaluate_wake_intent("بقول لك يا زميل")["should_reply"])

    def test_rejected_phrases(self) -> None:
        from zimil.voice.wake_intent import evaluate_wake_intent

        # Record 51 (owner): the secret words are «بقولك يا زميل» / «يا زميل»
        # — utterances CONTAINING «يا زميل» now wake (incl. «بقولك يا زميل»).
        for bad in (
            "يا زميلي",
            "إيه يا زميلي عامل إيه",
            "hey zimil",
            "واحد زميلي قالي امبارح",
            "بقولك يا صاحبي",
        ):
            self.assertFalse(evaluate_wake_intent(bad)["should_reply"], bad)

    def test_unified_command_wake_help_and_examples(self) -> None:
        from zimil.web.unified_commands import handle_unified_command

        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "u.sqlite3"
            help_res = handle_unified_command("/help", db_path=db, is_owner=True)
            self.assertIn("اختبار ذكاء النداء الصارم («بقولك يا زميل» فقط)", help_res["reply"])  # 53: ONE call
            self.assertNotIn("يا زميلي vs كلام الأصحاب", help_res["reply"])

            empty = handle_unified_command("/wake", db_path=db)
            self.assertIn("مثال: /wake بقولك يا زميل افتح الكاميرا", empty["reply"])  # 51
            self.assertNotIn("إيه يا زميلي", empty["reply"])

            ok = handle_unified_command("/wake بقولك يا زميل افتح الكاميرا", db_path=db)
            self.assertIn("هيرد", ok["reply"])

            old = handle_unified_command("/wake بقولك يا زميل افتح الكاميرا", db_path=db)
            self.assertIn("هيرد", old["reply"])  # 53: the ONE call


class TestV248WebhookFailClosed(unittest.TestCase):
    def test_gate_matrix(self) -> None:
        from web_app import _telegram_webhook_gate

        # Empty secret: loopback allowed, external rejected (fail-closed).
        self.assertTrue(_telegram_webhook_gate("", "", "127.0.0.1")[0])
        self.assertTrue(_telegram_webhook_gate("", "", "::1")[0])
        self.assertTrue(_telegram_webhook_gate("", "", "::ffff:127.0.0.1")[0])
        ok, err = _telegram_webhook_gate("", "", "203.0.113.7")
        self.assertFalse(ok)
        self.assertIn("سر تيليجرام غير مضبوط", err)

        # Set secret: constant-time compare — wrong rejected, right allowed.
        ok, err = _telegram_webhook_gate("unit-secret", "wrong", "127.0.0.1")
        self.assertFalse(ok)
        self.assertEqual(err, "Unauthorized webhook secret")
        self.assertTrue(_telegram_webhook_gate("unit-secret", "unit-secret", "203.0.113.7")[0])

    def _start_server(self, env: dict):
        from web_app import create_server

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        server, state = create_server(host="127.0.0.1", port=0, data_dir=Path(tmp.name), load_env=False)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        def _stop() -> None:
            server.shutdown()
            server.server_close()
            thread.join(timeout=3)

        self.addCleanup(_stop)
        return server.server_address[1]

    def _post_webhook(self, port: int, headers: dict | None = None) -> int:
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/telegram/webhook",
            data=json.dumps({}).encode("utf-8"),
            headers={"Content-Type": "application/json", **(headers or {})},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status
        except urllib.error.HTTPError as exc:
            code = exc.code
            exc.close()
            return code

    def test_http_secret_set_wrong_and_right(self) -> None:
        with mock.patch.dict("os.environ", {"TELEGRAM_WEBHOOK_SECRET": "http-secret"}, clear=False):
            port = self._start_server({})
            self.assertEqual(
                self._post_webhook(port, {"X-Telegram-Bot-Api-Secret-Token": "nope"}), 403
            )
            self.assertEqual(
                self._post_webhook(port, {"X-Telegram-Bot-Api-Secret-Token": "http-secret"}), 200
            )

    def test_http_secret_empty_loopback_allowed(self) -> None:
        with mock.patch.dict("os.environ", {"TELEGRAM_WEBHOOK_SECRET": ""}, clear=False):
            port = self._start_server({})
            self.assertEqual(self._post_webhook(port), 200)


class TestV248LoginLockout(unittest.TestCase):
    def test_auth_lockout_helpers(self) -> None:
        import zimil.ops.auth as auth_mod

        key = "unit:user_lock_helper"
        auth_mod.record_login_success(key)  # start clean
        for _ in range(auth_mod.LOGIN_LOCKOUT_MAX_FAILURES):
            self.assertFalse(auth_mod.is_login_locked(key))
            auth_mod.record_login_failure(key)
        self.assertTrue(auth_mod.is_login_locked(key))
        auth_mod.record_login_success(key)
        self.assertFalse(auth_mod.is_login_locked(key))

    def _start_server(self):
        from web_app import create_server

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        server, state = create_server(host="127.0.0.1", port=0, data_dir=Path(tmp.name), load_env=False)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        def _stop() -> None:
            server.shutdown()
            server.server_close()
            thread.join(timeout=3)

        self.addCleanup(_stop)
        return server.server_address[1]

    def _login(self, port: int, body: dict) -> int:
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/auth/login",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status
        except urllib.error.HTTPError as exc:
            code = exc.code
            exc.close()
            return code

    def test_http_lockout_after_five_failures(self) -> None:
        port = self._start_server()
        uname = "lockuser_v248"
        for _ in range(5):
            self.assertEqual(self._login(port, {"username": uname, "password": "wrong-pass"}), 401)
        status = self._login(port, {"username": uname, "password": "wrong-pass"})
        self.assertEqual(status, 429)
        # A different username is not affected by the first one's lockout.
        self.assertEqual(self._login(port, {"username": "other_v248", "password": "wrong"}), 401)

    def test_http_token_lockout_per_ip(self) -> None:
        with mock.patch.dict("os.environ", {"DOOZ_ACCESS_TOKEN": "unit-tok-248"}, clear=False):
            port = self._start_server()
            for _ in range(5):
                self.assertEqual(self._login(port, {"token": "bad-token"}), 401)
            self.assertEqual(self._login(port, {"token": "bad-token"}), 429)


class TestV248InjectionGuard(unittest.TestCase):
    def test_agent_rejects_compound_commands(self) -> None:
        from zimil.brain.agent import has_injection_chars, run_guarded_cmd

        self.assertTrue(has_injection_chars("echo hi; cat /etc/passwd"))
        self.assertTrue(has_injection_chars("echo `id`"))
        self.assertTrue(has_injection_chars("echo $(whoami)"))
        self.assertTrue(has_injection_chars("ls | grep x"))
        self.assertFalse(has_injection_chars("echo hello"))

        for bad in (
            "echo hi; cat /etc/passwd",
            "echo `id`",
            "echo $(whoami)",
            "ls | grep x",
            "echo a && rm -rf /tmp/x",
        ):
            out = run_guarded_cmd(bad, ask_confirm=False)
            self.assertIn("محارف حقن", out, bad)

        ok = run_guarded_cmd("echo hello", ask_confirm=False)
        self.assertIn("[رمز الخروج: 0]", ok)
        self.assertIn("hello", ok)

    def test_dooz_ask_blocks_compound_before_run(self) -> None:
        import scripts.dooz_ask as da

        with mock.patch.object(
            da,
            "translate_request",
            return_value={"command": "echo hi; cat /etc/passwd", "explain": "x", "risk": "low", "source": "offline"},
        ):
            self.assertEqual(da.main(["compound test"]), 3)

        with mock.patch.object(
            da,
            "translate_request",
            return_value={"command": "echo simple-ok", "explain": "x", "risk": "low", "source": "offline"},
        ):
            # Non-tty stdin: safe command is never auto-run (returns 0 without executing).
            self.assertEqual(da.main(["simple test"]), 0)


class TestV248VersionAndBrand(unittest.TestCase):
    def test_version_pins(self) -> None:
        self.assertEqual(config.APP_VERSION, "2.8.4")
        self.assertEqual(config.APP_NAME, "ZiMiL")

        pkg = json.loads(Path("android/package.json").read_text(encoding="utf-8"))
        self.assertEqual(pkg["version"], "2.8.4")

        sw = Path("ui/sw.js").read_text(encoding="utf-8")
        self.assertIn("zimil-v2.8.4", sw)
        self.assertIn("(v2.8.4)", sw)

        idx = Path("ui/index.html").read_text(encoding="utf-8")
        self.assertIn("v2.8.4", idx)
        self.assertNotIn("?v=2.4.7", idx)

    def test_brand_theme_untouched(self) -> None:
        t = config.BRAND_THEME
        self.assertEqual(t["sky_primary"], "#339ec9")
        self.assertEqual(t["eg_red"], "#ce1126")
        # Icons must never be replaced by this release (they exist and are non-empty).
        self.assertGreater(Path("ui/icon-192.png").stat().st_size, 100)
        self.assertGreater(Path("ui/icon-512.png").stat().st_size, 100)


class TestV248DocsUnified16(unittest.TestCase):
    def test_roster_is_16(self) -> None:
        self.assertEqual(len(agents.AGENT_ROSTER), 25)  # 53: +humaneditor/animalinguist  # 49: +krombo/designauditor  # 48: +maestro

    def test_readme_public_safe_and_current(self) -> None:
        # Record 32d strict rules: the public description is rewritten in full
        # with every change — features+benefits for users, ZERO internal
        # structure names and ZERO personal name (owner directive).
        readme = Path("README.md").read_text(encoding="utf-8")
        self.assertNotIn("17 متخصصاً", readme)
        self.assertNotIn("فريق من 17", readme)
        for banned in ("الظابط", "مرصاد", "القبطان", "خوارزمي", "ذات نفسي", "بنّاء", "موزّع", "المِستر", "فهد"):
            self.assertNotIn(banned, readme)
        self.assertIn("كلمة بكلمة", readme)
        self.assertIn("كمّل", readme)
        self.assertIn("يفكّر من نفسه", readme)
        # Public README: no internal file names or handoff doc mentions.
        self.assertNotIn("HANDOFF_PROMPT", readme)
        self.assertNotIn(".py", readme)

    def test_continuity_and_handoff_archive(self) -> None:
        cont = Path("CONTINUITY.md").read_text(encoding="utf-8")
        self.assertIn("17 عضواً", cont)
        self.assertIn("v2.7.0", cont)
        self.assertIn("بقولك يا زميل", cont)

        hand = Path("HANDOFF.md").read_text(encoding="utf-8")
        self.assertIn("أرشيف تاريخي", hand.splitlines()[0])
        self.assertIn("HANDOFF_PROMPT.md", hand.splitlines()[0])

    def test_system_directive_clean(self) -> None:
        directive = Path("system_directive.txt").read_text(encoding="utf-8")
        self.assertNotIn("وكيلاً ذكياً", directive)
        self.assertIn("طبقات داخلية", directive)
        self.assertNotIn("15 وكيلاً", directive)
        self.assertNotIn("الـ 13", directive)
        self.assertNotIn("Remotion", directive)
        self.assertNotIn("HF_TOKEN", directive)

    def test_env_example_names_only(self) -> None:
        env_ex = Path(".env.example").read_text(encoding="utf-8")
        for name in (
            "TELEGRAM_BOT_TOKEN",
            "TELEGRAM_OWNER_CHAT_ID",
            "TELEGRAM_WEBHOOK_SECRET",
            "PUBLIC_BASE_URL",
        ):
            self.assertIn(f"{name}=", env_ex)
        # Names only — no values assigned.
        for line in env_ex.splitlines():
            if line.split("=", 1)[0].strip() in {
                "TELEGRAM_BOT_TOKEN",
                "TELEGRAM_OWNER_CHAT_ID",
                "TELEGRAM_WEBHOOK_SECRET",
                "PUBLIC_BASE_URL",
            }:
                self.assertEqual(line.split("=", 1)[1].strip(), "", line)


class TestV248HandoffGenerated(unittest.TestCase):
    def test_generated_handoff_rules_and_notes(self) -> None:
        from scripts.gen_handoff import FILE_NOTES, build_handoff_markdown

        md = build_handoff_markdown()
        # New strict wake rule (and old phrase explicitly rejected).
        self.assertIn("«بقولك يا زميل»", md)
        self.assertIn("«بقولك يا زميل»", md)  # mentioned as rejected
        self.assertIn("20) " if False else "20. **تحديث إلزامي", md)
        self.assertIn("19. **مقفول تماماً", md)
        # Expanded bans.
        self.assertIn("remotion-dev/remotion", md)
        self.assertIn("HF_TOKEN", md)
        self.assertIn("pip install rank-bm25", md)
        # Visual identity pinned.
        self.assertIn("#339ec9", md)
        self.assertIn("icon-192.png", md)
        # FILE_NOTES section + builder lock note.
        self.assertIn("FILE_NOTES", md)
        self.assertIn("zimil/studio/builder_studio.py", md)
        notes = dict(FILE_NOTES)
        self.assertIn("مقفول تماماً", notes["zimil/studio/builder_studio.py"])
        self.assertIn("بقولك يا زميل", notes["zimil/voice/wake_intent.py"])
        # Env names + CLI additions.
        self.assertIn("TELEGRAM_WEBHOOK_SECRET", md)
        self.assertIn("PUBLIC_BASE_URL", md)
        self.assertIn("`rules`, `theme`", md)
        # Secret-free.
        self.assertNotIn("6030962164", md)
        self.assertNotIn("fake_live_key_termux_sim", md)
        self.assertNotIn("AIza", md)
        self.assertNotIn("gsk_", md)


class TestV248DoozScriptHygiene(unittest.TestCase):
    def test_dooz_sh_no_auto_gen_handoff(self) -> None:
        dooz = Path("scripts/dooz.sh").read_text(encoding="utf-8")
        # gen_handoff must appear exactly once — only the manual `dooz handoff` command.
        self.assertEqual(dooz.count("gen_handoff.py"), 1)
        self.assertIn("handoff)", dooz)
        # New theme command + fixed help text.
        self.assertIn("theme)", dooz)
        self.assertIn("18-agent Ranks", dooz)
        self.assertIn("بقولك يا زميل only", dooz)
        self.assertNotIn("14-agent", dooz)
        self.assertNotIn("يا زميلي vs friend talk", dooz)

    def test_restart_wrapper_exists_and_parses(self) -> None:
        restart = Path("scripts/restart.sh")
        self.assertTrue(restart.is_file())
        proc = subprocess.run(["bash", "-n", str(restart)], capture_output=True, text=True, timeout=10)
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_docker_copies_everything_needed(self) -> None:
        dockerfile = Path("Dockerfile").read_text(encoding="utf-8")
        self.assertIn("COPY *.py ./", dockerfile)
        self.assertIn("COPY scripts ./scripts", dockerfile)
        self.assertIn("COPY ui ./ui", dockerfile)
        self.assertIn("COPY tools ./tools", dockerfile)
        dockerignore = Path(".dockerignore").read_text(encoding="utf-8")
        self.assertIn(".git", dockerignore)
        self.assertIn(".env", dockerignore)
        self.assertIn("tests/", dockerignore)
        # Static import completeness: every local module web_app imports must exist.
        import web_app  # noqa: F401  (import must succeed with the copied file set)


class TestV248TgPollSilencePattern(unittest.TestCase):
    """Bot-silence pattern (bridge record 7): tg_poll death = total silence → instant fix."""

    def test_silence_matched_critical_with_ready_fix(self) -> None:
        from zimil.ops.termux_helper import explain_termux_error

        for raw in (
            "tg-poll is not running",
            "bot not responding",
            "البوت مش بيرد",
            "البوت لا يرد",
        ):
            exp = explain_termux_error(raw)
            self.assertTrue(exp["matched"], raw)
            self.assertEqual(exp["importance"], "critical_must", raw)
            self.assertIn("tg-poll stop", exp["fix_cmd"], raw)
            self.assertTrue(any("بقولك يا زميل" in s for s in exp["steps"]), raw)

    def test_existing_patterns_unaffected(self) -> None:
        from zimil.ops.termux_helper import explain_termux_error

        dns = explain_termux_error("[ERR] Tunnel hostname does NOT resolve yet")
        self.assertTrue(dns["matched"])
        self.assertEqual(dns["importance"], "normal_should")
        token = explain_termux_error("telegram_bot_token unauthorized 401")
        self.assertTrue(token["matched"])
        self.assertEqual(token["importance"], "critical_must")


class TestV248DeferredFixes(unittest.TestCase):
    """Deferred fixes (bridge record 7): tg_poll offset-after-success + /wake strict desc + «تفريغ» typo."""

    def test_tg_poll_offset_advances_only_after_successful_forward(self) -> None:
        src = Path("scripts/tg_poll.py").read_text(encoding="utf-8")
        fwd = src.find("_forward_local(upd")
        adv = src.find("offset = uid + 1")
        self.assertGreater(fwd, 0)
        self.assertGreater(adv, fwd, "offset must advance only after a successful forward")
        self.assertIn("retry_backoff_s = 10", src)

    def test_wake_bot_command_uses_strict_new_format(self) -> None:
        from zimil.web.telegram_bot import BOT_COMMANDS

        wake = next(c for c in BOT_COMMANDS if c["command"] == "wake")
        self.assertIn("«بقولك يا زميل»", wake["description"])
        self.assertIn("«بقولك يا زميل»", wake["description"])
        self.assertNotIn("بقول لك يا زميل", wake["description"])
        self.assertNotIn("يا زميلي", wake["description"])

    def test_voice_log_uses_tafreeq_not_tanseeff(self) -> None:
        self.assertNotIn("تنصيف", Path("zimil/web/telegram_bot.py").read_text(encoding="utf-8"))
        self.assertNotIn("تنصيف", Path("scripts/gen_handoff.py").read_text(encoding="utf-8"))
        self.assertIn("تفريغ الصوت", Path("zimil/web/telegram_bot.py").read_text(encoding="utf-8"))


class TestV249VoiceWakeOwner(unittest.TestCase):
    """v2.4.9: voice-only wake gating + telegram voice replies + owner directive (bridge records 8-9)."""

    def test_webhook_voice_gated_by_strict_wake_only(self) -> None:
        src = Path("web_app.py").read_text(encoding="utf-8")
        i_cmd = src.find("handle_bot_command(txt_tg")
        # Record 18: the guest-dictation branch (lent-phone intent + obligatory
        # owner-voiceprint proof) intentionally runs BEFORE the command
        # delegation; the strict wake gate for every OTHER voice note still
        # comes after the commands and silences everything else.
        self.assertIn("_verify_owner_voice_b64", src[:i_cmd])
        i_gate = src.find('if parsed_tg.get("input_type") == "voice":', i_cmd)
        self.assertGreater(i_cmd, 0)
        self.assertGreater(i_gate, i_cmd, "voice gate must come after commands")
        i_wake = src.find("evaluate_wake_intent(txt_tg)", i_gate)
        self.assertGreater(i_wake, i_gate, "voice branch must run the strict wake evaluator")
        self.assertIn('"wake": "silenced"', src)

    def test_telegram_voice_reply_wiring(self) -> None:
        src = Path("web_app.py").read_text(encoding="utf-8")
        self.assertIn("send_telegram_voice_bytes(", src)
        self.assertIn('prefs_tg["voice_reply"]', src)
        self.assertIn('"voice_sent": sent_voice_tg', src)
        tb = Path("zimil/web/telegram_bot.py").read_text(encoding="utf-8")
        self.assertIn('mime_type: str = "audio/mpeg"', tb)

    def test_owner_directive_markers(self) -> None:
        d = Path("system_directive.txt").read_text(encoding="utf-8")
        self.assertIn("ملف المالك —", d)
        self.assertIn("البث أولًا بأول", d)
        self.assertIn("المراجعة الخُماسية", d)
        self.assertIn("زميل يتعلّم ويحفظ ذاكرته الخاصة", d)
        # Record 56: the workflow charter moved to the owner's Drive;
        # the system directive (still in-repo config) keeps the markers:
        self.assertFalse(Path("DOOZ_WORKFLOW.md").exists())


if __name__ == "__main__":
    unittest.main()
