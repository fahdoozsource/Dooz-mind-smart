"""ZiMiL self-check — Record 59 (owner suggestion 3).

Runs right after `dooz update` (and any time via `dooz check`):
boots the core modules, verifies the unified version spots, ffmpeg,
the offline Vosk model, node, data-dir writability and API keys.
Prints an Arabic report and saves it to data/selfcheck_report.json.
`--fix` applies the safe fixes (install ffmpeg via pkg when missing)
— running it is the owner's explicit approval.
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


_LOG = logging.getLogger(__name__)


def _write_report(payload: dict, data_dir: Path | None = None) -> tuple[bool, str]:
    """Atomically persist the self-check report with owner-only file permissions."""
    try:
        if data_dir is None:
            from zimil.core.config import DATA_DIR

            data_dir = DATA_DIR
        data_dir.mkdir(parents=True, exist_ok=True)
        report_path = data_dir / "selfcheck_report.json"
        fd, temp_name = tempfile.mkstemp(prefix=".selfcheck-report-", suffix=".tmp", dir=data_dir)
        temp_path = Path(temp_name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(json.dumps(payload, ensure_ascii=False, indent=1))
                handle.flush()
                os.fsync(handle.fileno())
            os.chmod(temp_path, 0o600)
            os.replace(temp_path, report_path)
            os.chmod(report_path, 0o600)
        finally:
            temp_path.unlink(missing_ok=True)
        return True, ""
    except Exception as exc:  # noqa: BLE001
        _LOG.error("Unable to persist self-check report (%s)", type(exc).__name__)
        return False, type(exc).__name__


def _check(name_ar: str, level: str, detail_ar: str, fix_hint_ar: str = "") -> dict:
    return {"name_ar": name_ar, "level": level, "detail_ar": detail_ar,
            "fix_hint_ar": fix_hint_ar}


def run_checks() -> tuple[list[dict], str]:
    sys.path.insert(0, str(ROOT))
    results: list[dict] = []
    version = "?"
    # 1) core files compile
    bad = []
    for rel in ("web_app.py", "zimil/core/config.py", "zimil/memory/router_memory.py"):
        try:
            compile((ROOT / rel).read_text(encoding="utf-8"), rel, "exec")
        except Exception as exc:  # noqa: BLE001
            bad.append(f"{rel}: {type(exc).__name__}")
    results.append(_check("تجميع الكود الأساسي", "fail" if bad else "ok",
                            "فيه ملفات مش بتتجمع: " + "، ".join(bad) if bad else "كله بيتجمع نضيف"))
    # 2) modules boot + version
    try:
        from zimil.core import config as _cfg

        version = str(_cfg.APP_VERSION)
        results.append(_check("إقلاع وحدات زميل", "ok", f"الإصدار الحالي v{version}"))
    except Exception as exc:  # noqa: BLE001
        results.append(_check("إقلاع وحدات زميل", "fail", f"فشل الاستيراد: {type(exc).__name__}: {exc}"))
    # 3) unified version spots
    try:
        sw = (ROOT / "ui" / "sw.js").read_text(encoding="utf-8", errors="ignore")
        m = re.search(r"zimil-v([\d.]+)", sw)
        pkg_v = ""
        pkg = ROOT / "android" / "package.json"
        if pkg.exists():
            pkg_v = str(json.loads(pkg.read_text(encoding="utf-8")).get("version") or "")
        sw_v = m.group(1) if m else ""
        unified = version == sw_v and (not pkg_v or pkg_v == version)
        results.append(_check("توحيد رقم الإصدار", "ok" if unified else "fail",
                                f"الكود v{version} — كاش الواجهة v{sw_v or '?'} — التطبيق v{pkg_v or '?'}"))
    except Exception as exc:  # noqa: BLE001
        results.append(_check("توحيد رقم الإصدار", "warn", f"تعذّر الفحص: {type(exc).__name__}"))
    # 4) ffmpeg
    if shutil.which("ffmpeg"):
        results.append(_check("ضغط الفيديو (ffmpeg)", "ok", "ffmpeg موجود — ضغط الفيديو والصوت شغال"))
    else:
        results.append(_check("ضغط الفيديو (ffmpeg)", "warn",
                                "ffmpeg مش موجود — ضغط الفيديو مش هيشتغل (الباقي شغال عادي)",
                                "التثبيت: pkg install ffmpeg -y — أو `dooz fix`"))
    # 5) offline Vosk model
    vosk = ROOT / "zm_vosk_ar"
    if vosk.is_dir() and any(vosk.iterdir()):
        results.append(_check("التفريغ الصوتي المحلي (Vosk)", "ok", "نموذج Vosk العربي موجود"))
    else:
        results.append(_check("التفريغ الصوتي المحلي (Vosk)", "warn",
                                "نموذج Vosk مش موجود — التفريغ المحلي أوفلاين مش جاهز (التفريغ بأونلاين شغال)"))
    # 6) node (JS syntax checks)
    if shutil.which("node"):
        results.append(_check("Node.js (فحص الواجهة)", "ok", "node موجود"))
    else:
        results.append(_check("Node.js (فحص الواجهة)", "warn", "node مش موجود — فحص جافاسكريبت مش هيشتغل"))
    # 7) data dir writable
    try:
        from zimil.core.config import DATA_DIR

        DATA_DIR.mkdir(parents=True, exist_ok=True)
        probe = DATA_DIR / ".selfcheck_probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        results.append(_check("مجلد البيانات", "ok", "قابل للكتابة — الذاكرة والقواعد هتتحفظ"))
    except Exception as exc:  # noqa: BLE001
        results.append(_check("مجلد البيانات", "fail", f"مش قابل للكتابة: {type(exc).__name__}"))
    # 8) at least one provider key
    key_names = ("OPENROUTER_API_KEY", "GEMINI_API_KEY", "GROQ_API_KEY", "NVIDIA_API_KEY",
                 "MISTRAL_API_KEY", "COHERE_API_KEY", "DEEPSEEK_API_KEY", "OPENAI_API_KEY",
                 "ANTHROPIC_API_KEY")
    import os

    have = [k for k in key_names if (os.environ.get(k) or "").strip()]
    results.append(_check("مفاتيح المزودين", "ok" if have else "warn",
                            f"فيه {len(have)} مفتاح مضبوط" if have else "مفيش أي مفتاح مضبوط — زميل مش هيعرف يرد من الموديلات لحد ما تضيف واحد في .env",
                            "ضيف مفتاح واحد على الأقل (مثلًا OPENROUTER_API_KEY) في ملف .env"))
    return results, version


def apply_fixes(results: list[dict]) -> list[dict]:
    """Record 59: safe auto-fixes only, run on the owner's explicit
    `dooz fix` command (= his approval to solve)."""
    fixes: list[dict] = []
    ffmpeg_row = next((r for r in results if r["name_ar"].startswith("ضغط الفيديو")), None)
    if ffmpeg_row and ffmpeg_row["level"] != "ok":
        if shutil.which("pkg"):
            try:
                proc = subprocess.run(["pkg", "install", "-y", "ffmpeg"],
                                      capture_output=True, text=True, timeout=900)
                ok = shutil.which("ffmpeg") is not None
                fixes.append(_check("تثبيت ffmpeg", "ok" if ok else "fail",
                                    "اتثبّت وضغط الفيديو بقى شغال" if ok else
                                    f"التثبيت ما كملش (خروج {proc.returncode}) — جرّب بنفسك: pkg install ffmpeg -y"))
            except Exception as exc:  # noqa: BLE001
                fixes.append(_check("تثبيت ffmpeg", "fail", f"فشل التثبيت: {type(exc).__name__}"))
        else:
            fixes.append(_check("تثبيت ffmpeg", "warn", "أمر pkg مش موجود على الجهاز ده — ثبّت ffmpeg بالطريقة المناسبة لجهازك"))
    return fixes


def run_auto_check(trigger_ar: str = "") -> dict:
    """Record 60 (owner): programmatic run for the automatic triggers
    (server start + network regain). Same 8 checks and same report
    file as the CLI; never prompts and never installs anything."""
    results, version = run_checks()
    fails = [r for r in results if r["level"] == "fail"]
    warns = [r for r in results if r["level"] == "warn"]
    if fails:
        summary = f"فيه {len(fails)} مشكلة لازم تتصلح. شغّل `dooz check` للتفاصيل."
    elif warns:
        summary = f"الأساسيات شغالة ✅ — وفيه {len(warns)} تنبيه (مش بيوقف الشغل)."
    else:
        summary = "كل الفحوصات خضراء ✅ — المشروع سليم."
    if trigger_ar:
        summary = f"[{trigger_ar}] " + summary
    report_ok, report_error = _write_report(
        {"at": time.time(), "version": version, "trigger": trigger_ar,
         "results": results, "summary_ar": summary}
    )
    if not report_ok:
        results.append(_check("حفظ تقرير الفحص", "fail", f"تعذّر حفظ التقرير ({report_error})"))
        fails = [r for r in results if r["level"] == "fail"]
        warns = [r for r in results if r["level"] == "warn"]
        summary = f"فشل حفظ تقرير الفحص ({report_error})؛ لا تعتبر الفحص ناجحاً."
        if trigger_ar:
            summary = f"[{trigger_ar}] " + summary
    return {"ok": not fails, "fails": len(fails), "warns": len(warns),
            "summary_ar": summary, "results": results}


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    do_fix = "--fix" in argv
    results, version = run_checks()
    fixes = apply_fixes(results) if do_fix else []
    if fixes:
        # refresh the ffmpeg row after a successful install
        for f in fixes:
            if f["level"] == "ok":
                for r in results:
                    if r["name_ar"].startswith("ضغط الفيديو"):
                        r["level"], r["detail_ar"] = "ok", "ffmpeg موجود — ضغط الفيديو والصوت شغال"
    all_rows = results + fixes
    fails = [r for r in all_rows if r["level"] == "fail"]
    warns = [r for r in all_rows if r["level"] == "warn"]
    icons = {"ok": "✅", "warn": "⚠️", "fail": "❌"}
    print(f"🩺 فحص زميل الذاتي — ZiMiL v{version}")
    for r in all_rows:
        hint = f"  ← الحل: {r['fix_hint_ar']}" if r.get("fix_hint_ar") and r["level"] != "ok" else ""
        print(f"{icons.get(r['level'], '?')} {r['name_ar']}: {r['detail_ar']}{hint}")
    if fails:
        summary = f"فيه {len(fails)} مشكلة لازم تتصلح قبل ما تعتمد على التحديث."
    elif warns:
        summary = f"الأساسيات شغالة ✅ — وفيه {len(warns)} تنبيه (مش بيوقف الشغل). شغّل `dooz fix` لإصلاح البسيط بموافقتك."
    else:
        summary = "كل الفحوصات خضراء ✅ — التحديث سليم."
    print(f"🏁 {summary}")
    report_ok, report_error = _write_report(
        {"at": time.time(), "version": version, "results": all_rows,
         "summary_ar": summary}
    )
    if not report_ok:
        print(f"❌ تعذّر حفظ تقرير الفحص ({report_error}) — راجع صلاحيات مجلد البيانات.")
        return 2
    return 2 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
