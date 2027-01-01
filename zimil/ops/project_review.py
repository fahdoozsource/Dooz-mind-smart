"""Record 52 (owner): the whole-project re-review, every single time.

After ANY edit — to ZiMiL itself above all, or to any project ZiMiL
builds — the work is re-read from the beginning: file by file, code by
code, line by line, word by word, symbol by symbol. Dead code with no
use, wrong code, things out of place, things needing order — all of it
surfaced in one Arabic report so nothing rotten survives an edit.

This is the deterministic structural pass (the agent/Krombo reviews
carry the deeper judgment): syntax of every Python file, duplicate
definitions, TODO/FIXME debt, possibly-dead modules (never referenced
anywhere else), secret-shaped strings, version consistency, giant
files, the tree classifier's [OTHER] leftovers, and — Record 52 — any
remaining trace of the deleted wake phrases. Report ONLY: this module
never deletes or rewrites anything.
"""

from __future__ import annotations

import ast
import json
import os
import tempfile
import re
import time
from pathlib import Path
from typing import Any

from zimil.core.config import DATA_DIR

_STATE_FILE = DATA_DIR / "project_review.json"
_ROOT = Path(__file__).resolve().parents[2]
_SKIP_DIRS = {".git", ".venv", "venv", "__pycache__", "node_modules", ".arena", ".pytest_cache", "data", "backups", "allowed_external", "secrets", "build", "dist"}
_OLD_WAKE_1 = "رد " + "يا زميل"
_OLD_WAKE_2 = "يا زميل" + " رد"
_SECRET_RE = re.compile(
    r"(sk-[A-Za-z0-9_-]{16,}|AKIA[0-9A-Z]{16}|BEGIN (RSA )?PRIVATE KEY|"
    r"api[_-]?key\s*[:=]\s*[\"'][^\"'\s]{12,}[\"']|password\s*[:=]\s*[\"'][^\"'\s]{6,}[\"'])",
    re.I,
)
_PLACEHOLDER_WORDS = ("fake", "test", "example", "placeholder", "your-", "xxx", "demo", "dummy")


def _py_files(root: Path) -> list[Path]:
    out: list[Path] = []
    for base in ("zimil", "tools", "scripts", "tests"):
        d = root / base
        if d.exists():
            out += [p for p in d.rglob("*.py") if not p.is_symlink() and not any(s in p.parts for s in _SKIP_DIRS)]
    f = root / "web_app.py"
    if f.exists():
        out.append(f)
    return sorted(out)


