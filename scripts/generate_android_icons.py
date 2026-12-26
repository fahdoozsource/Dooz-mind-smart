#!/usr/bin/env python3
"""Generate Android launcher icons (`ic_launcher*.png`) from `ui/icon-512.png` during CI.

Fixes the missing ZiMiL emblem on the Android APK installer screen (uses ImageMagick `convert`
or Pillow when available on GitHub Actions `ubuntu-latest`, with safe PNG fallback).
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

DENSITIES = {
    "mipmap-mdpi": (48, 108),
    "mipmap-hdpi": (72, 162),
    "mipmap-xhdpi": (96, 216),
    "mipmap-xxhdpi": (144, 324),
    "mipmap-xxxhdpi": (192, 432),
}


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    src = root / "ui" / "icon-512.png"
    res = root / "android" / "android" / "app" / "src" / "main" / "res"
    if not src.is_file():
        print(f"[WARN] Source icon not found: {src}", file=sys.stderr)
        return 1
    if not res.is_dir():
        print(f"[WARN] Android res directory not found yet: {res}", file=sys.stderr)
        return 1

    has_pil = False
    try:
        from PIL import Image  # type: ignore
        has_pil = True
    except Exception:
        has_pil = False

    magick = shutil.which("convert") or shutil.which("magick")
    for folder, (legacy_px, fg_px) in DENSITIES.items():
        d = res / folder
        d.mkdir(parents=True, exist_ok=True)
        for name, px in (
            ("ic_launcher.png", legacy_px),
            ("ic_launcher_round.png", legacy_px),
            ("ic_launcher_foreground.png", fg_px),
        ):
            out = d / name
            if has_pil:
                from PIL import Image  # type: ignore
                im = Image.open(src).convert("RGBA").resize((px, px), Image.LANCZOS)
                im.save(out, format="PNG")
            elif magick:
                cmd = [magick, str(src), "-resize", f"{px}x{px}", str(out)]
                subprocess.run(cmd, check=True)
            else:
                shutil.copy2(src, out)

    # Set calm slate-cerulean adaptive background matching ZiMiL balanced sky-blue branding
    bg_xml = res / "values" / "ic_launcher_background.xml"
    bg_xml.parent.mkdir(parents=True, exist_ok=True)
    bg_xml.write_text(
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<resources>\n'
        '    <color name="ic_launcher_background">#08131D</color>\n'
        '    <color name="zimil_sky_primary">#339EC9</color>\n'
        '    <color name="zimil_sky_deep">#247FA5</color>\n'
        '    <color name="zimil_eg_red">#CE1126</color>\n'
        '    <color name="zimil_eg_white">#F1F5F9</color>\n'
        '    <color name="zimil_eg_black">#0B0E14</color>\n'
        '</resources>\n',
        encoding="utf-8",
    )
    print(f"[OK] Generated ZiMiL Android launcher icons into {res}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
