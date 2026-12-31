"""Record 37: full self-inspection + security scan cores.

Used by the `self_inspect` / `security_scan` tools and the owner routes
(/api/self-inspect, /api/security/scan) plus the twice-daily auto scan.

Safety contract:
- self_inspect is strictly READ-ONLY (syntax compile in memory, AST scans).
- security_scan AUTO-FIXES only trivially safe items (.gitignore gaps,
  world-readable .env mode). Deleting code or changing secrets is NEVER
  automatic — it only reports, and the owner decides. Offensive actions
  always require the owner's explicit approval (standing rule).
"""

from __future__ import annotations

import ast
import json
import os
import re
import stat
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

_SKIP_DIRS = {".git", "__pycache__", "node_modules", ".venv", "venv", "build", "dist", ".arena", ".cache"}
_TEXT_SUFFIXES = {".py", ".js", ".html", ".css", ".md", ".sh", ".yml", ".yaml", ".toml", ".json", ".txt"}

_SECRET_RULES: list[tuple[str, re.Pattern[str], str]] = [
    ("OpenAI-style key (sk-…)", re.compile(r"sk-(?:proj-)?[A-Za-z0-9_-]{20,}"), "critical"),
    ("GitHub token (ghp_…)", re.compile(r"ghp_[A-Za-z0-9]{20,}"), "critical"),
    ("GitHub fine-grained token", re.compile(r"github_pat_[A-Za-z0-9_]{22,}"), "critical"),
    ("AWS access key id", re.compile(r"AKIA[0-9A-Z]{16}"), "critical"),
    ("Google API key (AIza…)", re.compile(r"AIza[0-9A-Za-z_-]{24,}"), "critical"),
    ("Slack token", re.compile(r"xox[baprs]-[A-Za-z0-9-]{10,}"), "critical"),
    ("Private key block", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), "critical"),
    ("JWT", re.compile(r"eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{5,}"), "warning"),
    (
        "hardcoded secret assignment",
        re.compile(r"(?i)\b(api[_-]?key|access[_-]?token|auth[_-]?token|client[_-]?secret|password|passwd)\b\s*[:=]\s*['\"][^'\"]{10,}['\"]"),
        "warning",
    ),
]
_PLACEHOLDER_HINTS = ("example", "placeholder", "your-", "your_", "xxx", "fake", "dummy", "test-", "test_", "changeme", "redacted", "•••")

_DANGEROUS_SINKS = ("eval(", "exec(", "os.system(", "shell=True", "pickle.loads", "pickle.load(")


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _iter_files(root: Path, suffixes: set[str]) -> list[Path]:
    out: list[Path] = []
    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        if any(part in _SKIP_DIRS for part in p.parts):
            continue
        if p.suffix.lower() in suffixes and p.name != ".env":
            out.append(p)
    return out


def _read(p: Path, cap: int = 400_000) -> str:
    try:
        return p.read_text(encoding="utf-8", errors="replace")[:cap]
    except Exception:
        return ""


def _mask(s: str) -> str:
    s = str(s or "")
    return (s[:5] + "•••" + s[-3:]) if len(s) > 10 else "•••"


