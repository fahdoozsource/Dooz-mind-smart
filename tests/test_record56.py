"""Record 56 (owner): CI fix context + extract-before-delete vault,
weekly cleanup, hardest-first study order + 3 strict seeds (57),
remaining YouTube skills (script/thumbnail/cuts/virality/pin),
before/after snapshots, night digest 23:30 + focus mode, fast-voice
primer, legacy-docs deletion (copies on owner Drive).
"""
from __future__ import annotations

import datetime as dt
import struct
import tempfile
import time
import unittest
from pathlib import Path


def _mini_png(path: Path) -> None:
    # 1x1-ish PNG header enough for png_size parsing paths
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR"
                     + struct.pack(">II", 800, 600) + b"\x08\x02\x00\x00\x00" + b"\x00\x00\x00\x00")


class TestVault56(unittest.TestCase):
    def test_extract_remember_then_delete_keeps_memory(self):
        from zimil.ops import attachment_vault as av

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            av._ATTACH_DIR = root / "att"
            av._UPLOADS_DIR = av._ATTACH_DIR / ".uploads"
            av._MEMORY_FILE = root / "mem.json"
            av._ATTACH_DIR.mkdir(parents=True)
            f = av._ATTACH_DIR / "big-video.mp4"
            f.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"x" * 5000)
            r = av.purge_after_task(f.name, note_ar="فيديو المستخدم للتحليل")
            self.assertTrue(r["ok"], r)
            self.assertFalse(f.exists())
            st = av.status()
            self.assertGreaterEqual(st["remembered"], 1)

    def test_weekly_cleanup_removes_stale_parts(self):
        from zimil.ops import attachment_vault as av

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            av._ATTACH_DIR = root / "att"
            av._UPLOADS_DIR = av._ATTACH_DIR / ".uploads"
            av._MEMORY_FILE = root / "mem.json"
            av._UPLOADS_DIR.mkdir(parents=True)
            part = av._UPLOADS_DIR / "dead.part"
            part.write_bytes(b"x" * 100)
            old = time.time() - 2 * 24 * 3600
            import os

            os.utime(part, (old, old))
            r = av.weekly_cleanup(force=True)
            self.assertTrue(r["ran"])
            self.assertFalse(part.exists())


class TestStudyHardest55_56(unittest.TestCase):
    def test_hardest_track_leads_the_day(self):
        from zimil.brain.study_cycle import today_plan

        plan = today_plan(dt.date(2030, 3, 3))
        first = plan["tracks"][0]
        self.assertIn(first["track"], ("reveng", "security", "code"))

    def test_three_new_seeds(self):
        from zimil.web.rules_guard import RulesStore

        with tempfile.TemporaryDirectory() as td:
            store = RulesStore(Path(td) / "m.sqlite3")
            store.ensure_defaults()
            titles = {r["title"] for r in store.list_rules()}
            self.assertTrue(any("الأصعب أهم" in t for t in titles))
            self.assertTrue(any("استخراج قبل المسح" in t for t in titles))
            self.assertTrue(any("سرعة الرد الصوتي" in t for t in titles))
            self.assertEqual(len(titles), 57)


class TestYouTubeSkills56(unittest.TestCase):
    def test_catalog_is_11(self):
        from zimil.ops.youtube_studio import skills_catalog

        cat = skills_catalog()
        self.assertEqual(len(cat), 11)
        names = " ".join(c["name_ar"] for c in cat)
        for w in ("السكربت", "الثامبنيل", "القص", "فيرال"):
            self.assertIn(w, names)

    def test_script_thumbnail_cuts_virality(self):
        from zimil.ops import youtube_studio as yt

        s = yt.script_writer("غلطة في الطبخ بتكلف فلوس")
        self.assertTrue(s["ok"] and s["hooks"])
        t = yt.thumbnail_ideas("غلطة في الطبخ بتكلف فلوس")
        self.assertTrue(t["ok"] and len(t["concepts"]) == 3)
        text = ("ليه الناس بتغلط في الموضوع ده؟ عشان سبب واضح ومهم جدا جدا. "
                "وده كلام عادي بيشرح الخطوات بالتفصيل. جرب الطريقة دي وهتفرق معاك فعلا كتير.")
        c = yt.cut_list_plan(text)
        self.assertTrue(c["ok"] and c["cuts"])
        v = yt.virality_plan("طبخ بيتي موفر")
        self.assertTrue(v["ok"] and v["angles"])
        r = yt.reply_draft("إزاي أعملها في البيت؟")
        self.assertTrue(r.get("pin_ar"))


class TestSnapshots56(unittest.TestCase):
    def test_capture_compare_pair_with_fake_runner(self):
        from zimil.ops import ui_snapshots as us

        def fake_runner(browser, url, path, w, h):
            _mini_png(Path(path))
            return True

        with tempfile.TemporaryDirectory() as td:
            orig = us._ROOT
            us._ROOT = Path(td) / "snaps"
            try:
                r1 = us.capture("https://example.com", "mysite", runner_fn=fake_runner, score=70)
                self.assertTrue(r1["ok"], r1)
                r2 = us.capture("https://example.com", "mysite", runner_fn=fake_runner, score=85)
                self.assertTrue(r2["ok"], r2)
                comp = us.compare("mysite")
                self.assertEqual(comp["pairs"], 2)
                self.assertIn("+15", comp["report_ar"])
            finally:
                us._ROOT = orig

    def test_no_browser_is_honest(self):
        from zimil.ops import ui_snapshots as us
        from zimil.ops.design_shots import find_browser

        if find_browser():
            self.skipTest("chromium present here")
        r = us.capture("https://example.com", "nope-test")
        self.assertFalse(r["ok"])
        self.assertFalse(r.get("available", True))


class TestDigestFocus56(unittest.TestCase):
    def test_digest_due_at_2330_and_focus_window(self):
        from zimil.ops import night_digest as nd

        with tempfile.TemporaryDirectory() as td:
            orig = nd._STATE_FILE
            nd._STATE_FILE = Path(td) / "nd.json"
            try:
                with tempfile.TemporaryDirectory() as td2:
                    db = Path(td2) / "m.db"
                    early = nd.run_if_due(db, now=dt.datetime(2030, 1, 1, 12, 0))
                    self.assertFalse(early["ran"])
                    late = nd.run_if_due(db, now=dt.datetime(2030, 1, 1, 23, 45))
                    self.assertTrue(late["ran"])
                    self.assertIn("تقرير الليل", late["report_ar"])
                f = nd.focus_status(now=dt.datetime(2030, 1, 1, 3, 0))
                self.assertTrue(f["active"])
                f2 = nd.focus_status(now=dt.datetime(2030, 1, 1, 12, 0))
                self.assertFalse(f2["active"])
            finally:
                nd._STATE_FILE = orig


class TestVoiceFast56(unittest.TestCase):
    def test_primer_predicts_and_warms(self):
        from zimil.voice.voice_fast import prime

        r = prime("قولي الامتحانات الأعمى عملت ايه النهارده")
        self.assertTrue(r["ok"])
        self.assertIn("الامتحانات", r["predicted_ar"])
        r2 = prime("x")
        self.assertEqual(r2["predicted_ar"], "")


class TestLegacyDocsDeleted56(unittest.TestCase):
    def test_files_gone_from_repo(self):
        for p in ("DOOZ_WORKFLOW.md", "zimil/STRUCTURE.md",
                  "android/CROSS_APP_GUIDE.md", "android/OFFLINE_VOICE_ROADMAP.md"):
            self.assertFalse(Path(p).exists(), p)


if __name__ == "__main__":
    unittest.main()
