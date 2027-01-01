"""Record 63 — external-review fixes: /api/tools/run security gating,
terminal_exec hardening, Dockerfile zimil copy, /hub scope bug,
mobile calm-down (offline strip, brand name, avatar, HQ fit),
honest README privacy line, CONTINUITY.md local-only, first-run
setup card, local no-key reminders, Docker build in CI."""
import os
import pathlib
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
os.environ.setdefault("DOOZ_DATA_DIR", tempfile.mkdtemp(prefix="dooz-r63-"))


def _read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


class TestRecord63Security(unittest.TestCase):
    def test_tools_run_blocks_terminal_and_write_without_login(self):
        src = _read("web_app.py")
        self.assertIn('name == "terminal_exec"', src)
        self.assertIn('not in ("session", "token")', src)

    def test_terminal_requires_write_context(self):
        from tools.builtin import _tool_terminal_exec
        from tools.registry import ToolContext

        owner_nowrite = ToolContext(source="web", allow_write=False, user_role="owner")
        res = _tool_terminal_exec({"command": "echo zimil-r63-ok"}, owner_nowrite)
        self.assertFalse(res.get("ok"))

    def test_terminal_secrets_and_home_wipe_blocked(self):
        from tools.builtin import _rm_destructive, _tool_terminal_exec
        from tools.registry import ToolContext

        owner = ToolContext(source="web", allow_write=True, user_role="owner")
        for cmd in ("cat .env", "rm -rf ~", "rm  -rf   /", "rm -rf $HOME", "less allowed_external/x.env"):
            res = _tool_terminal_exec({"command": cmd}, owner)
            self.assertFalse(res.get("ok"), cmd)
        self.assertFalse(_rm_destructive("rm -rf ./build"))
        self.assertTrue(_rm_destructive("rm -rf ~"))
        # The web context is denied even for the owner; shell execution is
        # reserved for an explicitly confirmed local CLI context.
        ok = _tool_terminal_exec({"command": "echo zimil-r63-ok"}, owner)
        self.assertFalse(ok.get("ok"), ok)
        self.assertIn("CLI", ok.get("error", ""))


class TestRecord63DockerAndHub(unittest.TestCase):
    def test_dockerfile_copies_zimil(self):
        self.assertIn("COPY zimil ./zimil", _read("Dockerfile"))

    def test_ci_builds_docker(self):
        self.assertIn("docker build", _read(".github/workflows/ci.yml"))

    def test_hub_daily_goals_inside_iife(self):
        hub = _read("ui/v250-hub.js")
        self.assertLess(hub.index("daily-goals-out"), hub.index("\n})();"))
        self.assertIn("initFourTabs", hub)


class TestRecord63MobileCalm(unittest.TestCase):
    def test_offline_banner_is_inflow_strip(self):
        idx = _read("ui/index.html")
        self.assertNotIn("position:fixed;top:0;left:0;right:0;z-index:9999", idx)
        self.assertLess(idx.index('id="zimil-offline-banner"'), idx.index('id="preview-mode-bar"'))

    def test_brand_name_never_clipped(self):
        css = _read("ui/app.css")
        self.assertIn("text-overflow: clip", css)

    def test_avatar_shrinks_on_phones(self):
        css = _read("ui/app.css")
        self.assertIn("#zimil-stage .zhc-char", css)

    def test_hq_page_fits_phone_width(self):
        hq = _read("ui/hq.html")
        self.assertIn("overflow-x:hidden", hq)
        self.assertIn("overflow-wrap:anywhere", hq)
        self.assertIn("min-width:0", hq)


class TestRecord63HonestyAndSetup(unittest.TestCase):
    def test_readme_privacy_is_honest(self):
        readme = _read("README.md")
        self.assertNotIn("مش بيتبعتوا لأي مكان", readme)
        self.assertIn("بتتبعت بس للمزود اللي انت مختاره", readme)

    def test_continuity_is_local_only(self):
        self.assertIn("CONTINUITY.md", _read(".gitignore"))

    def test_first_run_setup_card(self):
        self.assertIn("zimil-setup-card", _read("ui/index.html"))
        js = _read("ui/app.js")
        self.assertIn("zimilSetupCardCheck", js)
        self.assertIn("/api/keys/status", js)
        self.assertIn("zimil-setup-card-visible", js)
        self.assertIn("body.zimil-setup-card-visible #zimil-stage", _read("ui/app.css"))
        self.assertIn("body.zimil-setup-card-visible #nv-orb", _read("ui/app.css"))


class TestRecord63LocalReminders(unittest.TestCase):
    def _run(self, text, is_owner=True):
        from zimil.web.unified_commands import handle_unified_command

        with tempfile.TemporaryDirectory() as td:
            return handle_unified_command(
                text, db_path=pathlib.Path(td) / "m.sqlite3",
                channel="web", is_owner=is_owner,
            )

    def test_reminder_after_two_hours_no_key_needed(self):
        import datetime

        r = self._run("ذكّرني بمعاد الدكتور بعد ساعتين")
        self.assertIsNotNone(r)
        self.assertEqual(r.get("command"), "remind-local")
        self.assertIn("معاد الدكتور", r["reply"])
        exp = (datetime.datetime.now() + datetime.timedelta(hours=2)).strftime("%H:%M")
        self.assertIn(exp, r["reply"])

    def test_reminder_tomorrow_and_clock(self):
        r = self._run("فكرني بتجديد النت بكرة")
        self.assertEqual(r.get("command"), "remind-local")
        self.assertIn("تجديد النت", r["reply"])
        r2 = self._run("ذكّرني بالمكالمة الساعة 5")
        self.assertEqual(r2.get("command"), "remind-local")
        self.assertIn("05:00", r2["reply"])

    def test_reminder_guest_and_titleless(self):
        rg = self._run("ذكّرني بمعاد الدكتور بعد ساعتين", is_owner=False)
        self.assertTrue(rg is None or rg.get("command") != "remind-local")
        r = self._run("ذكّرني بعد ساعتين")
        self.assertEqual(r.get("command"), "remind-local")
        self.assertIn("بإيه؟", r["reply"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