def run_self_inspect(root: Path | None = None) -> dict[str, Any]:
    """Line-by-line health scan of ZiMiL's own code: syntax errors,
    duplicate definitions, TODO debt, dead-code candidates, biggest files."""
    root = Path(root) if root else repo_root()
    py_files = _iter_files(root, {".py"})
    other_files = _iter_files(root, {".js", ".html", ".css", ".sh"})
    syntax_errors: list[dict[str, Any]] = []
    duplicate_defs: list[dict[str, Any]] = []
    todo_items: list[dict[str, Any]] = []
    defined: dict[str, list[str]] = {}
    file_stats: list[dict[str, Any]] = []
    total_lines = 0

    all_text_by_name: dict[str, str] = {}
    texts: dict[Path, str] = {}
    for p in py_files + other_files:
        texts[p] = _read(p)

    for p in py_files:
        rel = str(p.relative_to(root))
        text = texts[p]
        lines = text.count("\n") + 1
        total_lines += lines
        file_stats.append({"path": rel, "lines": lines, "bytes": p.stat().st_size})
        for i, line in enumerate(text.splitlines(), 1):
            if re.search(r"\b(TODO|FIXME|XXX|HACK)\b", line):
                todo_items.append({"path": rel, "line": i, "text": line.strip()[:160]})
        try:
            tree = ast.parse(text, filename=rel)
        except SyntaxError as exc:
            syntax_errors.append({"path": rel, "line": exc.lineno or 0, "error": str(exc.msg)[:160]})
            continue
        seen_here: dict[str, int] = {}
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                defined.setdefault(node.name, []).append(rel)
                if node.name in seen_here:
                    duplicate_defs.append({"name": node.name, "path": rel, "lines": [seen_here[node.name], node.lineno]})
                seen_here[node.name] = node.lineno
        all_text_by_name[rel] = text

    corpus = "\n".join(all_text_by_name.values())
    dead_candidates: list[dict[str, Any]] = []
    for name, files in sorted(defined.items()):
        if name.startswith("__") or name == "main":
            continue
        refs = len(re.findall(rf"\b{re.escape(name)}\b", corpus))
        if refs <= len(files):
            dead_candidates.append({"name": name, "defined_in": files[0], "references": refs})
            if len(dead_candidates) >= 40:
                break

    file_stats.sort(key=lambda f: -f["lines"])
    crit = len(syntax_errors) + len(duplicate_defs)
    verdict = (
        "الكود سليم بنيوياً: لا أخطاء صياغة ولا تعريفات مكررة."
        if crit == 0
        else f"يوجد {len(syntax_errors)} خطأ صياغة و{len(duplicate_defs)} تعريفاً مكرراً — أولوية إصلاح فورية."
    )
    return {
        "ok": True,
        "root": str(root),
        "scanned_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "files_scanned": len(py_files) + len(other_files),
        "python_files": len(py_files),
        "total_lines_python": total_lines,
        "syntax_errors": syntax_errors[:30],
        "duplicate_definitions": duplicate_defs[:30],
        "dead_code_candidates": dead_candidates,
        "todo_count": len(todo_items),
        "todo_sample": todo_items[:20],
        "largest_files": file_stats[:10],
        "verdict": verdict,
        "workflow_steps": [
            f"جمعت كل ملفات المشروع: {len(py_files)} بايثون + {len(other_files)} واجهة/نص = {len(py_files) + len(other_files)} ملف.",
            "فحصت صياغة كل ملف بايثون سطراً بسطر (تجميع في الذاكرة — لا كتابة ملفات).",
            "دوّرت على تعريفات عليا مكررة (نفس الاسم معرّف أكثر من مرة في نفس الملف/المشروع).",
            "رشّحت الكود الميت: أسماء معرّفة ومفيش أي مرجع تاني ليها في المشروع كله.",
            "عدّيت TODO/FIXME/XXX/HACK وطلّعت أكبر الملفات بالأسطر.",
            "الخطوة الجاية اختيارية من زر «🧹 نظّف ورتّب»: بيشيل الكاش بس (انظر run_cleanup).",
            "بحث الفيديو (video_research) بيتم بنفس أدوات زميل وبيظهر في نفس المكان ده عند تنفيذ أي بحث فيديو من الشات — نتائجه جزء من تقرير العمل الموثّق هنا.",
        ],
        "note": "التحليل قراءة فقط — لا يُحذف أو يُعدّل أي شيء تلقائياً؛ أي تنظيف بقرار المالك.",
    }


_CACHE_DIR_NAMES = {"__pycache__", ".pytest_cache", ".ruff_cache", ".mypy_cache"}


def _dir_size(p: Path) -> int:
    total = 0
    try:
        for f in p.rglob("*"):
            try:
                if f.is_file():
                    total += f.stat().st_size
            except OSError:
                continue
    except Exception:
        return 0
    return total


