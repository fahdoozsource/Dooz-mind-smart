"""Record 32h: BookBrain, voice digest + voiceprint wake gate, offline STT,
hunter drafts, periodic private-repo reminder, /weekly un-shadowing."""

from __future__ import annotations

import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

_ISOLATED_ENV = {
    "GEMINI_API_KEY": "",
    "OPENAI_API_KEY": "",
    "GROQ_API_KEY": "",
    "OPENROUTER_API_KEY": "",
    "TELEGRAM_BOT_TOKEN": "",
    "TELEGRAM_OWNER_CHAT_ID": "",
    "DOOZ_ACCESS_TOKEN": "",
    "GITHUB_TOKEN": "",
}


def _fake_wiki(_q):
    return [
        {"title": "ويكي أ", "url": "https://ar.wikipedia.org/wiki/A", "trust": 3, "kind": "encyclopedia",
         "excerpt": "الجاذبية هي قوة جذب متبادلة بين الأجسام ذات الكتلة، وتتناسب طردياً مع حاصل ضرب الكتلتين وتتناسب عكسياً مع مربع المسافة بينهما حسب قانون نيوتن للجاذبية العام."},
        {"title": "ويكي ب", "url": "https://ar.wikipedia.org/wiki/B", "trust": 3, "kind": "encyclopedia",
         "excerpt": "قانون الجاذبية العام لنيوتن ينص على أن قوة الجاذبية بين جسمين تتناسب طردياً مع حاصل ضرب كتلتيهما وعكسياً مع مربع المسافة الفاصلة بينهما وتجذب الأجسام نحو بعضها البعض."},
        {"title": "ويكي ج", "url": "https://ar.wikipedia.org/wiki/C", "trust": 3, "kind": "encyclopedia",
         "excerpt": "الأرض كوكب صخري يدور حول الشمس مرة كل 365.25 يوماً تقريباً ويملك قمراً واحداً طبيعياً يؤثر في ظاهرة المد والجزر على محيطات الأرض."},
    ]


class TestBookBrain(unittest.TestCase):
    def test_fields_cover_all_sciences_and_religion(self) -> None:
        from zimil.knowledge.book_brain import FIELDS, FIELD_BY_ID, infer_field

        FIELD_IDS = set(FIELD_BY_ID)

        self.assertGreaterEqual(len(FIELDS), 20)
        for fid in ("physics", "chemistry", "religion", "history_civilizations",
                    "cybersecurity", "programming", "psychology", "astronomy_space",
                    "biology_medicine", "mathematics", "economics_business"):
            self.assertIn(fid, FIELD_IDS)
        self.assertEqual(infer_field("عايز بحث في الفيزياء عن الحركة")["id"], "physics")
        self.assertEqual(infer_field("أركان الإسلام في الدين")["id"], "religion")
        self.assertEqual(infer_field("التشفير والأمن السيبراني")["id"], "cybersecurity")

    def test_research_corroborates_and_queues_single_source(self) -> None:
        from zimil.knowledge.book_brain import research_books

        rep = research_books("قانون الجاذبية العام", "physics", fetchers=(_fake_wiki,))
        self.assertTrue(rep["ok"])
        self.assertEqual(len(rep["consensus"]), 1)  # two independent sources agree
        self.assertGreaterEqual(rep["consensus"][0]["support_count"], 2)
        self.assertEqual(len(rep["review_queue"]), 1)  # single-source stays unconfirmed
        self.assertEqual(rep["review_queue"][0]["support_count"], 1)

    def test_save_verified_vs_candidate_and_coverage(self) -> None:
        from zimil.knowledge.book_brain import field_coverage, research_books, save_research
        from zimil.memory.router_memory import MemoryStore

        with tempfile.TemporaryDirectory() as td:
            mem = MemoryStore(Path(td) / "m.sqlite3")
            rep = research_books("قانون الجاذبية العام", "physics", fetchers=(_fake_wiki,))
            out = save_research(rep, mem)
            self.assertGreaterEqual(out["saved_verified"], 1)
            self.assertGreaterEqual(out["saved_review"], 1)
            stats = mem.stats()
            self.assertGreaterEqual(stats.get("verified", 0), 1)
            cov = field_coverage(mem)
            self.assertGreaterEqual(cov["total_verified"], 1)
            self.assertIn("الفيزياء", cov["covered_counts"])
            self.assertNotIn("الفيزياء", cov["missing_fields"])
            self.assertIn("الدين (قرآن وحديث وفقه وسيرة)", cov["missing_fields"])  # not researched yet


