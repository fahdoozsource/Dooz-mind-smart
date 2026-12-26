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
            # Old behaviour: rewriter only prefixes /api/, so /health/mind and
            # /chat/stream would hit the bundled app's own localhost origin.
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

    def test_layout_and_retry_regressions_are_detected(self) -> None:
        audit = _load_audit()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ui = root / "ui"
            ui.mkdir()
            # Generic rewriter passes fetch coverage, but there is no periodic
            # health retry and the CSS lacks the record-28 phone layout rules.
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


if __name__ == "__main__":
    unittest.main()
