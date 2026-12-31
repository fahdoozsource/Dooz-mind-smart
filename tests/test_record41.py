"""Record 41: AI-model-building ban (strict Dooz rule, smart refusal),
primary/assistant agent semantics (assistant works only when the primary
calls him; names «مساعد <الأساسي>»), hrevaluator renamed «مراقب المكاتب»,
six orbiting workflow steps, hands-free wake (no button to summon;
«كلمني» opens live chat; draggable minimized live ball), auto-hiding
feedback/verdict buttons, autonomous training & exams lab, and ZiMiL's
own platform key (/v1 OpenAI-compatible endpoints).
"""

import os
import unittest
from pathlib import Path
from unittest import mock

from zimil.core import config as config


def _read(rel: str) -> str:
    return (config.BASE_DIR / rel).read_text(encoding="utf-8")


class TestAiModelBan41(unittest.TestCase):
    def test_detector_bans_model_building_and_clones(self):
        from zimil.core.router_text_utils import detect_ai_model_build_request as d

        banned = [
            "علّمني أبني نموذج ذكاء اصطناعي من الصفر",
            "عاوز تدريب نموذج تعلم آلي على بياناتي",
            "ابنِ لي نموذج لغوي زي ChatGPT",
            "train an LLM from scratch for my app",
            "fine-tune a model for sentiment analysis",
            "اعمل نسخة من شات جي بي تي",
            "build a chatgpt clone",
            "محتاج مشروع بناء نموذج ذكاء اصطناعي لشركتي",
        ]
        for text in banned:
            self.assertTrue(d(text), text)

    def test_detector_allows_using_models_and_learning(self):
        from zimil.core.router_text_utils import detect_ai_model_build_request as d

        allowed = [
            "اعمل تطبيق شات بيستخدم OpenAI API",
            "استخدم نموذج deepseek في مشروعي",
            "درّبني على البرمجة",
            "عايز أتعلم سيكيوريتي",
            "كيف أستخدم نموذج لغوي عبر API؟",
            "ساعدني أبني موقع لمتجري الإلكتروني",
        ]
        for text in allowed:
            self.assertFalse(d(text), text)

    def test_router_refuses_before_any_model_call(self):
        import tempfile

        from tools.registry import ToolContext, build_default_registry
        from zimil.memory.router_memory import MemoryStore, ModelRouter, RuntimeConfigStore

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            mem = MemoryStore(db_path=root / "mem.sqlite3", md_log_path=root / "d.md")
            router = ModelRouter(mem, RuntimeConfigStore(path=root / "cfg.json"), build_default_registry())
            ctx = ToolContext(source="web", user_id="owner", user_role="owner")
            res = router.generate(
                [{"role": "user", "content": "علّمني أبني نموذج ذكاء اصطناعي"}],
                "علّمني أبني نموذج ذكاء اصطناعي",
                ctx,
            )
            self.assertEqual(res.get("source"), "dooz-rule")
            self.assertIn("ممنوع منعاً باتاً", res.get("reply") or "")
            self.assertIn("API", res.get("reply") or "")  # allowed alternative offered

    def test_ban_and_partner_seeds_present(self):
        import tempfile

        from zimil.web.rules_guard import RulesStore

        with tempfile.TemporaryDirectory() as td:
            store = RulesStore(Path(td) / "r.db")
            self.assertEqual(store.ensure_defaults(), 57)  # 56: +hardest/vault/voice-speed seeds  # 55: +hygiene/intent seeds  # 54: +3 strict seeds  # 52: +ask-first/sandbox/humanlike seed  # 50: +orthography seed  # 49: +learning seed
            titles = [r["title"] for r in store.list_rules()]
            self.assertTrue(any("بناء أو تدريب نماذج الذكاء" in t for t in titles))
            self.assertTrue(any("الأساسي والمساعد" in t for t in titles))