def run_cleanup(root: Path | None = None, *, apply: bool = False) -> dict[str, Any]:
    """Record 38 (owner: «زر تعديل وتنظيف وتنسيق وترتيب بعد الفحص»):
    safe cleanup plan over regenerable caches ONLY (__pycache__, .pytest_cache,
    .ruff_cache, .mypy_cache, stray .pyc files). Source files are NEVER
    touched automatically — dead-code/duplicate fixes stay owner decisions
    reported by run_self_inspect. With apply=False this is a dry-run plan;
    with apply=True the listed cache items are actually removed."""
    import shutil

    root = Path(root) if root else repo_root()
    steps: list[dict[str, Any]] = []
    total_bytes = 0
    removed = 0

    def _consider(path: Path, kind: str, size: int) -> None:
        nonlocal total_bytes, removed
        rel = str(path.relative_to(root)) if path.is_relative_to(root) else str(path)
        total_bytes += size
        done = False
        if apply:
            try:
                if kind == "dir":
                    shutil.rmtree(path, ignore_errors=True)
                else:
                    path.unlink(missing_ok=True)
                done = not path.exists()
                if done:
                    removed += 1
            except Exception:
                done = False
        steps.append({"action": kind, "path": rel, "bytes": size, "done": done})

    for p in sorted(root.rglob("*")):
        if ".git" in p.parts:
            continue
        try:
            if p.is_dir() and p.name in _CACHE_DIR_NAMES:
                _consider(p, "dir", _dir_size(p))
            elif p.is_file() and p.suffix in (".pyc", ".pyo") and "__pycache__" not in p.parts:
                try:
                    _consider(p, "file", p.stat().st_size)
                except OSError:
                    continue
        except Exception:
            continue

    steps_sorted = sorted(steps, key=lambda s: -int(s.get("bytes") or 0))
    return {
        "ok": True,
        "apply": bool(apply),
        "scanned_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "root": str(root),
        "items_found": len(steps_sorted),
        "bytes_found": total_bytes,
        "removed_count": removed,
        "steps": steps_sorted[:60],
        "workflow_steps": [
            "دوّرت على الكاش القابل لإعادة التوليد بس: __pycache__ و.pytest_cache و.ruff_cache وملفات .pyc الشاردة.",
            "مفيش أي ملف مصدر (كود/واجهة/بيانات) بيتلمس أبداً — الكود الميت والمكررات تقرير للمالك بس.",
            ("اتشال فعلياً: " + str(removed) + " عنصر واتحرر " + str(total_bytes) + " بايت.") if apply else "دي خطة بس (معاينة) — دوس «نظّف فعلياً» للإزالة. الكاش بيتولّد لوحده تاني من غير أثر.",
        ],
        "verdict": (
            f"🧹 اتنظّف {removed} عنصر كاش واتحرر {total_bytes} بايت — المشروع أخف، وصفر كود اتلمس."
            if apply and removed
            else (f"لقيت {len(steps_sorted)} عنصر كاش ({total_bytes} بايت) جاهز للتنضيف — دوس «🧹 نظّف فعلياً»." if steps_sorted else "المشروع نضيف أصلاً: مفيش كاش متراكم.")
        ),
        "note": "التنظيف التلقائي للكاش فقط. حذف كود ميت أو تعديل مكررات يفضل بقرار المالك من تقرير الفحص الشامل.",
    }


def _git_ls_files(root: Path, name: str) -> bool:
    try:
        proc = subprocess.run(["git", "ls-files", "--error-unmatch", name], cwd=str(root), capture_output=True, text=True, timeout=15)
        return proc.returncode == 0
    except Exception:
        return False


def _pip_audit_findings(root: Path) -> list[dict[str, Any]] | None:
    """None when pip-audit is unavailable; otherwise its vuln list (capped)."""
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "pip_audit", "-f", "json"],
            cwd=str(root), capture_output=True, text=True, timeout=120,
        )
    except Exception:
        return None
    if proc.returncode not in (0, 1) or not (proc.stdout or "").strip():
        return None
    try:
        data = json.loads(proc.stdout)
    except Exception:
        return None
    deps = data.get("dependencies") or []
    out: list[dict[str, Any]] = []
    for dep in deps:
        for vuln in dep.get("vulns") or []:
            out.append(
                {
                    "package": dep.get("name"),
                    "version": dep.get("version"),
                    "id": vuln.get("id"),
                    "fix_versions": vuln.get("fix_versions") or [],
                    "description": str(vuln.get("description") or "")[:200],
                }
            )
    return out[:30]


