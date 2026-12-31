"""Record 66 — owner strict rule (2026-12-31): «أي مشكلة تظهر تتحل
مرة واحدة بس للأبد» — every problem is solved once and for all from
its root; temporary patches/band-aids are banned. Seeded into
ZiMiL's own owner-rules (rules_guard.ensure_defaults) so ZiMiL
itself follows it in every self-repair, and recorded as binding
methodology for the agent too (CONTINUITY standing rules)."""
import os
import pathlib
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
os.environ.setdefault("DOOZ_DATA_DIR", tempfile.mkdtemp(prefix="dooz-r66-"))

from zimil.web.rules_guard import RulesStore


class TestRecord66ForeverRule(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)
        self.rules = RulesStore(db_path=self.root / "mem.sqlite3")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _forever(self):
        return [
            r
            for r in self.rules.list_rules()
            if "مرة واحدة للأبد" in (r.get("title") or "")
        ]

    def test_seeded_once_for_everyone(self) -> None:
        self.assertEqual(self.rules.ensure_defaults(), 64)
        self.assertEqual(self.rules.ensure_defaults(), 0)
        seeded = self._forever()
        self.assertEqual(len(seeded), 1)
        self.assertEqual(seeded[0]["audience"], "all")

    def test_rule_content_is_the_forever_doctrine(self) -> None:
        self.rules.ensure_defaults()
        body = self._forever()[0]["body"]
        for phrase in (
            "مرة واحدة للأبد",
            "السبب الجذري",
            "اختبار رجوع",
            "ممنوع المسكنات",
            "نفس الفئة",
        ):
            self.assertIn(phrase, body)

    def test_rule_reaches_zimils_prompt(self) -> None:
        self.rules.ensure_defaults()
        block = self.rules.active_prompt_block(audience="all")
        self.assertIn("مرة واحدة للأبد", block)


class TestRecord66Version(unittest.TestCase):
    def test_version_2_9_3(self) -> None:
        from zimil.core import config

        self.assertEqual(config.APP_VERSION, "2.9.3")


if __name__ == "__main__":
    unittest.main()
