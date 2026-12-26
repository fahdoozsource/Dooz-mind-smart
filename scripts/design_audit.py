#!/usr/bin/env python3
"""ZiMiL design audit (record 28, v1) — a small zero-dependency guardrail.

Fahd's phone screenshots showed three classes of breakage reaching him:
  1. a fetch path the native fetch-rewriter did not prefix with the server
     address, so the bundled APK falsely reported "server down";
  2. a one-shot health check with no retry, so the offline banner stuck;
  3. mobile layout rules that let the composer row and the avatar journey
     overflow / stack vertically on a narrow screen.

This audit statically checks the exact regression markers for those classes
(plus the adaptive-icon safe-zone wiring). It is deliberately v1: a future
v2 can add headless-browser screenshots at 360/390/430px widths and a real
horizontal-overflow measurement. Run:  python3 scripts/design_audit.py [root]
Exit code 0 = clean, 1 = problems listed on stdout.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

FETCH_PATH_RE = re.compile(r"""\b(?:apiFetch|fetch)\s*\(\s*['"`](\/[^'"`$]*)""")
STARTSWITH_RE = re.compile(r"""startsWith\(\s*['"]([^'"]*)['"]\s*\)""")
HEALTH_INTERVAL_RE = re.compile(r"setInterval\s*\([\s\S]{0,240}?loadHealth\s*\(", re.I)


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return ""


def _rule_bodies(css: str, selector: str) -> list[str]:
    return re.findall(re.escape(selector) + r"\s*\{([^}]*)\}", css)


def _norm(body: str) -> str:
    return re.sub(r"\s+", "", body)


def audit_ui(root: Path) -> list[str]:
    """Return a list of human-readable problems (empty list = clean)."""
    issues: list[str] = []
    ui = root / "ui"
    if not ui.is_dir():
        return [f"ui directory not found under {root}"]

    app_js = _read(ui / "app.js")
    if not app_js:
        issues.append("ui/app.js is missing or unreadable")

    # 1) Every literal fetch/apiFetch absolute path must be covered by the
    #    native fetch-rewriter (or be a generic '/' prefix with '//' guard).
    prefixes = STARTSWITH_RE.findall(app_js[:6000])
    generic = "/" in prefixes
    covered_prefixes = [p for p in prefixes if p not in ("/", "//")]
    for js_file in sorted(ui.glob("*.js")):
        text = _read(js_file)
        for path in FETCH_PATH_RE.findall(text):
            if generic:
                continue
            if any(path.startswith(p) for p in covered_prefixes):
                continue
            issues.append(
                f"uncovered fetch path {path!r} in {js_file.name}: the APK fetch-rewriter "
                "does not prefix it with the server address (bundled UI would hit localhost)"
            )

    # 2) If the offline banner can be shown, a periodic health re-check must
    #    exist so it clears itself when the server comes back.
    if "zimilShowOfflineBanner(true)" in app_js and not HEALTH_INTERVAL_RE.search(app_js):
        issues.append(
            "offline banner can be shown but no periodic loadHealth() re-check exists; "
            "the banner would stick after the server returns"
        )

    # 3) Phone layout markers: composer row must wrap; avatar journey must sit
    #    in one horizontal row under a column-stacked companion.
    css = _read(ui / "app.css")
    if not css:
        issues.append("ui/app.css is missing or unreadable")
    else:
        composer_bodies = [_norm(b) for b in _rule_bodies(css, ".arena-composer-meta")]
        if composer_bodies and not any("flex-wrap:wrap" in b for b in composer_bodies):
            issues.append(
                ".arena-composer-meta has no flex-wrap:wrap rule; the mode/model/voice "
                "controls overflow off small phone screens"
            )
        body_wrap_bodies = [_norm(b) for b in _rule_bodies(css, "#zimil-stage .za-body-wrap")]
        if body_wrap_bodies and not any("flex-direction:column" in b for b in body_wrap_bodies):
            issues.append(
                "#zimil-stage .za-body-wrap is not column-stacked; the journey steps "
                "get squeezed beside the core on phones"
            )
        journey_bodies = [_norm(b) for b in _rule_bodies(css, "#zimil-stage .za-journey")]
        if journey_bodies and not any("flex-wrap:nowrap" in b for b in journey_bodies):
            issues.append(
                "#zimil-stage .za-journey is missing its single-row nowrap rule; "
                "the 5 steps wrap into a tall vertical list"
            )

    # 4) Adaptive icon safe-zone wiring must stay in the generator.
    gen = _read(root / "scripts" / "generate_android_icons.py")
    for marker in ("CONTENT_BOX", "FOREGROUND_FIT", "mipmap-anydpi-v26"):
        if marker not in gen:
            issues.append(
                f"android icon generator is missing {marker!r}; the launcher "
                "emblem/name may be cropped by adaptive-icon masks again"
            )

    return issues


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    root = Path(args[0]).resolve() if args else Path(__file__).resolve().parents[1]
    issues = audit_ui(root)
    if issues:
        print("[DESIGN-AUDIT] FAIL")
        for issue in issues:
            print(f" - {issue}")
        return 1
    print(
        "[OK] design audit passed: fetch-path coverage, health retry, "
        "composer wrap, avatar stack, icon safe-zone"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
