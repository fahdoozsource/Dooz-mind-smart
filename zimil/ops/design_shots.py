"""Record 50 (owner): real screenshots for the design reviewer.

«مراجع التصميم» now gets eyes: when a headless Chromium is available
on the device, ZiMiL photographs its own running UI at phone, tablet
and desktop sizes; the audit then reports the actual pixel sizes and
flags broken/blank captures. Screenshot *content* analysis (what a
human sees) stays honest: pixel dimensions + file sanity today,
deeper visual critique is built on top of these captures later.

Everything degrades gracefully: no Chromium → an honest
``available: False`` with the structural audit carrying on alone.
The runner is injectable so tests never need a real browser.
"""

from __future__ import annotations

import shutil
import struct
import subprocess
import time
from pathlib import Path
from typing import Any, Callable

BROWSER_CANDIDATES = ("chromium", "chromium-browser", "google-chrome",
                      "google-chrome-stable", "chrome")
DEFAULT_SIZES = (("mobile", 414, 896), ("tablet", 834, 1112), ("desktop", 1366, 768))


def find_browser() -> str:
    for name in BROWSER_CANDIDATES:
        found = shutil.which(name)
        if found:
            return found
    return ""


def png_size(path: Path) -> tuple[int, int]:
    """(width, height) of a PNG from its IHDR chunk — no Pillow needed."""
    try:
        data = Path(path).read_bytes()[:33]
        if len(data) < 24 or data[:8] != b"\x89PNG\r\n\x1a\n":
            return (0, 0)
        width, height = struct.unpack(">II", data[16:24])
        return (int(width), int(height))
    except Exception:
        return (0, 0)


def _default_runner(browser: str, url: str, path: Path, width: int, height: int) -> bool:
    try:
        subprocess.run(
            [browser, "--headless=new", "--disable-gpu", "--no-sandbox",
             f"--screenshot={path}", f"--window-size={width},{height}",
             "--hide-scrollbars", "--virtual-time-budget=4000", url],
            timeout=45, check=False, capture_output=True)
        return path.exists() and path.stat().st_size > 0
    except Exception:
        return False


def capture_screenshots(base_url: str, out_dir: Path | str, *,
                        runner_fn: Callable[..., bool] | None = None,
                        sizes=DEFAULT_SIZES) -> dict[str, Any]:
    """Photograph the running UI at several sizes (best effort, honest)."""
    browser = find_browser()
    runner = runner_fn or _default_runner
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    shots: list[dict[str, Any]] = []
    problems: list[str] = []
    if not browser and runner_fn is None:
        return {"ok": False, "available": False, "tool": "",
                "shots": [], "problems": problems,
                "note_ar": ("لقطات الشاشة محتاجة متصفح كروم على الجهاز (chromium) — "
                            "من غيره مراجع التصميم بيكمل بالفحص البنيوي على الملفات.")}
    for name, w, h in sizes:
        path = out / f"shot-{name}.png"
        try:
            done = bool(runner(browser, str(base_url), path, int(w), int(h)))
        except Exception:
            done = False
        if not done or not path.exists():
            problems.append(f"لقطة {name} ({w}x{h}) ما اتاخدتش.")
            continue
        pw, ph = png_size(path)
        shots.append({"name": name, "path": str(path), "width": pw, "height": ph,
                      "size_bytes": path.stat().st_size})
        if (pw, ph) == (0, 0):
            problems.append(f"لقطة {name} مش ملف صورة سليم (PNG).")
    return {"ok": bool(shots), "available": True, "tool": browser or "injected-runner",
            "shots": shots, "problems": problems,
            "note_ar": (f"اتاخدت {len(shots)} لقطة حقيقية من الواجهة الشغالة."
                        if shots else "ما قدرتش آخد أي لقطة — راجع إن الـUI شغال والكروم مثبّت.")}


def shot_inventory(shots_dir: Path | str) -> dict[str, Any]:
    """Inventory existing captures (used by the audit report)."""
    base = Path(shots_dir)
    shots: list[dict[str, Any]] = []
    if base.exists():
        for p in sorted(base.glob("*.png")):
            w, h = png_size(p)
            try:
                size = p.stat().st_size
            except Exception:
                size = 0
            shots.append({"name": p.stem, "path": str(p), "width": w,
                          "height": h, "size_bytes": int(size)})
    return {"count": len(shots), "shots": shots, "at": time.time()}
