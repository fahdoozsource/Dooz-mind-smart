"""Record 45 (owner directive): the LIVING 3D COMPANY built with Sculta.

The owner asked: use Sculta to make the live company better and more
precise — see the agents as PERSONS in 3D, organized at their desks,
watch them live, control/inspect, and click any person to see his
shape, task, status and evaluation anytime.

This module generates a deterministic Sculta script of the office:
floor, meeting table, and one distinct person per employee at his own
desk (desk, chair, monitor, body, head — heights vary per person),
then runs the real Sculta engine (native binary or `npx sculta-3d`)
to produce office.glb (interactive 3D, node names = eNN_<part>) and
office.png (a rendered poster that works even offline).

Honest limits, stated plainly:
  - Sculta builds STATIC geometry (it is a modeling engine, not an
    animation engine). Life/motion in the UI comes from the live
    status layer (working/idle states from company.snapshot()) shown
    alongside the 3D scene; persons do not walk with skeletal motion.
  - The GLB has no per-person materials/colors (Sculta geometry only);
    the UI colors each employee by his roster color.
"""

from __future__ import annotations

import hashlib
import shutil
import subprocess
import threading
import time
from typing import Any, Callable

from zimil.core.config import DATA_DIR

_DIR = DATA_DIR / "company3d"
_SCRIPT = _DIR / "office.sculta"
_GLB = _DIR / "office.glb"
_PNG = _DIR / "office.png"
_META = _DIR / "office.json"
_LOCK = threading.Lock()

COLS = 5
ROW_DY = 44.0
COL_DX = 48.0


