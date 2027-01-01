import importlib.util
import tempfile
import unittest
from pathlib import Path


def _load_audit():
    path = Path(__file__).resolve().parents[1] / "scripts" / "design_audit.py"
    spec = importlib.util.spec_from_file_location("design_audit", str(path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestDesignAudit(unittest.TestCase):
    def test_repo_passes_design_audit(self) -> None:
        audit = _load_audit()
        root = Path(__file__).resolve().parents[1]
        self.assertEqual(audit.audit_ui(root), [])

    def test_uncovered_fetch_path_is_detected(self) -> None:
        audit = _load_audit()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ui = root / "ui"
            ui.mkdir()
            (ui / "app.js").write_text(
                "window.fetch = (input) => { if (typeof input === 'string' && input.startsWith('/api/')) input = 'http://127.0.0.1:8080' + input; };\n"
                "async function loadHealth() { await fetch('/health/mind'); }\n"
                "function sendIt() { return apiFetch('/chat/stream', {}); }\n"
                "zimilShowOfflineBanner(true);\n"
                "setInterval(() => loadHealth(), 15000);\n",
                encoding="utf-8",
            )
            (ui / "app.css").write_text(
                ".arena-composer-meta { display: flex; }\n"
                "#zimil-stage .za-body-wrap { display: flex; }\n"
                "#zimil-stage .za-journey { display: flex; flex-wrap: wrap; }\n",
                encoding="utf-8",
            )
            problems = audit.audit_ui(root)
            self.assertTrue(any("/health/mind" in p for p in problems), problems)
            self.assertTrue(any("/chat/stream" in p for p in problems), problems)

    def test_all_pages_report_duplicate_ids_and_unserved_local_assets(self) -> None:
        audit = _load_audit()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ui = root / "ui"
            ui.mkdir()
            (root / "web_app.py").write_text('if path == "/": pass\n', encoding="utf-8")
            (ui / "index.html").write_text(
                '<link rel="stylesheet" href="/missing.css"><main id="same"></main>\n',
                encoding="utf-8",
            )
            (ui / "extra.html").write_text(
                '<div id="duplicate"></div><span id="duplicate"></span>\n',
                encoding="utf-8",
            )
            problems = audit.audit_ui(root)
            joined = "\n".join(problems)
            self.assertIn("unserved local href reference '/missing.css'", joined)
            self.assertIn("extra.html: duplicate HTML ids: duplicate", joined)

    def test_legacy_plaintext_backup_controls_must_be_disabled(self) -> None:
        audit = _load_audit()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ui = root / "ui"
            ui.mkdir()
            (ui / "index.html").write_text(
                '<button id="bak-drive-btn" type="button">upload</button>\n',
                encoding="utf-8",
            )
            (ui / "hq.html").write_text(
                '<button id="driveTestBtn" type="button" disabled>test</button>\n',
                encoding="utf-8",
            )
            (ui / "app.js").write_text(
                "fetch('/api/backups/drive/upload')\n",
                encoding="utf-8",
            )
            problems = audit.audit_ui(root)
            joined = "\n".join(problems)
            self.assertIn("bak-drive-btn", joined)
            self.assertIn("retired plaintext backup route", joined)

    def test_layout_and_retry_regressions_are_detected(self) -> None:
        audit = _load_audit()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ui = root / "ui"
            ui.mkdir()
            (ui / "app.js").write_text(
                "window.fetch = (input) => { if (typeof input === 'string' && input.startsWith('/') && !input.startsWith('//')) input = 'http://127.0.0.1:8080' + input; };\n"
                "async function loadHealth() { await fetch('/health/mind'); }\n"
                "zimilShowOfflineBanner(true);\n",
                encoding="utf-8",
            )
            (ui / "app.css").write_text(
                ".arena-composer-meta { display: flex; gap: 6px; }\n"
                "#zimil-stage .za-body-wrap { display: flex; flex-direction: row; }\n"
                "#zimil-stage .za-journey { display: flex; flex-wrap: wrap; }\n",
                encoding="utf-8",
            )
            problems = audit.audit_ui(root)
            joined = "\n".join(problems)
            self.assertIn("periodic loadHealth", joined)
            self.assertIn("flex-wrap:wrap", joined)
            self.assertIn("column-stacked", joined)
            self.assertIn("single-row nowrap", joined)


class TestDesignAuditContrast(unittest.TestCase):
    def test_contrast_ratio_known_values(self) -> None:
        audit = _load_audit()
        self.assertAlmostEqual(audit.contrast_ratio("#000000", "#ffffff"), 21.0, places=1)
        self.assertAlmostEqual(audit.contrast_ratio("#ffffff", "#000000"), 21.0, places=1)
        self.assertLess(audit.contrast_ratio("#777777", "#ffffff"), 4.5)
        self.assertGreaterEqual(audit.contrast_ratio("#767676", "#ffffff"), 4.5)

    def test_low_contrast_light_token_is_detected(self) -> None:
        audit = _load_audit()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ui = root / "ui"
            ui.mkdir()
            (ui / "app.js").write_text(
                "window.fetch = (input) => { if (typeof input === 'string' && input.startsWith('/') && !input.startsWith('//')) input = 'http://127.0.0.1:8080' + input; };\n"
                "async function loadHealth() { await fetch('/health/mind'); }\n"
                "zimilShowOfflineBanner(true);\n"
                "setInterval(() => loadHealth(), 15000);\n",
                encoding="utf-8",
            )
            (ui / "app.css").write_text(
                ":root { --bg:#08131d; --panel:#0d1d2b; --panel-2:#12273a; --surface:#17324a; --border:#214866; --text:#f1f5f9; --muted:#94a3b8; --accent:#339ec9; }\n"
                "body.z-light { --bg:#e9f4fb; --panel:#ffffff; --text:#0a2e45; --muted:#55788f; }\n"
                ".arena-composer-meta { display:flex; flex-wrap:wrap; }\n"
                "#zimil-stage .za-body-wrap { flex-direction:column; }\n"
                "#zimil-stage .za-journey { flex-wrap:nowrap; }\n"
                "body.arena-clean #zimil-stage { width:min(94vw,430px); }\n",
                encoding="utf-8",
            )
            problems = audit.audit_ui(root)
            self.assertTrue(any("contrast too low" in p and "light" in p for p in problems), problems)


if __name__ == "__main__":
    unittest.main()
