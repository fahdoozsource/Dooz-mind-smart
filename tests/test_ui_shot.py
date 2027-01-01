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
        self.assertEqual(ui_shot.parse_widths("360,390,430,1200"), (360, 390, 430, 1200))
        self.assertEqual(ui_shot.DEFAULT_WIDTHS, (360, 390, 430, 1200))
        source = (Path(__file__).resolve().parents[1] / "scripts" / "ui_shot.py").read_text(encoding="utf-8")
        self.assertIn('default=",".join(str(width) for width in DEFAULT_WIDTHS)', source)
        self.assertEqual(ui_shot.parse_widths(" 390 "), (390,))
        with self.assertRaises(ValueError):
            ui_shot.parse_widths("100")
        with self.assertRaises(ValueError):
            ui_shot.parse_widths("")

    def test_responsive_audit_covers_every_current_page_and_owner_hq(self) -> None:
        source = (Path(__file__).resolve().parents[1] / "scripts" / "ui_shot.py").read_text(encoding="utf-8")
        for route in ('("/", "home")', '("/hub", "hub")', '("/analyze-me", "analyze-me")',
                      '("/coaches", "coaches")', '("/hq", "hq")',
                      '("/logic-lab", "logic-lab")', '("/terms", "terms")'):
            self.assertIn(route, source)
        self.assertIn("--owner-hq", source)
        self.assertIn("/api/auth/setup", source)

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


class TestUiShotRecord30(unittest.TestCase):
    def test_overflow_js_excludes_intentional_offcanvas(self) -> None:
        ui_shot = _load_ui_shot()
        self.assertIn("isOffscreenFixed", ui_shot.OVERFLOW_JS)
        self.assertIn("visibility", ui_shot.OVERFLOW_JS)
        self.assertIn("position === 'fixed'", ui_shot.OVERFLOW_JS)

    def test_overflow_js_is_valid_javascript(self) -> None:
        import shutil
        import subprocess
        import tempfile

        node = shutil.which("node")
        if not node:
            self.skipTest("node not available")
        ui_shot = _load_ui_shot()
        with tempfile.TemporaryDirectory() as td:
            probe = Path(td) / "probe.js"
            probe.write_text("const OVERFLOW_JS = " + ui_shot.OVERFLOW_JS + ";\n", encoding="utf-8")
            proc = subprocess.run([node, "--check", str(probe)], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_icon_sheet_builds_when_renderer_available(self) -> None:
        import shutil
        import tempfile

        ui_shot = _load_ui_shot()
        try:
            import PIL  # noqa: F401
            have_renderer = True
        except Exception:
            have_renderer = bool(shutil.which("montage") or shutil.which("convert"))
        if not have_renderer:
            self.skipTest("no Pillow/ImageMagick renderer available")
        with tempfile.TemporaryDirectory() as td:
            sheet = ui_shot.build_icon_sheet(Path(td))
            self.assertTrue(sheet.is_file())
            self.assertGreater(sheet.stat().st_size, 1000)
            self.assertEqual(sheet.name, "icon-sheet.png")


if __name__ == "__main__":
    unittest.main()