class TestPrimaryAssistantSemantics41(unittest.TestCase):
    def test_assistants_named_and_always_assisting(self):
        # Record 42 (owner refinement): the assistant works in EVERY task
        # as assistant under the primary's direction — the pair is always
        # [primary, assistant] when the office has one.
        from zimil.brain.agents import PARTNER_ROSTER, get_agent, pick_partner

        self.assertEqual(len(PARTNER_ROSTER), 25)  # 53  # 49: +krombo2/designauditor2  # 48: +maestro2
        for partner in PARTNER_ROSTER:
            self.assertTrue(partner["name"].startswith("مساعد "), partner["name"])
        self.assertEqual([w["id"] for w in pick_partner("engineer")], ["engineer", "engineer2"])
        self.assertEqual(
            [w["id"] for w in pick_partner("engineer", need_helper=True)],
            ["engineer", "engineer2"],
        )
        self.assertEqual(get_agent("engineer2")["name"], "مساعد خوارزمي")

    def test_assign_agents_assistant_active_in_every_task(self):
        from zimil.brain.agents import assign_agents

        fast = assign_agents("اكتب لي دالة بايثون صغيرة", tier="fast")
        if fast.get("partner"):
            self.assertTrue(fast["assistant_active"])
            self.assertEqual(len(fast["workers"]), 2)
            self.assertEqual(fast["workers"][1]["id"], fast["partner"]["id"])
        deep = assign_agents("اكتب لي دالة بايثون صغيرة", tier="deep")
        if deep.get("partner"):
            self.assertTrue(deep["assistant_active"])
            self.assertEqual(len(deep["workers"]), 2)

    def test_hrevaluator_renamed_monitor(self):
        from zimil.brain.agents import assign_agents, get_agent

        self.assertEqual(get_agent("hrevaluator")["name"], "مراقب المكاتب")
        self.assertEqual(get_agent("hrevaluator2")["name"], "مساعد مراقب المكاتب")
        plan = assign_agents("مراقب المكاتب يراجع أداء الوكلاء")
        self.assertEqual(plan["specialist"]["id"], "hrevaluator")


class TestOrbWakeLiveUi41(unittest.TestCase):
    def test_six_steps_with_owner_names_and_colors(self):
        js = _read("ui/zimil-avatar.js")
        for label in ("① فهم", "② فكّر", "③ بحث وتحليل", "④ راجع", "⑤ نفّذ", "✓ تمّت كل حاجة"):
            self.assertIn(label, js)
        css = _read("ui/app.css")
        self.assertIn(".nv-step.s3{background:#14b8a6", css)
        self.assertIn(".nv-step.s6{background:#ec4899", css)
        # the cartoon character itself is untouched (Record 38 Nova svg)
        self.assertIn('id="nv-m"', js)

    def test_wake_is_hands_free_and_call_button_opens_live(self):
        v2 = _read("ui/zimil-v2.js")
        # auto-start no longer gated on a previously stored opt-in flag
        self.assertIn("visibilitychange", v2)
        self.assertNotIn("localStorage.getItem('zimil_wake_on') === '1'", v2)
        # «كلمني» opens the live conversation directly
        self.assertIn("zEl('btn-wake-word').onclick", v2)
        self.assertIn("btn-live-voice-open", v2)

    def test_live_ball_is_draggable(self):
        v2 = _read("ui/zimil-v2.js")
        self.assertIn("setPointerCapture", v2)
        self.assertIn("justDragged", v2)
        self.assertIn("touch-action:none", v2)

    def test_feedback_and_verdict_buttons_disappear_after_press(self):
        v2 = _read("ui/zimil-v2.js")
        self.assertIn("btn.remove()", v2)  # 👎 report button removes itself
        app_js = _read("ui/app.js")
        self.assertIn("hidePanel", app_js)  # verdict panel hides after voting
        self.assertIn("checkin.remove()", app_js)


