"""Record 44 (owner directives batch):
- versioning precision: ONLY the first (left) part may be multi-digit;
  middle+last single digit (2.7.10 still refused, 10.0.0 valid);
- owner name «دووز / DooZ» everywhere + the new strict seeds;
- named index (every mistake/rule/info/addition/problem has a name+place);
- solved-problems ledger revisited every task (never forgotten);
- universal task guard (pre-check/audience, post-check, fix before telling);
- the company: 20 employees with targets, live tasks, honest evaluation,
  promotions and penalties;
- «بقولك يا زميل» wake flow: wake-only + silence → greeting by name,
  wake + command → collected until silence;
- screen-video steps: watch, extract ordered steps, execute with approval;
- reply styles (5 Egyptian choices) + language switch (precise i18n);
- training candidates: found daily (≤10), explained first, approval gate;
- any tool by name/task + audience question + Sculta 3D in the catalog."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent


def _bump():
    spec = importlib.util.spec_from_file_location("bump44", ROOT / "scripts" / "bump_version.py")
    mod = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod


class TestVersionPrecision44(unittest.TestCase):
    def test_first_part_only_may_grow(self):
        b = _bump()
        self.assertTrue(b.valid_version("2.8.1"))
        self.assertTrue(b.valid_version("10.0.0"))
        self.assertTrue(b.valid_version("100.9.9"))
        self.assertFalse(b.valid_version("2.7.10"))   # last part two digits
        self.assertFalse(b.valid_version("2.10.3"))   # middle part two digits
        self.assertFalse(b.valid_version("2.8"))

    def test_carry_into_multi_digit_first(self):
        b = _bump()
        self.assertEqual(b.next_version("9.9.9"), "10.0.0")
        self.assertEqual(b.next_version("10.9.9"), "11.0.0")
        self.assertEqual(b.next_version("2.8.0"), "2.8.1")

    def test_current_is_281(self):
        from zimil.core.config import APP_VERSION

        self.assertEqual(APP_VERSION, "2.8.4")

    def test_cli_still_refuses_2710(self):
        proc = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "bump_version.py"), "--set", "2.7.10"],
            capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(proc.returncode, 2)

    def test_seed_has_precision_text(self):
        from zimil.web.rules_guard import RulesStore

        with tempfile.TemporaryDirectory() as td:
            store = RulesStore(db_path=Path(td) / "r.sqlite3")
            store.ensure_defaults()
            bodies = " ".join(str(r.get("body") or "") for r in store.list_rules(include_deleted=True))
        self.assertIn("10.0.0", bodies)
        self.assertIn("على الشمال", bodies)


class TestOwnerNameAndSeeds44(unittest.TestCase):
    def test_owner_name_constants(self):
        from zimil.core.config import OWNER_NAME, OWNER_NAME_AR

        self.assertEqual(OWNER_NAME, "DooZ")
        self.assertEqual(OWNER_NAME_AR, "دووز")

    def test_new_seeds_present(self):
        from zimil.web.rules_guard import RulesStore

        with tempfile.TemporaryDirectory() as td:
            store = RulesStore(db_path=Path(td) / "r.sqlite3")
            store.ensure_defaults()
            rules = store.list_rules(include_deleted=True)
            blob = " ".join(f"{r.get('title')} {r.get('body')}" for r in rules)
        self.assertGreaterEqual(len(rules), 45)
        for needle in ("دووز / DooZ", "سجل الأسماء", "لا تُنسى", "حارس",
                       "سؤال الجمهور", "بقولك يا زميل", "غرفة الشركة",
                       "فيديو الشاشة", "شخصيات رد زميل", "١٠"):
            self.assertIn(needle, blob, needle)


class TestNamedIndex44(unittest.TestCase):
    def test_register_find_where(self):
        from zimil.ops.named_index import NameIndex

        with tempfile.TemporaryDirectory() as td:
            idx = NameIndex(Path(td) / "idx.json")
            res = idx.register("problem", "فحص النسخ الاحتياطي",
                               location="zimil/ops/backup_watch.py",
                               summary_ar="بيتأكد إن النسخة موجودة بعد كل تعديل",
                               audience="owner")
            self.assertTrue(res["ok"])
            found = idx.find("فحص النسخ الاحتياطي")
            self.assertEqual(found["location"], "zimil/ops/backup_watch.py")
            self.assertEqual(found["audience"], "owner")
            self.assertIn("backup_watch", idx.where("فحص النسخ"))
            self.assertIsNone(idx.find("حاجة مش موجودة خالص"))
            self.assertFalse(idx.register("rule", "  ")["ok"])

    def test_kinds_filter(self):
        from zimil.ops.named_index import NameIndex

        with tempfile.TemporaryDirectory() as td:
            idx = NameIndex(Path(td) / "idx.json")
            idx.register("tool", "ffmpeg", location="pkg install ffmpeg -y")
            idx.register("rule", "قاعدة الترقيم", location="rules_guard")
            self.assertEqual(len(idx.list_all(kind="tool")), 1)
            self.assertEqual(len(idx.list_all()), 2)


class TestSolvedLedger44(unittest.TestCase):
    def test_record_and_revisit_healthy_then_recurred(self):
        from zimil.ops.named_index import NameIndex
        from zimil.ops.solved_ledger import SolvedLedger

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ledger = SolvedLedger(root / "solved.json", index=NameIndex(root / "idx.json"))
            ledger.record_solved("backup:no_drive_upload", kind="problem",
                                 cause_ar="Drive مش مصرح", fix_ar="رفع يدوي ناجح",
                                 check_id="backup", problem_codes=["no_drive_upload"])
            healthy = ledger.revisit({"backup": lambda: []})
            self.assertTrue(healthy["ok"])
            self.assertEqual(ledger.get("backup:no_drive_upload")["status"], "solved")
            back = ledger.revisit({"backup": lambda: ["no_drive_upload"]})
            self.assertFalse(back["ok"])
            entry = ledger.get("backup:no_drive_upload")
            self.assertEqual(entry["status"], "recurred")
            self.assertEqual(entry["recurrences"], 1)
            self.assertEqual(back["recurred"][0]["name"], "backup:no_drive_upload")
            again = ledger.revisit({"backup": lambda: []})
            self.assertTrue(again["ok"])
            self.assertEqual(ledger.get("backup:no_drive_upload")["status"], "solved")
            # also findable by name in the index (instant lookup)
            self.assertIsNotNone(NameIndex(root / "idx.json").find("backup:no_drive_upload"))


class TestTaskGuard44(unittest.TestCase):
    def test_audience_gate_for_new_things(self):
        from zimil.ops.task_guard import preflight

        gate = preflight("أداة جديدة", is_new=True)
        self.assertFalse(gate["ok"])
        self.assertTrue(gate["needs_audience"])
        self.assertIn("المستخدمين", gate["question_ar"])
        gate2 = preflight("أداة جديدة", is_new=True, audience="all")
        self.assertTrue(gate2["ok"])

    def test_run_guarded_fix_before_report(self):
        from zimil.ops.task_guard import run_guarded

        calls = {"fix": 0}

        def _fix(result):
            calls["fix"] += 1
            return {"ok": True, "value": 42}

        res = run_guarded("مهمة تجريبية", lambda: {"ok": True, "value": 0},
                          expected_check=lambda r: r.get("value") == 42,
                          fix=_fix, audience="owner")
        self.assertTrue(res["ok"])
        self.assertEqual(res["stage"], "done")
        self.assertEqual(calls["fix"], 1)

    def test_run_guarded_never_reports_unverified_success(self):
        from zimil.ops.task_guard import run_guarded

        res = run_guarded("مهمة تجريبية", lambda: {"ok": True},
                          expected_check=lambda r: False, audience="owner")
        self.assertFalse(res["ok"])
        self.assertEqual(res["stage"], "post")

    def test_run_guarded_work_exception(self):
        from zimil.ops.task_guard import run_guarded

        def _boom():
            raise RuntimeError("x")

        res = run_guarded("مهمة تجريبية", _boom, audience="owner")
        self.assertFalse(res["ok"])
        self.assertEqual(res["stage"], "work")


class TestCompany44(unittest.TestCase):
    def setUp(self):
        from zimil.ops.company import Company

        self._tmp = tempfile.TemporaryDirectory()
        self.company = Company(Path(self._tmp.name) / "perf.json")

    def tearDown(self):
        self._tmp.cleanup()

    def test_twenty_employees_honest_start(self):
        snap = self.company.snapshot()
        self.assertEqual(snap["total"], 25)  # 53  # Record 49: +krombo/designauditor
        self.assertEqual(len({e["desk"] for e in snap["employees"]}), 25)  # 53  # 49
        for e in snap["employees"]:
            self.assertIn("مهام", e["target_ar"])
            self.assertIsNone(e["score"])  # never invented
            self.assertEqual(e["level"], "لسه بيتقيّم")
            self.assertEqual(e["status_ar"], "قاعد على مكتبه جاهز لأي مهمة")

    def test_results_promotion_and_penalty(self):
        for _ in range(3):
            self.company.record_result("engineer", success=True, task_title="تعديل كود")
        emp = next(e for e in self.company.snapshot()["employees"] if e["id"] == "engineer")
        self.assertEqual(emp["successes"], 3)
        self.assertIsNotNone(emp["score"])
        self.assertTrue(emp["promotions"])  # crossed a level honestly
        res = self.company.record_result("engineer", success=False, task_title="مهمة صعبة")
        self.assertTrue(res["ok"])
        emp = next(e for e in self.company.snapshot()["employees"] if e["id"] == "engineer")
        self.assertEqual(emp["failures"], 1)
        self.assertTrue(emp["penalties"])
        self.assertFalse(self.company.record_result("nope", success=True)["ok"])

    def test_live_current_task(self):
        self.company.set_current("seeker", "بيبحث عن مصادر جديدة")
        emp = next(e for e in self.company.snapshot()["employees"] if e["id"] == "seeker")
        self.assertTrue(emp["working"])
        self.assertIn("بيبحث", emp["status_ar"])
        self.company.clear_current("seeker")
        emp = next(e for e in self.company.snapshot()["employees"] if e["id"] == "seeker")
        self.assertFalse(emp["working"])


class TestWakeFlow44(unittest.TestCase):
    def test_wake_only_then_silence_greets_dooz(self):
        from zimil.ops.afar_wake import WakeFlow

        flow = WakeFlow(wake_timeout=4.0, silence_end=1.5)
        events = flow.feed("بقولك يا زميل", now=100.0)
        self.assertEqual(events[0]["type"], "woke")
        self.assertEqual(flow.tick(102.0), [])  # still waiting politely
        events = flow.tick(104.5)  # silence after wake-only → greeting
        self.assertEqual(events[0]["type"], "greeting_needed")
        self.assertIn("دووز", events[0]["text"])
        self.assertIn("تحت أمرك", events[0]["text"])
        self.assertEqual(flow.state, "idle")

    def test_wake_plus_command_collected_until_silence(self):
        from zimil.ops.afar_wake import WakeFlow

        flow = WakeFlow(wake_timeout=4.0, silence_end=1.5)
        events = flow.feed("بقول لك يا زميل خش شوف لي الأخبار", now=100.0)
        self.assertEqual(events[0]["type"], "collecting")
        self.assertEqual(flow.tick(101.0), [])  # not silent yet
        events = flow.tick(102.0)  # owner finished speaking
        self.assertEqual(events[0]["type"], "command_ready")
        self.assertIn("شوف لي الأخبار", events[0]["text"])

    def test_wake_then_command_in_next_utterance(self):
        from zimil.ops.afar_wake import WakeFlow

        flow = WakeFlow(wake_timeout=4.0, silence_end=1.5)
        flow.feed("بقولك يا زميل", now=100.0)
        events = flow.feed("عايزك تعمل لي كوباية قهوة", now=101.0)
        self.assertEqual(events[0]["type"], "collecting")
        events = flow.tick(103.0)
        self.assertEqual(events[0]["type"], "command_ready")
        self.assertIn("قهوة", events[0]["text"])

    def test_plain_speech_idle_ignored(self):
        from zimil.ops.afar_wake import WakeFlow

        flow = WakeFlow()
        self.assertEqual(flow.feed("النهاردة الجو حلو", now=1.0), [])


class _FakeRunner:
    """Fake ffmpeg: creates the requested frame files, returns rc=0."""

    def __call__(self, cmd, **kw):
        pattern = cmd[-1]
        out_dir = Path(pattern).parent
        out_dir.mkdir(parents=True, exist_ok=True)
        for i in range(1, 4):
            (out_dir / f"f-{i:03d}.jpg").write_bytes(b"x")
        return SimpleNamespace(returncode=0, stdout="", stderr="")


class TestVideoSteps44(unittest.TestCase):
    def test_build_steps_dedupes_unchanged_screen(self):
        from zimil.ops.video_steps import build_steps

        with tempfile.TemporaryDirectory() as td:
            frames = [Path(td) / f"f-{i:03d}.jpg" for i in range(1, 5)]
            texts = iter(["افتح الإعدادات اضغط هنا", "افتح الإعدادات اضغط هنا",
                          "اكتب الاسم في الخانة", "اكتب الاسم في الخانة واضغط حفظ"])
            steps = build_steps(frames, reader_fn=lambda _f: next(texts))
        self.assertEqual(len(steps), 3)
        self.assertEqual([s["n"] for s in steps], [1, 2, 3])
        self.assertEqual(steps[0]["frames"], 2)

    def test_analyze_with_fake_ffmpeg_and_ocr(self):
        from zimil.ops.video_steps import analyze_video

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            video = root / "screen.mp4"
            video.write_bytes(b"fake")
            texts = iter(["خطوة واحد افتح التطبيق", "خطوة واحد افتح التطبيق", "خطوة اتنين دوس حفظ"])
            res = analyze_video(video, out_dir=root / "frames",
                                runner=_FakeRunner(), reader_fn=lambda _f: next(texts))
            self.assertTrue(res["ok"])
            self.assertEqual(len(res["steps"]), 2)
            self.assertIn("خطوة", res["report_ar"])

    def test_execute_needs_approval_and_stops_on_failure(self):
        from zimil.ops.video_steps import execute_steps

        steps = [{"n": 1, "text": "افتح"}, {"n": 2, "text": "احفظ"}, {"n": 3, "text": "اخرج"}]
        denied = execute_steps(steps, approved=False, actuator=lambda s: {"executed": True})
        self.assertEqual(denied["stage"], "needs_approval")
        ok = execute_steps(steps, approved=True, actuator=lambda s: {"executed": True})
        self.assertTrue(ok["ok"])
        self.assertEqual(ok["done_steps"], 3)

        def _flaky(step):
            return {"executed": step["n"] != 2, "message": "ما تمتش"}

        stopped = execute_steps(steps, approved=True, actuator=_flaky)
        self.assertFalse(stopped["ok"])
        self.assertEqual(stopped["failed_step"], 2)
        self.assertEqual(stopped["done_steps"], 1)


class TestReplyStyles44(unittest.TestCase):
    def test_five_styles_egyptian_labels(self):
        from zimil.ops.reply_styles import STYLES

        self.assertEqual(list(STYLES), ["default", "candid", "professional", "friendly", "efficient"])
        labels = {v["label_ar"] for v in STYLES.values()}
        self.assertEqual(len(labels), 5)
        self.assertIn("صريح من غير مجاملة", labels)  # Record 45 self-explanatory names
        # each style thinks differently (distinct directives)
        directives = {v["directive_ar"] for v in STYLES.values()}
        self.assertEqual(len(directives), 5)

    def test_default_injects_nothing_chosen_injects(self):
        # Record 45: the default is now the ADAPTIVE personality — it always
        # injects (built from the person's learned profile when given).
        from zimil.ops.reply_styles import ReplyPrefs

        with tempfile.TemporaryDirectory() as td:
            prefs = ReplyPrefs(Path(td) / "p.json")
            default_block = prefs.prompt_block("u1")
            self.assertIn("المتكيّفة", default_block)
            learned = prefs.prompt_block("u1", "- [style] dialect: مصري")
            self.assertIn("مصري", learned)
            prefs.set("u1", style="candid")
            block = prefs.prompt_block("u1")
            self.assertIn("بلا أي مجاملة", block)
            prefs.set("u1", lang="en")
            en_block = prefs.prompt_block("u1")
            self.assertIn("English", en_block)
            self.assertIn("100%", en_block)
            payload = prefs.public_payload("u1")
            self.assertEqual({s["id"] for s in payload["styles"]},
                             {"default", "professional", "friendly", "candid", "efficient"})
            self.assertIn("nav_company", payload["i18n"])
            self.assertEqual(payload["i18n"]["lang_switch"]["en"], "🌐 Switch language: العربية")


_PAGE44 = """Practice Quiz
1. What color is the sky on a clear day?
A) Blue
B) Green
2. Which gas do plants absorb from the air?
A) Oxygen
B) Carbon dioxide
Answer Key:
1. A
2. B
"""


class TestTrainingCandidates44(unittest.TestCase):
    def setUp(self):
        from zimil.ops import training_lab

        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        self._patches = [
            mock.patch.object(training_lab, "_PROGRESS_FILE", root / "p.json"),
            mock.patch.object(training_lab, "_CERTIFIED_FILE", root / "c.json"),
            mock.patch.object(training_lab, "_LAST_REPORT_FILE", root / "l.json"),
            mock.patch.object(training_lab, "_SCHEDULE_FILE", root / "s.json"),
            mock.patch.object(training_lab, "_CANDIDATES_FILE", root / "cand.json"),
            mock.patch.object(training_lab, "DATA_DIR", root),
        ]
        for p in self._patches:
            p.start()

    def tearDown(self):
        for p in self._patches:
            p.stop()
        self._tmp.cleanup()

    def test_plan_today_caps_10_pending_with_explanations(self):
        from zimil.ops.training_lab import plan_today

        plan = plan_today(fetch_fn=lambda _u: _PAGE44)
        self.assertLessEqual(len(plan["candidates"]), 10)
        self.assertGreater(len(plan["candidates"]), 0)
        for c in plan["candidates"]:
            self.assertEqual(c["status"], "pending_approval")
            self.assertIn("مستني موافقتك", c["explain_ar"])
        ids = [c["id"] for c in plan["candidates"]]
        self.assertEqual(len(ids), len(set(ids)))

    def test_solve_refused_until_owner_approves(self):
        from zimil.ops.training_lab import approve_candidate, plan_today, solve_candidate

        plan = plan_today(fetch_fn=lambda _u: _PAGE44)
        first = plan["candidates"][0]
        denied = solve_candidate(first["id"], fetch_fn=lambda _u: _PAGE44,
                                 solver=lambda _q, ch, _r: ch[0])
        self.assertFalse(denied["ok"])
        self.assertEqual(denied["stage"], "needs_approval")
        self.assertIn("مستني موافقتك", denied["explain_ar"])
        approved = approve_candidate(first["id"], approve=True)
        self.assertTrue(approved["ok"])
        self.assertEqual(approved["candidate"]["status"], "approved")
        solved = solve_candidate(first["id"], fetch_fn=lambda _u: _PAGE44,
                                 solver=lambda _q, ch, _r: ch[0])
        self.assertTrue(solved["ok"])
        self.assertEqual(solved["candidate"]["status"], "solved")


class TestToolRequests44(unittest.TestCase):
    def setUp(self):
        from zimil.studio import tools_radar as tools_radar

        self._tmp = tempfile.TemporaryDirectory()
        self._patch = mock.patch.object(
            tools_radar, "_TOOL_REQUESTS_FILE", Path(self._tmp.name) / "treq.json")
        self._patch.start()

    def tearDown(self):
        self._patch.stop()
        self._tmp.cleanup()

    def test_match_by_id_name_and_task(self):
        from zimil.studio.tools_radar import TRUSTED_TOOLS_CATALOG, match_tool

        self.assertEqual(match_tool("ffmpeg")["id"], "ffmpeg")
        self.assertEqual(match_tool("قص وضغط الفيديو محليا")["id"], "ffmpeg")
        self.assertTrue(any(e["id"] == "sculta-3d" for e in TRUSTED_TOOLS_CATALOG))

    def test_audience_question_first_then_command(self):
        from zimil.studio.tools_radar import request_tool

        gate = request_tool("ffmpeg")
        self.assertTrue(gate["ok"])
        self.assertTrue(gate["needs_audience"])
        self.assertIn("المستخدمين", gate["question_ar"])
        confirmed = request_tool("ffmpeg", audience="owner")
        self.assertTrue(confirmed["ok"])
        self.assertFalse(confirmed["needs_audience"])
        self.assertIn("pkg install", confirmed["install_cmd"])
        self.assertIn("دووز", confirmed["report_ar"])

    def test_unknown_tool_honest(self):
        from zimil.studio.tools_radar import request_tool

        res = request_tool("أداة خيالية غير موجودة إطلاقًا")
        self.assertFalse(res["ok"])
        self.assertFalse(res["found"])


class TestModel3d44(unittest.TestCase):
    def test_no_engine_gives_install_hint(self):
        from zimil.ops import model3d

        fake_probe = {"available": False, "native_binary": "", "npx": "", "node": ""}
        with mock.patch.object(model3d, "probe", return_value=fake_probe):
            res = model3d.build_model("plate = box(1,1,1)", "/tmp/x44/out")
        self.assertFalse(res["ok"])
        self.assertIn("Sculta", res["error_ar"])

    def test_build_with_fake_engine(self):
        from zimil.ops import model3d

        def _fake_run(cmd, **kw):
            out = cmd[cmd.index("--out") + 1]
            Path(out).parent.mkdir(parents=True, exist_ok=True)
            Path(out).write_bytes(b"glb")
            if "--render" in cmd:
                Path(cmd[cmd.index("--render") + 1]).write_bytes(b"png")
            return SimpleNamespace(returncode=0, stdout="mdl ok", stderr="")

        fake_probe = {"available": True, "native_binary": "/fake/sculta", "npx": "", "node": ""}
        with tempfile.TemporaryDirectory() as td, \
                mock.patch.object(model3d, "probe", return_value=fake_probe):
            res = model3d.build_model("plate = box(40, 24, 6)", Path(td) / "plate", runner=_fake_run)
        self.assertTrue(res["ok"])
        self.assertTrue(res["model_file"].endswith(".glb"))


class _FakeMemory:
    def export_memory(self):
        return {"verified": [{"id": 1}], "candidates": [{"id": 2}]}


class _FakeNotify:
    def __init__(self):
        self.created = []

    def create(self, **kw):
        self.created.append(kw)
        return kw


class TestBackupLedgerIntegration44(unittest.TestCase):
    def test_solved_fault_recorded_and_recurrence_flagged(self):
        from zimil.ops import backup_watch, solved_ledger
        from zimil.ops.named_index import NameIndex

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ledger = solved_ledger.SolvedLedger(root / "solved.json",
                                                index=NameIndex(root / "idx.json"))
            state = SimpleNamespace(memory=_FakeMemory(), notify=_FakeNotify())
            due_health = {"last_upload_at": None, "last_name": "x", "last_version": 1,
                          "age_hours": 99.0, "due": True}
            ok_health = {"last_upload_at": 9999999999.0, "last_name": "x", "last_version": 2,
                         "age_hours": 1.0, "due": False}
            with mock.patch.object(solved_ledger, "_DEFAULT", ledger), \
                    mock.patch.object(backup_watch, "drive_health_status",
                                      side_effect=[due_health, ok_health]), \
                    mock.patch.object(backup_watch, "drive_upload_backup",
                                      return_value={"ok": True, "name": "x", "version": 2}):
                rep = backup_watch.verify_and_report(state, backups_dir=root / "backups")
            self.assertTrue(rep["fixed_all"])
            entry = ledger.get("backup:no_drive_upload")
            self.assertIsNotNone(entry)
            self.assertEqual(entry["status"], "solved")
            # fault comes back later → revisit flags the recurrence by name
            with mock.patch.object(solved_ledger, "_DEFAULT", ledger), \
                    mock.patch.object(backup_watch, "drive_health_status", return_value=due_health), \
                    mock.patch.object(backup_watch, "drive_upload_backup",
                                      side_effect=RuntimeError("Drive لسه مش مصرح")):
                rep2 = backup_watch.verify_and_report(state, backups_dir=root / "backups")
            recurred = (rep2.get("revisit") or {}).get("recurred") or []
            self.assertTrue(any(r["name"] == "backup:no_drive_upload" for r in recurred))


class TestCompanyUiAndEndpoints44(unittest.TestCase):
    def test_index_has_new_modals_and_buttons(self):
        idx = (ROOT / "ui" / "index.html").read_text(encoding="utf-8")
        for needle in ("modal-company", "modal-connections", "modal-style",
                       "btn-company-open", "btn-connections-open", "btn-style-open",
                       "company-canvas", "connections-list", "style-options",
                       "training-candidates", 'data-i18n="nav_company"'):
            self.assertIn(needle, idx, needle)

    def test_js_has_office_wake_and_candidates(self):
        js = (ROOT / "ui" / "zimil-v2.js").read_text(encoding="utf-8")
        for needle in ("_z44drawOffice", "_z44WakeOnly", "_z44WakeCommand",
                       "_z44refreshConnections", "_z44refreshCandidates",
                       "_z44refreshCompany", "تحت أمرك يا دووز", "_z44applyLang"):
            self.assertIn(needle, js, needle)

    def test_css_has_new_styles(self):
        css = (ROOT / "ui" / "app.css").read_text(encoding="utf-8")
        for needle in (".conn-row", ".conn-toggle", ".style-opt", ".company-chip", ".cand-card"):
            self.assertIn(needle, css, needle)

    def test_web_app_endpoints_exist(self):
        # Record 46 file-split: company routes moved (connected part) to
        # zimil/web/company_routes.py — check both homes together.
        src = ((ROOT / "web_app.py").read_text(encoding="utf-8")
               + (ROOT / "zimil/web/company_routes.py").read_text(encoding="utf-8"))
        for needle in ('"/api/company/status"', '"/api/connections/status"',
                       '"/api/reply-style"', '"/api/training/candidates"',
                       '"/api/video/analyze"', '"/api/video/execute"',
                       '"/api/tools/request"', '"/api/company/record"'):
            self.assertIn(needle, src, needle)


if __name__ == "__main__":
    unittest.main()
