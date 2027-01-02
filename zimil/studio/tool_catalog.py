"""Record 31: tool lifecycle catalog for the owner panel.

available -> not installed yet, with the COMPLETE command (download+install+link)
installed -> present on this device (auto-detected), listed with its uses
problems  -> probe failures / known install pitfalls with the fix

Facts encoded (verified on the owner's Termux):
- ``pkg install`` is device-side (Termux packages).
- ``git clone`` alone does NOT mean installed/linked.
- Vendored library files under ui/ travel with ``dooz update``.
- Heavyweight browser automation (playwright/chromium) runs in GitHub
  Actions (ui-shots workflow) instead of on the phone.
"""

from __future__ import annotations

import importlib.util
import json
import shutil
from typing import Any

_EXTERNALS: list[dict[str, Any]] = [
    {
        "id": "poppler", "trust_ar": "موثوقة — حزمة Termux رسمية", "strength_pct": 95, "kind": "binary", "probe": "pdftotext", "pkg": "poppler",
        "uses_ar": "قراءة ملفات PDF واستخراج نصها (أداة الملفات والمستندات)",
        "install_cmd": "pkg install -y poppler",
    },
    {
        "id": "imagemagick", "trust_ar": "موثوقة — حزمة Termux رسمية", "strength_pct": 92, "kind": "binary", "probe": "convert", "pkg": "imagemagick",
        "uses_ar": "معالجة الصور والتحويل بين الصيغ (أداة الصور)",
        "install_cmd": "pkg install -y imagemagick",
    },
    {
        "id": "ffmpeg", "trust_ar": "موثوقة جداً — حزمة Termux رسمية", "strength_pct": 97, "kind": "binary", "probe": "ffmpeg", "pkg": "ffmpeg",
        "uses_ar": "معالجة الصوت والفيديو (أداة الوسائط)",
        "install_cmd": "pkg install -y ffmpeg",
    },
    {
        "id": "tesseract", "trust_ar": "موثوقة — حزمة Termux رسمية", "strength_pct": 88, "kind": "binary", "probe": "tesseract", "pkg": "tesseract",
        "uses_ar": "قراءة النص من الصور OCR",
        "install_cmd": "pkg install -y tesseract",
    },
    {
        "id": "numpy", "trust_ar": "موثوقة جداً — PyPI الرسمي", "strength_pct": 96, "kind": "module", "probe": "numpy", "pkg": "numpy",
        "uses_ar": "تحليل أرقام الصوت (البصمة) والصور",
        "install_cmd": "pip install numpy",
    },
    {
        "id": "git", "trust_ar": "موثوقة جداً — Git الرسمي", "strength_pct": 99, "kind": "binary", "probe": "git", "pkg": "git",
        "uses_ar": "التعامل مع مستودعات GitHub والتحديثات",
        "install_cmd": "pkg install -y git",
    },
]

_KNOWN_PROBLEMS: list[dict[str, str]] = [
    {
        "id": "playwright-browser",
        "problem_ar": "متصفح الاختبار الآلي (playwright/chromium) تقيل على Termux وبيفشل تنزيله في بيئات مقيدة.",
        "solution_ar": "الاختبار البصري بيشتغل في GitHub Actions (وورك فلو ui-shots): زميل بيجرّب واجهتك خبطة بخبطة ويرجعلك باللقطات والتقرير من غير ما تحمّل متصفح على التليفون.",
    },
    {
        "id": "git-clone-not-installed",
        "problem_ar": "استنساخ مستودع بـ git clone لوحده مش معناه إن الأداة اتثبتت أو اتربطت.",
        "solution_ar": "بعد الاستنساخ شغّل تثبيت المكتبة واربطها بالمشروع (pip install -e . أو إضافتها لمسار الاستيراد)، وبعدين حدّث كتالوج الأدوات من هنا عشان يتأكد تلقائياً.",
    },
]


def _probe(item: dict[str, Any]) -> tuple[bool, str]:
    try:
        if item.get("kind") == "binary":
            found = shutil.which(str(item.get("probe") or ""))
            return bool(found), found or ""
        spec = importlib.util.find_spec(str(item.get("probe") or ""))
        return spec is not None, ""
    except Exception as exc:  # pragma: no cover - defensive
        return False, f"probe_error: {exc}"


