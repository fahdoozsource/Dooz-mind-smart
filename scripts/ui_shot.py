#!/usr/bin/env python3
"""ZiMiL UI screenshot harness (record 29) — "ZiMiL's eyes" before delivery.

Captures the real UI at phone widths (360 / 390 / 430) and, with the
Playwright backend, also measures actual horizontal overflow in the rendered
layout (elements whose bounding box sticks out of the viewport), so future
design changes are verified against pixels, not impressions.

Backends:
  * playwright — full screenshots + overflow measurement.
      pip install playwright && playwright install chromium
  * binary (google-chrome / chromium CLI) — screenshots only; overflow
      measurement is reported as skipped, never faked.

With no --base-url it boots a throwaway local ZiMiL server (temp data dir,
ephemeral port) so it works from a bare checkout:
      python3 scripts/ui_shot.py
      python3 scripts/ui_shot.py --base-url http://127.0.0.1:8080 --widths 360,430

Exit codes: 0 = captured clean, 1 = overflow found, 2 = no usable browser.
Screenshots default to a temp dir (/tmp/zimil-shots) so the repo stays clean;
override with --out.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_WIDTHS = (360, 390, 430)
CHROME_CANDIDATES = (
    "google-chrome",
    "google-chrome-stable",
    "chromium",
    "chromium-browser",
    "chrome",
)

# Runs in the page: report viewport vs scroll width and any element whose
# rendered box sticks out of the viewport horizontally. Elements inside a
# deliberate horizontal scroll container are ignored (they can scroll).
OVERFLOW_JS = """() => {
  const vw = window.innerWidth;
  const inScroller = (el) => {
    let n = el.parentElement;
    while (n) {
      const ox = getComputedStyle(n).overflowX;
      if (ox === 'auto' || ox === 'scroll') return true;
      n = n.parentElement;
    }
    return false;
  };
  const bad = [];
  document.querySelectorAll('*').forEach((el) => {
    const r = el.getBoundingClientRect();
    if (r.width > 0 && (r.right > vw + 1 || r.left < -1) && !inScroller(el)) {
      bad.push({
        tag: el.tagName.toLowerCase(),
        cls: (el.className && el.className.baseVal !== undefined ? el.className.baseVal : String(el.className || '')).slice(0, 60),
        right: Math.round(r.right),
        left: Math.round(r.left),
        width: Math.round(r.width),
      });
    }
  });
  return {
    innerWidth: vw,
    scrollWidth: document.documentElement.scrollWidth,
    offenders: bad.slice(0, 20),
  };
}"""


def parse_widths(text: str) -> tuple[int, ...]:
    widths: list[int] = []
    for part in str(text).split(","):
        part = part.strip()
        if not part:
            continue
        w = int(part)
        if w < 240 or w > 1200:
            raise ValueError(f"width {w} out of supported range 240-1200")
        widths.append(w)
    if not widths:
        raise ValueError("at least one width is required")
    return tuple(widths)


def find_chrome(which=shutil.which) -> str | None:
    for name in CHROME_CANDIDATES:
        found = which(name)
        if found:
            return str(found)
    return None


def has_playwright(find_spec=importlib.util.find_spec) -> bool:
    try:
        return find_spec("playwright") is not None
    except Exception:
        return False


def choose_backend(requested: str, playwright_ok: bool, chrome_path: str | None) -> str | None:
    """Pure backend selection (unit-tested). Returns 'playwright' | 'binary' | None."""
    if requested == "playwright":
        return "playwright" if playwright_ok else None
    if requested == "binary":
        return "binary" if chrome_path else None
    if requested == "auto":
        if playwright_ok:
            return "playwright"
        if chrome_path:
            return "binary"
    return None


def start_local_server() -> tuple[object, str, Path]:
    """Boot a throwaway ZiMiL server; returns (server, base_url, tempdir)."""
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from web_app import create_server  # local import: heavy module

    tmp = Path(tempfile.mkdtemp(prefix="zimil-shot-"))
    server, _state = create_server(host="127.0.0.1", port=0, data_dir=tmp, load_env=False)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    time.sleep(0.3)
    port = server.server_address[1]
    return server, f"http://127.0.0.1:{port}/", tmp


def capture_playwright(base_url: str, widths: tuple[int, ...], out: Path) -> list[dict]:
    from playwright.sync_api import sync_playwright  # type: ignore

    results: list[dict] = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page()
            for w in widths:
                page.set_viewport_size({"width": w, "height": 844})
                page.goto(base_url, wait_until="load", timeout=20000)
                page.wait_for_timeout(700)
                shot = out / f"zimil-{w}w.png"
                page.screenshot(path=str(shot), full_page=True)
                overflow = page.evaluate(OVERFLOW_JS)
                results.append(
                    {
                        "width": w,
                        "screenshot": str(shot),
                        "backend": "playwright",
                        "innerWidth": overflow.get("innerWidth"),
                        "scrollWidth": overflow.get("scrollWidth"),
                        "offenders": overflow.get("offenders", []),
                    }
                )
        finally:
            browser.close()
    return results


def capture_binary(chrome: str, base_url: str, widths: tuple[int, ...], out: Path) -> list[dict]:
    results: list[dict] = []
    for w in widths:
        shot = out / f"zimil-{w}w.png"
        cmd = [
            chrome,
            "--headless=new",
            "--no-sandbox",
            "--disable-gpu",
            "--hide-scrollbars",
            f"--window-size={w},844",
            f"--screenshot={shot}",
            "--virtual-time-budget=10000",
            base_url,
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
        ok = shot.is_file() and shot.stat().st_size > 0
        results.append(
            {
                "width": w,
                "screenshot": str(shot),
                "backend": "binary",
                "captured": ok,
                "overflow": "skipped (CLI screenshot backend cannot measure layout; use playwright for measurement)",
                "stderr_tail": (proc.stderr or "")[-300:] if not ok else "",
            }
        )
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ZiMiL UI screenshot harness (phone widths + overflow)")
    parser.add_argument("--base-url", default="", help="UI base URL (default: boot a throwaway local server)")
    parser.add_argument("--widths", default="360,390,430", help="comma-separated viewport widths")
    parser.add_argument("--out", default="", help="screenshot output dir (default: /tmp/zimil-shots)")
    parser.add_argument("--backend", choices=("auto", "playwright", "binary"), default="auto")
    parser.add_argument("--json", action="store_true", help="print machine-readable JSON summary")
    args = parser.parse_args(list(sys.argv[1:]) if argv is None else argv)

    try:
        widths = parse_widths(args.widths)
    except ValueError as exc:
        print(f"[UI-SHOT] invalid --widths: {exc}", file=sys.stderr)
        return 2

    out = Path(args.out) if args.out else Path(tempfile.gettempdir()) / "zimil-shots"
    out.mkdir(parents=True, exist_ok=True)

    chrome = find_chrome()
    backend = choose_backend(args.backend, has_playwright(), chrome)
    if backend is None:
        print(
            "[UI-SHOT] no usable browser backend found.\n"
            "Install one of:\n"
            "  pip install playwright && playwright install chromium   (full: screenshots + overflow)\n"
            "  google-chrome / chromium present on PATH                (screenshots only)",
            file=sys.stderr,
        )
        return 2

    server = None
    base_url = args.base_url
    try:
        if not base_url:
            server, base_url, _tmp = start_local_server()
        if backend == "playwright":
            results = capture_playwright(base_url, widths, out)
        else:
            results = capture_binary(chrome or "", base_url, widths, out)
    except Exception as exc:  # server boot / browser launch problems
        print(f"[UI-SHOT] FAIL: {exc}", file=sys.stderr)
        return 2
    finally:
        if server is not None:
            server.shutdown()
            server.server_close()

    overflow_found = False
    for r in results:
        if r["backend"] == "playwright":
            offenders = r.get("offenders") or []
            scroll_bad = (r.get("scrollWidth") or 0) > (r.get("innerWidth") or 0) + 1
            if offenders or scroll_bad:
                overflow_found = True
            print(
                f"[UI-SHOT] {r['width']}w backend=playwright innerWidth={r.get('innerWidth')} "
                f"scrollWidth={r.get('scrollWidth')} offenders={len(offenders)} shot={r['screenshot']}"
            )
            for o in offenders[:5]:
                print(f"           overflow: <{o.get('tag')}> .{o.get('cls')} right={o.get('right')} left={o.get('left')}")
        else:
            ok = bool(r.get("captured"))
            if not ok:
                overflow_found = True
            print(f"[UI-SHOT] {r['width']}w backend=binary captured={ok} shot={r['screenshot']} overflow=skipped")
            if not ok and r.get("stderr_tail"):
                print(f"           chrome: {r['stderr_tail'].strip()[-200:]}")

    if args.json:
        print(json.dumps({"backend": backend, "base_url": base_url, "results": results}, ensure_ascii=False, indent=2))

    if overflow_found:
        print("[UI-SHOT] FAIL: horizontal overflow detected (see offenders above)")
        return 1
    print(f"[UI-SHOT] OK: screenshots in {out} (backend={backend})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
