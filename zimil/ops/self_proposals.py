"""Record 55 (owner): ZiMiL PROPOSES ITS OWN UPGRADES.

The rule: whenever ZiMiL or any agent hits work it cannot do at full
quality for a missing tool/skill/library — or an upgrade/replacement
would make it stronger/faster/more accurate — it proposes it to the
owner immediately, with full details (what, why it helps, how, and
problems + solutions), and waits for his word. Installed once, it
never nags again; rejected once, it stays remembered as rejected.
The HQ lists every proposal with تنفيذ / رفض buttons; chatting
«محتاج ايه» or «اقتراحاتك» shows the same list.

Detectors (deterministic): Chromium (real screenshots), ffmpeg
(animal sound analysis + video), MarkItDown (document engine).
GitHub research recommendations already flow through research_watch
(the same family — owner-gated reserves).
"""
from __future__ import annotations

import json
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Callable

from zimil.core.config import DATA_DIR

_STATE_FILE = DATA_DIR / "self_proposals.json"


def _read() -> dict[str, Any]:
    try:
        return json.loads(_STATE_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _write(data: dict[str, Any]) -> None:
    try:
        _STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = _STATE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(_STATE_FILE)
    except Exception:
        pass


def _default_runner(cmd: str) -> dict[str, Any]:
    try:
        r = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=1200)
        return {"ok": r.returncode == 0, "ran": True,
                "output_ar": ((r.stdout or "")[-1200:] + (r.stderr or "")[-400:])}
    except Exception as exc:
        return {"ok": False, "ran": True, "output_ar": str(exc)[:300]}


def _browser_ok() -> bool:
    try:
        from zimil.ops.design_shots import find_browser

        return bool(find_browser())
    except Exception:
        return False


def _ffmpeg_ok() -> bool:
    return bool(shutil.which("ffmpeg") or shutil.which("ffprobe"))


def _markitdown_ok() -> bool:
    try:
        from zimil.ops.doc_convert import markitdown_available

        return bool(markitdown_available())
    except Exception:
        return False


CATALOG: dict[str, dict[str, Any]] = {
    "browser_eye": {
        "name_ar": "متصفح الفحص (Chromium)",
        "what_ar": "متصفح حقيقي ياخد لقطات شاشة من الواجهة الشغالة",
        "benefit_ar": "مراجع التصميم بيشوف زي البشر بالظبط (مقاسات وألوان وأزرار حقيقية) بدل الفحص البنائي بس، وبيقدر يجرب ويضغط كأنه مستخدم",
        "how_ar": "بيتثبت من مدير حزم الجهاز نفسه (pkg في Termux — من غير روت، ومن غير تنزيلات غريبة) وبعدها بيتأكد بلقطة حقيقية",
        "problems_ar": "حجمه كبير شوية (مئات الميجا) وبياخد مساحة — الحل: بيتثبت مرة واحدة وبيفضل، وتقدر تشيله في أي وقت",
        "check": _browser_ok,
        "install_cmds": (("pkg install -y chromium", "Termux"), ("apt-get install -y chromium", "apt-get")),
    },
    "ffmpeg": {
        "name_ar": "أدوات الصوت والفيديو (ffmpeg)",
        "what_ar": "حزمة فحص وقص وتحويل الصوت والفيديو",
        "benefit_ar": "لغوي الكائنات بيحلل الأصوات بصريًا (سبيكتروغرام ولقطات)، وخط الفيديو بيقص ويركب — من غيرها التحليل بيقف عند الوصف",
        "how_ar": "بتتثبت من مدير حزم الجهاز (pkg install ffmpeg) في دقايق",
        "problems_ar": "مساحتها متوسطة — الحل: تثبيت مرة واحدة",
        "check": _ffmpeg_ok,
        "install_cmds": (("pkg install -y ffmpeg", "Termux"), ("apt-get install -y ffmpeg", "apt-get")),
    },
    "markitdown": {
        "name_ar": "محرك مستندات MarkItDown (Microsoft)",
        "what_ar": "بيحول PDF وWord وPowerPoint ولينكات يوتيوب لنص Markdown نظيف وخفيف",
        "benefit_ar": "بيوفر لحد ~٧٠٪ من توكنز الموديلات عند قراءة المستندات ويدي إجابات أدق (الجداول والتنسيق بيضيعوا توكنز كتير في الطرق العادية)",
        "how_ar": "بيتثبت بـ pip install markitdown مرة واحدة، والمحرك القديم بيفضل بديل تلقائي",
        "problems_ar": "بعض الملفات المعقدة جدًا نتيجة تحويلها أقل من الأصلي — الحل: المحرك القديم موجود لو النتيجة مش كافية",
        "check": _markitdown_ok,
        "install_cmds": (("pip install markitdown", "pip"),),
    },
}


