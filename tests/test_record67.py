"""Record 67 — owner: "when an update drops it must appear inside the
app; I tap and it updates" + "all hub buttons do nothing" (silent UI
death). Root fixes: (1) /api/update-check (owner-only) comparing the
checkout sha vs the remote branch sha AND the process version vs the
on-disk version (stale process after a branch switch); (2) POST
/api/hq/update spawning the same detached `dooz update`; (3) a slim
top update strip in the UI with one-tap update + force-poll to done;
(4) hub opener/tabs registered FIRST in zimil-v2.js (fault isolation)
plus a once-visible global UI error trap in both main scripts."""
import os
import pathlib
import tempfile
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
os.environ.setdefault("DOOZ_DATA_DIR", tempfile.mkdtemp(prefix="dooz-r67-"))


def _read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


class TestUpdateCompareLogic(unittest.TestCase):
    def test_decision_table(self):
        from zimil.ops.update_check import compare_status

        self.assertTrue(compare_status("aaa", "bbb", "2.9.4", "2.9.4")["update_available"])
        self.assertFalse(compare_status("aaa", "aaa", "2.9.4", "2.9.4")["update_available"])
        self.assertFalse(compare_status("aaa", None, "2.9.4", "2.9.4")["update_available"])
        self.assertFalse(compare_status(None, "bbb", "2.9.4", "2.9.4")["update_available"])
        self.assertTrue(compare_status("aaa", "aaa", "2.9.3", "2.9.4")["restart_needed"])
        self.assertFalse(compare_status("aaa", "aaa", "2.9.4", "2.9.4")["restart_needed"])
        self.assertFalse(compare_status("aaa", "aaa", None, "2.9.4")["restart_needed"])
        self.assertFalse(compare_status("aaa", "aaa", "2.9.4", None)["restart_needed"])

    def test_disk_version_reads_config_file(self):
        from zimil.core import config
        from zimil.ops.update_check import disk_version

        self.assertEqual(disk_version(ROOT), config.APP_VERSION)
        self.assertIsNone(disk_version(ROOT / "no-such-dir"))

    def test_build_status_outside_repo_is_harmless(self):
        from zimil.ops.update_check import build_status

        with tempfile.TemporaryDirectory() as td:
            st = build_status(pathlib.Path(td), force=True)
        self.assertTrue(st["ok"])
        self.assertIsNone(st["branch"])
        self.assertFalse(st["update_available"])
        self.assertFalse(st["remote_reachable"])


class TestStartUpdate(unittest.TestCase):
    def test_spawns_detached_dooz_update_once(self):
        from zimil.ops import update_check as uc

        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            fake = mock.Mock()
            fake.pid = 4242
            with mock.patch.object(uc.subprocess, "Popen", return_value=fake) as popen:
                r1 = uc.start_update(base)
                self.assertTrue(r1["ok"], r1)
                self.assertEqual(r1["pid"], 4242)
                args, kwargs = popen.call_args
                self.assertEqual(args[0], ["bash", "scripts/dooz.sh", "update"])
                self.assertTrue(kwargs.get("start_new_session"))
                self.assertEqual(kwargs.get("cwd"), str(base))
                self.assertTrue(kwargs["stdout"].closed)
                self.assertTrue(kwargs["stderr"].closed)
                # second tap while the lock is fresh: refused, no respawn
                r2 = uc.start_update(base)
                self.assertFalse(r2["ok"])
                self.assertEqual(popen.call_count, 1)

    def test_spawn_failure_removes_stale_update_lock(self):
        from zimil.ops import update_check as uc

        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            with mock.patch.object(uc.subprocess, "Popen", side_effect=OSError("spawn failed")):
                result = uc.start_update(base)
            self.assertFalse(result["ok"])
            self.assertFalse(uc._lock_path(base).exists())


class TestWiring(unittest.TestCase):
    def test_endpoints_owner_only_in_web_app(self):
        web = _read("web_app.py")
        self.assertIn('path == "/api/update-check"', web)
        self.assertIn('path == "/api/hq/update"', web)
        for anchor in ('"/api/update-check"', '"/api/hq/update"'):
            seg = web[web.index(anchor): web.index(anchor) + 900]
            self.assertIn("is_owner", seg, anchor)

    def test_strip_in_index_and_css(self):
        html = _read("ui/index.html")
        for el_id in ("zimil-update-strip", "zimil-update-text", "zimil-update-btn", "zimil-update-x"):
            self.assertIn(f'id="{el_id}"', html)
        css = _read("ui/app.css")
        self.assertIn("#zimil-update-strip", css)
        self.assertIn("top: calc(10px + env(safe-area-inset-top", css)

    def test_strip_controller_in_zimil_v2(self):
        js = _read("ui/zimil-v2.js")
        self.assertIn("/api/update-check?force=1", js)
        self.assertIn("/api/hq/update", js)
        self.assertIn("zimilUpdateDismissed", js)
        self.assertIn("150000", js)  # poll deadline

    def test_hub_registration_is_early_and_unique(self):
        js = _read("ui/zimil-v2.js")
        early = js.index("const _hubBtn67")
        training = js.index("const _trainBtn")
        self.assertLess(early, training)
        self.assertEqual(js.count("btn-zimil-hub"), 2)  # early wiring + comments only
        self.assertNotIn("if (hubBtn) hubBtn.onclick", js)
        self.assertNotIn("hubTabsBar.addEventListener", js)

    def test_silent_death_trap_and_shorter_timeout(self):
        for rel in ("ui/app.js", "ui/zimil-v2.js"):
            self.assertIn("__zimilUiTrap", _read(rel), rel)
        js = _read("ui/zimil-v2.js")
        self.assertIn("(12 ثانية)", js)
        self.assertNotIn("(25 ثانية)", js)


if __name__ == "__main__":
    unittest.main()