def run_security_scan(root: Path | None = None, *, auto_fix: bool = True) -> dict[str, Any]:
    """Scan ZiMiL for leaked secrets, exposed config, dangerous sinks and
    known dependency vulnerabilities. Auto-fixes ONLY trivially safe items
    (.gitignore gap, world-readable .env). Everything else is reported
    with its damage and fix for the owner to approve."""
    root = Path(root) if root else repo_root()
    findings: list[dict[str, Any]] = []
    fixed: list[str] = []

    def add(severity: str, title: str, detail: str, fix: str, *, auto_fixed: bool = False) -> None:
        findings.append({"severity": severity, "title": title, "detail": detail, "fix": fix, "auto_fixed": auto_fixed})

    secret_hits = 0
    for p in _iter_files(root, _TEXT_SUFFIXES):
        rel = str(p.relative_to(root))
        in_tests = rel.startswith("tests" + os.sep) or "/tests/" in rel.replace(os.sep, "/")
        text = _read(p)
        for label, rx, sev in _SECRET_RULES:
            for m in rx.finditer(text):
                raw = m.group(0)
                if any(h in raw.lower() for h in _PLACEHOLDER_HINTS):
                    continue
                line_no = text.count("\n", 0, m.start()) + 1
                real_sev = "info" if in_tests else sev
                add(
                    real_sev,
                    f"سرّ محتمل مكشوف: {label}",
                    f"{rel}:{line_no} — {_mask(raw)}",
                    "احذف السر من الكود فوراً، ضعه في .env/البيئة، ودوّر المفتاح الأصلي عند المزود لأنه صار مكشوفاً.",
                )
                secret_hits += 1
                if secret_hits >= 40:
                    break
            if secret_hits >= 40:
                break

    env_path = root / ".env"
    if _git_ls_files(root, ".env"):
        add("critical", ".env مُتتبَّع في Git", "ملف .env (وكل المفاتيح فيه) قد يصل لمستودع GitHub.", "أزله من التتبع: git rm --cached .env — ودوّر كل المفاتيح داخله.")
    gitignore = root / ".gitignore"
    gi_text = _read(gitignore) if gitignore.exists() else ""
    if ".env" not in [ln.strip() for ln in gi_text.splitlines()]:
        did = False
        if auto_fix:
            try:
                with gitignore.open("a", encoding="utf-8") as fh:
                    fh.write("\n.env\n.env.*\n!/.env.example\n")
                did = True
                fixed.append(".gitignore: أُضيفت قاعدة حماية .env")
            except Exception:
                did = False
        add("warning", ".gitignore بلا حماية .env", "خطر أن يُرفع ملف البيئة بالخطأ مع أي تحديث.", "أضف الأسطر: .env و .env.* (مع استثناء .env.example).", auto_fixed=did)
    if env_path.exists():
        try:
            mode = stat.S_IMODE(env_path.stat().st_mode)
            if mode & 0o004:
                did = False
                if auto_fix:
                    try:
                        env_path.chmod(0o600)
                        did = True
                        fixed.append(".env: ضُبطت صلاحياته 600")
                    except Exception:
                        did = False
                add("warning", ".env مقروء للجميع", f"صلاحيات الملف {oct(mode)} تسمح لأي مستخدم محلي بقراءة مفاتيحك.", "chmod 600 .env", auto_fixed=did)
        except Exception:
            pass
    else:
        add("info", "لا يوجد .env حالياً", "المفاتيح تُقرأ من بيئة عملية التشغيل.", "عند تجهيز المفاتيح أنشئ .env بصلاحيات 600 ولا تضعه في Git أبداً.")

    for p in _iter_files(root, {".py"}):
        rel = str(p.relative_to(root))
        text = _read(p)
        for sink in _DANGEROUS_SINKS:
            n = text.count(sink)
            if n:
                add(
                    "info",
                    f"نقطة حساسة: {sink}",
                    f"{rel} — يتكرر {n} مرة. بستخدمها زميل داخلياً (معمل اختبار/أدوات مالك) لكنها خط الدفاع الأول لو وصل كود خارجي.",
                    "راجع أن كل استخدام خلف صلاحية مالك/معمل معزول، ولا تقبل كوداً من الويب أو المحادثات كأمر تنفيذي مباشر.",
                )

    app_py = root / "web_app.py"
    if app_py.exists():
        t = _read(app_py)
        if "Access-Control-Allow-Origin" in t and '"*"' in t:
            add("info", "CORS مفتوح (*)", "الخادم يرد على أي أصل — مقبول لتطبيق محلي لكنه يوسّع سطح الهجوم لو تعرّض السيرفر للإنترنت.", "اجعله أصلاً محدداً (جهاز المالك) عند النشر العام؛ على الجهاز المحلي الخطر محدود.")

    vulns = _pip_audit_findings(root)
    if vulns is None:
        add("info", " pip-audit غير مثبّت", "لا أستطيع فحص ثغرات المكتبات المعروفة تلقائياً بدونه.", "ثبّته: pip install pip-audit — ثم سيظهر الفحص هنا (مع الإصلاحات المقترحة لكل حزمة).")
    elif vulns:
        for v in vulns:
            add(
                "warning",
                f"ثغرة معروفة في {v['package']} {v.get('version') or ''}",
                f"{v.get('id') or ''} — {v.get('description') or ''}",
                (f"حدّث الحزمة للإصدارات الآمنة: {', '.join(v.get('fix_versions') or [])}" if v.get("fix_versions") else "حدّث الحزمة لأحدث إصدار آمن."),
            )
    else:
        add("info", "المكتبات نظيفة من الثغرات المعروفة", "pip-audit لم يجد ثغرات معروفة في الحزم المثبتة الآن.", "كرر الفحص دورياً — أضيفه للفحص الدوري كل 12 ساعة مع باقي الفحص.")

    add(
        "info",
        "المستودع العام: حذر مضاعف",
        "زميل يعمل من مستودع عام باتفاق مؤجل مع المالك — أي سر يتسرب للكود يصبح علنياً فوراً.",
        "اجعل المستودع خاصاً (Settings ←visibility) عند تجهيز توكن Termux، وفعّل الحماية من الأسرار في GitHub (Secret scanning) — يظل المالك يذكّرك بهذا يومياً.",
    )

    counts = {"critical": 0, "warning": 0, "info": 0}
    for f in findings:
        counts[f["severity"]] = counts.get(f["severity"], 0) + 1
    verdict = (
        "🛡️ الوضع آمن: لا أسرار مكشوفة ولا مشاكل حرجة."
        if counts["critical"] == 0 and counts["warning"] == 0
        else f"وُجدت {counts['critical']} مشكلة حرجة و{counts['warning']} تحذيراً — راجع القائمة وطبّق الإصلاحات (الآمن منها طُبّق تلقائياً فقط)."
    )
    return {
        "ok": True,
        "scanned_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "counts": counts,
        "findings": findings,
        "auto_fixed": fixed,
        "verdict": verdict,
        "recommendations": [
            "pip-audit دورياً لثغرات المكتبات + bandit لفحص كود بايثون أمنياً + gitleaks قبل كل رفع لمسح الأسرار.",
            "تدوير المفاتيح دورياً (كل 90 يوماً) وعند أي شك في تسرب — وأبول مفاتيح قديمة فوراً.",
            "تفعيل تحقق ثنائي (2FA) على حساب GitHub وحسابات المزودين، ومستودع خاص عند الإمكان.",
            "أي فعل هجومي أو اختبار اختراق على هدف خارجي: بموافقة المالك الصريحة كل مرة — الدفاع والترميم ذاتي، والهجوم ممنوع من غير إذن.",
        ],
        "note": "الإصلاح التلقائي محدود عمداً في العناصر الآمنة فقط (.gitignore/صلاحيات .env). الباقي تقرير للمالك — لا حذف ولا تدوير مفاتيح من غير قراره.",
    }