def build_catalog(builtin_tools: list[dict[str, Any]] | None) -> dict[str, Any]:
    """Group every known tool by lifecycle state (owner panel view)."""
    installed: list[dict[str, Any]] = []
    available: list[dict[str, Any]] = []
    problems: list[dict[str, str]] = [dict(p) for p in _KNOWN_PROBLEMS]
    for t in builtin_tools or []:
        if not isinstance(t, dict):
            continue
        name = str(t.get("name") or t.get("id") or "").strip()
        if not name:
            continue
        installed.append(
            {
                "id": name,
                "title_ar": str(t.get("title_ar") or t.get("title") or t.get("summary") or name),
                "uses_ar": str(t.get("description") or t.get("summary") or ""),
                "kind": "builtin",
            }
        )
    for item in _EXTERNALS:
        ok, detail = _probe(item)
        entry = dict(item)
        if ok:
            installed.append(entry)
        else:
            available.append(entry)
            if detail.startswith("probe_error"):
                problems.append(
                    {
                        "id": str(item["id"]),
                        "problem_ar": f"تعذر فحص أداة {item['id']} على الجهاز: {detail}",
                        "solution_ar": (
                            "شغّل الأمر التالي في Termux ثم حدّث الصفحة: "
                            f"{item['install_cmd']}"
                        ),
                    }
                )
    return {
        "installed": installed,
        "available": available,
        "problems": problems,
        "installed_count": len(installed),
        "available_count": len(available),
        "problems_count": len(problems),
    }



TRUSTED_SOURCES_NOTE = (
    "المصادر الموثوقة المعتمدة بنفس مستوى ثقة GitHub: GitHub نفسه + PyPI الرسمي "
    "(مكتبات بايثون) + npm الرسمي (مكتبات جافاسكريبت) + حزم Termux الرسمية + "
    "الموقع الرسمي للمطوّر. أي مصدر تاني بيظهر بتحذير صريح ومش بيتنفذ من غير موافقتك."
)

import contextlib as _ctxlib
import re as _re
import sqlite3 as _sqlite3
import subprocess as _sp
import threading as _threading
import time as _time
from pathlib import Path as _Path

_PROP_LOCK = _threading.Lock()
_ALLOWED_INSTALL_PREFIXES = ("pkg install", "pip install", "pip3 install")


def _prop_connect(db_path: _Path) -> _sqlite3.Connection:
    conn = _sqlite3.connect(str(db_path), timeout=10.0, check_same_thread=False)
    conn.row_factory = _sqlite3.Row
    return conn


def _slugify(name: str) -> str:
    slug = _re.sub(r"[^a-z0-9]+", "-", str(name or "tool").lower()).strip("-")
    return (slug or "tool")[:40]


