import importlib.util
import unittest
from pathlib import Path
from unittest import mock


def _load_ui_shot():
    path = Path(__file__).resolve().parents[1] / "scripts" / "ui_shot.py"
    spec = importlib.util.spec_from_file_location("ui_shot", str(path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestUiShot(unittest.TestCase):
    def test_parse_widths(self) -> None:
        ui_shot = _load_ui_shot()
        self.assertEqual(ui_shot.parse_widths("360,390,430"), (360, 390, 430))
        self.assertEqual(ui_shot.parse_widths(" 390 "), (390,))
        with self.assertRaises(ValueError):
            ui_shot.parse_widths("100")
        with self.assertRaises(ValueError):
            ui_shot.parse_widths("")

    def test_find_chrome(self) -> None:
        ui_shot = _load_ui_shot()
        self.assertIsNone(ui_shot.find_chrome(which=lambda _name: None))
        found = ui_shot.find_chrome(
            which=lambda name: f"/usr/bin/{name}" if name == "chromium" else None
        )
        self.assertEqual(found, "/usr/bin/chromium")

    def test_choose_backend_matrix(self) -> None:
        ui_shot = _load_ui_shot()
        self.assertEqual(ui_shot.choose_backend("auto", True, None), "playwright")
        self.assertEqual(ui_shot.choose_backend("auto", False, "/usr/bin/chromium"), "binary")
        self.assertIsNone(ui_shot.choose_backend("auto", False, None))
        self.assertIsNone(ui_shot.choose_backend("playwright", False, "/usr/bin/chromium"))
        self.assertIsNone(ui_shot.choose_backend("binary", True, None))

    def test_overflow_js_measures_rendered_layout(self) -> None:
        ui_shot = _load_ui_shot()
        self.assertIn("getBoundingClientRect", ui_shot.OVERFLOW_JS)
        self.assertIn("overflowX", ui_shot.OVERFLOW_JS)
        self.assertIn("scrollWidth", ui_shot.OVERFLOW_JS)

    def test_no_backend_exits_2_honestly(self) -> None:
        ui_shot = _load_ui_shot()
        with mock.patch.object(ui_shot, "has_playwright", return_value=False):
            rc = ui_shot.main(["--backend", "playwright", "--base-url", "http://127.0.0.1:9/"])
        self.assertEqual(rc, 2)

    def test_invalid_widths_exit_2(self) -> None:
        ui_shot = _load_ui_shot()
        self.assertEqual(ui_shot.main(["--widths", "10"]), 2)


if __name__ == "__main__":
    unittest.main()