class TestTrainingLab41(unittest.TestCase):
    _PAGE = """Practice Quiz
1. What does HTML stand for?
A) Hyper Text Markup Language
B) High Text Machine Language
C) Hyperlink Text Mode Language
2. Which tag creates a paragraph?
A) <p>
B) <par>
C) <pg>
3. What does CSS stand for?
A) Computer Style Sheets
B) Cascading Style Sheets
C) Creative Style System
Answer Key:
1. A
2. A
3. B
"""

    def test_training_reaches_100_by_retrying_misses(self):
        from zimil.ops.training_lab import run_training

        res = run_training(
            skill="programming",
            url="https://example.test/quiz",
            fetch_fn=lambda _u: self._PAGE,
            max_rounds=4,
        )
        self.assertTrue(res["ok"])
        self.assertEqual(res["final_score"], 100.0)
        self.assertTrue(res["target_reached"])
        self.assertIn("محترف", res["level"])
        self.assertIn("five_rounds", res)
        self.assertEqual(res["five_rounds"]["kind"], "training-report")

    def test_training_never_fakes_100_when_rounds_run_out(self):
        from zimil.ops.training_lab import run_training

        res = run_training(
            skill="programming",
            url="https://example.test/quiz",
            fetch_fn=lambda _u: self._PAGE,
            max_rounds=1,
        )
        self.assertTrue(res["ok"])
        self.assertLess(res["final_score"], 100.0)
        self.assertFalse(res["target_reached"])

    def test_training_fetch_failure_is_honest(self):
        from zimil.ops.training_lab import run_training

        def _boom(_u):
            raise OSError("network down")

        res = run_training(skill="security", url="https://example.test/x", fetch_fn=_boom)
        self.assertFalse(res["ok"])
        self.assertIn("تعذر", res["report_ar"])

    def test_curated_sources_and_auto_search(self):
        from zimil.ops.training_lab import CURATED_SOURCES, list_sources, run_training

        skills = {s["skill"] for s in CURATED_SOURCES}
        self.assertTrue({"programming", "security", "general"} <= skills)
        self.assertTrue(all(s["access"] in ("public", "account") for s in CURATED_SOURCES))
        self.assertTrue(list_sources("security"))
        res = run_training(skill="security", fetch_fn=lambda _u: self._PAGE, max_rounds=2)
        self.assertTrue(res["auto_searched"])  # searched by himself, no owner input

    def test_training_tool_owner_only_and_registered(self):
        from tools.registry import ToolContext, build_default_registry

        reg = build_default_registry()
        tool = reg._tools["autonomous_training"]
        self.assertEqual(tool.audience, "owner")
        outsider = ToolContext(source="web", user_role="user", user_id="u1")
        res = reg.execute("autonomous_training", {"skill": "programming"}, outsider)
        self.assertFalse(res.get("ok"))


class TestPlatformKey41(unittest.TestCase):
    def test_platform_key_status_flow(self):
        import web_app

        class _Headers(dict):
            pass

        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(web_app._zimil_platform_key_status(_Headers()), "not_configured")
        with mock.patch.dict(os.environ, {"ZIMIL_API_KEY": "test-platform-key"}):
            self.assertEqual(web_app._zimil_platform_key_status(_Headers(Authorization="Bearer wrong")), "bad")
            self.assertEqual(
                web_app._zimil_platform_key_status(_Headers(Authorization="Bearer test-platform-key")), "ok"
            )
            self.assertEqual(
                web_app._zimil_platform_key_status(_Headers(**{"X-API-Key": "test-platform-key"})), "ok"
            )

    def test_endpoints_wired(self):
        src = _read("web_app.py")
        self.assertIn('path == "/v1/chat/completions"', src)
        self.assertIn('path == "/v1/models"', src)
        self.assertIn('path == "/api/training/run"', src)
        self.assertIn('path == "/api/training/sources"', src)
        self.assertIn("ZIMIL_API_KEY", src)
        self.assertIn("ZIMIL_API_KEY", _read(".env.example"))


class TestVersion41(unittest.TestCase):
    def test_version_279(self):
        self.assertEqual(config.APP_VERSION, "2.8.4")


if __name__ == "__main__":
    unittest.main()
