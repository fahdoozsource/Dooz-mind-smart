"""Record 47 (owner-approved batch): cartoon two-desk office, agent↔agent
visits + comms log, load balancing, family-device IP linking with a
rotating code, expanded design vocabulary, editable names, Egyptian
voice default + Telegram thinking steps."""
import tempfile
import unittest
from pathlib import Path


class _TempCompany(unittest.TestCase):
    """Company singleton with temp comms file + cleaned live boards."""

    def setUp(self):
        from zimil.ops import company as _c

        self._td = tempfile.TemporaryDirectory()
        self._old = _c._COMMS_FILE
        _c._COMMS_FILE = Path(self._td.name) / "comms.json"
        self.company = _c._DEFAULT
        self.company._current.clear()

    def tearDown(self):
        from zimil.ops import company as _c

        self.company._current.clear()
        _c._COMMS_FILE = self._old
        self._td.cleanup()


class TestTaskQueue47(_TempCompany):
    def test_simultaneous_tasks_queue(self):
        from zimil.ops import company as _c

        r = _c.add_task("engineer", "مهمة أ")
        self.assertEqual(r["active_count"], 1)
        r = _c.add_task("engineer", "مهمة ب")
        self.assertEqual(r["active_count"], 2)
        self.assertEqual(_c.active_tasks("engineer"), ["مهمة أ", "مهمة ب"])
        snap = _c.snapshot()
        eng = next(e for e in snap["employees"] if e["id"] == "engineer")
        self.assertEqual(eng["active_count"], 2)
        self.assertEqual(eng["current_task"], "مهمة ب")
        r = _c.remove_task("engineer", "مهمة أ")
        self.assertEqual(r["active_count"], 1)
        self.assertEqual(_c.active_loads().get("engineer"), 1)


class TestAgentComms47(_TempCompany):
    def test_ask_and_log(self):
        from zimil.ops import company as _c

        bad = _c.ask_agent("engineer", "engineer", text_ar="نفسه؟")
        self.assertFalse(bad["ok"])
        ok = _c.ask_agent("engineer", "seeker", text_ar="محتاج بحث سريع")
        self.assertTrue(ok["ok"])
        self.assertEqual(ok["message"]["from_id"], "engineer")
        self.assertEqual(ok["message"]["to_id"], "seeker")
        comms = _c.list_comms()
        self.assertEqual(len(comms), 1)
        self.assertIn("بحث", comms[0]["text_ar"])
        # both live boards show the exchange
        self.assertIn("seeker", _c.active_loads())
        self.assertTrue((self.company._current.get("engineer") or {}).get("task"))


class TestLoadBalance47(_TempCompany):
    def test_overload_and_rebalance(self):
        from zimil.ops import company as _c
        from zimil.ops import harmony as _h

        for i in range(5):
            _c.add_task("engineer", f"مهمة {i}")
        rep = _h.load_report()
        eng = next(r for r in rep["loads"] if r["agent_id"] == "engineer")
        self.assertTrue(eng["overloaded"])
        out = _h.rebalance()
        self.assertGreaterEqual(out["moved_count"], 2)
        self.assertTrue(all(m["from_id"] == "engineer" for m in out["moved"]))
        after = _h.load_report()
        eng2 = next(r for r in after["loads"] if r["agent_id"] == "engineer")
        self.assertFalse(eng2["overloaded"])
        self.assertGreater(eng2["assistant_active_tasks"], 0)