class TestVoiceDigestAndWakeGate(unittest.TestCase):
    def test_digest_voice_text_cleans_and_caps(self) -> None:
        from zimil.web.digest_reports import digest_voice_text

        spoken = digest_voice_text("t", "# عنوان\nنص **مهم** هنا " * 40)
        self.assertTrue(spoken.startswith("تقرير زميل الدوري جاهز"))
        self.assertNotIn("#", spoken)
        self.assertNotIn("*", spoken)
        self.assertLessEqual(len(spoken), 700)

    def test_scheduler_fires_voice_fn(self) -> None:
        from zimil.web.digest_reports import DigestStore, ProjectDigestScheduler
        from zimil.memory.router_memory import MemoryStore
        from zimil.web.rules_guard import OwnerNotifyStore, ReportsStore, RulesStore

        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "m.sqlite3"
            sent_texts: list[str] = []
            sent_voice: list[str] = []
            sched = ProjectDigestScheduler(
                store=DigestStore(db),
                memory=MemoryStore(db),
                rules=RulesStore(db_path=str(db)),
                reports=ReportsStore(db, Path(td) / "reports"),
                notify=OwnerNotifyStore(db_path=db),
                proposals=mock.MagicMock(),
                generate_fn=lambda _msgs, _prompt, _ctx: {"reply": "نص التقرير التجريبي الكامل."},
                ctx_factory=lambda: None,
                telegram_fn=lambda t: sent_texts.append(t),
                voice_fn=lambda t: sent_voice.append(t),
            )
            row = sched.generate_now("manual-test")
            self.assertIsNotNone(row)
            self.assertEqual(len(sent_texts), 1)
            self.assertEqual(len(sent_voice), 1)
            self.assertIn("تقرير زميل", sent_voice[0])

    def test_wake_and_stt_endpoints(self) -> None:
        from web_app import create_server

        env_patch = mock.patch.dict("os.environ", _ISOLATED_ENV, clear=False)
        env_patch.start()
        self.addCleanup(env_patch.stop)
        with tempfile.TemporaryDirectory() as td:
            server, _state = create_server(host="127.0.0.1", port=0, data_dir=Path(td), load_env=False)
            port = server.server_address[1]
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                def post(path, payload):
                    req = urllib.request.Request(
                        f"http://127.0.0.1:{port}{path}",
                        data=json.dumps(payload).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    try:
                        with urllib.request.urlopen(req, timeout=5) as r:
                            return r.status, json.loads(r.read().decode("utf-8"))
                    except urllib.error.HTTPError as exc:
                        return exc.code, json.loads(exc.read().decode("utf-8"))

                status, data = post("/api/wake/verify-voice", {"audio_b64": ""})
                self.assertEqual(status, 200)
                self.assertTrue(data["ok"])
                self.assertIn(data["decision"], ("owner", "not_owner", "unavailable"))
                self.assertIn("voiceprint_enrolled", data)

                status, data = post("/api/stt/offline", {"audio_b64": "", "ext": ".webm"})
                self.assertEqual(status, 200)
                self.assertTrue(data["ok"])
                self.assertEqual(data["how"], "none")  # no model in sandbox: honest, no fake text
                self.assertIn("available", data["status"])
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=3)


class TestOfflineStt(unittest.TestCase):
    def test_status_shape_and_graceful_none(self) -> None:
        from zimil.voice.offline_stt import offline_status, offline_transcribe

        st = offline_status()
        for key in ("available", "vosk_package", "model_present", "model_dir", "ffmpeg", "hint"):
            self.assertIn(key, st)
        self.assertEqual(offline_transcribe(b"", ".ogg"), ("", "none"))


