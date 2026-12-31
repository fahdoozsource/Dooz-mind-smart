"""Record 53 (owner): ZiMiL watches its OWN model catalog daily.

Every day ZiMiL itself checks the models it carries: which are still
offered by their providers (where a models-list API exists), which
newer/stronger versions appeared, which ones never get used or keep
failing (from provider telemetry), and which are likely retired.
It then sends the owner ONE detailed report in simple Arabic with
clear recommendations (أضف / استبدل / احذف المقترح) — the owner
approves or rejects; nothing is removed automatically.

Honesty rule: providers don't always announce retirements. Where no
models-list exists, the verdict says so plainly and leans on the
telemetry (success/failure) instead of pretending certainty.
"""
from __future__ import annotations

import json
import re
import time
import urllib.request
from pathlib import Path
from typing import Any, Callable

from zimil.core.config import DATA_DIR, DEFAULT_MODEL_CATALOG

_STATE_FILE = DATA_DIR / "model_watch.json"
_OPENROUTER_MODELS = "https://openrouter.ai/api/v1/models"


def _read() -> dict[str, Any]:
    try:
        return json.loads(_STATE_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _write(data: dict[str, Any]) -> None:
    try:
        _STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        _STATE_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:
        pass


def _default_fetcher(url: str, timeout: int = 20) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "ZiMiL-ModelWatch/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read(8 * 1024 * 1024)


def _upstream_ids(fetcher: Callable[[str], bytes]) -> set[str]:
    """OpenRouter's public model list (the one catalog we can diff exactly)."""
    try:
        data = json.loads(fetcher(_OPENROUTER_MODELS).decode("utf-8", "ignore"))
        return {str(m.get("id") or "") for m in (data.get("data") or []) if m.get("id")}
    except Exception:
        return set()


def _version_key(mid: str) -> tuple[str, tuple[int, ...]]:
    """('gemini-3.8-flash', ...) -> ('gemini-', (3, 8)) for cousin checks."""
    m = re.search(r"(\d+(?:\.\d+)*)", mid)
    if not m:
        return (mid, ())
    nums = tuple(int(x) for x in m.group(1).split("."))
    return (mid[: m.start()], nums)


def _telemetry_by_provider(db_path: Path | None) -> dict[str, Any]:
    if db_path is None:
        return {}
    try:
        from zimil.providers.provider_health import get_provider_health_report

        rep = get_provider_health_report(Path(db_path)) or {}
        return rep if isinstance(rep, dict) else {}
    except Exception:
        return {}


def build_report(db_path: Path | None = None,
                 fetcher: Callable[[str], bytes] | None = None) -> dict[str, Any]:
    """Daily model-catalog audit + owner recommendations."""
    fetch = fetcher or _default_fetcher
    upstream = _upstream_ids(fetch)
    catalog = [dict(m) for m in DEFAULT_MODEL_CATALOG]
    catalog_ids = {str(m.get("id") or "") for m in catalog}
    telemetry = _telemetry_by_provider(db_path)

    missing_upstream: list[str] = []
    ok_upstream: list[str] = []
    unchecked: list[str] = []
    for m in catalog:
        mid = str(m.get("id") or "")
        prov = str(m.get("provider") or "")
        if prov == "openrouter":
            (ok_upstream if mid in upstream else missing_upstream).append(mid)
        elif prov in ("groq", "gemini", "deepseek", "mistral", "cohere", "anthropic", "openai", "nvidia"):
            unchecked.append(mid)  # no public diff list used — telemetry judges
        else:
            unchecked.append(mid)

    # newer cousins upstream that we don't carry yet (same family stem,
    # strictly higher version) — recommendations only, owner decides.
    suggestions: list[str] = []
    if upstream:
        known_stems: dict[str, tuple[int, ...]] = {}
        for mid in catalog_ids:
            stem, ver = _version_key(mid)
            if ver and (stem not in known_stems or ver > known_stems[stem]):
                known_stems[stem] = ver
        for mid in sorted(upstream):
            if mid in catalog_ids or ":free" in mid:
                continue
            stem, ver = _version_key(mid)
            if ver and stem in known_stems and ver > known_stems[stem]:
                suggestions.append(mid)
    for mid in missing_upstream:
        suggestions.append(f"احذف/استبدل المقترح (مش موجود عند OpenRouter دلوقتي): {mid}")
    for mid in ok_upstream:
        pass
    for mid in suggestions[:0]:
        pass

    recs: list[str] = []
    if missing_upstream:
        recs.append("موديلات مش موجودة عند مزوّدها حاليًا (راجعها معايا قبل الحذف): "
                    + "، ".join(missing_upstream[:8]))
    if suggestions:
        newer = [x for x in suggestions if not x.startswith("احذف")]
        if newer:
            recs.append("نسخ أحدث من نفس العائلات ظهرت ومش عندنا لسه (أضفها بموافقتك): "
                        + "، ".join(newer[:8]))
    unused_hint = ""
    try:
        text_t = json.dumps(telemetry, ensure_ascii=False)
        unused_hint = (" بيانات صحة المزودين متاحة في تقرير المفاتيح بالمقرّ (نجاح/فشل لكل مزوّد)."
                       if text_t and text_t != "{}" else
                       " لسه مفيش بيانات استخدام كافية للحكم على اللي مش شغال — هتتكلم مع الوقت.")
    except Exception:
        pass

    lines = [
        "🤖 تقرير مراقبة الموديلات اليومية (زميل بيراجع كتالوجه بنفسه):",
        f"• الموديلات المسجلة: {len(catalog)} — متأكدين إنهم لسه موجودين عند OpenRouter: {len(ok_upstream)}"
        + (f"، ومش موجودين دلوقتي: {len(missing_upstream)}" if missing_upstream else "، وكلهم موجودين ✅")
        + f"، و{len(unchecked)} من مزوّدين تانيين بنحكم عليهم من الصحة والأخطاء بس (المزوّد مش بيعلن التقاعد دايمًا).",
    ]
    for r in recs:
        lines.append(f"• توصية: {r}")
    if not recs:
        lines.append("• مفيش تغييرات موصى بيها النهارده — الكتالوج زي ما هو شغال وحديث.")
    lines.append("•" + unused_hint)
    lines.append("• قرارك: قولي «أضف <الموديل>» أو «احذف <الموديل>» من الشات أو المقرّ وأنا أنفّذ فورًا — مفيش حذف تلقائي أبدًا.")
    try:
        from zimil.ops.five_rounds import attach as _attach54m
        from zimil.ops.five_rounds import model_rounds as _mrounds54

        report = _attach54m("\n".join(lines), _mrounds54(
            total=len(catalog), verified_ok=len(ok_upstream),
            missing=len(missing_upstream), suggestions=len([x for x in suggestions if not str(x).startswith("احذف")]),
            telemetry=bool(telemetry)))
    except Exception:
        report = "\n".join(lines)
    state = {"updated_at": time.time(), "total": len(catalog),
             "missing_upstream": missing_upstream, "suggestions": suggestions[:20],
             "report_ar": report}
    _write(state)
    return {"ok": True, "report_ar": report, **state}


def status() -> dict[str, Any]:
    st = _read()
    return {"ok": True, "last_at": st.get("updated_at", 0),
            "total": st.get("total", 0),
            "last_report_ar": str(st.get("report_ar") or "")[:800]}
