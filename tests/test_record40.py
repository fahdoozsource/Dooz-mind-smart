"""Record 40: false-offline banner root fix (/health/ping + 4-failure
threshold), fast dooz update (hard git timeouts + background Drive
backup), orb avatar with orbiting workflow steps (big stage removed),
project picker in the chat list, sky-blue light mode, Gemini-style live
voice glow, versioned APK filenames (ZiMiL-vX.Y.Z.apk), digest voice
report on every surface, same-specialty partner agents (alternating /
parallel), gamedesigner renamed «جيمينج جرافيتي», partner model
inheritance, index.html stray-tail cleanup, clearer report-error button.
"""

import json
import os
import unittest
from unittest import mock

from zimil.core import config as config


def _read(rel: str) -> str:
    return (config.BASE_DIR / rel).read_text(encoding="utf-8")


class TestVersionAndApk40(unittest.TestCase):
    def test_version_current_everywhere(self):
        self.assertEqual(config.APP_VERSION, "2.8.4")
        self.assertIn('"version": "2.8.4"', _read("android/package.json"))
        self.assertIn("zimil-v2.8.4", _read("ui/sw.js"))
        self.assertIn("?v=2.8.4", _read("ui/index.html"))

    def test_workflow_publishes_versioned_apk_name(self):
        yml = _read(".github/workflows/build-apk.yml")
        self.assertIn("id: apkver", yml)
        self.assertIn('ZiMiL-v${VER}.apk', yml)
        self.assertIn("zimil/core/config.py", yml)  # version read from source of truth
        self.assertIn("steps.apkver.outputs.apk_name", yml)
        # stable fallback name kept so latest/download never breaks
        self.assertIn("android/ZiMiL.apk", yml)

    def test_app_version_endpoint_prefers_versioned_url_with_fallback(self):
        src = _read("web_app.py")
        self.assertIn("ZiMiL-v{config.APP_VERSION}.apk", src)
        self.assertIn("update_url_fallback", src)
        self.assertIn("releases/latest/download/ZiMiL.apk", src)


class TestHealthPingRootFix40(unittest.TestCase):
    def test_lightweight_ping_route_and_allowlist(self):
        src = _read("web_app.py")
        self.assertIn('path == "/health/ping"', src)
        self.assertIn('"/health/ping"', src)  # auth allowlist next to /health/mind

    def test_ui_ping_drives_banner_with_four_failure_threshold(self):
        js = _read("ui/app.js")
        self.assertIn("zimilPing", js)
        self.assertIn("fetch('/health/ping'", js)
        self.assertIn("zimilHealthFailures >= 4", js)
        self.assertNotIn("zimilHealthFailures >= 2", js)

    def test_index_html_no_stray_tail_after_html(self):
        html = _read("ui/index.html")
        self.assertEqual(html.count("</html>"), 1)
        self.assertEqual(html.count('id="zimil-offline-banner"'), 1)
        self.assertTrue(html.rstrip().endswith("</html>"))


class TestFastUpdate40(unittest.TestCase):
    def test_dooz_sh_hard_timeouts_and_background_backup(self):
        sh = _read("scripts/dooz.sh")
        self.assertIn("GIT_HTTP_LOW_SPEED_LIMIT=1500", sh)
        self.assertIn("GIT_HTTP_LOW_SPEED_TIME=6", sh)
        self.assertIn("timeout 30 git pull", sh)
        # Drive backup no longer blocks the update return path
        self.assertIn("nohup python3 scripts/drive_backup.py --quiet", sh)
        # quick check compiles the real packages, not every root shim
        self.assertIn("python3 -m compileall -q web_app.py zimil tools", sh)


class TestOrbAvatarAndPicker40(unittest.TestCase):
    def test_big_stage_no_longer_built_on_load(self):
        js = _read("ui/zimil-avatar.js")
        self.assertIn("__zimilWantClassicStage", js)
        # classic builder retained dormant (old CSS/tests stay valid)
        self.assertIn("zhc-char", js)

    def test_orb_steps_name_and_brand_key(self):
        js = _read("ui/zimil-avatar.js")
        self.assertIn("hero.id='nv-orb'", js)
        for label in ("① فهم", "② فكّر", "③ بحث وتحليل", "④ راجع", "⑤ نفّذ", "✓ تمّت كل حاجة"):
            self.assertIn(label, js)
        self.assertIn("nv-name-bar", js)
        self.assertIn("zimil_brand_alias", js)  # same key applyBrand uses
        self.assertIn("ball-big", js)

    def test_orb_css_and_sky_light(self):
        css = _read("ui/app.css")
        self.assertIn("#nv-orb{", css)
        self.assertIn(".nv-step.on", css)
        self.assertIn("#nv-orb .all{animation:nvf", css)
        self.assertIn("body.z-light{--n-bg:#e8f3fc", css)

    def test_project_picker_in_chat_list(self):
        self.assertIn('id="chat-project-picker"', _read("ui/index.html"))
        js = _read("ui/app.js")
        self.assertIn("renderProjectPicker", js)
        self.assertIn("proj-chip", js)
        self.assertIn("المشروع الحالي", _read("ui/zimil-avatar.js"))