def run_deep_audit(root: Path | None = None) -> dict[str, Any]:
    """Record 64: a Claude-Code-style deep audit INSIDE ZiMiL itself —
    the owner asked for ZiMiL to carry the same first-pass expertise:
    find the vulnerabilities and the bugs, and say the strengths and
    the weaknesses plainly. Strictly READ-ONLY and bounded:

    1. static self-inspection (syntax, duplicate defs, dead code);
    2. exposed-secrets scan (non-test files, placeholders skipped);
    3. dangerous-sink inventory (shell=True/eval/pickle/...);
    4. Dockerfile COPY coverage vs the packages web_app imports;
    5. JS RUNTIME smoke (scripts/js_runtime_smoke.js fake-DOM load —
       catches ReferenceErrors that syntax checks cannot);
    6. endpoint-auth heuristic (routes with no owner check nearby);
    7. git hygiene (tracked .env / CONTINUITY, uncommitted changes);
    8. strengths inventory (test count, CI, version consistency).
    """
    import shutil as _shutil

    root = Path(root) if root else repo_root()
    issues: list[dict[str, Any]] = []
    strengths: list[str] = []

    def _issue(sev: str, title: str, detail: str, where: str = "") -> None:
        issues.append({"severity": sev, "title_ar": title, "detail_ar": detail, "where": where})

    # ---- 1) static self-inspection -------------------------------------
    insp = run_self_inspect(root)
    if insp.get("syntax_errors"):
        _issue("critical", f"عندنا {len(insp['syntax_errors'])} خطأ صياغة في كود بايثون",
               "الكود ده مش هيشتغل أصلًا — أولوية إصلاح فورية.", "; ".join(e["path"] for e in insp["syntax_errors"][:5]))
    else:
        strengths.append("كود بايثون سليم الصياغة بالكامل (فحص سطر بسطر).")
    if insp.get("duplicate_definitions"):
        _issue("high", f"عندنا {len(insp['duplicate_definitions'])} تعريف مكرر", "نفس الاسم معرّف أكثر من مرة — الثاني بيغطي على الأول وده مصدر أخطاء خفية.", "; ".join(d["path"] for d in insp["duplicate_definitions"][:5]))
    for f in (insp.get("largest_files") or [])[:6]:
        if f["lines"] > 4500:
            _issue("medium", f"ملف ضخم: {f['path']} ({f['lines']} سطر)", "الملفات الكبيرة صعبة الصيانة ومراجعتها — جدولة تقسيمها على وحدات أصغر.", f["path"])
    if insp.get("todo_count"):
        _issue("info", f"عندنا {insp['todo_count']} علامة TODO/FIXME", "ديون تقنية متسجلة — راجعها دوريًا ونضّف اللي اتحل.", "")
    dead_n = len(insp.get("dead_code_candidates") or [])
    if dead_n > 15:
        _issue("info", f"عندنا {dead_n} دالة مرشحة كود ميت", "معرّفة ومفيش مراجع ليها في المشروع — اتأكد منها قبل حذف أي حاجة (القرار للمالك).", "")

    # ---- 2+3) secrets + dangerous sinks (non-test files) ---------------
    def _rel_parts(p: Path) -> tuple[str, ...]:
        try:
            return p.relative_to(root).parts
        except Exception:
            return ()

    text_files = [p for p in _iter_files(root, set(_TEXT_SUFFIXES)) if not (len(_rel_parts(p)) > 0 and _rel_parts(p)[0] == "tests")]
    secret_hits: list[str] = []
    for p in text_files:
        txt = _read(p)
        for rule_name, pat, sev in _SECRET_RULES:
            for m in pat.finditer(txt):
                frag = m.group(0).lower()
                if any(h in frag for h in _PLACEHOLDER_HINTS):
                    continue
                rel = str(p.relative_to(root))
                secret_hits.append(f"{rule_name} في {rel}")
                break
            if len(secret_hits) >= 20:
                break
        if len(secret_hits) >= 20:
            break
    if secret_hits:
        _issue("critical", f"لقينا {len(secret_hits)} سرّ محتمل مكشوف في الكود", "؛ ".join(secret_hits[:8]) + " — لو حقيقي: دوّر المفتاح فورًا وبدّل اللي اتسرّب.", "")
    else:
        strengths.append("مفيش مفاتيح سرية مكشوفة في ملفات المشروع (فحص بأنماط المفاتيح المعروفة).")

    py_texts = {p: _read(p) for p in text_files if p.suffix == ".py"}
    sink_notes: list[str] = []
    for sink in _DANGEROUS_SINKS:
        where = [str(p.relative_to(root)) for p, t in py_texts.items() if sink in t]
        if where:
            sink_notes.append(f"{sink} في {len(where)} ملف ({'، '.join(where[:4])})")
    if sink_notes:
        _issue("info", "أماكن تنفيذ أوامر/كود ديناميكي في المشروع", "؛ ".join(sink_notes) + " — ده طبيعي لأدوات المالك، المهم كل واحدة وراها بوابة تحقق (مالك/جلسة).", "")

    # ---- 4) Dockerfile COPY coverage ------------------------------------
    dockerfile = root / "Dockerfile"
    if not dockerfile.is_file():
        _issue("high", "مفيش Dockerfile في المشروع", "التشغيل في حاويات مش هيشتغل من غيره.", "Dockerfile")
    else:
        dtext = dockerfile.read_text(encoding="utf-8", errors="ignore")
        sources: set[str] = set()
        for m in re.finditer(r"^\s*COPY\s+(.+?)\s+\S+\s*$", dtext, re.M):
            for tok in m.group(1).split():
                sources.add(tok.rstrip("/").split("/")[-1])
        web_app_text = (root / "web_app.py").read_text(encoding="utf-8", errors="ignore") if (root / "web_app.py").is_file() else ""
        pkgs = set()
        for m in re.finditer(r"^\s*(?:from|import)\s+([A-Za-z_][\w]*)", web_app_text, re.M):
            name = m.group(1)
            if (root / name).is_dir():
                pkgs.add(name)
        missing_pkgs = sorted(pkgs - sources)
        if missing_pkgs:
            _issue("critical", "الـ Dockerfile مش بينسخ حزم مستوردة: " + "، ".join(missing_pkgs),
                   "التشغيل في Docker هيقع بـ No module named — ضيف COPY للفولدرات الناقصة.", "Dockerfile")
        elif pkgs:
            strengths.append("الـ Dockerfile بينسخ كل الحزم اللي السيرفر بيستوردها.")
        if "docker build" in (root / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8", errors="ignore"):
            strengths.append("CI بيبني صورة Docker بجد كل مرة — أي كسر في الـ Dockerfile بيظهر فورًا.")

    # ---- 5) JS runtime smoke --------------------------------------------
    node = _shutil.which("node")
    harness = root / "scripts" / "js_runtime_smoke.js"
    core_js = [root / n for n in ("ui/app.js", "ui/zimil-v2.js", "ui/v250-hub.js", "ui/zimil-avatar.js", "ui/sw.js")]
    core_js = [p for p in core_js if p.is_file()]
    js_ok = 0
    if node and harness.is_file() and core_js:
        try:
            proc = subprocess.run([node, str(harness), *[str(p) for p in core_js]],
                                  cwd=str(root), capture_output=True, text=True, timeout=30)
            for line in (proc.stdout or "").splitlines():
                if line.startswith("RUNTIME-ERROR "):
                    _issue("high", "خطأ تشغيل في ملف واجهة", line.split("::", 1)[-1].strip(), line.split()[1] if len(line.split()) > 1 else "")
                elif line.startswith("OK "):
                    js_ok += 1
            if js_ok == len(core_js):
                strengths.append(f"فحص تشغيل الواجهة: {js_ok} ملفات جافاسكريبت اتحمّلت من غير أخطاء وقت التشغيل (مش بس صياغة).")
        except Exception as exc:
            _issue("medium", "فحص تشغيل الجافاسكريبت ما كملش", f"{type(exc).__name__}: {str(exc)[:120]}", "")
    elif core_js:
        _issue("info", "فحص تشغيل الجافاسكريبت اتخطى", "node مش موجود على الجهاز — الفحص التشغيلي محتاج Node (في Termux: pkg install nodejs).", "")

    # ---- 6) endpoint-auth heuristic --------------------------------------
    candidates: list[str] = []
    seen_paths: set[str] = set()
    _skip_prefixes = ("/api/auth/", "/api/health", "/api/telegram", "/api/apk/latest")
    for p in [root / "web_app.py", *sorted((root / "zimil" / "web").glob("*.py"))]:
        if not p.is_file():
            continue
        lines = p.read_text(encoding="utf-8", errors="ignore").splitlines()
        for i, line in enumerate(lines):
            m = re.search(r'path == "(/api/[^"]+)"', line)
            if not m:
                continue
            route = m.group(1)
            if route in seen_paths or route.startswith(_skip_prefixes):
                continue
            seen_paths.add(route)
            window = chr(10).join(lines[i:i + 14])
            if not any(k in window for k in ("is_owner", "authenticated", "_guest_blocked", "actor[")):
                candidates.append(route)
    if candidates:
        _issue("info", f"عندنا {len(candidates)} نقطة وصول من غير تحقق مالك صريح جنبها في الكود (قائمة مراجعة)",
               "الخادم بيقفل غير المسجلين عمومًا (401)، فدي مش ثغرات مؤكدة — دي قائمة مراجعة بشرية لصلاحيات المالك تحديدًا: " + "، ".join(candidates[:14]), "")

    # ---- 7) git hygiene ---------------------------------------------------
    if _git_ls_files(root, ".env"):
        _issue("critical", "ملف .env (المفاتيح) متتبّع في git!", "لو اترفع على GitHub فالمفاتيح اتسرّبت — دوّرها كلها فورًا.", ".env")
    if _git_ls_files(root, "CONTINUITY.md"):
        _issue("medium", "ملف CONTINUITY الداخلي لسه متتبّع في git", "ده دفتر شغل داخلي — الأصح يبقى محلي بس ومتجاهَل (Record 63).", "CONTINUITY.md")
    try:
        proc = subprocess.run(["git", "status", "--porcelain"], cwd=str(root), capture_output=True, text=True, timeout=15)
        dirty = [ln for ln in (proc.stdout or "").splitlines() if ln.strip()]
        if dirty:
            _issue("info", f"عندنا {len(dirty)} تعديل لسه ما اتحفظش في git", "طبيعي أثناء الشغل — احفظ وادفع أول ما تخلص دفعة.", "")
    except Exception:
        pass

    # ---- 8) strengths inventory ------------------------------------------
    tests_dir = root / "tests"
    test_count = 0
    test_files = 0
    if tests_dir.is_dir():
        for p in tests_dir.glob("test_*.py"):
            test_files += 1
            try:
                test_count += p.read_text(encoding="utf-8", errors="ignore").count("def test_")
            except Exception:
                pass
    if test_count:
        strengths.append(f"عندنا {test_count} اختبار آلي في {test_files} ملف — والـ CI بيشغّلهم على كل دفعة.")
    wf_dir = root / ".github" / "workflows"
    if wf_dir.is_dir() and list(wf_dir.glob("*.yml")):
        strengths.append(f"عندنا {len(list(wf_dir.glob('*.yml')))} سير عمل CI (اختبارات + APK + لقطات واجهة).")

    def _ver_from(path: Path, pattern: str) -> str:
        try:
            m = re.search(pattern, path.read_text(encoding="utf-8", errors="ignore"))
            return m.group(1) if m else ""
        except Exception:
            return ""

    v_cfg = _ver_from(root / "zimil" / "core" / "config.py", r'APP_VERSION\s*=\s*"([^"]+)"')
    v_pkg = ""
    try:
        v_pkg = str(json.loads((root / "android" / "package.json").read_text(encoding="utf-8")).get("version") or "")
    except Exception:
        pass
    if v_cfg and v_pkg and v_cfg == v_pkg:
        strengths.append(f"رقم الإصدار موحّد في كل الأماكن: {v_cfg}.")
    elif v_cfg and v_pkg:
        _issue("medium", "أرقام الإصدار مش موحدة", f"config.py بيقول {v_cfg} وandroid/package.json بيقول {v_pkg} — شغّل scripts/bump_version.py.", "")

    order = {"critical": 0, "high": 1, "medium": 2, "info": 3}
    issues.sort(key=lambda it: order.get(it["severity"], 9))
    counts = {"critical": 0, "high": 0, "medium": 0, "info": 0}
    for it in issues:
        counts[it["severity"]] = counts.get(it["severity"], 0) + 1
    if counts["critical"]:
        summary = f"الفحص الشامل: لازم تتصلّح فورًا — عندنا {counts['critical']} مشكلة خطيرة و{counts['high']} عالية قبل أي نشر."
    elif counts["high"]:
        summary = f"الفحص الشامل: مفيش خطير، بس عندنا {counts['high']} مشكلة عالية محتاجة إصلاح قبل النشر العام."
    elif counts["medium"]:
        summary = f"الفحص الشامل: المشروع سليم في الأساسيات — عندنا {counts['medium']} ملاحظة متوسطة للتحسين."
    else:
        summary = "الفحص الشامل: المشروع سليم — مفيش مشاكل خطيرة أو عالية، وباقي ملاحظات صيانة بسيطة بس."
    return {
        "ok": True,
        "scanned_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "summary_ar": summary,
        "strengths_ar": strengths,
        "issues": issues,
        "counts": counts,
        "checks": {
            "files_scanned": insp.get("files_scanned"),
            "python_lines": insp.get("total_lines_python"),
            "js_runtime_files": len(core_js),
            "js_runtime_ok": js_ok,
            "test_count": test_count,
            "test_files": test_files,
            "version": v_cfg,
        },
        "note": "فحص قراءة فقط — مش بيعدّل ولا بيحذف أي حاجة؛ الإصلاح قرار المالك.",
    }
