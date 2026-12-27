#!/usr/bin/env python3
"""Generate Android launcher icons (`ic_launcher*.png`) from `ui/icon-512.png` during CI.

Record 28 (the owner home-screen review): the artwork itself is untouched, but the
old generator squeezed the whole 512px artwork into every density, so on
modern launchers the adaptive-icon mask cropped the ZiMiL wordmark and the
emblem looked small/dim. Now:
  * legacy + round icons use a tight crop of the artwork tile, so the emblem
    and the ZiMiL name fill more of the small launcher size;
  * the adaptive foreground contains only the emblem+name content, fitted
    inside the central safe zone on a transparent canvas (the system paints
    the brand background color behind it), so masks cannot clip the name;
  * explicit anydpi-v26 adaptive XML wires background color + foreground.

Uses ImageMagick `convert` or Pillow when available on GitHub Actions
`ubuntu-latest`, with a safe whole-image PNG fallback.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

DENSITIES = {
    "mipmap-mdpi": (48, 108),
    "mipmap-hdpi": (72, 162),
    "mipmap-xhdpi": (96, 216),
    "mipmap-xxhdpi": (144, 324),
    "mipmap-xxxhdpi": (192, 432),
}

# Fractions of the 512px source artwork. TILE_BOX trims the outer glow margin;
# CONTENT_BOX tightly frames the chrome emblem + ZiMiL wordmark inside the tile.
TILE_BOX = (0.07, 0.07, 0.93, 0.93)
CONTENT_BOX = (0.165, 0.155, 0.835, 0.815)
FOREGROUND_FIT = 0.72  # content width as a fraction of the adaptive canvas


def _px_box(size: tuple[int, int], box: tuple[float, float, float, float]) -> tuple[int, int, int, int]:
    w, h = size
    return (int(box[0] * w), int(box[1] * h), int(box[2] * w), int(box[3] * h))


def _crop_geometry(size: tuple[int, int], box: tuple[float, float, float, float]) -> tuple[int, int, int, int]:
    x0, y0, x1, y1 = _px_box(size, box)
    return (x1 - x0, y1 - y0, x0, y0)


def _run(cmd: list[str]) -> None:
    subprocess.run(cmd, check=True, capture_output=True, text=True)


def _generate_pil(src: Path, res: Path) -> None:
    from PIL import Image, ImageDraw, ImageFilter  # type: ignore

    im = Image.open(src).convert("RGBA")
    tile = im.crop(_px_box(im.size, TILE_BOX))
    content = im.crop(_px_box(im.size, CONTENT_BOX))
    for folder, (legacy_px, fg_px) in DENSITIES.items():
        d = res / folder
        d.mkdir(parents=True, exist_ok=True)
        legacy = tile.resize((legacy_px, legacy_px), Image.LANCZOS)
        legacy.save(d / "ic_launcher.png", format="PNG")
        legacy.save(d / "ic_launcher_round.png", format="PNG")

        # Adaptive foreground: emblem+name fitted inside the central safe zone.
        target_w = max(1, int(fg_px * FOREGROUND_FIT))
        target_h = max(1, round(target_w * content.height / max(1, content.width)))
        if target_h > int(fg_px * FOREGROUND_FIT):
            target_h = int(fg_px * FOREGROUND_FIT)
            target_w = max(1, round(target_h * content.width / max(1, content.height)))
        fg_content = content.resize((target_w, target_h), Image.LANCZOS)
        inset = max(2, int(min(target_w, target_h) * 0.05))
        mask = Image.new("L", (target_w, target_h), 0)
        ImageDraw.Draw(mask).rectangle(
            [inset, inset, target_w - inset - 1, target_h - inset - 1], fill=255
        )
        mask = mask.filter(ImageFilter.GaussianBlur(max(1.0, target_w * 0.015)))
        fg_content.putalpha(mask)
        canvas = Image.new("RGBA", (fg_px, fg_px), (0, 0, 0, 0))
        canvas.alpha_composite(
            fg_content,
            ((fg_px - target_w) // 2, (fg_px - target_h) // 2),
        )
        canvas.save(d / "ic_launcher_foreground.png", format="PNG")


def _generate_magick(src: Path, res: Path, magick: str) -> None:
    # Source is 512x512; geometry strings are computed from the fractions above.
    tile_w, tile_h, tile_x, tile_y = _crop_geometry((512, 512), TILE_BOX)
    cont_w, cont_h, cont_x, cont_y = _crop_geometry((512, 512), CONTENT_BOX)
    with tempfile.TemporaryDirectory() as tmp:
        tmpd = Path(tmp)
        for folder, (legacy_px, fg_px) in DENSITIES.items():
            d = res / folder
            d.mkdir(parents=True, exist_ok=True)
            crop = f"{tile_w}x{tile_h}+{tile_x}+{tile_y}"
            for name in ("ic_launcher.png", "ic_launcher_round.png"):
                _run([
                    magick, str(src), "-crop", crop, "+repage",
                    "-resize", f"{legacy_px}x{legacy_px}", str(d / name),
                ])

            target_w = max(1, int(fg_px * FOREGROUND_FIT))
            target_h = max(1, round(target_w * cont_h / max(1, cont_w)))
            if target_h > int(fg_px * FOREGROUND_FIT):
                target_h = int(fg_px * FOREGROUND_FIT)
                target_w = max(1, round(target_h * cont_w / max(1, cont_h)))
            inset = max(2, int(min(target_w, target_h) * 0.05))
            blur = max(1, round(target_w * 0.015))
            content_png = tmpd / "content.png"
            mask_png = tmpd / "mask.png"
            alpha_png = tmpd / "content_alpha.png"
            _run([
                magick, str(src), "-crop", f"{cont_w}x{cont_h}+{cont_x}+{cont_y}",
                "+repage", "-resize", f"{target_w}x{target_h}", str(content_png),
            ])
            _run([
                magick, "-size", f"{target_w}x{target_h}", "xc:black",
                "-fill", "white",
                "-draw", f"rectangle {inset},{inset} {target_w - inset - 1},{target_h - inset - 1}",
                "-blur", f"0x{blur}", str(mask_png),
            ])
            _run([
                magick, str(content_png), str(mask_png),
                "-alpha", "off", "-compose", "CopyOpacity", "-composite", str(alpha_png),
            ])
            _run([
                magick, "-size", f"{fg_px}x{fg_px}", "xc:none", str(alpha_png),
                "-gravity", "center", "-composite",
                str(d / "ic_launcher_foreground.png"),
            ])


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
        from PIL import Image  # type: ignore  # noqa: F401
        has_pil = True
    except Exception:
        has_pil = False

    magick = shutil.which("convert") or shutil.which("magick")
    if has_pil:
        _generate_pil(src, res)
    elif magick:
        _generate_magick(src, res, magick)
    else:
        # No renderer available: keep the previous safe whole-image behavior.
        for folder, (legacy_px, fg_px) in DENSITIES.items():
            d = res / folder
            d.mkdir(parents=True, exist_ok=True)
            for name, px in (
                ("ic_launcher.png", legacy_px),
                ("ic_launcher_round.png", legacy_px),
                ("ic_launcher_foreground.png", fg_px),
            ):
                shutil.copy2(src, d / name)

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

    # Explicit adaptive-icon wiring: brand background color + safe-zone foreground.
    adaptive_xml = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<adaptive-icon xmlns:android="http://schemas.android.com/apk/res/android">\n'
        '    <background android:drawable="@color/ic_launcher_background" />\n'
        '    <foreground android:drawable="@mipmap/ic_launcher_foreground" />\n'
        '</adaptive-icon>\n'
    )
    adaptive_dir = res / "mipmap-anydpi-v26"
    adaptive_dir.mkdir(parents=True, exist_ok=True)
    (adaptive_dir / "ic_launcher.xml").write_text(adaptive_xml, encoding="utf-8")
    (adaptive_dir / "ic_launcher_round.xml").write_text(adaptive_xml, encoding="utf-8")

    print(f"[OK] Generated ZiMiL Android launcher icons into {res}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
