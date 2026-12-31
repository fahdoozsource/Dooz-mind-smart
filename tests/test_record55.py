"""Record 55 (owner batch): daily hygiene + secret scan, chunked 1GB
attachments, MarkItDown hook, agent renames (البشري/كائنتجي), the two
new strict seeds, self-proposals, study overrides, YouTube tab
package/analysis, blind exams (3-day) + creature curve, site
readiness, voice blends (new voices, no imitation), catalog audit.
"""
from __future__ import annotations

import base64
import tempfile
import unittest
from pathlib import Path


class TestHygiene55(unittest.TestCase):
    def test_note_files_flagged_and_deleted_code_kept(self):
        from zimil.ops.project_hygiene import clean_project

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "تقرير-النهارده.md").write_text("x", encoding="utf-8")
            (root / "main.py").write_text("print(1)", encoding="utf-8")
            (root / "README.md").write_text("desc", encoding="utf-8")
            r = clean_project(root)
            self.assertTrue(r["deleted"])
            self.assertFalse((root / "تقرير-النهارده.md").exists())
            self.assertTrue((root / "main.py").exists())
            self.assertTrue((root / "README.md").exists())


class TestSecretScan55(unittest.TestCase):
    def test_keys_masked_never_echoed(self):
        from zimil.ops.secret_scan import scan_text

        fake = "sk-" + "A" * 32
        hits = scan_text(f"key={fake}")
        self.assertTrue(hits)
        self.assertNotIn(fake, hits[0]["preview_ar"])
        self.assertIn("••••", hits[0]["preview_ar"])


class TestChunkedAttach55(unittest.TestCase):
    def test_begin_chunk_finish_roundtrip(self):
        from zimil.ops import screen_share as ss

        payload = b"hello-1gb-world" * 100
        b = ss.begin_upload("big video.mp4", len(payload))
        self.assertTrue(b["ok"], b)
        uid = b["upload_id"]
        half = len(payload) // 2
        c1 = ss.append_chunk(uid, 0, base64.b64encode(payload[:half]).decode())
        self.assertTrue(c1["ok"], c1)
        # wrong offset refused
        bad = ss.append_chunk(uid, 0, base64.b64encode(b"x").decode())
        self.assertFalse(bad["ok"])
        c2 = ss.append_chunk(uid, half, base64.b64encode(payload[half:]).decode())
        self.assertTrue(c2["ok"], c2)
        fin = ss.finish_upload(uid)
        self.assertTrue(fin["ok"], fin)
        saved = ss._ATTACH_DIR / fin["file"]
        self.assertEqual(saved.read_bytes(), payload)

    def test_oversize_begin_refused(self):
        from zimil.ops import screen_share as ss

        r = ss.begin_upload("huge.bin", 2 * 1024 * 1024 * 1024)
        self.assertFalse(r["ok"])


class TestRenamesAndSeeds55(unittest.TestCase):
    def test_agent_names_owner_picked(self):
        from zimil.brain.agents import AGENT_ROSTER, PARTNER_ROSTER

        names = {a["name"] for a in AGENT_ROSTER}
        self.assertIn("البشري", names)
        self.assertIn("كائنتجي", names)
        pnames = {a["name"] for a in PARTNER_ROSTER}
        self.assertIn("مساعد البشري", pnames)
        self.assertIn("مساعد كائنتجي", pnames)

    def test_two_new_seeds_present(self):
        from zimil.web.rules_guard import RulesStore

        with tempfile.TemporaryDirectory() as td:
            store = RulesStore(Path(td) / "m.sqlite3")
            store.ensure_defaults()
            titles = {r["title"] for r in store.list_rules()}
            self.assertTrue(any("نظافة يومية" in t for t in titles))
            self.assertTrue(any("افهم القصد" in t for t in titles))


class TestMarkItDown55(unittest.TestCase):
    def test_fallback_when_missing(self):
        from zimil.ops.doc_convert import convert_bytes

        r = convert_bytes("a.txt", b"hello", max_chars=100)
        # either real markitdown ran, or None (fall back) — never a fake ok
        if r is not None:
            self.assertEqual(r["engine"], "markitdown")


class TestSelfProposals55(unittest.TestCase):
    def test_reject_is_remembered_and_never_renags(self):
        from zimil.ops import self_proposals as sp

        with tempfile.TemporaryDirectory() as td:
            orig = sp._STATE_FILE
            sp._STATE_FILE = Path(td) / "sp.json"
            try:
                st = sp.refresh()
                keys = {p["key"] for p in st["proposals"]}
                self.assertIn("markitdown", keys)
                sp.act("markitdown", "reject")
                st2 = sp.refresh()
                cur = next(p for p in st2["proposals"] if p["key"] == "markitdown")
                self.assertEqual(cur["status"], "rejected")
            finally:
                sp._STATE_FILE = orig


