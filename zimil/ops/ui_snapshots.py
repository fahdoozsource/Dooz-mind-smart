"""Record 56 (owner): BEFORE/AFTER screenshots for any UI — ZiMiL's own
or a user's site/project. Each capture stores the PNG + metadata
(url, label, size, audit score when known). Comparing the two newest
captures of a label gives the honest before/after pair: file sizes,
dimensions, timestamps, and score delta when scores were recorded.

Works for the owner (design daily registers ZiMiL's own UI every day)
and for users (POST /api/ui-snapshots/capture on their project URL).
Needs Chromium for real captures; without it the answer says so
plainly instead of faking a screenshot.
"""
from __future__ import annotations

import json
import re
import shutil
import time
from pathlib import Path
from typing import Any, Callable

from zimil.core.config import DATA_DIR

_ROOT = DATA_DIR / "ui_snapshots"


def _safe_label(raw: Any) -> str:
    lab = re.sub(r"[^0-9a-zA-Z_\-]", "-", str(raw or "ui")).strip("-")[:40]
    return lab or "ui"


def _png_dims(path: Path) -> str:
    try:
        from zimil.ops.design_shots import png_size

        w, h = png_size(path)
        return f"{w}x{h}"
    except Exception:
        return ""


def _register(file_path: Path, label: str, url: str, score: int | None) -> dict[str, Any]:
    lab = _safe_label(label)
    stamp = int(time.time())
    dest_dir = _ROOT / f"{lab}-{stamp}"
    _n56 = 0
    while dest_dir.exists():  # two captures in the same second stay distinct
        _n56 += 1
        dest_dir = _ROOT / f"{lab}-{stamp}-{_n56}"
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / "shot.png"
    shutil.copyfile(file_path, dest)
    meta = {"label": lab, "url": str(url or ""), "ts": stamp,
            "file": dest.name, "bytes": dest.stat().st_size,
            "dims": _png_dims(dest), "score": score}
    (dest_dir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    return meta


def record_existing(png_path: Path | str, label: str, *, url: str = "",
                    score: int | None = None) -> dict[str, Any]:
    p = Path(png_path)
    if not p.is_file():
        return {"ok": False, "error_ar": "ملف اللقطة مش موجود."}
    return {"ok": True, "meta": _register(p, label, url, score)}


def capture(url: str, label: str = "ui", *, runner_fn: Callable[..., bool] | None = None,
            score: int | None = None) -> dict[str, Any]:
    u = str(url or "").strip()
    if not re.match(r"^https?://", u):
        return {"ok": False, "error_ar": "ابعتهالي رابط يبدأ بـ http أو https."}
    try:
        from zimil.ops.design_shots import capture_screenshots, find_browser

        browser = find_browser()
        if not browser and runner_fn is None:
            return {"ok": False, "available": False,
                    "error_ar": ("لقطات الشاشة الحقيقية محتاجة «متصفح الفحص» (Chromium) — "
                                 "مش موجود على الجهاز ده. قولي «نزّل متصفح الفحص» وأنا أثبّته.")}
        tmp_out = _ROOT / "_tmp"
        shots = capture_screenshots(u, tmp_out, runner_fn=runner_fn,
                                    sizes=(("desktop", 1366, 768),))
        items = (shots or {}).get("shots") or []
        if not items:
            return {"ok": False, "error_ar": "المتصفح ما قدرش ياخد لقطة من الرابط ده (الموقع يمكن واقع أو بيمنع)."}
        first = items[0]
        fpath = Path(first.get("path") or "") if isinstance(first, dict) else Path(str(first))
        if not fpath.is_file():
            return {"ok": False, "error_ar": "اللقطة اتاخدت بس ما لقيتش ملفها."}
        meta = _register(fpath, label, u, score)
        return {"ok": True, "meta": meta, "compare": compare(label)}
    except Exception as exc:
        return {"ok": False, "error_ar": f"تعذّرت اللقطة ({str(exc)[:160]})"}


def _metas(label: str) -> list[dict[str, Any]]:
    lab = _safe_label(label)
    out: list[dict[str, Any]] = []
    try:
        if _ROOT.is_dir():
            for d in sorted(_ROOT.iterdir()):
                if d.is_dir() and d.name.startswith(lab + "-"):
                    mf = d / "meta.json"
                    if mf.is_file():
                        try:
                            out.append(json.loads(mf.read_text(encoding="utf-8")))
                        except Exception:
                            continue
    except Exception:
        pass
    out.sort(key=lambda m: float(m.get("ts") or 0))
    return out


def compare(label: str = "ui") -> dict[str, Any]:
    metas = _metas(label)
    if not metas:
        return {"ok": True, "pairs": 0,
                "report_ar": f"📸 لقطات «{label}»: لسه مفيش لقطات — خد أول لقطة «قبل» وبعد أي تعديل خد «بعد» للمقارنة."}
    latest = metas[-1]
    lines = [f"📸 قبل/بعد «{label}»: {len(metas)} لقطة محفوظة.",
             f"• الأحدث: {latest.get('dims') or '?'} — {latest.get('bytes', 0) // 1024}KB"
             + (f" — نتيجة تصميم {latest['score']}/100" if latest.get("score") is not None else "")]
    if len(metas) >= 2:
        prev = metas[-2]
        lines.append(f"• اللي قبلها: {prev.get('dims') or '?'} — {prev.get('bytes', 0) // 1024}KB"
                     + (f" — نتيجة {prev['score']}/100" if prev.get("score") is not None else ""))
        if latest.get("score") is not None and prev.get("score") is not None:
            delta = int(latest["score"]) - int(prev["score"])
            lines.append(f"• فرق النتيجة: {'+' if delta > 0 else ''}{delta} نقطة")
        size_delta = int(latest.get("bytes") or 0) - int(prev.get("bytes") or 0)
        lines.append(f"• فرق الحجم: {'+' if size_delta > 0 else ''}{size_delta // 1024}KB")
    else:
        lines.append("• دي أول لقطة («قبل») — بعد ما تعدّل خد لقطة تانية («بعد») وهتطلع المقارنة.")
    return {"ok": True, "pairs": len(metas), "latest": latest,
            "previous": metas[-2] if len(metas) >= 2 else None,
            "report_ar": "\n".join(lines)}


def status(label: str = "ui") -> dict[str, Any]:
    got = compare(label)
    return {"ok": True, "label": _safe_label(label), "captures": got.get("pairs", 0),
            "report_ar": got.get("report_ar", "")}