class TestHunterDrafts(unittest.TestCase):
    def test_compliant_draft_saved_never_sent(self) -> None:
        from zimil.ops.hunter import hunter_draft
        from zimil.memory.router_memory import MemoryStore

        with tempfile.TemporaryDirectory() as td:
            mem = MemoryStore(Path(td) / "m.sqlite3")
            res = hunter_draft(
                {"name": "أستاذ أحمد", "why_relevant": "مدرسته تبحث عن مدرسين رياضيات", "channel": "whatsapp"},
                {"sender_name": "فريق زميل", "value_prop": "بنجهز اختبارات تفاعلية للطلاب بأدواتنا"},
                mem,
            )
            self.assertTrue(res["ok"])
            self.assertFalse(res["sent"])
            self.assertTrue(res["saved_as_candidate"])
            self.assertIn("لا شكراً", res["draft"])  # opt-out always present

    def test_bulk_and_vague_refused(self) -> None:
        from zimil.ops.hunter import draft_outreach

        bulk = draft_outreach({"name": "x", "targets": [1, 2]}, {"sender_name": "y", "value_prop": "عرض واضح وكافي"})
        self.assertFalse(bulk["ok"])
        vague = draft_outreach({"name": "x"}, {"sender_name": "y", "value_prop": "عرض واضح وكافي"})
        self.assertFalse(vague["ok"])
        self.assertTrue(any("why_relevant" in p or "سبب حقيقي" in p for p in vague["problems"]))


class TestCommands32h(unittest.TestCase):
    def test_digest_weekly_books_routing(self) -> None:
        from zimil.web.digest_reports import DigestStore
        from zimil.web.unified_commands import handle_unified_command

        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "m.sqlite3"
            DigestStore(db).save_report(
                title="تقرير المشروع الدوري — اختبار", body="ملخص جسم التقرير",
                period_start=0, period_end=1, stats={},
            )
            own_digest = handle_unified_command("/digest", db_path=db, channel="telegram", user_id="1", is_owner=True)
            self.assertIn("ملخص جسم التقرير", own_digest["reply"])  # project digest, not shadowed
            weekly = handle_unified_command("/weekly", db_path=db, channel="telegram", user_id="1", is_owner=True)
            self.assertIn("ملخّص أسبوعك", weekly["reply"])  # pre-existing weekly digest reachable again
            books_owner = handle_unified_command("/books", db_path=db, channel="telegram", user_id="1", is_owner=True)
            self.assertIn("24 مجالاً", books_owner["reply"])
            books_stranger = handle_unified_command("/books", db_path=db, channel="telegram", user_id="2", is_owner=False)
            self.assertIn("للمالك فقط", books_stranger["reply"])

    def test_new_rule_seeds(self) -> None:
        from zimil.web.rules_guard import RulesStore

        with tempfile.TemporaryDirectory() as td:
            rules = RulesStore(db_path=str(Path(td) / "m.sqlite3"))
            self.assertEqual(rules.ensure_defaults(), 57)  # 56: +hardest/vault/voice-speed seeds  # 55: +hygiene/intent seeds  # 54: +3 strict seeds  # 52: +ask-first/sandbox/humanlike seed  # 50: +orthography seed  # 49: +learning seed  # 39: +privacy/audience/7x seed  # 38: +5 strict seeds (five-rounds/digits/free-chat/branch-drive/app-link)
            seeded = rules.list_rules()
            books = [r for r in seeded if "عقل الكتب" in (r.get("title") or "")]
            self.assertEqual(len(books), 1)
            self.assertEqual(books[0]["audience"], "all")
            repo = [r for r in seeded if "مستودع المشروع خاصاً" in (r.get("title") or "")]
            self.assertEqual(len(repo), 1)
            self.assertEqual(repo[0]["audience"], "owner")


class TestRegistryTools32h(unittest.TestCase):
    def test_new_tools_registered(self) -> None:
        from tools.registry import build_default_registry

        names = {t["name"] for t in build_default_registry().list_tools()}
        for tool in ("research_books", "knowledge_coverage", "offline_stt_status", "hunter_draft"):
            self.assertIn(tool, names)
        self.assertEqual(len(names), 62)  # 52: +humanlike_check/browser_check/project_review  # 51: +agent_move  # 50: +project_preview  # 39: +sandbox_profiles/credential/knowledge/router  # 36: +firecrawl_scrape


if __name__ == "__main__":
    unittest.main()