class TestStudyOverrides55(unittest.TestCase):
    def test_add_and_remove_topic(self):
        import datetime as dt

        from zimil.brain.study_cycle import set_override, today_plan

        day = dt.date(2030, 1, 7)
        set_override(day.isoformat(), add_topics=["موضوع خاص جدا"])
        plan = today_plan(day)
        topics = [t["topic_ar"] for t in plan["tracks"]]
        self.assertIn("موضوع خاص جدا", topics)
        first = topics[0]
        set_override(day.isoformat(), remove_topics=[first])
        plan2 = today_plan(day)
        self.assertNotIn(first, [t["topic_ar"] for t in plan2["tracks"]])


class TestYouTube55(unittest.TestCase):
    def test_full_package_complete(self):
        from zimil.ops.youtube_studio import analyze_channel, full_package

        r = full_package("غلطة بتعملها كل يوم في المطبخ وبتكلفك فلوس")
        self.assertTrue(r["ok"], r)
        self.assertTrue(r["video_prompt_ar"])
        self.assertTrue(r["description_ar"])
        self.assertTrue(r["titles"])
        self.assertTrue(r["hashtags"])
        self.assertTrue(r["poster_prompt_ar"])
        self.assertEqual(len(r["shorts"]), 3)
        a = analyze_channel("https://youtube.com/@mycooking", audience_ar="ربات بيوت بيحبوا توفير")
        self.assertTrue(a["ok"])
        self.assertTrue(a["proposals"])


class TestBlindExams55(unittest.TestCase):
    def test_all_agents_examined_and_due_cached(self):
        from zimil.brain import blind_exams as be

        with tempfile.TemporaryDirectory() as td:
            orig = be._STATE_FILE
            be._STATE_FILE = Path(td) / "exams.json"
            try:
                r = be.run_exams(Path(td) / "m.sqlite3", force=True)
                self.assertGreaterEqual(len(r["results"]), 40)
                names = {x["name_ar"] for x in r["results"]}
                self.assertIn("البشري", names)
                self.assertIn("كائنتجي", names)
                curve = be.creature_weekly_curve()
                self.assertIn("points", curve)
            finally:
                be._STATE_FILE = orig


class TestSiteReadiness55(unittest.TestCase):
    def test_missing_items_listed(self):
        from zimil.ops.site_readiness import check_html

        r = check_html("<html><body><h1>hi</h1></body></html>")
        self.assertFalse(r["ok"] is False)
        self.assertIn("privacy", r["missing"])
        self.assertLess(r["percent"], 60)

    def test_good_page_scores_higher(self):
        from zimil.ops.site_readiness import check_html

        html = ("<html><head><meta name='theme-color' content='#fff'></head><body>"
                "سياسة الخصوصية privacy terms الشروط refund الاسترداد cookie كوكيز "
                "أوافق على الشروط contact me@example.com unsubscribe إلغاء الاشتراك "
                "حذف البيانات delete my data <button>go</button>"
                "<img src='x.png' alt='صورة'></body></html>")
        r = check_html(html)
        self.assertGreaterEqual(r["percent"], 70)


class TestVoiceBlend55(unittest.TestCase):
    def test_create_and_link(self):
        from zimil.ops import voice_blend as vb

        with tempfile.TemporaryDirectory() as td:
            orig = vb._STATE_FILE
            vb._STATE_FILE = Path(td) / "vb.json"
            try:
                r = vb.create_blend("الراوي الحكيم", "ذكر", ["orus", "charon"],
                                    persona_ar="حكيم هادي")
                self.assertTrue(r["ok"], r)
                lst = vb.list_blends()
                self.assertIn("الراوي الحكيم", lst["blends"])
                bases = vb.suggest_bases("أنثى", "مرح")
                self.assertTrue(bases)
            finally:
                vb._STATE_FILE = orig


class TestCatalogAudit55(unittest.TestCase):
    def test_tools_audited_with_verdicts(self):
        from zimil.ops.catalog_audit import audit_tools

        r = audit_tools()
        self.assertGreaterEqual(r["total"], 60)
        for row in r["rows"]:
            self.assertIn(row["verdict_ar"], (
                "مرشح بقوة", "متوسط — شغال وله قيمة", "ضعيف — راجعه", "مالوش لازمة ظاهرة — قرارك"))


if __name__ == "__main__":
    unittest.main()
