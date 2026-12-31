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
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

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
      if (ox === 'auto' || ox === 'scroll' || ox === 'hidden' || ox === 'clip') return true;
      n = n.parentElement;
    }
    return false;
  };
  const isHidden = (el) => {
    let n = el;
    while (n && n !== document.documentElement) {
      const cs = getComputedStyle(n);
      if (cs.display === 'none' || cs.visibility === 'hidden') return true;
      if (parseFloat(cs.opacity || '1') === 0) return true;
      n = n.parentElement;
    }
    return false;
  };
  // Record 30 fix: closed drawers/panels are position:fixed and transformed
  // fully off-screen on purpose (translateX(105%) etc.). Their children are
  // not UI overflow — skip anything inside a fixed ancestor whose own box
  // sits entirely outside the viewport horizontally.
  const isOffscreenFixed = (el) => {
    let n = el;
    while (n && n !== document.documentElement) {
      const cs = getComputedStyle(n);
      if (cs.position === 'fixed') {
        const r = n.getBoundingClientRect();
        return r.width > 0 && (r.right <= 0 || r.left >= vw);
      }
      n = n.parentElement;
    }
    return false;
  };
  const bad = [];
  document.querySelectorAll('*').forEach((el) => {
    const r = el.getBoundingClientRect();
    if (r.width === 0) return;
    if (r.right <= vw + 1 && r.left >= -1) return;
    if (inScroller(el) || isHidden(el) || isOffscreenFixed(el)) return;
    bad.push({
      tag: el.tagName.toLowerCase(),
      cls: (el.className && el.className.baseVal !== undefined ? el.className.baseVal : String(el.className || '')).slice(0, 60),
      right: Math.round(r.right),
      left: Math.round(r.left),
      width: Math.round(r.width),
    });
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


def start_local_server() -> tuple[object, str, Path, str | None]:
    """Boot a throwaway server in guest mode; returns server, URL, tempdir, prior token."""
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from web_app import create_server  # local import: heavy module

    # A fresh database with no owner normally enters local-open owner mode.
    # Set a disposable token so the unauthenticated /hq capture really tests
    # the guest 403 boundary; the owner-HQ pass later logs in through setup.
    previous_token = os.environ.get("DOOZ_ACCESS_TOKEN")
    os.environ["DOOZ_ACCESS_TOKEN"] = "ui-shot-guest-boundary-token"
    tmp = Path(tempfile.mkdtemp(prefix="zimil-shot-"))
    try:
        server, _state = create_server(host="127.0.0.1", port=0, data_dir=tmp, load_env=False)
    except Exception:
        if previous_token is None:
            os.environ.pop("DOOZ_ACCESS_TOKEN", None)
        else:
            os.environ["DOOZ_ACCESS_TOKEN"] = previous_token
        raise
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    time.sleep(0.3)
    port = server.server_address[1]
    return server, f"http://127.0.0.1:{port}/", tmp, previous_token


def capture_playwright(base_url: str, widths: tuple[int, ...], out: Path, owner_hq: bool = False) -> list[dict]:
    from playwright.sync_api import sync_playwright  # type: ignore

    # Public surfaces are captured individually; /hq is owner-only and is
    # checked separately as a 403 boundary in the isolated unauthenticated run.
    routes = (
        ("/", "home"),
        ("/hub", "hub"),
        ("/analyze-me", "analyze-me"),
        ("/coaches", "coaches"),
        ("/hq", "hq"),
        ("/logic-lab", "logic-lab"),
        ("/terms", "terms"),
    )
    results: list[dict] = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            args=[
                "--enable-webgl",
                "--ignore-gpu-blocklist",
                "--use-gl=angle",
                "--use-angle=swiftshader",
                "--enable-unsafe-swiftshader",
            ]
        )
        try:
            page = browser.new_page()
            # Verify the real server exposes every stylesheet/script used by
            # the pages, including the owner-only HQ assets (whose page itself
            # is intentionally 403 in this unauthenticated screenshot run).
            required_assets = (
                "/app.css", "/app.js", "/zimil-v2.js", "/zimil-avatar.js",
                "/v250-hub.js", "/zimil-pages.css", "/zimil-design-v4.css",
                "/hq-immersive.css", "/hq-immersive.js", "/three.module.min.js",
            )
            for asset in required_assets:
                response = page.request.get(base_url.rstrip("/") + asset, timeout=10000)
                expected = "text/css" if asset.endswith(".css") else "javascript"
                content_type = response.headers.get("content-type", "")
                if not response.ok or expected not in content_type:
                    raise RuntimeError(
                        f"UI asset failed: {asset} status={response.status} "
                        f"content-type={content_type!r}"
                    )
            for w in widths:
                page.set_viewport_size({"width": w, "height": 844})
                for route, slug in routes:
                    page.goto(base_url.rstrip("/") + route, wait_until="load", timeout=20000)
                    page.wait_for_timeout(500)
                    if route == "/hq":
                        # The guest HQ page is intentionally owner-gated. Do not
                        # capture its transient "connecting" state before the
                        # API's 403 response reveals the locked-state UI.
                        page.wait_for_function(
                            "() => { const locked = document.querySelector('#locked'); "
                            "const main = document.querySelector('#main'); "
                            "return (!!locked && !locked.hidden) || (!!main && !main.hidden); }",
                            timeout=5000,
                        )
                    if route == "/hub":
                        # Guest users receive an owner-only response for daily
                        # priorities; wait until the page replaces its loading copy.
                        page.wait_for_function(
                            "() => { const el = document.querySelector('#daily-goals-out'); "
                            "return !!el && !el.textContent.includes('جاري قراءة'); }",
                            timeout=5000,
                        )
                    if route == "/":
                        # The isolated first-run data directory can show the one-time
                        # assistant-name choice. Dismiss it so the screenshot shows
                        # the usable workspace rather than an onboarding overlay.
                        name_choice = page.locator("#zimil-name-main")
                        try:
                            name_choice.wait_for(state="visible", timeout=3000)
                            name_choice.click(timeout=2000)
                            page.wait_for_timeout(500)
                        except Exception:
                            # Returning/authenticated sessions have no name prompt.
                            pass
                    shot = out / f"zimil-{slug}-{w}w.png"
                    page.screenshot(path=str(shot), full_page=True)
                    overflow = page.evaluate(OVERFLOW_JS)
                    results.append(
                        {
                            "route": route,
                            "width": w,
                            "screenshot": str(shot),
                            "backend": "playwright",
                            "innerWidth": overflow.get("innerWidth"),
                            "scrollWidth": overflow.get("scrollWidth"),
                            "offenders": overflow.get("offenders", []),
                        }
                    )

            if owner_hq:
                # This mode is restricted by main() to the throwaway local
                # server. Never bootstrap an owner on a caller-supplied URL.
                setup = page.evaluate(
                    """async () => {
                        const response = await fetch("/api/auth/setup", {
                            method: "POST",
                            headers: {"Content-Type": "application/json"},
                            body: JSON.stringify({
                                username: "ui-shot-owner",
                                password: "UiShot-owner-2026!"
                            })
                        });
                        return {status: response.status, body: await response.json()};
                    }"""
                )
                if setup["status"] != 200:
                    raise RuntimeError(f"isolated owner setup failed: HTTP {setup['status']}")
                for w in widths:
                    page.set_viewport_size({"width": w, "height": 844})
                    hq_console_errors: list[str] = []
                    def _capture_hq_console(msg: Any) -> None:
                        if msg.type == "error":
                            hq_console_errors.append(msg.text[:500])
                    page.on("console", _capture_hq_console)
                    response = page.goto(base_url.rstrip("/") + "/hq", wait_until="load", timeout=20000)
                    if response is None or response.status != 200:
                        raise RuntimeError(f"authenticated owner HQ failed at {w}px")
                    page.locator("#hq-immersive").wait_for(state="visible", timeout=5000)
                    if not page.locator(".hq3d-detail").evaluate("(el) => el.hidden"):
                        raise RuntimeError("HQ character detail panel must stay hidden until a character is selected")
                    page.wait_for_function(
                        "() => { const loading = document.querySelector('#hq-immersive .hq3d-loading'); return !!loading && loading.hidden; }",
                        timeout=20000,
                    )
                    # The scene marks the loading panel hidden immediately after building the
                    # WebGL scene, just before the first animation frame. Wait for two
                    # frames so screenshots capture rendered pixels, not the empty canvas.
                    page.evaluate(
                        "() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))"
                    )
                    page.wait_for_function(
                        "() => { const root = document.querySelector('#hq-immersive'); "
                        "const canvas = root?.querySelector('.hq3d-canvas'); "
                        "const fallback = root?.querySelector('.hq3d-fallback'); "
                        "return (!!canvas && !canvas.hidden && canvas.width > 0 && canvas.height > 0) "
                        "|| (!!fallback && !fallback.hidden); }",
                        timeout=10000,
                    )
                    scene_mode = page.evaluate(
                        "() => document.querySelector('#hq-immersive .hq3d-canvas')?.hidden ? 'fallback' : 'webgl'"
                    )
                    scene_message = page.evaluate(
                        "() => { const root = document.querySelector('#hq-immersive'); "
                        "const loading = root?.querySelector('.hq3d-loading'); "
                        "return root?.dataset.hq3dFallbackReason || (loading && !loading.hidden ? loading.textContent : ''); }"
                    )
                    webgl_available = page.evaluate(
                        "() => { const c = document.createElement('canvas'); return !!(c.getContext('webgl2') || c.getContext('webgl')); }"
                    )
                    page.remove_listener("console", _capture_hq_console)
                    if webgl_available and scene_mode != "webgl":
                        raise RuntimeError(f"WebGL is available but HQ scene fell back at {w}px: {scene_message}")
                    shot = out / f"zimil-hq-owner-{w}w.png"
                    page.screenshot(path=str(shot), full_page=True)
                    overflow = page.evaluate(OVERFLOW_JS)
                    results.append(
                        {
                            "route": "/hq-owner",
                            "width": w,
                            "screenshot": str(shot),
                            "backend": "playwright",
                            "scene_mode": scene_mode,
                            "scene_message": scene_message,
                            "console_errors": hq_console_errors,
                            "innerWidth": overflow.get("innerWidth"),
                            "scrollWidth": overflow.get("scrollWidth"),
                            "offenders": overflow.get("offenders", []),
                        }
                    )

                # Force WebGL context creation to fail in a separate page to
                # exercise the real 2D/HTML fallback even on GPU-capable CI.
                fallback_page = page.context.new_page()
                fallback_page.set_viewport_size({"width": 390, "height": 844})
                fallback_page.add_init_script(
                    """(() => {
                        const original = HTMLCanvasElement.prototype.getContext;
                        HTMLCanvasElement.prototype.getContext = function(type, ...args) {
                            if (["webgl", "webgl2", "experimental-webgl"].includes(String(type).toLowerCase())) {
                                return null;
                            }
                            return original.call(this, type, ...args);
                        };
                    })();"""
                )
                fallback_response = fallback_page.goto(
                    base_url.rstrip("/") + "/hq", wait_until="load", timeout=20000
                )
                if fallback_response is None or fallback_response.status != 200:
                    raise RuntimeError("authenticated HQ fallback page failed to load")
                fallback_page.wait_for_function(
                    "() => { const root = document.querySelector('#hq-immersive'); "
                    "const canvas = root?.querySelector('.hq3d-canvas'); "
                    "const fallback = root?.querySelector('.hq3d-fallback'); "
                    "const loading = root?.querySelector('.hq3d-loading'); "
                    "return !!root && !!canvas && !!fallback && !!loading "
                    "&& canvas.hidden && !fallback.hidden && loading.hidden; }",
                    timeout=15000,
                )
                fallback_shot = out / "zimil-hq-owner-fallback-390w.png"
                fallback_page.screenshot(path=str(fallback_shot), full_page=True)
                fallback_overflow = fallback_page.evaluate(OVERFLOW_JS)
                results.append(
                    {
                        "route": "/hq-owner-fallback",
                        "width": 390,
                        "screenshot": str(fallback_shot),
                        "backend": "playwright",
                        "scene_mode": "fallback",
                        "scene_message": fallback_page.locator(".hq3d-loading").text_content() or "",
                        "innerWidth": fallback_overflow.get("innerWidth"),
                        "scrollWidth": fallback_overflow.get("scrollWidth"),
                        "offenders": fallback_overflow.get("offenders", []),
                    }
                )
                fallback_page.close()
        finally:
            browser.close()
    return results


def capture_binary(chrome: str, base_url: str, widths: tuple[int, ...], out: Path) -> list[dict]:
    routes = (
        ("/", "home"),
        ("/hub", "hub"),
        ("/analyze-me", "analyze-me"),
        ("/coaches", "coaches"),
        ("/hq", "hq"),
        ("/logic-lab", "logic-lab"),
        ("/terms", "terms"),
    )
    results: list[dict] = []
    for w in widths:
        for route, slug in routes:
            shot = out / f"zimil-{slug}-{w}w.png"
            cmd = [
                chrome,
                "--headless=new",
                "--no-sandbox",
                "--disable-gpu",
                "--hide-scrollbars",
                f"--window-size={w},844",
                f"--screenshot={shot}",
                "--virtual-time-budget=10000",
                base_url.rstrip("/") + route,
            ]
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
            ok = shot.is_file() and shot.stat().st_size > 0
            results.append(
                {
                    "route": route,
                    "width": w,
                    "screenshot": str(shot),
                    "backend": "binary",
                    "captured": ok,
                    "overflow": "skipped (CLI screenshot backend cannot measure layout; use playwright for measurement)",
                    "stderr_tail": (proc.stderr or "")[-300:] if not ok else "",
                }
            )
    return results


def build_icon_sheet(out: Path) -> Path:
    """Record 30: render launcher-icon previews at real display sizes.

    Runs the Android icon generator into a temp tree and composites a contact
    sheet: adaptive foreground on the brand background (large preview + 96dp)
    and legacy tiles (large + true 48dp), so name/emblem legibility at home-
    screen size is checked visually before an APK build. Uses Pillow when
    available, else ImageMagick montage; raises RuntimeError otherwise.
    """
    out.mkdir(parents=True, exist_ok=True)
    sheet_path = out / "icon-sheet.png"
    with tempfile.TemporaryDirectory(prefix="zimil-icons-") as td:
        work = Path(td)
        (work / "scripts").mkdir(parents=True)
        (work / "ui").mkdir(parents=True)
        res = work / "android" / "android" / "app" / "src" / "main" / "res"
        res.mkdir(parents=True)
        shutil.copy2(ROOT / "scripts" / "generate_android_icons.py", work / "scripts" / "generate_android_icons.py")
        shutil.copy2(ROOT / "ui" / "icon-512.png", work / "ui" / "icon-512.png")
        proc = subprocess.run(
            [sys.executable, str(work / "scripts" / "generate_android_icons.py")],
            capture_output=True, text=True, timeout=300,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"icon generator failed: {(proc.stderr or proc.stdout)[-300:]}")
        fg_big = res / "mipmap-xxxhdpi" / "ic_launcher_foreground.png"
        fg_small = res / "mipmap-mdpi" / "ic_launcher_foreground.png"
        legacy48 = res / "mipmap-mdpi" / "ic_launcher.png"
        for needed in (fg_big, fg_small, legacy48):
            if not needed.is_file():
                raise RuntimeError(f"generated icon missing: {needed.name}")

        try:
            from PIL import Image  # type: ignore
        except Exception:
            Image = None  # type: ignore
        if Image is not None:
            brand = (8, 19, 29, 255)
            grey = (52, 52, 52, 255)

            def _cell(path: Path, size: int, flatten: bool) -> Image.Image:
                im = Image.open(path).convert("RGBA").resize((size, size), Image.LANCZOS)
                if flatten:
                    bg = Image.new("RGBA", (size, size), brand)
                    bg.alpha_composite(im)
                    return bg
                return im

            cells = [
                _cell(fg_big, 152, True),
                _cell(legacy48, 152, False),
                _cell(fg_small, 96, True),
                _cell(legacy48, 48, False),
            ]
            sheet = Image.new("RGBA", (152 * 2 + 96 + 48 + 40, 168), grey)
            x = 8
            for cell in cells:
                y = (168 - cell.height) // 2
                sheet.alpha_composite(cell, (x, y))
                x += cell.width + 8
            sheet.save(sheet_path, format="PNG")
            return sheet_path

        montage = shutil.which("montage") or shutil.which("magick")
        convert = shutil.which("convert") or shutil.which("magick")
        if not montage or not convert:
            raise RuntimeError("icon sheet needs Pillow or ImageMagick (montage/convert) installed")
        cells_dir = work / "cells"
        cells_dir.mkdir()
        def _magick(args: list[str]) -> None:
            proc2 = subprocess.run(args, capture_output=True, text=True, timeout=120)
            if proc2.returncode != 0:
                raise RuntimeError(f"icon sheet imaging failed: {(proc2.stderr or '')[-200:]}")
        _magick([convert, str(fg_big), "-background", "#08131D", "-flatten", "-resize", "152x152", str(cells_dir / "c1.png")])
        _magick([convert, str(legacy48), "-resize", "152x152", str(cells_dir / "c2.png")])
        _magick([convert, str(fg_small), "-background", "#08131D", "-flatten", "-resize", "96x96", str(cells_dir / "c3.png")])
        _magick([convert, str(legacy48), "-resize", "48x48", str(cells_dir / "c4.png")])
        _magick([montage, str(cells_dir / "c1.png"), str(cells_dir / "c2.png"), str(cells_dir / "c3.png"), str(cells_dir / "c4.png"), "-tile", "4x1", "-geometry", "+6+6", "-background", "#343434", str(sheet_path)])
        return sheet_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ZiMiL UI screenshot harness (phone widths + overflow)")
    parser.add_argument("--base-url", default="", help="UI base URL (default: boot a throwaway local server)")
    parser.add_argument("--widths", default="360,390,430", help="comma-separated viewport widths")
    parser.add_argument("--out", default="", help="screenshot output dir (default: /tmp/zimil-shots)")
    parser.add_argument("--backend", choices=("auto", "playwright", "binary"), default="auto")
    parser.add_argument("--json", action="store_true", help="print machine-readable JSON summary")
    parser.add_argument("--owner-hq", action="store_true", help="also capture owner HQ on the throwaway local server only")
    parser.add_argument("--icons", action="store_true", help="build the 48dp/96dp launcher-icon preview sheet only (icon-sheet.png)")
    args = parser.parse_args(list(sys.argv[1:]) if argv is None else argv)

    try:
        widths = parse_widths(args.widths)
    except ValueError as exc:
        print(f"[UI-SHOT] invalid --widths: {exc}", file=sys.stderr)
        return 2

    out = Path(args.out) if args.out else Path(tempfile.gettempdir()) / "zimil-shots"
    out.mkdir(parents=True, exist_ok=True)


    if args.icons:
        try:
            sheet = build_icon_sheet(out)
        except Exception as exc:
            print(f"[UI-SHOT] icon sheet failed: {exc}", file=sys.stderr)
            return 2
        print(f"[UI-SHOT] icon sheet: {sheet}")
        return 0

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
    previous_access_token = None
    restore_access_token = False
    try:
        if args.owner_hq and base_url:
            raise ValueError("--owner-hq is allowed only with the throwaway local server; omit --base-url")
        if not base_url:
            server, base_url, _tmp, previous_access_token = start_local_server()
            restore_access_token = True
        if backend == "playwright":
            results = capture_playwright(base_url, widths, out, owner_hq=args.owner_hq)
        else:
            results = capture_binary(chrome or "", base_url, widths, out)
    except Exception as exc:  # server boot / browser launch problems
        print(f"[UI-SHOT] FAIL: {exc}", file=sys.stderr)
        return 2
    finally:
        if server is not None:
            server.shutdown()
            server.server_close()
        if restore_access_token:
            if previous_access_token is None:
                os.environ.pop("DOOZ_ACCESS_TOKEN", None)
            else:
                os.environ["DOOZ_ACCESS_TOKEN"] = previous_access_token


    try:
        (out / "overflow-report.json").write_text(
            json.dumps(results, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
        )
    except Exception:
        pass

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
                print(f"::error::UI_OVERFLOW width={r['width']} <{o.get('tag')}> .{o.get('cls')} right={o.get('right')} left={o.get('left')}")
                print(f"           overflow: <{o.get('tag')}> .{o.get('cls')} right={o.get('right')} left={o.get('left')}")
        else:
            ok = bool(r.get("captured"))
            if not ok:
                overflow_found = True
            print(f"[UI-SHOT] {r['width']}w backend=binary captured={ok} shot={r['screenshot']} overflow=skipped")
            if not ok and r.get("stderr_tail"):
                print(f"           chrome: {r['stderr_tail'].strip()[-200:]}")

    if overflow_found:
        print(f"::error::UI_OVERFLOW_SUMMARY backend={backend} — see UI_OVERFLOW lines above and overflow-report.json artifact")

    if args.json:
        print(json.dumps({"backend": backend, "base_url": base_url, "results": results}, ensure_ascii=False, indent=2))

    if overflow_found:
        print("[UI-SHOT] FAIL: horizontal overflow detected (see offenders above)")
        return 1
    print(f"[UI-SHOT] OK: screenshots in {out} (backend={backend})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
