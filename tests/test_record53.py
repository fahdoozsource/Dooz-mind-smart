"""Record 53 (owner): voiceprint self-edit gate (defined but inactive
until the 120-minute enrollment completes); roster seats for the human
editor + creature linguist (25 primaries + 25 partners); the creature
ear (real sounds only, honest confidence); daily model-catalog watch;
daily design review; «المقرّ» HQ state with masked passwords; batch-53
chat intents; giant-file split step 1 (tools registry unchanged)."""
import json
import tempfile
import unittest
from pathlib import Path

from zimil.brain.agents import AGENT_ROSTER, PARTNER_ROSTER, partner_for


class TestRoster53(unittest.TestCase):
    def test_new_seats(self):
        ids = [a["id"] for a in AGENT_ROSTER]
        self.assertEqual(len(ids), 25)
        self.assertIn("humaneditor", ids)
        self.assertIn("animalinguist", ids)
        titles = {a["name"] for a in AGENT_ROSTER}
        self.assertIn("البشري", titles)
        self.assertIn("كائنتجي", titles)
        self.assertEqual(len(PARTNER_ROSTER), 25)
        self.assertEqual(partner_for("animalinguist")["id"], "animalinguist2")
        self.assertEqual(partner_for("humaneditor")["id"], "humaneditor2")

    def test_company_snapshot_counts_new_seats(self):
        from zimil.ops.company import snapshot

        snap = snapshot()
        self.assertEqual(snap["total"], 25)
        self.assertEqual(snap["hq_name_ar"], "المقرّ")


class TestVoiceGate53(unittest.TestCase):
    def test_unverified_voice_blocked_everywhere(self):
        from zimil.web.unified_commands import handle_unified_command

        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "mem.sqlite3"
            r = handle_unified_command(
                "ضيف قاعدة جديدة: ممنوع اللمس من غير موافقة",
                db_path=db, channel="afar-wake", user_id="owner",
                is_owner=True, voice_verified=False)
            self.assertIsNotNone(r)
            self.assertIn("⛔", r["reply"] + r.get("reply_ar", ""))
            r2 = handle_unified_command(
                "ضيف قاعدة جديدة: ممنوع اللمس من غير موافقة",
                db_path=db, channel="live", user_id="owner",
                is_owner=True, voice_verified=None)
            self.assertIsNotNone(r2)
            self.assertIn("⛔", r2["reply"])
            r3 = handle_unified_command(
                "ضيف قاعدة جديدة: القهوة الصبح بدري",
                db_path=db, channel="web", user_id="owner",
                is_owner=True, voice_verified=None)
            self.assertIsNotNone(r3)
            self.assertNotIn("⛔", r3["reply"])

    def test_gate_helper_rules(self):
        from zimil.voice.selfedit_gate import refusal_ar, voiceprint_fully_ready
        from zimil.web.unified_commands import _VOICE_CHANNELS_53
        from zimil.voice.voice_guard import VoiceProfileStore

        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "mem.sqlite3"
            store = VoiceProfileStore(db_path=db)
            ready, _st = voiceprint_fully_ready(store)
            self.assertFalse(ready)
            self.assertIn("afar-wake", _VOICE_CHANNELS_53)
            self.assertIn("بصمة", refusal_ar(ready))


