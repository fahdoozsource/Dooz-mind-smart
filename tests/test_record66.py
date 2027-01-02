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

        self.assertEqual(config.APP_VERSION, "2.9.4")



class TestOwnerChangeLog66(unittest.TestCase):
    def setUp(self):
        import zimil.ops.change_log as log

        self._tmp = tempfile.TemporaryDirectory()
        self._log = log
        self._old = log._LOG_FILE
        log._LOG_FILE = pathlib.Path(self._tmp.name) / "changes.jsonl"

    def tearDown(self):
        self._log._LOG_FILE = self._old
        self._tmp.cleanup()

    def _record(self):
        return self._log.record_change(
            entity_type="test", entity_id="item-1", action="create",
            requested_by="owner", reason="إضافة عنصر اختبار",
            summary="عنصر اختبار", scope="owner", owner_approved=True,
            interface="TestOwnerChangeLog66", dependencies=["SQLite"],
            preserve=["existing data"], tests=["unit test"],
            rollback=["restore previous value"], duplicate_check=["checked"],
            replaced_item="none", tested=False,
        )

    def test_append_only_status_updates_and_listing(self):
        first = self._record()
        self.assertEqual(first["test_status"], "pending")
        self._log.update_test_status(first["id"], passed=True, details="CI passed")
        self._log.update_owner_approval(first["id"], approved=True, owner_id="owner")
        rows = self._log.list_changes()
        self.assertEqual(len(rows), 1)
        self.assertTrue(rows[0]["tested"])
        self.assertEqual(rows[0]["test_status"], "passed")
        self.assertTrue(rows[0]["owner_approved"])
        self.assertEqual(rows[0]["summary"], "عنصر اختبار")

    def test_rejects_incomplete_change_record(self):
        with self.assertRaises(ValueError):
            self._log.record_change(
                entity_type="test", entity_id="x", action="create",
                requested_by="owner", reason="x", summary="x", scope="owner",
                owner_approved=False, interface="", dependencies=[],
                preserve=[], tests=[], rollback=[], duplicate_check=[],
                replaced_item="",
            )

    def test_rule_changes_are_logged(self):
        from zimil.web.rules_guard import RulesStore

        store = RulesStore(pathlib.Path(self._tmp.name) / "rules.sqlite3")
        rule = store.create("قاعدة اختبار سجل التغييرات", title="قاعدة اختبار")
        self.assertEqual(rule.get("change_log_status"), "recorded")
        changed = store.update(int(rule["id"]), body="قاعدة اختبار سجل التغييرات بعد التعديل")
        self.assertEqual(changed.get("change_log_status"), "recorded")
        rows = self._log.list_changes(entity_type="rule")
        self.assertEqual([r["action"] for r in rows], ["update", "create"])

class TestChangeLogWiring66(unittest.TestCase):
    def test_owner_endpoint_and_hq_panel_exist(self):
        root = pathlib.Path(__file__).resolve().parents[1]
        routes = (root / "zimil/web/v260_routes.py").read_text(encoding="utf-8")
        hq = (root / "ui/hq.html").read_text(encoding="utf-8")
        self.assertIn('path == "/api/hq/change-log"', routes)
        route = routes[routes.index('path == "/api/hq/change-log"'):][:500]
        self.assertIn("if not is_owner", route)
        self.assertIn('id="hq-change-log"', hq)
        self.assertIn('id="changeLogOut"', hq)
        self.assertIn('fetch("/api/hq/change-log"', hq)


if __name__ == "__main__":
    unittest.main()