class TestDeviceLink47(unittest.TestCase):
    def setUp(self):
        from zimil.ops import device_link as _dl

        self._td = tempfile.TemporaryDirectory()
        self._old = _dl._FILE
        _dl._FILE = Path(self._td.name) / "devices.json"
        self.dl = _dl

    def tearDown(self):
        self.dl._FILE = self._old
        self._td.cleanup()

    def test_full_link_flow(self):
        guest = self.dl.request_link_code("guest", "192.168.1.50")
        self.assertFalse(guest["ok"])
        r = self.dl.request_link_code("owner", "192.168.1.50", label_ar="موبايل أخوي")
        self.assertTrue(r["ok"])
        self.assertEqual(len(r["code"]), 6)
        # pending visible to the target device by IP
        self.assertEqual(len(self.dl.pending_for_ip("192.168.1.50")), 1)
        bad = self.dl.confirm_link("000000", device_name="x")
        self.assertFalse(bad["ok"])
        ok = self.dl.confirm_link(r["code"], device_name="موبايل أخوي", platform="android")
        self.assertTrue(ok["ok"])
        self.assertEqual(ok["device"]["user_id"], "owner")
        # single use
        again = self.dl.confirm_link(r["code"], device_name="x")
        self.assertFalse(again["ok"])
        mine = self.dl.list_devices("owner")
        self.assertEqual(len(mine), 1)
        self.assertEqual(self.dl.list_devices("someone-else"), [])
        un = self.dl.unlink_device("owner", mine[0]["id"])
        self.assertTrue(un["ok"])
        self.assertEqual(self.dl.list_devices("owner"), [])

    def test_code_rotation_and_expiry(self):
        import time as _t

        r1 = self.dl.request_link_code("owner", "10.0.0.9")
        r2 = self.dl.request_link_code("owner", "10.0.0.9")
        self.assertNotEqual(r1["code"], r2["code"])
        stale = self.dl.confirm_link(r1["code"], device_name="قديم")
        self.assertFalse(stale["ok"])  # rotated out
        # expire the fresh code
        data = self.dl._read()
        data["pending"][0]["expires_at"] = _t.time() - 1
        self.dl._write(data)
        expired = self.dl.confirm_link(r2["code"], device_name="منتهي")
        self.assertFalse(expired["ok"])
        self.assertIn("انتهت", expired["error_ar"])


class TestTwoDeskOffice47(unittest.TestCase):
    def test_two_desks_split_persons_and_punishment_panel(self):
        from zimil.ops import company3d as _c3

        emp = [{"id": "x", "level": "خبير", "penalties": [{"note": "تأخير"}]}]
        script = _c3.office_script(emp, dict(_c3._DEFAULT_DESIGN))
        for token in ("e00_body", "e00_head", "a00_body", "a00_head",
                      "e00_desk", "a00_desk", "e00_trophy", "e00_warn"):
            self.assertIn(token, script)
        # demotion: level drops → trophy/decor gone, warn panel stays
        emp2 = [{"id": "x", "level": "مبتدئ", "penalties": [{"note": "تأخير"}]}]
        script2 = _c3.office_script(emp2, dict(_c3._DEFAULT_DESIGN))
        self.assertNotIn("e00_trophy", script2)
        self.assertIn("e00_warn", script2)


class TestDesignVocab47(unittest.TestCase):
    def setUp(self):
        from zimil.ops import company3d as _c3

        self._td = tempfile.TemporaryDirectory()
        self._old = _c3.DESIGN_FILE
        _c3.DESIGN_FILE = Path(self._td.name) / "design.json"
        self.c3 = _c3

    def tearDown(self):
        self.c3.DESIGN_FILE = self._old
        self._td.cleanup()

    def test_new_plain_words(self):
        r = self.c3.apply_design_instruction("كبّر المكاتب وكبّر الناس")
        self.assertTrue(r["changed"])
        self.assertEqual(r["design"]["desk_scale"], 1.15)
        self.assertEqual(r["design"]["person_scale"], 1.15)
        r = self.c3.apply_design_instruction("شيل الشاشات وزوّد كراسي اجتماع")
        self.assertFalse(r["design"]["monitors"])
        self.assertEqual(r["design"]["meeting_seats"], 12)
        script = self.c3.office_script(
            [{"id": "x", "level": "مبتدئ", "penalties": []}], r["design"])
        self.assertNotIn("_monitor", script)
        r = self.c3.apply_design_instruction("رجّع كل حاجة زي ما كانت")
        self.assertTrue(r["changed"])
        self.assertEqual(float(r["design"].get("spacing") or 1.0), 1.0)


class TestNameEditable47(unittest.TestCase):
    def test_latest_name_wins_no_lock(self):
        from zimil.memory.router_memory import MemoryStore

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            mem = MemoryStore(db_path=root / "m.sqlite3", md_log_path=root / "l.md")
            self.assertTrue(mem.set_user_name("u9", "أحمد"))
            self.assertTrue(mem.set_user_name("u9", "محمود"))  # editable anytime
            self.assertEqual(mem.get_user_name("u9"), "محمود")


class TestEgyptianVoiceDefault47(unittest.TestCase):
    def test_default_style_is_zimil_voice(self):
        from zimil.core.config import DEFAULT_TTS_STYLES
        from zimil.providers import router_providers as _rp
        import inspect

        self.assertIn("zimil_voice", DEFAULT_TTS_STYLES)
        self.assertIn("مصري", DEFAULT_TTS_STYLES["zimil_voice"])
        sig = inspect.signature(_rp.synthesize_tts_gemini)
        self.assertEqual(sig.parameters["style_key"].default, "zimil_voice")


if __name__ == "__main__":
    unittest.main()
