"""Record 33 tests: الأرشيفنجي (BookBrain expansion + daily cycle),
الصيّاد v2 (discovery + unique drafts + approval-gated send),
multi-account key pools, owner-vs-all ask-first gate, daily private-repo
reminder, per-account voiceprint, code-only offline fallback."""
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock


# agent identity: الأرشيفنجي
class TestArchivistAgent33(unittest.TestCase):
    def test_agent_registered(self) -> None:
        from zimil.brain.agents import AGENT_ROSTER, get_agent

        a = get_agent("archivist")
        self.assertIsNotNone(a)
        self.assertIn("أرشيفنجي", a["name"])
        ids = [x["id"] for x in AGENT_ROSTER]
        self.assertEqual(len(ids), len(set(ids)))  # unique

    def test_fields_and_fetchers(self) -> None:
        import zimil.knowledge.book_brain as bb
        from zimil.knowledge.book_brain import DEFAULT_FETCHERS, FIELDS

        fids = {f["id"] for f in FIELDS}
        for expected in ("ancient_manuscripts", "languages_linguistics", "maps_atlases"):
            self.assertIn(expected, fids)
        self.assertTrue(callable(bb.fetch_wikisource))
        names = {fn.__name__ for fn in DEFAULT_FETCHERS}
        self.assertIn("fetch_archive_org", names)
        self.assertIn("fetch_wiktionary", names)
        self.assertEqual(len(DEFAULT_FETCHERS), 8)

    def test_coverage_offline(self) -> None:
        from zimil.knowledge.book_brain import field_coverage

        with tempfile.TemporaryDirectory() as td:
            cov = field_coverage(Path(td) / "bb.sqlite3")
            self.assertIn("fields_total", cov)


# Hunter v2 — real API: draft_for_candidate(cand, offer), offer keys
# value_prop/sender_name/proof/cta/lang; send_approved(channel=, to=, draft=,
# approved=, role=) keyword-only.
class TestHunterV2(unittest.TestCase):
    def _cand(self, name: str = "مخبز النور", website: str = "https://bakery.example") -> dict:
        return {
            "name": name,
            "category": "مخابز وحلويات",
            "signals": ["عندهم صفحة نشاط قديمة وبضاعة موسمية بلا تطبيق"],
            "phone": "+201001234567",
            "emails": ["info@bakery.example"],
            "website": website,
        }

    def _offer(self, sender: str = "فهد") -> dict:
        return {
            "value_prop": "برنامج محاسبة للمخابز يحسب تكلفة الرغيف ويتابع الفرن أول بأول",
            "sender_name": sender,
            "proof": "اشتغلنا مع مخبز في القاهرة ووفّرنا وقت المحاسب للنص.",
            "cta": "لو مناسب، مكالمة عشر دقايق الأسبوع ده؟",
        }

    def test_unique_drafts_per_candidate(self) -> None:
        from zimil.ops.hunter import draft_for_candidate

        a = draft_for_candidate(self._cand(), self._offer("فهد"))
        b = draft_for_candidate(
            self._cand("حلويات الشام", "https://sham.example"), self._offer("فهد")
        )
        c = draft_for_candidate(self._cand(), self._offer("أحمد"))
        self.assertTrue(a["ok"])
        self.assertIn("مخبز النور", a["draft"])
        self.assertNotEqual(a["draft"], b["draft"])  # per-prospect tailoring
        self.assertNotEqual(a["draft"], c["draft"])  # sender signature differs
        self.assertEqual(a["channel"], "whatsapp")

    def test_send_refused_without_approval(self) -> None:
        from zimil.ops.hunter import draft_for_candidate, send_approved

        draft = draft_for_candidate(self._cand(), self._offer())["draft"]
        for approved in (False, None):
            res = send_approved(
                channel="email", to="info@bakery.example", draft=draft,
                approved=bool(approved), role="owner",
            )
            self.assertFalse(res.get("sent"))

    def test_send_refused_for_non_owner(self) -> None:
        from zimil.ops.hunter import draft_for_candidate, send_approved

        draft = draft_for_candidate(self._cand(), self._offer())["draft"]
        res = send_approved(
            channel="email", to="info@bakery.example", draft=draft,
            approved=True, role="user",
        )
        self.assertFalse(res.get("sent"))

    def test_whatsapp_link_normalized(self) -> None:
        from zimil.ops.hunter import draft_for_candidate, send_approved

        draft = draft_for_candidate(self._cand(), self._offer())["draft"]
        res = send_approved(
            channel="whatsapp", to="+20 (100) 123-4567", draft=draft,
            approved=True, role="owner",
        )
        self.assertTrue(str(res.get("link") or "").startswith("https://wa.me/201001234567"))


# multi-account key pools
class TestKeyPools33(unittest.TestCase):
    def test_env_keys_multi(self) -> None:
        from zimil.providers.router_providers import _env_keys

        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "a, b", "GEMINI_API_KEY_2": "c", "GEMINI_API_KEY_3": "b"}, clear=False):
            self.assertEqual(_env_keys("GEMINI_API_KEY"), ["a", "b", "c"])

    def test_pool_failover_quota(self) -> None:
        from zimil.providers.router_providers import _pool_call

        seen = []

        def fake(k: str) -> str:
            seen.append(k)
            if k == "k1":
                raise RuntimeError("HTTP 429 RESOURCE_EXHAUSTED")
            return "ok"

        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "k1,k2"}, clear=False):
            self.assertEqual(_pool_call("gemini", "GEMINI_API_KEY", fake), "ok")
        self.assertEqual(seen, ["k1", "k2"])