def refresh() -> dict[str, Any]:
    """Run detectors; open proposals for what's missing (deduped)."""
    state = _read()
    props: dict[str, Any] = dict(state.get("proposals") or {})
    for key, meta in CATALOG.items():
        try:
            have = bool(meta["check"]())
        except Exception:
            have = False
        cur = props.get(key) or {}
        if have:
            if cur and cur.get("status") not in ("done",):
                cur = dict(cur)
                cur["status"] = "done"
                cur["updated_at"] = time.time()
                props[key] = cur
            continue
        if cur.get("status") in ("rejected", "pending", "approved"):
            continue  # remembered — never nag twice
        props[key] = {"key": key, "name_ar": meta["name_ar"],
                      "what_ar": meta["what_ar"], "benefit_ar": meta["benefit_ar"],
                      "how_ar": meta["how_ar"], "problems_ar": meta["problems_ar"],
                      "status": "pending", "created_at": time.time(),
                      "updated_at": time.time()}
    state["proposals"] = props
    state["updated_at"] = time.time()
    _write(state)
    return {"ok": True, "proposals": list(props.values())}


def act(key: str, action: str, *, runner: Callable[[str], dict[str, Any]] | None = None) -> dict[str, Any]:
    """Owner decision: execute (install+verify) / reject (remembered)."""
    state = _read()
    props: dict[str, Any] = dict(state.get("proposals") or {})
    cur = props.get(str(key))
    if not cur:
        return {"ok": False, "error_ar": "الاقتراح ده مش موجود."}
    if action == "reject":
        cur["status"] = "rejected"
        cur["updated_at"] = time.time()
        props[str(key)] = cur
        state["proposals"] = props
        _write(state)
        return {"ok": True, "report_ar": f"تمام — «{cur.get('name_ar')}» اترفض واتسجل. مش هيتعرض تاني."}
    if action != "execute":
        return {"ok": False, "error_ar": "الفعل لازم يكون execute أو reject."}
    meta = CATALOG.get(str(key)) or {}
    run = runner or _default_runner
    if str(key) == "browser_eye":
        try:
            from zimil.ops.browser_install import install_browser

            res = install_browser(runner=run)
            report = str(res.get("report_ar") or "")
            ok = bool(res.get("ok"))
        except Exception as exc:
            ok, report = False, f"تثبيت متصفح الفحص تعثّر: {str(exc)[:200]}"
    else:
        ok = False
        report = ""
        for cmd, label in meta.get("install_cmds", ()):
            r = run(cmd)
            if r.get("ok"):
                report = f"الأمر ({label}) نجح."
                break
            report = f"الأمر ({label}) فشل: {str(r.get('output_ar') or '')[:200]}"
        try:
            ok = bool(meta.get("check", lambda: False)())
        except Exception:
            ok = False
        if ok:
            report = "✅ اتثبت واتأكدت منه: " + str(meta.get("name_ar") or key)
    if ok:
        cur["status"] = "done"
    else:
        cur["status"] = "pending"
    cur["updated_at"] = time.time()
    cur["last_result_ar"] = report[:600]
    props[str(key)] = cur
    state["proposals"] = props
    _write(state)
    return {"ok": ok, "report_ar": report}


def status() -> dict[str, Any]:
    refreshed = refresh()
    props = refreshed.get("proposals") or []
    pending = [p for p in props if p.get("status") == "pending"]
    lines = ["💡 اقتراحات زميل لنفسه (بانتظار كلمتك):"]
    if not pending:
        lines.append("• مفيش اقتراحات معلقة — كل الأدوات الأساسية موجودة أو مرفوضة بقرارك ✅")
    for p in pending:
        lines.append(f"• {p['name_ar']}: {p['benefit_ar']} — ({p['how_ar']})")
    return {"ok": True, "proposals": props, "pending": len(pending),
            "report_ar": "\n".join(lines)}