class TestCreatureEar53(unittest.TestCase):
    def test_profile_and_clip_analysis(self):
        from zimil.ops.animal_sounds import analyze_clip, profile_for

        self.assertEqual(profile_for("سمعت قطة بتنونو")["species_ar"], "قطة")

        def fake_runner(cmd):
            return {"ok": True,
                    "output_ar": "duration=2.5\ncodec_type=audio\nmean_volume: -20.0 dB\nmax_volume: -3.0 dB"}

        with tempfile.TemporaryDirectory() as td:
            f = Path(td) / "cat.wav"
            f.write_bytes(b"RIFFxxxx")
            r = analyze_clip(str(f), species_hint="صوت قطة", runner=fake_runner)
            self.assertTrue(r["ok"])
            self.assertEqual(r["species_ar"], "قطة")
            self.assertIn("خرخرة", r["report_ar"])
            self.assertIn("ثقة", r["report_ar"])

    def test_daily_session_with_fake_library(self):
        from zimil.ops.animal_sounds import daily_animal_session

        payload = {"query": {"pages": {"1": {
            "title": "File:Cat purr.ogg",
            "imageinfo": [{"url": "https://example.com/cat.ogg",
                           "mime": "audio/ogg", "duration": 3.0}],
        }}}}
        fetches = []

        def fake_fetcher(url, timeout=25):
            fetches.append(url)
            if "commons" in url:
                return json.dumps(payload).encode("utf-8")
            return b"OggS-fake-audio-bytes"

        def fake_runner(cmd):
            return {"ok": True, "output_ar": "duration=3.0\ncodec_type=audio"}

        r = daily_animal_session(mem=None, fetcher=fake_fetcher, runner=fake_runner)
        self.assertTrue(r["ok"])
        self.assertIn("تقرير", r["report_ar"])
        self.assertGreaterEqual(r["library_count"], 1)

    def test_commons_license_metadata_is_retained(self):
        from zimil.ops.animal_sounds import commons_library

        payload = {"query": {"pages": {"1": {
            "title": "File:Bird.ogg",
            "imageinfo": [{
                "url": "https://example.com/bird.ogg",
                "mime": "audio/ogg", "size": 1234, "duration": 4.0,
                "extmetadata": {
                    "LicenseShortName": {"value": "CC BY-SA 4.0"},
                    "LicenseUrl": {"value": "https://creativecommons.org/licenses/by-sa/4.0/"},
                    "Artist": {"value": "Example Recorder"},
                    "AttributionRequired": {"value": "true"}
                }
            }]
        }}}}
        result = commons_library("bird", fetcher=lambda url: json.dumps(payload).encode())
        self.assertEqual(len(result), 1)
        self.assertTrue(result[0]["license_verified"])
        self.assertEqual(result[0]["license_name"], "CC BY-SA 4.0")
        self.assertTrue(result[0]["attribution_required"])
        self.assertTrue(result[0]["training_candidate"])
        self.assertFalse(result[0]["training_eligible"])
        self.assertTrue(result[0]["reference_only"])
        self.assertEqual(result[0]["training_review_status"], "pending_human_license_review")

    def test_commons_missing_license_is_not_training_eligible(self):
        from zimil.ops.animal_sounds import commons_library

        payload = {"query": {"pages": {"1": {
            "title": "File:Unknown.ogg",
            "imageinfo": [{"url": "https://example.com/a.ogg", "mime": "audio/ogg"}]
        }}}}
        result = commons_library("bird", fetcher=lambda url: json.dumps(payload).encode())
        self.assertFalse(result[0]["license_verified"])
        self.assertFalse(result[0]["training_candidate"])
        self.assertFalse(result[0]["training_eligible"])
        self.assertTrue(result[0]["reference_only"])

    def test_media_runner_never_invokes_a_shell(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from zimil.ops.animal_sounds import _subprocess_runner

        with patch("zimil.ops.animal_sounds.subprocess.run",
                   return_value=SimpleNamespace(returncode=0, stdout="ok", stderr="")) as run:
            result = _subprocess_runner("ffprobe -v error -show_entries format=duration")
        self.assertTrue(result["ok"])
        self.assertFalse(run.call_args.kwargs["shell"])
        self.assertIsInstance(run.call_args.args[0], list)

    def test_no_file_no_invention(self):
        from zimil.ops.animal_sounds import analyze_clip

        r = analyze_clip("")
        self.assertFalse(r["ok"])


class TestModelWatch53(unittest.TestCase):
    def test_report_flags_missing_upstream(self):
        from zimil.brain.model_watch import build_report

        def fake(url, timeout=20):
            return b'{"data":[{"id":"openai/gpt-5"}]}'

        r = build_report(fetcher=fake)
        self.assertTrue(r["ok"])
        self.assertGreater(len(r["missing_upstream"]), 0)
        self.assertIn("تقرير مراقبة الموديلات", r["report_ar"])


class TestDesignDaily53(unittest.TestCase):
    def test_daily_review_cached(self):
        from zimil.ops.design_daily import daily_design_review

        first = daily_design_review(force=True)
        self.assertTrue(first["ok"])
        self.assertEqual(first["score"], 100)
        second = daily_design_review()
        self.assertTrue(second.get("cached"))


class TestHqState53(unittest.TestCase):
    def test_enriched_users_password_masked(self):
        from zimil.ops.auth import AuthStore
        from zimil.ops.hq_state import enriched_users

        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "mem.sqlite3"
            store = AuthStore(db_path=db)
            store.create_user("sara", "secret-pass-123", "سارة", email="sara@example.com")
            users = enriched_users(db)
            self.assertEqual(len(users), 1)
            u = users[0]
            self.assertEqual(u["password_ar"], "••••••••")
            self.assertNotIn("secret-pass-123", json.dumps(u, ensure_ascii=False))
            self.assertEqual(u["email"], "sara@example.com")

    def test_hq_state_shape(self):
        from unittest.mock import patch

        from zimil.ops.hq_state import build_hq_state

        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "mem.sqlite3"
            with patch("zimil.ops.hq_state._ensure_daily", return_value={}):
                st = build_hq_state(db)
            self.assertTrue(st["ok"])
            self.assertIn("pulse", st)
            self.assertIn("users", st)
            self.assertIn("changelog", st)
            self.assertEqual(st["pulse"]["staff"], 25)


    def test_owner_user_detail_is_scoped_and_audited(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from zimil.memory.chat_store import ChatStore
        from zimil.memory.router_memory import MemoryStore
        from zimil.ops.auth import AuthStore
        from zimil.ops.hq_state import user_detail
        from zimil.ops.phone_actions import add_note, add_task

        class Reports:
            def __init__(self, target_id, other_id):
                self.target_id = target_id
                self.other_id = other_id

            def list_reports(self, limit=100):
                return [
                    {"id": 1, "user_id": self.target_id, "note": "target report", "media": []},
                    {"id": 2, "user_id": self.other_id, "note": "private other report", "media": []},
                ]

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            db = root / "users.sqlite3"
            auth = AuthStore(db_path=db)
            target = auth.create_user("target1", "target-pass-123", "Target", email="target@example.com")
            other = auth.create_user("other1", "other-pass-123", "Other", email="other@example.com")
            chats = ChatStore(path=root / "chats.json")
            chats.create_chat("Target chat", user_id=target["id"], user_role="user")
            chats.append_message("user", "target private message", user_id=target["id"], user_role="user")
            chats.create_chat("Other chat", user_id=other["id"], user_role="user")
            chats.append_message("user", "other private message", user_id=other["id"], user_role="user")
            memory = MemoryStore(db_path=db, md_log_path=root / "lessons.md")
            memory.upsert_profile_fact(target["id"], "style", "tone", "هادئ", source="test")
            add_note(db, target["id"], "target note")
            add_task(db, target["id"], "target task")
            app_state = SimpleNamespace(memory=memory, chats=chats, reports=Reports(target["id"], other["id"]), voice=None)

            with patch("zimil.ops.device_link.list_devices", return_value=[]), patch(
                "zimil.ops.device_link.list_commands", return_value=[]
            ):
                detail = user_detail(db, app_state, target["id"], "owner-id")

            self.assertTrue(detail["ok"])
            self.assertEqual(detail["user"]["id"], target["id"])
            self.assertEqual(len(detail["conversations"]), 1)
            self.assertIn("target private message", json.dumps(detail["conversations"], ensure_ascii=False))
            self.assertNotIn("other private message", json.dumps(detail, ensure_ascii=False))
            self.assertEqual([r["id"] for r in detail["reports"]], [1])
            self.assertEqual(detail["notes"][0]["content"], "target note")
            self.assertEqual(detail["tasks"][0]["title"], "target task")
            self.assertEqual(detail["access_audit"][0]["actor_user_id"], "owner-id")
            self.assertEqual(detail["data_errors"], [])
            self.assertFalse(detail["terms_acceptance"]["accepted"])

    def test_hq_user_session_action_requires_explicit_confirmation(self):
        from types import SimpleNamespace
        from zimil.web.v260_routes import handle_v260_post

        class Handler:
            def __init__(self):
                self.payload = None
                self.status = None

            def _send_json(self, payload, status=200):
                self.payload = payload
                self.status = status

        with tempfile.TemporaryDirectory() as td:
            handler = Handler()
            app_state = SimpleNamespace(memory=SimpleNamespace(db_path=Path(td) / "db.sqlite3"))
            handled = handle_v260_post(
                handler, app_state, "/api/hq/user/action",
                {"user_id": "user-id", "action": "revoke_sessions"},
                "owner-id", True,
            )
            self.assertTrue(handled)
            self.assertEqual(handler.status, 400)
            self.assertFalse(handler.payload["ok"])

    def test_http_user_deletion_is_blocked_until_full_data_purge(self):
        root = Path(__file__).resolve().parents[1]
        web = (root / "web_app.py").read_text(encoding="utf-8")
        start = web.find('            if path == "/api/auth/users":', web.find("def do_DELETE"))
        end = web.find('            if path == "/api/decisions":', start)
        self.assertGreaterEqual(start, 0)
        self.assertGreater(end, start)
        route = web[start:end]
        self.assertIn("409", route)
        self.assertIn("لم يتم حذف أي بيانات", route)
        self.assertNotIn("app_state.auth.delete_user", route)

    def test_hq_user_detail_ui_exposes_scoped_detail_and_session_control(self):
        root = Path(__file__).resolve().parents[1]
        hq = (root / "ui" / "hq.html").read_text(encoding="utf-8")
        self.assertIn("/api/hq/user?id=", hq)
        self.assertIn('id="userRevokeSessionsBtn"', hq)
        self.assertIn("data-permission-scope", hq)
        self.assertIn("/api/hq/user/action", hq)

    def test_hq_owner_can_change_one_user_permission_and_audit_it(self):
        from types import SimpleNamespace
        from zimil.ops.auth import AuthStore
        from zimil.web.v260_routes import handle_v260_post

        class Handler:
            def __init__(self):
                self.payload = None
                self.status = None

            def _send_json(self, payload, status=200):
                self.payload = payload
                self.status = status

        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "db.sqlite3"
            user = AuthStore(db_path=db).create_user(
                "permission-user", "member-pass-123", "Member", email="permission@example.com"
            )
            handler = Handler()
            app_state = SimpleNamespace(memory=SimpleNamespace(db_path=db))
            handled = handle_v260_post(
                handler, app_state, "/api/hq/user/action",
                {"user_id": user["id"], "action": "set_permission",
                 "scope": "microphone", "status": "denied", "confirm": True},
                "owner-id", True,
            )
            self.assertTrue(handled)
            self.assertEqual(handler.status, 200)
            self.assertTrue(handler.payload["ok"])
            from zimil.ops.phone_actions import get_permission_status
            self.assertEqual(get_permission_status(db, user["id"], "microphone"), "denied")

    def test_hq_user_detail_api_rejects_non_owner(self):
        from types import SimpleNamespace
        from zimil.web.v260_routes import handle_v260_get

        class Handler:
            def __init__(self):
                self.payload = None
                self.status = None

            def _send_json(self, payload, status=200):
                self.payload = payload
                self.status = status

        with tempfile.TemporaryDirectory() as td:
            handler = Handler()
            app_state = SimpleNamespace(memory=SimpleNamespace(db_path=Path(td) / "db.sqlite3"))
            handled = handle_v260_get(
                handler, app_state, "/api/hq/user", {"id": ["user-id"]},
                "regular-user", False,
            )
            self.assertTrue(handled)
            self.assertEqual(handler.status, 403)
            self.assertFalse(handler.payload["ok"])

class TestBatch53Intents53(unittest.TestCase):
    def _call(self, text, **kw):
        from zimil.web.unified_commands import handle_unified_command

        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "mem.sqlite3"
            args = dict(db_path=db, channel="web", user_id="owner", is_owner=True)
            args.update(kw)
            return handle_unified_command(text, **args)

    def test_hq_hidden_from_regular_users(self):
        r = self._call("افتح المقرّ", user_id="someone", is_owner=False)
        self.assertIsNotNone(r)
        self.assertEqual(r["command"], "hq_open")
        self.assertIn("مخفي", r["reply"])

    def test_hq_owner_gets_link(self):
        r = self._call("افتح المقرّ")
        self.assertIsNotNone(r)
        self.assertIn("/hq", r["reply"])

    def test_animal_profile_answer(self):
        r = self._call("معنى صوت القطة الخرخرة")
        self.assertIsNotNone(r)
        self.assertIn("قطة", r["reply"])

    def test_model_watch_owner_only(self):
        r = self._call("مراقبة الموديلات", user_id="someone", is_owner=False)
        self.assertIsNotNone(r)
        self.assertIn("للمالك فقط", r["reply"])


class TestGiantSplit53(unittest.TestCase):
    def test_registry_unchanged_after_split(self):
        from tools.builtin import register_builtin_tools
        from tools.registry import ToolRegistry

        reg = ToolRegistry()
        register_builtin_tools(reg)
        self.assertEqual(len(reg._tools), 62)


if __name__ == "__main__":
    unittest.main()