class TestDigestVoiceAndLive40(unittest.TestCase):
    def test_digest_spoken_on_every_surface(self):
        src = _read("web_app.py")
        self.assertIn("_zimil_owner_digest_voice", src)
        self.assertIn('kind="digest-voice"', src)
        self.assertIn("voice_fn=lambda _txt: _zimil_owner_digest_voice(_txt)", src)
        v2 = _read("ui/zimil-v2.js")
        self.assertIn("x.kind === 'digest-voice'", v2)

    def test_digest_voice_actually_creates_bell_notification(self):
        # Regression guard (ruff F821 catch): the module-level helper must
        # resolve app_state from globals and really create the bell item —
        # a silent NameError here would mean the browser never speaks it.
        import web_app

        created = {}

        class _Notify:
            def create(self, **kw):
                created.update(kw)
                return {"id": 1}

        class _State:
            notify = _Notify()

        missing = object()
        prev = web_app.__dict__.get("app_state", missing)
        web_app.__dict__["app_state"] = _State()
        try:
            with mock.patch.object(web_app, "_zimil_owner_telegram_voice", lambda _t: None):
                web_app._zimil_owner_digest_voice("تقرير اليوم جاهز")
        finally:
            if prev is missing:
                web_app.__dict__.pop("app_state", None)
            else:
                web_app.__dict__["app_state"] = prev
        self.assertEqual(created.get("kind"), "digest-voice")
        self.assertIn("تقرير اليوم جاهز", created.get("body") or "")

    def test_live_overlay_glow_and_light_mode(self):
        v2 = _read("ui/zimil-v2.js")
        self.assertIn("zliveGlow", v2)
        self.assertIn("body.z-light #zimil-live-overlay", v2)

    def test_report_error_button_is_clearly_labeled(self):
        v2 = _read("ui/zimil-v2.js")
        self.assertIn("بلّغ عن خطأ", v2)
        self.assertIn("زر الإبلاغ عن خطأ", v2)


class TestPartnerAgents40(unittest.TestCase):
    def test_every_office_has_a_partner(self):
        from zimil.brain.agents import AGENT_PARTNERS, AGENT_ROSTER, PARTNER_ROSTER

        self.assertEqual(len(AGENT_ROSTER), 25)  # 53  # 49: +krombo/designauditor  # 48: +maestro
        self.assertEqual(len(PARTNER_ROSTER), 25)  # 53  # 49: +krombo2/designauditor2  # 48: +maestro2
        for agent in AGENT_ROSTER:
            self.assertIn(agent["id"], AGENT_PARTNERS, agent["id"])
            partner_id = AGENT_PARTNERS[agent["id"]]
            self.assertTrue(any(p["id"] == partner_id for p in PARTNER_ROSTER))

    def test_partners_are_on_call_assistants_record41(self):
        # Record 42 (owner refinement): the assistant works in EVERY task
        # as assistant under the primary's direction — the pair is always
        # [primary, assistant] (need_helper/parallel remain accepted hints).
        from zimil.brain.agents import pick_partner

        self.assertEqual([w["id"] for w in pick_partner("engineer")], ["engineer", "engineer2"])
        self.assertEqual([w["id"] for w in pick_partner("engineer", need_helper=True)], ["engineer", "engineer2"])
        both = pick_partner("engineer", parallel=True)
        self.assertEqual([w["id"] for w in both], ["engineer", "engineer2"])

    def test_assign_agents_includes_partner_and_workers(self):
        from zimil.brain.agents import assign_agents

        plan = assign_agents("اعمل لعبة بمراحل وتحكم كويس", tier="deep")
        self.assertEqual(plan["specialist"]["id"], "gamedesigner")
        self.assertIsNotNone(plan["partner"])
        self.assertEqual(plan["partner"]["id"], "gamedesigner2")
        self.assertTrue(plan["workers"])

    def test_gamedesigner_renamed_keep_id(self):
        from zimil.brain.agents import get_agent

        agent = get_agent("gamedesigner")
        self.assertEqual(agent["name"], "جيمينج جرافيتي")
        self.assertEqual(agent["id"], "gamedesigner")  # keys/dispatch unchanged
        self.assertEqual(get_agent("gamedesigner2")["name"], "مساعد جيمينج جرافيتي")

    def test_partner_model_inheritance_and_override(self):
        base = config.agent_model_preference("engineer")
        self.assertTrue(base)
        # partner inherits the base office's model when it has no own entry
        self.assertEqual(config.agent_model_preference("engineer2"), base)
        # env override wins for the named office (owner example)
        with mock.patch.dict(os.environ, {"ZIMIL_AGENT_MODELS": '{"engineer":"deepseek-chat"}'}):
            self.assertEqual(config.agent_model_preference("engineer"), "deepseek-chat")
        # an explicit partner entry wins over inheritance
        with mock.patch.dict(os.environ, {"ZIMIL_AGENT_MODELS": '{"engineer2":"some/partner-model"}'}):
            self.assertEqual(config.agent_model_preference("engineer2"), "some/partner-model")
        # JSON package stays valid + in sync
        pkg = json.loads(_read("android/package.json"))
        self.assertEqual(pkg["version"], config.APP_VERSION)


if __name__ == "__main__":
    unittest.main()