# owner-vs-all ask-first gate
class TestAskFirstGate33(unittest.TestCase):
    def test_pending_mirrors_candidate(self) -> None:
        from zimil.memory.knowledge_autopilot import verify_and_store_finding
        from zimil.memory.router_memory import MemoryStore

        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "m.sqlite3"
            mem = MemoryStore(db)
            res = verify_and_store_finding(
                db, topic="موضوع تجريبي للقرار", claim="معلومة تجريبية قصيرة بلا مصدر قوي",
                source_url="https://random-blog.example.com/x",
            )
            self.assertTrue(res["needs_audience_decision"])
            cands = [
                r for r in (mem.list_lessons(limit=50, status="candidate") or [])
                if "needs-audience" in str(r.get("tags") or "")
            ]
            self.assertGreaterEqual(len(cands), 1)

    def test_rule_seeded(self) -> None:
        from zimil.web.rules_guard import RulesStore

        with tempfile.TemporaryDirectory() as td:
            rules = RulesStore(db_path=str(Path(td) / "m.sqlite3"))
            self.assertEqual(rules.ensure_defaults(), 57)  # 56: +hardest/vault/voice-speed seeds  # 55: +hygiene/intent seeds  # 54: +3 strict seeds  # 52: +ask-first/sandbox/humanlike seed  # 50: +orthography seed  # 49: +learning seed  # 39: +privacy/audience/7x seed  # 38: +5 strict seeds (five-rounds/digits/free-chat/branch-drive/app-link)
            titles = [r.get("title") or "" for r in rules.list_rules()]
            self.assertTrue(any("اسأل المالك أولاً" in t for t in titles))


# daily private-repo reminder — real API: _seed_private_repo_reminder(db_path)
class TestPrivateRepoDaily33(unittest.TestCase):
    def _today_items(self, db: Path) -> list[dict]:
        from datetime import date

        from zimil.memory.sync_reminders import sync_reminders_since

        payload = sync_reminders_since(db, "owner", 0, include_deleted=True) or {}
        items = payload.get("items") or payload.get("reminders") or []
        today = date.today().isoformat()
        return [i for i in items if "مستودع المشروع خاصاً" in str(i.get("title") or "") and str(i.get("due_date") or "")[:10] == today]

    def test_seed_idempotent_daily(self) -> None:
        import web_app

        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "m.sqlite3"
            env = {"GITHUB_USERNAME": "fahd", "DOOZ_DEFAULT_GITHUB_REPO": "Dooz-mind-smart"}
            with mock.patch.object(web_app, "_repo_is_private", lambda: False), \
                    mock.patch.dict(os.environ, env, clear=False):
                web_app._seed_private_repo_reminder(db)
                web_app._seed_private_repo_reminder(db)  # same day: no duplicate
            items = self._today_items(db)
            self.assertEqual(len(items), 1)
            self.assertIn("github.com/fahd/Dooz-mind-smart/settings", str(items[0].get("notes") or ""))

    def test_seed_stops_when_private(self) -> None:
        import web_app

        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "m.sqlite3"
            with mock.patch.object(web_app, "_repo_is_private", lambda: True):
                web_app._seed_private_repo_reminder(db)
            self.assertEqual(len(self._today_items(db)), 0)


# per-account voiceprint — real API: _enrolled_voice_user_ids(app_state, owner_id)
class TestVoiceprintAnyAccount33(unittest.TestCase):
    def test_enrolled_ids_from_users(self) -> None:
        import web_app

        class _Voice:
            def list_samples(self, user_id: str) -> list:
                return [{}] if user_id == "fahd" else []

        class _Auth:
            def list_users(self) -> list[dict]:
                return [{"id": "fahd"}, {"id": "mona"}]

        class _App:
            voice = _Voice()
            auth = _Auth()

        ids = web_app._enrolled_voice_user_ids(_App(), "fahd")  # type: ignore[arg-type]
        self.assertIn("fahd", ids)
        self.assertNotIn("mona", ids)


# offline fallback — lookup reads verified_knowledge (status='active')
class TestOfflineFallback33(unittest.TestCase):
    def test_local_answer_when_vault_has_hit(self) -> None:
        from zimil.memory.knowledge_autopilot import lookup_local_knowledge

        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "m.sqlite3"
            lookup_local_knowledge(db, "تمهيد")  # ensures tables exist
            conn = sqlite3.connect(str(db))
            conn.execute(
                "INSERT INTO verified_knowledge(topic, claim, source_url, source_domain, "
                "trust_score, agent_id, status, rounds_passed, recorded_date) "
                "VALUES(?,?,?,?,?,?,?,?,?)",
                ("قانون الجاذبية العام", "F = G*m1*m2/r^2 — قوة الجاذبية بين كتلتين.",
                 "https://example.com/g", "example.com", 0.99, "archivist", "active", 5, "2026-12-24"),
            )
            conn.commit(); conn.close()
            res = lookup_local_knowledge(db, "قانون الجاذبية العام؟")
            self.assertTrue(res.get("hits"))


if __name__ == "__main__":
    unittest.main()
