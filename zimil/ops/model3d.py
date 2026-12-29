"""Record 44 (owner asked about Sculta / sculta-3d): ZiMiL's 3D modeling
workshop tool.

Research verdict (Record 44): Sculta (wrong-nebula/sculta, npm
`sculta-3d`) is a headless pure-Rust 3D polyhedral modeling engine BUILT
FOR AI AGENTS — a tiny CLI + MCP server (~1.7MB native / 0.8MB WASM),
zero GPU, strict manifold booleans, exports GLB/STL/3MF/STEP + PNG/SVG
previews, and ships a Linux ARM64 native binary (Termux aarch64 works)
or runs instantly via `npx -y sculta-3d` with Node 18+. It is therefore
a STRONG fit to become a real ZiMiL capability: ZiMiL writes a
Sculta-Pipe script, runs it strictly, and hands back the model file +
preview — exactly like Blender headless but ~500x lighter and made for
agents. Stronger-for-agents alternatives were searched: none matched
its size + MCP + no-GPU combination for a phone.

This module is the honest wrapper: probe for the engine (native binary
or npx), run a script file strict, export mesh + preview. Nothing is
downloaded or installed silently — install runs through the trusted
tools radar with the owner's approval (install_hint below).
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Any, Callable

INSTALL_HINT_AR = ("عشان أشغّل ورشة النمذجة ثلاثية الأبعاد محتاج محرك Sculta. "
                   "ثبّته بموافقتك من Termux: "
                   "pkg install nodejs-lts -y ثم npx -y sculta-3d --version "
                   "(أو نزّل النسخة الأصلية sculta-linux-aarch64 من GitHub Releases).")

# A starter example ZiMiL can build on the first request (flanged plate).
EXAMPLE_SCRIPT = '''units("mm")
plate = box(40, 24, 6) | cut(cyl(5, 12))
'''


def probe(runner: Callable[..., Any] | None = None) -> dict[str, Any]:
    run = runner or subprocess.run
    native = shutil.which("sculta")
    node = shutil.which("node")
    npx = shutil.which("npx")
    version = ""
    if native:
        try:
            proc = run([native, "--version"], capture_output=True, text=True, timeout=20)
            version = str(getattr(proc, "stdout", "") or "").strip()[:80]
        except Exception:
            version = ""
    return {
        "native_binary": native or "",
        "node": node or "",
        "npx": npx or "",
        "available": bool(native or npx),
        "version": version,
        "install_hint_ar": INSTALL_HINT_AR,
        "engine_note_ar": ("Sculta: محرك نمذجة ثلاثي الأبعاد خفيف مصمم للوكلاء الأذكياء — "
                           "بلا GPU، تصدير GLB/STL/STEP، ومعاينة PNG. باحث عنه Record 44."),
    }


def build_model(script_text: str, out_stem: str | Path, *,
                fmt: str = "glb", render_png: bool = True,
                runner: Callable[..., Any] | None = None) -> dict[str, Any]:
    """Run one Sculta-Pipe script strictly and export the model (+preview).
    Returns honest ok/error with the exact engine output tail."""
    run = runner or subprocess.run
    info = probe(runner=run)
    if not info["available"]:
        return {"ok": False, "error_ar": INSTALL_HINT_AR, "probe": info}
    script_path = Path(str(out_stem) + ".sculta")
    script_path.parent.mkdir(parents=True, exist_ok=True)
    script_path.write_text(str(script_text or EXAMPLE_SCRIPT), encoding="utf-8")
    out_file = str(out_stem) + "." + fmt.lower()
    base = [info["native_binary"], "eval", "--strict", "--out", out_file]
    if render_png:
        base += ["--render", str(out_stem) + ".png"]
    base.append(str(script_path))
    if info["native_binary"]:
        cmd = base
    else:
        cmd = [info["npx"], "-y", "sculta-3d"] + base[1:]
    try:
        proc = run(cmd, capture_output=True, text=True, timeout=240)
    except Exception as exc:
        return {"ok": False, "error_ar": f"تشغيل المحرك وقع: {exc.__class__.__name__}",
                "probe": info}
    out = (getattr(proc, "stdout", "") or "") + (getattr(proc, "stderr", "") or "")
    produced = Path(out_file).exists()
    preview = Path(str(out_stem) + ".png").exists()
    if getattr(proc, "returncode", 1) == 0 and produced:
        return {"ok": True, "model_file": out_file, "preview_file": str(out_stem) + ".png" if preview else "",
                "engine_output": out.strip()[-1200:], "probe": info,
                "report_ar": f"✅ النموذج اتبنى بنجاح (strict) واتصدّر: {out_file}" + (f" + معاينة {out_stem}.png" if preview else "")}
    return {"ok": False, "model_file": out_file if produced else "",
            "engine_output": out.strip()[-1200:],
            "error_ar": "المحرك رجّع خطأ — دي رسالته الحرفية تحت، وبصلّح السكربت على أساسها.",
            "probe": info}