def review_project(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or _ROOT)
    findings: list[str] = []
    details: dict[str, Any] = {}

    syntax_errors: list[str] = []
    py_files = _py_files(root)
    for p in py_files:
        try:
            compile(p.read_text(encoding="utf-8", errors="ignore"), str(p), "exec")
        except SyntaxError as exc:
            syntax_errors.append(f"{p.relative_to(root)}:{exc.lineno} — {exc.msg}")
    details["syntax_errors"] = syntax_errors
    details["python_files"] = len(py_files)
    if syntax_errors:
        findings.append(f"أخطاء صياغة في {len(syntax_errors)} ملف: " + "؛ ".join(syntax_errors[:5]))

    duplicates: list[str] = []
    for p in py_files:
        try:
            tree = ast.parse(p.read_text(encoding="utf-8", errors="ignore"))
        except Exception:
            continue
        seen: dict[str, int] = {}
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                seen[node.name] = seen.get(node.name, 0) + 1
        for name, n in seen.items():
            if n > 1:
                duplicates.append(f"{p.relative_to(root)}: «{name}» معرف {n} مرات")
    details["duplicate_defs"] = duplicates
    if duplicates:
        findings.append(f"تعريفات مكررة ({len(duplicates)}): " + "؛ ".join(duplicates[:5]))

    debt: list[str] = []
    for p in py_files:
        if "tests" in p.parts:
            continue
        for m in re.finditer(r"\b(TODO|FIXME|XXX|HACK)\b", p.read_text(encoding="utf-8", errors="ignore")):
            debt.append(f"{p.relative_to(root)} ({m.group(1)})")
            break
    details["debt_files"] = debt[:30]
    if debt:
        findings.append(f"علامات ديون (TODO/FIXME) في {len(debt)} ملف — راجعها واحد واحد.")

    all_text = ""
    for p in py_files:
        try:
            all_text += p.read_text(encoding="utf-8", errors="ignore") + "\n"
        except Exception:
            pass
    dead: list[str] = []
    zdir = root / "zimil"
    if zdir.exists():
        for p in sorted(zdir.rglob("*.py")):
            if p.name == "__init__.py" or p.name == "project_review.py":
                continue
            stem = p.stem
            refs = all_text.count(stem)
            own = p.read_text(encoding="utf-8", errors="ignore").count(stem)
            if refs - own <= 0:
                dead.append(str(p.relative_to(root)))
    details["possibly_dead_modules"] = dead
    if dead:
        findings.append(f"وحدات ممكن تكون ميتة (مش متشابكة في أي مكان تاني) ({len(dead)}): "
                        + "، ".join(dead[:8]) + " — تأكد يدويًا قبل أي حذف؛ ممكن تكون مربوطة ديناميكيًا.")

    secrets: list[str] = []
    for p in py_files + [root / "ui" / "zimil-v2.js"]:
        if "tests" in p.parts or not p.exists():
            continue
        text = p.read_text(encoding="utf-8", errors="ignore")
        for m in _SECRET_RE.finditer(text):
            frag = m.group(0).lower()
            if any(w in frag for w in _PLACEHOLDER_WORDS):
                continue
            secrets.append(str(p.relative_to(root)))
            break
    details["secret_shaped_files"] = secrets
    if secrets:
        findings.append(f"نصوص شبه أسرار في {len(secrets)} ملف: " + "، ".join(secrets[:6]))

    traces: list[str] = []
    scan_exts = {".py", ".js", ".md", ".java", ".html", ".sh"}
    for p in root.rglob("*"):
        if not p.is_file() or p.is_symlink() or p.suffix not in scan_exts:
            continue
        if any(s in p.parts for s in _SKIP_DIRS) or p.name == "project_review.py":
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        if _OLD_WAKE_1 in text or _OLD_WAKE_2 in text:
            traces.append(str(p.relative_to(root)))
    details["old_wake_traces"] = traces
    if traces:
        findings.append(f"آثار عبارات نداء محذوفة لسه في {len(traces)} ملف: " + "، ".join(traces[:8]))

    cfg = root / "zimil" / "core" / "config.py"
    version = ""
    version_defs = 0
    if cfg.exists():
        text = cfg.read_text(encoding="utf-8", errors="ignore")
        m = re.search(r'APP_VERSION\s*=\s*"([^"]+)"', text)
        version = m.group(1) if m else ""
        version_defs = len(re.findall(r"^APP_VERSION\s*=", text, re.M))
    details["app_version"] = version
    details["app_version_defs"] = version_defs
    if version_defs != 1:
        findings.append(f"APP_VERSION معرف {version_defs} مرة — لازم مرة واحدة بالحرف.")

    giants: list[str] = []
    for p in py_files:
        try:
            n = len(p.read_text(encoding="utf-8", errors="ignore").splitlines())
        except Exception:
            continue
        if n > 2500:
            giants.append(f"{p.relative_to(root)} ({n} سطر)")
    details["giant_files"] = giants
    if giants:
        findings.append("ملفات عملاقة (فوق ٢٥٠٠ سطر — فكّر في تقسيمها قبل ما تزيد): " + "، ".join(giants[:6]))

    score = max(0, 100 - 20 * len(syntax_errors) - 10 * len(duplicates)
                - 15 * len(traces) - 15 * len(secrets) - 5 * len(debt))
    details["scope"] = {
        "python_syntax": "all Python files under zimil/, tools/, scripts/, tests/, plus web_app.py",
        "duplicate_definitions": "top-level Python functions, async functions, and classes",
        "todo_markers": "Python production files",
        "secret_patterns": "Python files plus ui/zimil-v2.js (pattern-based heuristic)",
        "legacy_phrase_traces": "tracked-style text scan for .py/.js/.md/.java/.html/.sh",
        "possibly_dead_modules": "filename-reference heuristic only; dynamic imports and runtime registration require manual review",
        "not_covered": [
            "semantic line-by-line correctness",
            "complete JavaScript/HTML/CSS/Android/YAML parsing",
            "runtime integration with external providers and device permissions",
            "proof that a symbol or module is dead",
        ],
    }
    blocking_findings = bool(syntax_errors or duplicates or secrets or traces)
    report = {
        "ok": True,
        "clean": not bool(findings),
        "blocking_findings": blocking_findings,
        "ts": int(time.time()),
        "score": score,
        "app_version": version,
        "findings_ar": findings or ["الفحص البنيوي الآلي لم يجد مؤشرات ضمن نطاق الفحوصات المعلنة؛ ده لا يثبت خلو المشروع من كل العيوب."],
        "details": details,
        "report_ar": (
            f"الفحص البنيوي الآلي للمشروع: النتيجة {score}/100 على «{version}». "
            "ده فحص آلي محدد النطاق، وليس مراجعة بشرية سطرًا بسطر أو ضمانًا لسلامة كل المسارات. "
            + ("لم تظهر مؤشرات ضمن نطاق الفحص." if not findings else "النتائج: " + " ← ".join(findings))
        ),
    }
    from zimil.core.audit5 import audit_report

    five_rounds, report["report_ar"] = audit_report(
        "project-review-report",
        "تقرير المراجعة البنيوية للمشروع",
        report["report_ar"],
        verification_status="unverified",
        audience="owner",
    )
    report["five_rounds"] = five_rounds
    try:
        _STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(
            prefix=".project-review-", suffix=".tmp", dir=str(_STATE_FILE.parent)
        )
        try:
            report["state_persisted"] = True
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(report, handle, ensure_ascii=False, indent=1)
                handle.flush()
                os.fsync(handle.fileno())
            os.chmod(tmp_name, 0o600)
            os.replace(tmp_name, _STATE_FILE)
            os.chmod(_STATE_FILE, 0o600)
        finally:
            try:
                os.unlink(tmp_name)
            except FileNotFoundError:
                pass
        report["state_persisted"] = True
    except Exception as exc:
        report["state_persisted"] = False
        report["state_error_type"] = type(exc).__name__
        report["blocking_findings"] = True
        report["clean"] = False
        report["findings_ar"].append(
            f"تعذّر حفظ سجل المراجعة بأمان ({type(exc).__name__})؛ لم يتم تجاهل فشل التسجيل."
        )
    return report


def status() -> dict[str, Any]:
    try:
        last = json.loads(_STATE_FILE.read_text(encoding="utf-8"))
        return {"ok": True, "last_review": last}
    except Exception:
        return {"ok": True, "last_review": None,
                "report_ar": "لسه ما اتعملتش مراجعة شاملة في الجلسة دي — قول «راجع المشروع كله»."
                }
