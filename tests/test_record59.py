"""Record 59 (owner review of PR #19 — not merged yet): static HANDOFF
files deleted (handoff is generated on demand), README is public-only
(services for users, zero internal secrets — strict new seed), brand
colors applied (deep navy in dark mode / sky blue in light mode),
avatar stage confined to chat top-center and hidden over panels,
live orb moves only while really hearing the owner, post-update
self-check (dooz check/fix), rules-diet button at the 25k alert,
and the daily cost-cap alert over the existing USD ledger."""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent


class TestHandoffFilesDeleted(unittest.TestCase):
    def test_static_files_gone_generator_alive(self):
        # R59 deleted the static files; R60 removed the generator,
        # endpoint, chat command and hub button entirely (owner).
        self.assertFalse((ROOT / "HANDOFF.md").exists())
        self.assertFalse((ROOT / "HANDOFF_PROMPT.md").exists())
        self.assertFalse((ROOT / "scripts" / "gen_handoff.py").exists())


class TestReadmePublicOnly(unittest.TestCase):
    def test_readme_speaks_to_users_only(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertNotIn(".py", readme)
        self.assertNotIn("HANDOFF", readme)
        self.assertNotIn("فهد", readme)
        for banned in ("الظابط", "مرصاد", "القبطان", "خوارزمي", "فتّاش",
                       "ذات نفسي", "رسّام", "حارس", "مرايا", "غربال",
                       "مختبرجي", "بنّاء", "موزّع"):
            self.assertNotIn(banned, readme)
        self.assertIn("releases/latest", readme)
        self.assertIn("كلمة بكلمة", readme)

    def test_strict_readme_seed(self):
        from zimil.web.rules_guard import RulesStore

        with tempfile.TemporaryDirectory() as td:
            store = RulesStore(Path(td) / "m.db")
            self.assertEqual(store.ensure_defaults(), 64)
            titles = " ".join(str(r.get("title") or "") for r in store.list_rules())
            self.assertIn("الوصف العام للمستخدم والفايدة بس", titles)


class TestEnvDualPrefix(unittest.TestCase):
    def test_regular_user_smtp_env_is_honored(self):
        import smtplib
        import web_app

        env = {
            "DOOZ_SMTP_HOST": "relay.invalid",
            "DOOZ_SMTP_PORT": "2525",
            "DOOZ_SMTP_USER": "sender@example.com",
            "DOOZ_SMTP_PASS": "app-password",
        }
        with mock.patch.dict(os.environ, env, clear=False):
            self.assertTrue(web_app._smtp_configured())
            with mock.patch("smtplib.SMTP") as smtp:
                self.assertTrue(web_app._zimil_send_smtp_email(
                    "user@example.com", "verification", "one-time code"
                ))
                smtp.assert_called_once_with("relay.invalid", 2525, timeout=10)
                smtp.return_value.__enter__.return_value.starttls.assert_called_once()
                smtp.return_value.__enter__.return_value.login.assert_called_once_with(
                    "sender@example.com", "app-password"
                )


class TestBrandColors(unittest.TestCase):
    def test_navy_dark_sky_light(self):
        from zimil.core import config

        self.assertEqual(config.BRAND_THEME["navy_primary"], "#1b5bb5")
        self.assertEqual(config.BRAND_THEME["sky_primary"], "#3aa7dd")
        css = (ROOT / "ui" / "app.css").read_text(encoding="utf-8")
        self.assertIn("--accent: #1b5bb5", css)          # dark mode: deep navy
        self.assertIn("--accent: #3aa7dd", css)          # light mode: sky blue
        self.assertNotIn("#339ec9", css)                 # old mid-sky swept out


class TestAvatarAndOrb(unittest.TestCase):
    def test_stage_confined_to_chat(self):
        css = (ROOT / "ui" / "app.css").read_text(encoding="utf-8")
        self.assertIn("body:has(.modal.open) #zimil-stage", css)
        self.assertIn("body:has(#zimil-live-overlay.open) #zimil-stage", css)
        js = (ROOT / "ui" / "zimil-avatar.js").read_text(encoding="utf-8")
        self.assertIn("_zaSyncVis", js)

    def test_orb_moves_only_while_hearing(self):
        css = (ROOT / "ui" / "app.css").read_text(encoding="utf-8")
        self.assertIn("#zimil-live-overlay.zl-hearing .zlive-orb", css)
        self.assertIn("#zimil-live-overlay.zl-hearing .zlive-eq span", css)
        self.assertNotIn("animation: zl-breathe 4.5s", css)  # always-on breathe gone
        js = (ROOT / "ui" / "zimil-v2.js").read_text(encoding="utf-8")
        self.assertIn("_zlHearingPulse", js)
        self.assertIn("zl-hearing", js)


class TestSelfcheck(unittest.TestCase):
    def test_report_shape_and_dooz_wiring(self):
        import scripts.selfcheck as sc

        results, _ver = sc.run_checks()
        names = {r["name_ar"] for r in results}
        self.assertIn("تجميع الكود الأساسي", names)
        self.assertIn("توحيد رقم الإصدار", names)
        unified = next(r for r in results if r["name_ar"] == "توحيد رقم الإصدار")
        self.assertEqual(unified["level"], "ok")
        sh = (ROOT / "scripts" / "dooz.sh").read_text(encoding="utf-8")
        self.assertIn("check)", sh)
        self.assertIn("fix)", sh)
        self.assertIn("scripts/selfcheck.py", sh)


class TestRulesDiet(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.root = Path(self._td.name)
        import zimil.web.rules_guard as rg

        self.rg = rg
        self._old = rg._SIZE_STATE
        rg._SIZE_STATE = self.root / "size_state.json"

    def tearDown(self):
        self.rg._SIZE_STATE = self._old
        self._td.cleanup()

    def test_25k_alert_advertises_diet_button(self):
        store = self.rg.RulesStore(self.root / "m.db")
        store.ensure_defaults()
        cur = len(store.active_prompt_block())
        self.rg._SIZE_STATE.write_text('{"last_alerted": 10000}', encoding="utf-8")
        row = store.create("قاعدة دايت " + ("d" * ((25000 - cur) + 30)), title="اختبار دايت")
        self.assertIn("دايت القواعد", row["size_alert_ar"])

    def test_diet_intent_owner_surfaces_only(self):
        from zimil.web.unified_commands import handle_unified_command

        db = self.root / "r.db"
        store = self.rg.RulesStore(db)
        store.ensure_defaults()
        r = handle_unified_command("اضغط القواعد", db_path=db, channel="web",
                                   user_id="owner", is_owner=True,
                                   voice_verified=None, session_key="d59",
                                   surface="ownerchat")
        self.assertIsNotNone(r)
        self.assertIn("دايت القواعد", r["reply"])
        # public web surface: no leak, no handling
        r2 = handle_unified_command("اضغط القواعد", db_path=db, channel="web",
                                    user_id="other", is_owner=False,
                                    voice_verified=None, session_key="d59",
                                    surface="web")
        self.assertTrue(r2 is None or "دايت" not in str(r2.get("reply") or ""))


class _FakeMemory:
    def __init__(self, today_usd):
        self._today = today_usd

    def usage_summary(self, days=1):
        return {"today": {"cost_usd": self._today, "requests": 3}}


class TestCostCap(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.root = Path(self._td.name)
        from zimil.ops import usage_watch as uw

        self.uw = uw
        self._old_cap, self._old_state = uw._CAP_STATE, uw._STATE_FILE
        uw._CAP_STATE = self.root / "cap.json"
        uw._STATE_FILE = self.root / "events.json"

    def tearDown(self):
        self.uw._CAP_STATE, self.uw._STATE_FILE = self._old_cap, self._old_state
        self._td.cleanup()

    def test_cap_status_and_once_daily_alert(self):
        with mock.patch.dict(os.environ, {"DOOZ_DAILY_COST_CAP_USD": "2.00"}):
            under = self.uw.check_daily_cost_cap(_FakeMemory(1.25))
            self.assertFalse(under["exceeded"])
            over = self.uw.check_daily_cost_cap(_FakeMemory(3.50))
            self.assertTrue(over["exceeded"])
            self.assertTrue(over.get("alerted_now"))
            again = self.uw.check_daily_cost_cap(_FakeMemory(3.60))
            self.assertTrue(again["exceeded"])
            self.assertFalse(again.get("alerted_now"))  # once per day
            events = json.loads((self.root / "events.json").read_text(encoding="utf-8"))
            kinds = [e.get("kind") for e in events.get("events", [])]
            self.assertIn("cost_cap", kinds)

    def test_cap_off_by_default(self):
        with mock.patch.dict(os.environ, {"DOOZ_DAILY_COST_CAP_USD": ""}):
            st = self.uw.daily_cap_status(_FakeMemory(99.0))
            self.assertFalse(st["exceeded"])


if __name__ == "__main__":
    unittest.main()