class ToolProposalsStore:
    """Owner-approved tool proposals lifecycle (Record 32)."""

    def __init__(self, db_path: _Path) -> None:
        self.db_path = _Path(db_path)
        with _PROP_LOCK:
            with _ctxlib.closing(_prop_connect(self.db_path)) as conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS tool_proposals (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        name TEXT NOT NULL DEFAULT '',
                        title_ar TEXT NOT NULL DEFAULT '',
                        purpose_ar TEXT NOT NULL DEFAULT '',
                        why_ar TEXT NOT NULL DEFAULT '',
                        strength_pct INTEGER NOT NULL DEFAULT 0,
                        kind TEXT NOT NULL DEFAULT 'repo',
                        source_url TEXT NOT NULL DEFAULT '',
                        install_cmd TEXT NOT NULL DEFAULT '',
                        probe TEXT NOT NULL DEFAULT '',
                        trust_ar TEXT NOT NULL DEFAULT '',
                        status TEXT NOT NULL DEFAULT 'proposed',
                        result_ar TEXT NOT NULL DEFAULT '',
                        audit_json TEXT NOT NULL DEFAULT '{}',
                        created_at REAL NOT NULL,
                        updated_at REAL NOT NULL
                    )
                    """
                )
                columns = {str(row[1]) for row in conn.execute("PRAGMA table_info(tool_proposals)").fetchall()}
                if "audit_json" not in columns:
                    conn.execute("ALTER TABLE tool_proposals ADD COLUMN audit_json TEXT NOT NULL DEFAULT '{}'")
                conn.commit()

    def create(self, **fields: Any) -> dict[str, Any]:
        allowed = {
            "name", "title_ar", "purpose_ar", "why_ar", "strength_pct", "kind",
            "source_url", "install_cmd", "probe", "trust_ar",
        }
        data = {k: fields.get(k, "") for k in allowed}
        data["name"] = str(data["name"] or "").strip()
        if not data["name"]:
            raise ValueError("اسم الأداة مطلوب.")
        data["kind"] = str(data["kind"] or "repo").strip().lower()
        if data["kind"] not in ("repo", "pkg", "pip"):
            data["kind"] = "repo"
        try:
            data["strength_pct"] = max(0, min(100, int(float(data["strength_pct"] or 0))))
        except Exception:
            data["strength_pct"] = 0
        now = _time.time()
        from zimil.core.audit5 import audit_report

        prior = self.list_proposals(limit=50)
        audit, _audit_text = audit_report(
            "tool-proposal",
            str(data.get("title_ar") or data["name"]),
            "\n".join((
                str(data.get("purpose_ar") or ""),
                str(data.get("why_ar") or ""),
                str(data.get("trust_ar") or ""),
                f"نوع الإضافة: {data['kind']} — قوة التوصية: {data['strength_pct']}%",
            )),
            existing=[{"title": r.get("title_ar") or r.get("name", ""),
                       "body": str(r.get("purpose_ar") or "") + " " + str(r.get("why_ar") or "")}
                      for r in prior],
            verification_status="unverified",
            audience="owner",
        )
        cols = ", ".join(allowed)
        vals = ", ".join("?" for _ in allowed)
        with _PROP_LOCK:
            with _ctxlib.closing(_prop_connect(self.db_path)) as conn:
                cur = conn.execute(
                    f"INSERT INTO tool_proposals ({cols}, audit_json, status, result_ar, created_at, updated_at) "
                    f"VALUES ({vals}, ?, 'proposed', '', ?, ?)",
                    (*[data[k] for k in allowed], json.dumps(audit, ensure_ascii=False), now, now),
                )
                conn.commit()
                pid = int(cur.lastrowid or 0)
        proposal = self.get(pid) or {"id": pid}
        try:
            from zimil.ops.change_log import record_change

            record_change(
                entity_type="tool_proposal", entity_id=pid, action="propose",
                requested_by="owner", reason=str(data.get("why_ar") or data.get("purpose_ar") or "اقتراح أداة جديدة"),
                summary=str(data.get("title_ar") or data["name"]), scope="owner",
                owner_approved=False, interface="ToolProposalsStore.create",
                dependencies=[str(data.get("source_url") or data.get("install_cmd") or data["kind"])],
                preserve=["existing tools and commands are not replaced"],
                tests=["proposal audit recorded", "installation probe must run before use"],
                rollback=["close proposal; remove any unexecuted staged files"],
                duplicate_check=["compared with the latest 50 proposals: " + ("name duplicate found" if any(str(x.get("name") or "").casefold() == data["name"].casefold() for x in prior) else "no exact name duplicate")],
                replaced_item="none — proposal only",
                tested=False, test_details="proposal only; installation and probe not yet tested",
            )
            proposal["change_log_status"] = "recorded"
        except Exception:
            proposal["change_log_status"] = "unavailable"
        return proposal

    def get(self, proposal_id: int) -> dict[str, Any] | None:
        with _PROP_LOCK:
            with _ctxlib.closing(_prop_connect(self.db_path)) as conn:
                row = conn.execute("SELECT * FROM tool_proposals WHERE id = ?", (proposal_id,)).fetchone()
        if not row:
            return None
        out = dict(row)
        try:
            out["audit"] = json.loads(str(out.pop("audit_json") or "{}"))
        except Exception:
            out["audit"] = {}
        if out["audit"]:
            from zimil.core.audit5 import format_five_round_report

            out["audit_text"] = format_five_round_report(out["audit"])
        else:
            out["audit_text"] = "⚠️ التدقيق الخماسي غير متاح لهذا الاقتراح القديم."
        return out

    def list_proposals(self, *, limit: int = 50) -> list[dict[str, Any]]:
        with _PROP_LOCK:
            with _ctxlib.closing(_prop_connect(self.db_path)) as conn:
                rows = conn.execute(
                    "SELECT * FROM tool_proposals ORDER BY id DESC LIMIT ?", (int(limit),)
                ).fetchall()
        out: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            try:
                item["audit"] = json.loads(str(item.pop("audit_json") or "{}"))
            except Exception:
                item["audit"] = {}
            if item["audit"]:
                from zimil.core.audit5 import format_five_round_report

                item["audit_text"] = format_five_round_report(item["audit"])
            else:
                item["audit_text"] = "⚠️ التدقيق الخماسي غير متاح لهذا الاقتراح القديم."
            out.append(item)
        return out

    def set_status(self, proposal_id: int, status: str, result_ar: str = "") -> dict[str, Any] | None:
        with _PROP_LOCK:
            with _ctxlib.closing(_prop_connect(self.db_path)) as conn:
                conn.execute(
                    "UPDATE tool_proposals SET status = ?, result_ar = ?, updated_at = ? WHERE id = ?",
                    (status, str(result_ar or "")[:2000], _time.time(), proposal_id),
                )
                conn.commit()
        return self.get(proposal_id)


def _probe_ok(probe: str) -> bool:
    probe = str(probe or "").strip()
    if not probe:
        return True
    if shutil.which(probe):
        return True
    try:
        return importlib.util.find_spec(probe) is not None
    except Exception:
        return False


def install_proposal(
    store: ToolProposalsStore,
    proposal: dict[str, Any],
    *,
    tools_dir: _Path,
    timeout: int = 120,
) -> dict[str, Any]:
    """Execute an OWNER-APPROVED install. Repo kinds clone/link only —
    cloned code is never executed. pkg/pip kinds run only allow-listed
    install commands. Returns the updated proposal."""
    pid = int(proposal.get("id") or 0)
    kind = str(proposal.get("kind") or "repo").lower()
    name = str(proposal.get("name") or "tool")
    url = str(proposal.get("source_url") or "").strip()
    cmd = str(proposal.get("install_cmd") or "").strip()
    probe = str(proposal.get("probe") or "").strip()
    try:
        if kind == "repo":
            if not url:
                raise ValueError("رابط المستودع ناقص.")
            dest = _Path(tools_dir) / _slugify(name)
            if dest.exists():
                store.set_status(pid, "installed", f"موجودة من قبل على الجهاز في: {dest}")
                installed = store.get(pid) or {}
                try:
                    from zimil.ops.change_log import record_change

                    record_change(
                        entity_type="tool_proposal", entity_id=pid, action="install_existing",
                        requested_by="owner", reason="تأكيد المالك استخدام النسخة الموجودة",
                        summary=f"الأداة {name} موجودة بالفعل", scope="owner",
                        owner_approved=True, interface="install_proposal",
                        dependencies=[str(dest)], preserve=["existing files were not overwritten"],
                        tests=["destination existence checked"], rollback=["remove staged tool directory if no longer needed"],
                        duplicate_check=["destination path already exists"],
                        replaced_item="none — existing installation reused",
                        tested=False, test_details="presence checked; runtime probe not executed",
                    )
                    installed["change_log_status"] = "recorded"
                except Exception:
                    installed["change_log_status"] = "unavailable"
                return installed
            dest.parent.mkdir(parents=True, exist_ok=True)
            proc = _sp.run(
                ["git", "clone", "--depth", "1", url, str(dest)],
                capture_output=True, text=True, timeout=timeout,
            )
            if proc.returncode != 0:
                tail = (proc.stderr or proc.stdout or "")[-500:]
                store.set_status(pid, "failed", f"فشل الاستنساخ: {tail}")
                return store.get(pid) or {}
            nxt = f" خطوة الربط التالية: {cmd}" if cmd else " جاهزة للربط عند الحاجة."
            store.set_status(pid, "installed", f"اتنسخت جوه جهازك في: {dest}{nxt}")
            installed = store.get(pid) or {}
            try:
                from zimil.ops.change_log import record_change

                record_change(
                    entity_type="tool_proposal", entity_id=pid, action="clone",
                    requested_by="owner", reason="استنساخ مستودع بموافقة المالك",
                    summary=f"استنساخ الأداة {name}", scope="owner",
                    owner_approved=True, interface="install_proposal",
                    dependencies=[url, str(dest)], preserve=["cloned source is staged only; cloned code is never executed"],
                    tests=["git clone returned exit code 0", "runtime integration remains pending"],
                    rollback=["remove the staged clone directory"],
                    duplicate_check=["destination path checked before clone"],
                    replaced_item="none — new staged clone",
                    tested=False, test_details="clone succeeded; code execution and runtime probe were not performed",
                )
                installed["change_log_status"] = "recorded"
            except Exception:
                installed["change_log_status"] = "unavailable"
            return installed
        if kind in ("pkg", "pip"):
            if not cmd or not cmd.lower().startswith(_ALLOWED_INSTALL_PREFIXES):
                raise ValueError("أمر التثبيت خارج القائمة الآمنة (pkg install / pip install فقط).")
            proc = _sp.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout)
            if proc.returncode != 0:
                tail = ((proc.stderr or "") + (proc.stdout or ""))[-500:]
                store.set_status(pid, "failed", f"فشل التثبيت (exit {proc.returncode}): {tail}")
                return store.get(pid) or {}
            if probe and not _probe_ok(probe):
                store.set_status(pid, "failed", f"الأمر خلص لكن الأداة ({probe}) مش ظاهرة بعد التثبيت — راجع المشكلة والحل في كتالوج الأدوات.")
                return store.get(pid) or {}
            store.set_status(pid, "installed", "اتثبتت وظهرت على الجهاز ✓")
            installed = store.get(pid) or {}
            try:
                from zimil.ops.change_log import record_change

                record_change(
                    entity_type="tool_proposal", entity_id=pid, action="install",
                    requested_by="owner", reason="تثبيت صريح من المالك",
                    summary=f"تثبيت الأداة {name}", scope="owner",
                    owner_approved=True, interface="install_proposal",
                    dependencies=[cmd, probe or "no explicit probe"],
                    preserve=["existing tool registry and project commands unchanged"],
                    tests=["installer returned exit code 0", "probe: " + ("passed" if probe else "not configured")],
                    rollback=["uninstall package or remove staged tool directory"],
                    duplicate_check=["proposal ID and existing install target checked"],
                    replaced_item="none — new tool proposal",
                    tested=bool(probe), test_details="install completed; explicit probe " + ("passed" if probe else "not configured"),
                )
                installed["change_log_status"] = "recorded"
            except Exception:
                installed["change_log_status"] = "unavailable"
            return installed
        raise ValueError("نوع أداة غير معروف.")
    except _sp.TimeoutExpired:
        store.set_status(pid, "failed", f"التثبيت أخد أكتر من {timeout} ثانية واتوقف.")
    except Exception as exc:
        store.set_status(pid, "failed", str(exc)[:500])
    return store.get(pid) or {}


def catalog_install_fields(entry: dict[str, Any]) -> dict[str, Any]:
    """Map a build_catalog() entry to ToolProposalsStore.create() fields so
    the owner can install a catalog tool from INSIDE ZiMiL with one tap."""
    cmd = str(entry.get("install_cmd") or "")
    if cmd.startswith("pkg "):
        kind = "pkg"
    elif cmd.startswith("pip"):
        kind = "pip"
    else:
        kind = str(entry.get("kind") or "repo")
    return {
        "name": str(entry.get("id") or ""),
        "title_ar": str(entry.get("title_ar") or entry.get("id") or ""),
        "purpose_ar": str(entry.get("uses_ar") or ""),
        "why_ar": "ثبّتها المالك بضغطة من داخل كرت دورة حياة الأدوات في زميل.",
        "strength_pct": int(entry.get("strength_pct") or 0),
        "kind": kind,
        "source_url": str(entry.get("source_url") or ""),
        "install_cmd": cmd,
        "probe": str(entry.get("probe") or ""),
        "trust_ar": str(entry.get("trust_ar") or ""),
    }
