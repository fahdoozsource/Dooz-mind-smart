#!/usr/bin/env python3
"""ZiMiL design audit (record 28 v1, record 29 v2) — a small zero-dependency guardrail.

the owner's phone screenshots showed three classes of breakage reaching him:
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
from urllib.parse import urlsplit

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


def _hex_rgb(value: str) -> tuple[int, int, int]:
    h = value.strip().lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def _rel_luminance(value: str) -> float:
    def _lin(c8: int) -> float:
        c = c8 / 255.0
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (_lin(v) for v in _hex_rgb(value))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_ratio(fg: str, bg: str) -> float:
    """WCAG 2.x contrast ratio between two hex colors."""
    lf, lb = _rel_luminance(fg), _rel_luminance(bg)
    hi, lo = max(lf, lb), min(lf, lb)
    return (hi + 0.05) / (lo + 0.05)


def _first_vars(css: str) -> dict[str, str]:
    """First hex value per CSS custom property (the dark :root theme)."""
    out: dict[str, str] = {}
    for name, val in re.findall(r"(--[a-z0-9-]+)\s*:\s*(#[0-9a-fA-F]{3,8})\b", css):
        out.setdefault(name, val.lower())
    return out


def _block_vars(css: str, selector: str) -> dict[str, str]:
    """Hex custom properties defined inside one selector block."""
    m = re.search(re.escape(selector) + r"\s*\{([^}]*)\}", css)
    if not m:
        return {}
    return {
        name.lower(): val.lower()
        for name, val in re.findall(r"(--[a-z0-9-]+)\s*:\s*(#[0-9a-fA-F]{3,8})\b", m.group(1))
    }


def audit_ui(root: Path) -> list[str]:
    """Return a list of human-readable problems (empty list = clean)."""
    issues: list[str] = []
    ui = root / "ui"
    if not ui.is_dir():
        return [f"ui directory not found under {root}"]

    index_html = _read(ui / "index.html")
    if not index_html:
        issues.append("ui/index.html is missing or unreadable")

    html_files = sorted(ui.glob("*.html"))
    for html_file in html_files:
        html_text = _read(html_file)
        # Ignore inline script/style source: strings and template literals may
        # contain HTML-looking text that is not part of the parsed document.
        html_markup = re.sub(
            r"<script\b[^>]*>[\s\S]*?</script\s*>|<style\b[^>]*>[\s\S]*?</style\s*>",
            "",
            html_text,
            flags=re.I,
        )
        html_ids = re.findall(r"""\bid=["']([^"']+)["']""", html_markup)
        seen_ids: set[str] = set()
        duplicate_ids: set[str] = set()
        for html_id in html_ids:
            if html_id in seen_ids:
                duplicate_ids.add(html_id)
            seen_ids.add(html_id)
        if duplicate_ids:
            issues.append(
                f"{html_file.name}: duplicate HTML ids: " + ", ".join(sorted(duplicate_ids))
            )
        for number, attrs in enumerate(re.findall(r"<button\b([^>]*)>", html_markup, re.I), 1):
            if not re.search(r"""\btype\s*=""", attrs, re.I):
                issues.append(
                    f"{html_file.name}: button #{number} has no explicit type; "
                    "it may submit a surrounding form accidentally"
                )

    for js_file in sorted(ui.glob("*.js")):
        js_text = _read(js_file)
        for number, attrs in enumerate(re.findall(r"<button\b([^>]*)>", js_text, re.I), 1):
            if not re.search(r"""\btype\s*=""", attrs, re.I):
                issues.append(
                    f"{js_file.name}: generated button #{number} has no explicit type; "
                    "dynamic UI controls must declare type=button or type=submit"
                )

    # Verify local HTML links and assets against the actual server routes.
    # This catches dead UI links even when the referenced file exists in ui/.
    web_entry = root / "web_app.py"
    if web_entry.is_file():
        route_sources = [web_entry, *sorted((root / "zimil" / "web").glob("*.py"))]
        served_routes: set[str] = {"/"}
        for source_path in route_sources:
            source = _read(source_path)
            served_routes.update(
                re.findall(r"""\bpath\s*==\s*["'](/[^"']*)["']""", source)
            )
            for route_block in re.findall(r"""\bpath\s+in\s*\(([^)]*)\)""", source, re.S):
                served_routes.update(re.findall(r"""["'](/[^"']+)["']""", route_block))
        for html_file in html_files:
            html_text = _read(html_file)
            html_markup = re.sub(
                r"<script\b[^>]*>[\s\S]*?</script\s*>|<style\b[^>]*>[\s\S]*?</style\s*>",
                "",
                html_text,
                flags=re.I,
            )
            for attr, raw_ref in re.findall(
                r"""\b(href|src|poster|action)\s*=\s*["']([^"']+)["']""",
                html_markup,
                re.I,
            ):
                ref = raw_ref.strip()
                if not ref or ref.startswith(("#", "//")) or re.match(
                    r"^(?:https?:|data:|blob:|javascript:|mailto:|tel:)", ref, re.I
                ):
                    continue
                local_path = urlsplit(ref).path
                if not local_path:
                    continue
                if local_path.startswith("/"):
                    if local_path not in served_routes:
                        issues.append(
                            f"{html_file.name}: unserved local {attr.lower()} reference {local_path!r}"
                        )
                else:
                    candidate = (html_file.parent / local_path).resolve()
                    try:
                        candidate.relative_to(ui.resolve())
                    except ValueError:
                        issues.append(
                            f"{html_file.name}: local {attr.lower()} reference escapes ui/: {ref!r}"
                        )
                    else:
                        if not candidate.is_file():
                            issues.append(
                                f"{html_file.name}: missing local {attr.lower()} asset {ref!r}"
                            )

    # Legacy plaintext Drive upload controls must remain visibly disabled.
    for page_name, control_id in (("index.html", "bak-drive-btn"), ("hq.html", "driveTestBtn")):
        page_text = _read(ui / page_name)
        match = re.search(
            rf"""<button\b(?=[^>]*\bid=["']{re.escape(control_id)}["'])([^>]*)>""",
            page_text,
            re.I,
        )
        if match and not re.search(r"\bdisabled\b", match.group(1), re.I):
            issues.append(f"{page_name}: legacy plaintext backup control {control_id!r} must be disabled")
    for page_path in sorted(ui.iterdir()):
        if page_path.is_file() and page_path.suffix.lower() in {".html", ".js"}:
            page_text = _read(page_path)
            for retired_route in (
                "/api/backups/drive/upload",
                "/api/backups/drive/restore",
                "/api/backups/drive/replace-latest",
                "/api/backups/drive/replace-version",
                "/api/backups/drive/open-version",
                "/api/backups/drive-project-now",
                "/api/backups/drive-restore-test",
            ):
                if retired_route in page_text:
                    issues.append(f"{page_path.name}: retired plaintext backup route is still referenced: {retired_route}")

    app_js = _read(ui / "app.js")
    if not app_js:
        issues.append("ui/app.js is missing or unreadable")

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

    if "zimilShowOfflineBanner(true)" in app_js and not HEALTH_INTERVAL_RE.search(app_js):
        issues.append(
            "offline banner can be shown but no periodic loadHealth() re-check exists; "
            "the banner would stick after the server returns"
        )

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

    gen = _read(root / "scripts" / "generate_android_icons.py")
    for marker in ("CONTENT_BOX", "FOREGROUND_FIT", "mipmap-anydpi-v26"):
        if marker not in gen:
            issues.append(
                f"android icon generator is missing {marker!r}; the launcher "
                "emblem/name may be cropped by adaptive-icon masks again"
            )

    shot = _read(root / "scripts" / "ui_shot.py")
    if not shot:
        issues.append("scripts/ui_shot.py is missing; UI changes cannot be screenshot-verified at phone widths")
    else:
        for marker in ("360", "390", "430", "OVERFLOW_JS", "icon-sheet", "isOffscreenFixed"):
            if marker not in shot:
                issues.append(f"scripts/ui_shot.py is missing {marker!r}; the phone-width overflow check weakened")

    if css:
        core_tokens = ("--bg", "--panel", "--panel-2", "--surface", "--border", "--text", "--muted", "--accent")
        dark_vars = _first_vars(css)
        for tok in core_tokens:
            if tok not in dark_vars:
                issues.append(f"design token {tok} is not defined in ui/app.css :root")
        pages_vars = _first_vars(_read(ui / "zimil-pages.css"))
        for tok, val in pages_vars.items():
            if tok in dark_vars and dark_vars[tok] != val:
                issues.append(
                    f"design token {tok} drifted: app.css={dark_vars[tok]} vs zimil-pages.css={val} "
                    "(single source violated)"
                )

    if css:
        stage_bodies = [_norm(b) for b in _rule_bodies(css, "body.arena-clean #zimil-stage")]
        if stage_bodies and not any("94vw" in b or "100vw" in b for b in stage_bodies):
            issues.append(
                "#zimil-stage has no viewport-relative width guard (min(94vw, ...)); "
                "it can overflow narrow phones again"
            )

    if css:
        pairs: list[tuple[str, str, str, str]] = []
        for label, vars_ in (("dark", _first_vars(css)), ("light", _block_vars(css, "body.z-light"))):
            for fg_tok, bg_tok in (("--text", "--bg"), ("--text", "--panel"), ("--muted", "--bg"), ("--muted", "--panel")):
                if vars_.get(fg_tok) and vars_.get(bg_tok):
                    pairs.append((f"{label} {fg_tok} on {bg_tok}", vars_[fg_tok], vars_[bg_tok], label))
        banner_m = re.search(
            r'id="zimil-offline-banner"[^>]*style="([^"]+)"',
            _read(ui / "index.html"),
        )
        if banner_m:
            style = banner_m.group(1)
            fg_m = re.search(r"(?:^|;)color:(#[0-9a-fA-F]{3,6})", style)
            bg_m = re.search(r"background:(#[0-9a-fA-F]{3,6})", style)
            if fg_m and bg_m:
                pairs.append(("offline banner text", fg_m.group(1), bg_m.group(1), "banner"))
        for label, fg, bg, _theme in pairs:
            ratio = contrast_ratio(fg, bg)
            if ratio < 4.5:
                issues.append(
                    f"contrast too low for {label}: {fg} on {bg} = {ratio:.2f} (< 4.5 WCAG AA)"
                )

    workflow = _read(root / ".github" / "workflows" / "ui-shots.yml")
    if not workflow:
        issues.append(".github/workflows/ui-shots.yml is missing; screenshot verification would silently disappear")
    else:
        for marker in ("workflow_dispatch", "playwright install", "scripts/ui_shot.py", "upload-artifact"):
            if marker not in workflow:
                issues.append(f"ui-shots workflow is missing {marker!r}; screenshot verification weakened")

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
        "[OK] design audit passed: page links/assets, fetch coverage, health retry, composer wrap, "
        "avatar stack, icon safe-zone, tokens, contrast, screenshot harness"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