def _layout(count: int) -> list[tuple[int, int]]:
    rows = (count + COLS - 1) // COLS
    out: list[tuple[int, int]] = []
    for i in range(count):
        out.append((i % COLS, i // COLS))
    return out, rows


def office_script(employees: list[dict[str, Any]]) -> str:
    """Deterministic Sculta script: one distinct person per desk."""
    lines = ['units("mm")']
    positions, rows = _layout(len(employees))
    width = COLS * COL_DX + 30.0
    depth = rows * ROW_DY + 40.0
    lines.append(f"floor = box({width:.0f}, {depth:.0f}, 3, at=(0, 0, -1.5))")
    lines.append(f"backwall = box({width:.0f}, 3, 30, at=(0, {depth/2:.0f}, 15))")
    # long meeting table at the front (the captain reviews work here)
    lines.append(f"table = box(90, 22, 3, at=(0, {-depth/2 + 18:.0f}, 9)) "
                 f"| union(box(4, 18, 9, at=(-40, {-depth/2 + 18:.0f}, 4.5))) "
                 f"| union(box(4, 18, 9, at=(40, {-depth/2 + 18:.0f}, 4.5)))")
    for idx, emp in enumerate(employees):
        col, row = positions[idx]
        x = (col - (COLS - 1) / 2.0) * COL_DX
        y = ((rows - 1) / 2.0 - row) * ROW_DY
        # distinct person: height/head vary deterministically per employee
        body_h = 15.0 + (idx % 5)              # 15..19
        head_r = 3.6 + (idx % 4) * 0.2         # 3.6..4.2
        seat_z = 6.0
        lines.append(
            f"e{idx:02d}_desk = box(24, 12, 2, at=({x:.0f}, {y:.0f}, 9)) "
            f"| union(box(2, 10, 9, at=({x-10:.0f}, {y:.0f}, 4.5))) "
            f"| union(box(2, 10, 9, at=({x+10:.0f}, {y:.0f}, 4.5)))"
        )
        lines.append(
            f"e{idx:02d}_chair = box(10, 10, 2, at=({x:.0f}, {y-11:.0f}, {seat_z-1:.0f})) "
            f"| union(box(10, 2, 12, at=({x:.0f}, {y-15:.0f}, {seat_z+5:.0f})))"
        )
        lines.append(f"e{idx:02d}_monitor = box(12, 1.5, 8, at=({x:.0f}, {y+3:.0f}, 14))")
        lines.append(
            f"e{idx:02d}_person = union([cyl(4, {body_h:.0f}, at=({x:.0f}, {y-9:.0f}, {seat_z + body_h/2:.1f})), "
            f"sphere({head_r:.1f}, at=({x:.0f}, {y-9:.0f}, {seat_z + body_h + head_r:.1f}))])"
        )
    # plants in the corners (life!)
    for j, (px, py) in enumerate([(-width/2+12, depth/2-12), (width/2-12, depth/2-12),
                                  (-width/2+12, -depth/2+12), (width/2-12, -depth/2+12)]):
        lines.append(f"plant{j} = cyl(4, 8, at=({px:.0f}, {py:.0f}, 4)) "
                     f"| union(sphere(6, at=({px:.0f}, {py:.0f}, 13)))")
    parts = ["floor", "backwall", "table"] + [f"plant{j}" for j in range(4)]
    for idx in range(len(employees)):
        parts += [f"e{idx:02d}_desk", f"e{idx:02d}_chair", f"e{idx:02d}_monitor", f"e{idx:02d}_person"]
    lines.append("scene = " + parts[0] + "".join(f" | union({p})" for p in parts[1:]))
    return "\n".join(lines) + "\n"


def script_hash(script: str) -> str:
    return hashlib.sha256(script.encode("utf-8")).hexdigest()[:16]


def _runner_cmd() -> list[str] | None:
    if shutil.which("sculta-3d"):
        return ["sculta-3d"]
    if shutil.which("npx"):
        return ["npx", "-y", "sculta-3d"]
    return None


def _meta() -> dict[str, Any]:
    try:
        import json

        data = json.loads(_META.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def status() -> dict[str, Any]:
    """Cached build status (never triggers a build)."""
    meta = _meta()
    built = bool(meta.get("hash")) and (_GLB.exists() or _PNG.exists())
    return {
        "ok": True,
        "available": built,
        "runner": meta.get("runner") or ("sculta-3d" if shutil.which("sculta-3d") else ("npx sculta-3d" if shutil.which("npx") else None)),
        "glb_url": "/media/company3d/office.glb" if _GLB.exists() else "",
        "png_url": "/media/company3d/office.png" if _PNG.exists() else "",
        "built_at": meta.get("built_at"),
        "employees": meta.get("employees", 0),
        "engine": "Sculta (strict manifold CSG) — المشهد الحقيقي مبني بمحرك Sculta",
        "note_ar": ("الشركة ثلاثية الأبعاد جاهزة: دوّر المشهد واسحب أي موظف لمعرفة تفاصيله. "
                    "Sculta بيبني الشكل الحقيقي (ثابت هندسيًا)، وحركة الشغل (شغال/جاهز) بتظهر من الحالة الحية جنب المشهد."
                    if built else
                    "لسه ما اتبنتش الشركة ثلاثية الأبعاد على الجهاز ده — دوس «ابنِ الشركة 3D بـ Sculta» وأنا أبنيها فورًا (محرك Sculta عبر npx، محتاج نود زي ما عندك في Termux)."),
    }


def build_office(*, runner_fn: Callable[..., Any] | None = None,
                 timeout: float = 240.0) -> dict[str, Any]:
    """Generate the script from the LIVE roster and run Sculta for real.
    Cached by script hash — rebuilt only when the office changes."""
    from zimil.ops import company as _company

    employees = _company.snapshot().get("employees") or []
    script = office_script(employees)
    shash = script_hash(script)
    meta = _meta()
    if meta.get("hash") == shash and (_GLB.exists() or _PNG.exists()):
        return {**status(), "cached": True}
    cmd = _runner_cmd()
    if runner_fn is None and cmd is None:
        return {"ok": False, "available": False,
                "error_ar": "لا sculta-3d ولا npx على الجهاز — ثبّت Node.js (عندك أصلًا في Termux) أو نفّذ: npm i -g sculta-3d",
                "note_ar": "الشركة ثلاثية الأبعاد محتاجة محرك Sculta — الجهاز مش لاقيه حاليًا بصدق، ومش هعمل مشهد وهمي."}
    args = (cmd or ["sculta-3d"]) + ["eval", "--strict", "--out", str(_GLB),
                                     "--render", str(_PNG), str(_SCRIPT)]
    _DIR.mkdir(parents=True, exist_ok=True)
    _SCRIPT.write_text(script, encoding="utf-8")
    t0 = time.time()
    try:
        if runner_fn is not None:
            res = runner_fn(args, timeout=timeout)
        else:
            res = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        out = (getattr(res, "stdout", "") or "") + (getattr(res, "stderr", "") or "")
        rc = int(getattr(res, "returncode", 1) or 0)
    except Exception as exc:  # timeout / missing binary — honest failure
        return {"ok": False, "available": _GLB.exists(),
                "error_ar": f"بناء Sculta وقف: {type(exc).__name__}: {exc}",
                "note_ar": "المحرك ما كملش البناء — جرّب تاني، أو ثبّت sculta-3d محليًا (npm i -g sculta-3d)."}
    if rc != 0 or not (_GLB.exists() or _PNG.exists()):
        return {"ok": False, "available": False,
                "error_ar": f"Sculta رجّع خطأ (code {rc}): {out[-400:]}"}
    import json

    _META.write_text(json.dumps({
        "hash": shash, "built_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "employees": len(employees), "runner": " ".join(cmd or ["sculta-3d"]),
        "build_seconds": round(time.time() - t0, 1),
    }, ensure_ascii=False), encoding="utf-8")
    try:
        from zimil.ops.named_index import register as _idx_register

        _idx_register("company3d", "office-3d", title_ar="شركة زميل ثلاثية الأبعاد (Sculta)",
                      location="data/company3d/office.glb + office.png",
                      summary_ar=f"مكتب حقيقي بمحرك Sculta: {len(employees)} موظفًا على مكاتبهم، "
                                 "دوّر المشهد وانقر أي موظف لتفاصيله.")
    except Exception:
        pass
    st = status()
    st["cached"] = False
    st["build_seconds"] = round(time.time() - t0, 1)
    return st
