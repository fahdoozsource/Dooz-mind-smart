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
COL_DX = 64.0  # Record 47: two real desks per office box


def _layout(count: int) -> list[tuple[int, int]]:
    rows = (count + COLS - 1) // COLS
    out: list[tuple[int, int]] = []
    for i in range(count):
        out.append((i % COLS, i // COLS))
    return out, rows


DESIGN_FILE = _DIR / "design.json"
LAYOUT_FILE = _DIR / "layout.json"  # Record 51: owner drag-moves (viewer units, mm)


def load_layout() -> dict[str, Any]:
    """Owner-moved furniture offsets {unit: {dx, dz}} — applied live by
    the 3D viewer on top of the canonical Sculta geometry (Record 51)."""
    try:
        import json as _json

        data = _json.loads(LAYOUT_FILE.read_text(encoding="utf-8"))
        moves = data.get("moves") if isinstance(data, dict) else None
        if isinstance(moves, dict):
            out: dict[str, Any] = {}
            for k, v in moves.items():
                if isinstance(v, dict):
                    out[str(k)] = {"dx": float(v.get("dx") or 0), "dz": float(v.get("dz") or 0)}
            return out
    except Exception:
        pass
    return {}


def save_layout(moves: dict[str, Any]) -> dict[str, Any]:
    """Merge owner drag offsets (absolute per unit, viewer mm units)."""
    cur = load_layout()
    for k, v in (moves or {}).items():
        if isinstance(v, dict):
            cur[str(k)] = {"dx": round(float(v.get("dx") or 0), 1),
                           "dz": round(float(v.get("dz") or 0), 1)}
    import json as _json

    try:
        _DIR.mkdir(parents=True, exist_ok=True)
        LAYOUT_FILE.write_text(_json.dumps({"moves": cur}, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:
        pass
    return cur
_DEFAULT_DESIGN = {"spacing": 1.0, "plants": True, "meeting_seats": 8, "rest": True}


def load_design() -> dict[str, Any]:
    try:
        import json as _json

        data = _json.loads(DESIGN_FILE.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return {**_DEFAULT_DESIGN, **data}
    except Exception:
        pass
    return dict(_DEFAULT_DESIGN)


def save_design(design: dict[str, Any]) -> dict[str, Any]:
    import json as _json

    try:
        _DIR.mkdir(parents=True, exist_ok=True)
        DESIGN_FILE.write_text(_json.dumps(design, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:
        pass
    return design


def apply_design_instruction(instruction_ar: str) -> dict[str, Any]:
    """Owner asks in plain Egyptian words -> design changes (Record 46:
    «عدّل التصميم زي ما بطلب بالظبط بطريقه مبسطه وسهله»). Keyword-simple
    and honest: unknown instructions change nothing and say so."""
    text = str(instruction_ar or "")
    design = load_design()
    changed: list[str] = []
    if any(w in text for w in ("كبّر المسافات", "وسّع", "وسع المكتب", "مسافات أكبر", "كبر المكتب")):
        design["spacing"] = round(min(1.6, float(design.get("spacing") or 1.0) * 1.15), 2)
        changed.append(f"المسافات بين المكاتب كبرت (×{design['spacing']})")
    if any(w in text for w in ("صغّر المسافات", "ضيّق", "مسافات أصغر", "صغر المكتب")):
        design["spacing"] = round(max(0.8, float(design.get("spacing") or 1.0) / 1.15), 2)
        changed.append(f"المسافات بين المكاتب صغرت (×{design['spacing']})")
    if any(w in text for w in ("شيل النباتات", "من غير نباتات", "بلا نباتات")):
        design["plants"] = False
        changed.append("النباتات اتشالت من المكتب")
    if any(w in text for w in ("رجّع النباتات", "رجع النباتات", "زوّد نباتات", "زود نباتات")):
        design["plants"] = True
        changed.append("النباتات رجعت للمكتب")
    if any(w in text for w in ("كبّر الاجتماع", "طاولة اجتماعات أكبر", "كراسي اجتماع أكتر", "اجتماع أكبر")):
        design["meeting_seats"] = 12
        changed.append("غرفة الاجتماعات كبرت: ١٢ كرسي اجتماع")
    if any(w in text for w in ("شيل الاستراحة", "من غير استراحة")):
        design["rest"] = False
        changed.append("الاستراحة اتشالت")
    if any(w in text for w in ("رجّع الاستراحة", "رجع الاستراحة", "زوّد استراحة")):
        design["rest"] = True
        changed.append("الاستراحة رجعت مكانها")
    # Record 47: expanded plain-words vocabulary (owner: keep growing the
    # design words from his simple phrases)
    if any(w in text for w in ("كبّر المكاتب", "المكاتب أكبر", "مكاتب كبيرة", "كبّر المكتبات")):
        design["desk_scale"] = round(min(1.5, float(design.get("desk_scale") or 1.0) * 1.15), 2)
        changed.append(f"المكاتب نفسها كبرت (×{design['desk_scale']})")
    if any(w in text for w in ("صغّر المكاتب", "المكاتب أصغر", "مكاتب صغيرة")):
        design["desk_scale"] = round(max(0.75, float(design.get("desk_scale") or 1.0) / 1.15), 2)
        changed.append(f"المكاتب نفسها صغرت (×{design['desk_scale']})")
    if any(w in text for w in ("كبّر الناس", "الناس أكبر", "موظفين أكبر", "كبّر الموظفين")):
        design["person_scale"] = round(min(1.6, float(design.get("person_scale") or 1.0) * 1.15), 2)
        changed.append(f"الموظفين كبروا (×{design['person_scale']})")
    if any(w in text for w in ("صغّر الناس", "الناس أصغر", "موظفين أصغر", "صغّر الموظفين")):
        design["person_scale"] = round(max(0.7, float(design.get("person_scale") or 1.0) / 1.15), 2)
        changed.append(f"الموظفين صغروا (×{design['person_scale']})")
    if any(w in text for w in ("شيل الشاشات", "من غير شاشات", "بلا شاشات")):
        design["monitors"] = False
        changed.append("الشاشات اتشالت من المكاتب")
    if any(w in text for w in ("رجّع الشاشات", "رجع الشاشات", "زوّد شاشات", "زود شاشات")):
        design["monitors"] = True
        changed.append("الشاشات رجعت للمكاتب")
    if any(w in text for w in ("زوّد كراسي اجتماع", "زود كراسي الاجتماع", "كراسي اجتماع أكتر", "اجتماع أكتر")):
        design["meeting_seats"] = min(16, int(design.get("meeting_seats") or 8) + 4)
        changed.append(f"كراسي الاجتماع بقت {design['meeting_seats']}")
    if any(w in text for w in ("قلّل كراسي الاجتماع", "قلل كراسي", "كراسي اجتماع أقل", "اجتماع أصغر")):
        design["meeting_seats"] = max(4, int(design.get("meeting_seats") or 8) - 4)
        changed.append(f"كراسي الاجتماع بقت {design['meeting_seats']}")
    if any(w in text for w in ("صغّر الاجتماع", "غرفة اجتماعات أصغر")):
        design["meeting_seats"] = 4
        changed.append("غرفة الاجتماعات صغرت: ٤ كراسي")
    if any(w in text for w in ("رجّع التصميم الأصلي", "رجع الأصلي", "صفّر التصميم", "رجع كل حاجة زي ما كانت", "رجّع كل حاجة", "رجع كل حاجة")):
        design.update(_DEFAULT_DESIGN)
        changed.append("التصميم رجع للأصلي بالكامل")
    if changed:
        save_design(design)
    return {"ok": True, "changed": changed, "design": design,
            "report_ar": ("✅ التصميم اتعدّل: " + " — ".join(changed) + " — هيتبني المكتب من أول وجديد بالشكل الجديد دلوقتي."
                          if changed else
                          "ما لقيتش تعديل تصميم واضح في كلامك — التصميم زي ما هو. جرّب تقول مثلًا: «كبّر المسافات»، «شيل النباتات»، «كبّر الاجتماع»، «رجّع الاستراحة».")}


def office_script(employees: list[dict[str, Any]], design: dict[str, Any] | None = None) -> str:
    """Deterministic Sculta script: one distinct person per desk, a real
    meeting room (table + named seats), a rest corner, and promotion
    decor (trophies/books on promoted employees' desks)."""
    design = {**_DEFAULT_DESIGN, **(design or load_design())}
    spacing = float(design.get("spacing") or 1.0)
    dx = COL_DX * spacing
    dy = ROW_DY * spacing
    lines = ['units("mm")']
    positions, rows = _layout(len(employees))
    width = COLS * dx + 34.0
    depth = rows * dy + 58.0
    lines.append(f"floor = box({width:.0f}, {depth:.0f}, 3, at=(0, 0, -1.5))")
    lines.append(f"backwall = box({width:.0f}, 3, 30, at=(0, {depth/2:.0f}, 15))")
    parts = ["floor", "backwall"]
    # meeting room (front-center): table + named seats the UI walks people to
    meet_y = -depth / 2 + 24.0
    lines.append(f"meettab = box(74, 24, 3, at=(6, {meet_y:.0f}, 9)) "
                 f"| union(box(4, 20, 9, at=(-28, {meet_y:.0f}, 4.5))) "
                 f"| union(box(4, 20, 9, at=(40, {meet_y:.0f}, 4.5)))")
    parts.append("meettab")
    if design.get("rest"):
        rest_x, rest_y = -width / 2 + 26.0, -depth / 2 + 22.0
        lines.append(f"restsofa = box(30, 10, 5, at=({rest_x:.0f}, {rest_y:.0f}, 4)) "
                     f"| union(box(30, 3, 10, at=({rest_x:.0f}, {rest_y+5:.0f}, 8))) "
                     f"| union(box(16, 9, 2, at=({rest_x+4:.0f}, {rest_y-10:.0f}, 3)))")
        parts.append("restsofa")
        for j in range(3):
            lines.append(f"restseat{j} = box(9, 9, 2, at=({rest_x-16+j*16:.0f}, {rest_y-11:.0f}, 5))")
            parts.append(f"restseat{j}")
    # Record 51 (owner): the SANDBOX — a clearly-distinct sealed test-box
    # zone in the live company (front-right, mirror of the rest corner):
    # raised pad, violet frame posts+beams, 4 profile benches (work /
    # experiments / media / web — the 4 sandbox_profiles), and a sign
    # post. Agents walk here to trial work; the viewer colors it apart.
    sbx, sby = width / 2 - 44.0, -depth / 2 + 26.0
    lines.append(f"sandbox_pad = box(76, 46, 1.4, at=({sbx:.0f}, {sby:.0f}, 0.7))")
    parts.append("sandbox_pad")
    _frame = ""
    for _ci, (_pxx, _pyy) in enumerate([(sbx-36, sby-21), (sbx+36, sby-21), (sbx-36, sby+21), (sbx+36, sby+21)]):
        _post = f"cyl(1.3, 26, at=({_pxx:.0f}, {_pyy:.0f}, 13))"
        _frame = _post if not _frame else f"{_frame} | union({_post})"
    for _beam in (f"box(74, 2, 2, at=({sbx:.0f}, {sby-21:.0f}, 26))",
                  f"box(74, 2, 2, at=({sbx:.0f}, {sby+21:.0f}, 26))",
                  f"box(2, 44, 2, at=({sbx-36:.0f}, {sby:.0f}, 26))",
                  f"box(2, 44, 2, at=({sbx+36:.0f}, {sby:.0f}, 26))"):
        _frame += f" | union({_beam})"
    lines.append(f"sandbox_frame = {_frame}")
    parts.append("sandbox_frame")
    for _bi in range(4):
        _bx = sbx - 18 + (_bi % 2) * 36
        _by = sby - 11 + (_bi // 2) * 22
        lines.append(
            f"sandbox_bench{_bi} = box(27, 11, 2, at=({_bx:.0f}, {_by:.0f}, 9)) "
            f"| union(box(2, 9, 9, at=({_bx-11:.0f}, {_by:.0f}, 4.5))) "
            f"| union(box(2, 9, 9, at=({_bx+11:.0f}, {_by:.0f}, 4.5))) "
            f"| union(box(9, 9, 2, at=({_bx:.0f}, {_by-10:.0f}, 5))) "
            f"| union(box(9, 2, 10, at=({_bx:.0f}, {_by-14:.0f}, 10)))")
        parts.append(f"sandbox_bench{_bi}")
    lines.append(f"sandbox_sign = cyl(1.1, 30, at=({sbx+40:.0f}, {sby-24:.0f}, 15)) "
                 f"| union(box(16, 1.6, 7, at=({sbx+40:.0f}, {sby-24:.0f}, 28)))")
    parts.append("sandbox_sign")
    seats = int(design.get("meeting_seats") or 8)
    for j in range(seats):
        if j < seats // 2:
            sx, sy = -26 + j * 13, meet_y - 17
        else:
            sx, sy = -26 + (j - seats // 2) * 13, meet_y + 17
        lines.append(f"meetseat{j} = box(9, 9, 2, at=({sx:.0f}, {sy:.0f}, 5)) "
                     f"| union(box(9, 2, 10, at=({sx:.0f}, {sy - 4 if sy < meet_y else sy + 4:.0f}, 9)))")
        parts.append(f"meetseat{j}")
    # Record 48: zone divider strips — offices grouped in clusters of 6
    # (المجموعة أ/ب/ج/د) so the floor reads organized, not overwhelming.
    _zone_bounds = [6, 12, 18]
    for _zi, _b in enumerate(_zone_bounds):
        if _b < len(employees):
            _brow = _b // COLS
            _by = ((rows - 1) / 2.0 - _brow) * dy + dy * 0.72
            lines.append(f"zoneline{_zi} = box({width:.0f}, 1.6, 1.2, at=(0, {_by:.0f}, 0.8))")
            parts.append(f"zoneline{_zi}")
    for idx, emp in enumerate(employees):
        col, row = positions[idx]
        # Record 47: TWO real desks per office box — the primary and his
        # assistant, side by side, each with his own distinct person.
        for kind, off in (("e", -15.0), ("a", 15.0)):
            x = (col - (COLS - 1) / 2.0) * dx + off
            y = ((rows - 1) / 2.0 - row) * dy + 10.0
            n = idx * 2 + (0 if kind == "e" else 1)
            _ds = float(design.get("desk_scale") or 1.0)
            _ps = float(design.get("person_scale") or 1.0)
            body_h = (15.0 + (n % 5)) * _ps
            head_r = (3.6 + (n % 4) * 0.2) * _ps
            seat_z = 6.0
            _dw = 24.0 * _ds
            lines.append(
                f"{kind}{idx:02d}_desk = box({_dw:.0f}, 12, 2, at=({x:.0f}, {y:.0f}, 9)) "
                f"| union(box(2, 10, 9, at=({x-_dw/2+2:.0f}, {y:.0f}, 4.5))) "
                f"| union(box(2, 10, 9, at=({x+_dw/2-2:.0f}, {y:.0f}, 4.5)))"
            )
            lines.append(
                f"{kind}{idx:02d}_chair = box(10, 10, 2, at=({x:.0f}, {y-11:.0f}, {seat_z-1:.0f})) "
                f"| union(box(10, 2, 12, at=({x:.0f}, {y-15:.0f}, {seat_z+5:.0f})))"
            )
            if design.get("monitors", True):
                lines.append(f"{kind}{idx:02d}_monitor = box(12, 1.5, 8, at=({x:.0f}, {y+3:.0f}, 14))")
                parts.append(f"{kind}{idx:02d}_monitor")
            # split body/head solids so the UI can animate a cartoon walk
            # (step bob + body roll + head counter-bob) and desk work nods.
            lines.append(f"{kind}{idx:02d}_body = cyl(4, {body_h:.0f}, at=({x:.0f}, {y-9:.0f}, {seat_z + body_h/2:.1f}))")
            # Record 48: arms as separate solids so the viewer can animate
            # gestures — typing sway at desks, swings while walking, and a
            # raised-arm greeting when two agents meet at a desk.
            _arm_h = body_h * 0.55
            lines.append(f"{kind}{idx:02d}_armL = cyl(1.1, {_arm_h:.0f}, at=({x-5.2:.0f}, {y-9:.0f}, {seat_z + body_h*0.62:.1f}))")
            lines.append(f"{kind}{idx:02d}_armR = cyl(1.1, {_arm_h:.0f}, at=({x+5.2:.0f}, {y-9:.0f}, {seat_z + body_h*0.62:.1f}))")
            lines.append(f"{kind}{idx:02d}_head = sphere({head_r:.1f}, at=({x:.0f}, {y-9:.0f}, {seat_z + body_h + head_r:.1f}))")
            parts += [f"{kind}{idx:02d}_desk", f"{kind}{idx:02d}_chair",
                      f"{kind}{idx:02d}_body", f"{kind}{idx:02d}_head",
                      f"{kind}{idx:02d}_armL", f"{kind}{idx:02d}_armR"]
        # promotion decor on the PRIMARY desk only (Record 46/47): level
        # drives it — demotion removes every addition automatically.
        level = str(emp.get("level") or "")
        px = (col - (COLS - 1) / 2.0) * dx - 15.0
        py = ((rows - 1) / 2.0 - row) * dy + 10.0
        if level in ("متقن", "خبير", "أسطورة 🏆"):
            lines.append(f"e{idx:02d}_trophy = cyl(1.6, 4, at=({px+8:.0f}, {py+3:.0f}, 12)) "
                         f"| union(sphere(2.2, at=({px+8:.0f}, {py+3:.0f}, 15.5)))")
            parts.append(f"e{idx:02d}_trophy")
            lines.append(f"e{idx:02d}_decor = box(6, 4, 1.5, at=({px-8:.0f}, {py+3:.0f}, 10.8)) "
                         f"| union(box(5, 3.5, 1.5, at=({px-8:.0f}, {py+3:.0f}, 12.3)))")
            parts.append(f"e{idx:02d}_decor")
            if level in ("خبير", "أسطورة 🏆"):
                lines.append(f"e{idx:02d}_deskplant = cyl(1.8, 3, at=({px-10:.0f}, {py-3:.0f}, 11.5)) "
                             f"| union(sphere(2.6, at=({px-10:.0f}, {py-3:.0f}, 15)))")
                parts.append(f"e{idx:02d}_deskplant")
        # Record 47: visible punishment — a warning panel stands at the
        # penalized employee's desk while penalties are on his record.
        _pens = emp.get("penalties") or []
        _now_ts = __import__("time").time()
        _any_active = any((not float(pn.get("expires_at") or 0)
                           or float(pn.get("expires_at") or 0) > _now_ts) for pn in _pens if isinstance(pn, dict))
        if _any_active:
            lines.append(f"e{idx:02d}_warn = cyl(0.7, 14, at=({px+12:.0f}, {py-6:.0f}, 7)) "
                         f"| union(box(7, 1, 5, at=({px+12:.0f}, {py-6:.0f}, 15)))")
            parts.append(f"e{idx:02d}_warn")
    if design.get("plants"):
        for j, (px, py) in enumerate([(-width/2+10, depth/2-10), (width/2-10, depth/2-10),
                                      (-width/2+10, -depth/2+10), (width/2-10, -depth/2+10),
                                      (width/2-12, meet_y)]):
            lines.append(f"plant{j} = cyl(4, 8, at=({px:.0f}, {py:.0f}, 4)) "
                         f"| union(sphere(6, at=({px:.0f}, {py:.0f}, 13)))")
            parts.append(f"plant{j}")
    # Record 51 FIX: no merged `scene = floor | union(...)` — build_office
    # now passes --scene so Sculta exports EVERY named part as its own
    # GLB node (e00_body, sandbox_bench0, meettab...). The old merged
    # single-mesh export meant the viewer could never find/address a
    # person or a desk — walks/bubbles/drag silently did nothing.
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
        "design": load_design(),
        "engine": "Sculta (strict manifold CSG) — المشهد الحقيقي مبني بمحرك Sculta",
        "sandbox": True,  # Record 51: sealed test-box zone in the scene
        "layout_moves": len(load_layout()),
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
    args = (cmd or ["sculta-3d"]) + ["eval", "--strict", "--scene", "--out", str(_GLB),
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
