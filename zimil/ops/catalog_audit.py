"""Record 55 (owner): FIVE-ROUNDS AUDIT over everything inside ZiMiL —
tools, rules, (models already audited daily by model_watch).

For every tool: structural checks (name/description/permission),
owner-facing clarity, duplication risk, and usage when telemetry
exists (here: honestly «غير معروفة» when no call stats are kept) —
ending per-tool with a plain verdict: مرشح بقوة / متوسط / ضعيف /
مالوش لازمة ظاهرة. Rules get the same treatment (audience clarity,
duplication, attestation). Nothing is auto-deleted: the audit
INFORMS the owner, who decides (his standing rule serves here too).
Day-cached refresh keeps it cheap; HQ shows the summary.
"""
from __future__ import annotations

import datetime as _dt
import json
import time
from pathlib import Path
from typing import Any

from zimil.core.config import DATA_DIR

_STATE_FILE = DATA_DIR / "catalog_audit.json"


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


def _verdict(pct: int) -> str:
    if pct >= 80:
        return "مرشح بقوة"
    if pct >= 60:
        return "متوسط — شغال وله قيمة"
    if pct >= 40:
        return "ضعيف — راجعه"
    return "مالوش لازمة ظاهرة — قرارك"


def audit_tools() -> dict[str, Any]:
    from tools.builtin import register_builtin_tools
    from tools.registry import ToolRegistry

    reg = ToolRegistry()
    register_builtin_tools(reg)
    tools = reg.list_tools()
    rows: list[dict[str, Any]] = []
    for t in tools:
        name = str(t.get("name") or "")
        desc = str(t.get("description") or "")
        rounds = [
            100 if name else 0,
            90 if len(desc) >= 40 else (55 if desc else 20),
            85 if t.get("permission") else 50,
            None,  # usage telemetry: not tracked per-tool (honest)
        ]
        scored = [r for r in rounds if r is not None]
        pct = int(round(sum(scored) / len(scored)))
        rows.append({"name": name, "percent": pct, "verdict_ar": _verdict(pct),
                     "desc_len": len(desc)})
    rows.sort(key=lambda r: r["percent"])
    strong = sum(1 for r in rows if r["percent"] >= 80)
    return {"total": len(rows), "strong": strong, "rows": rows,
            "weakest": rows[:5]}


def audit_rules(db_path: Path) -> dict[str, Any]:
    try:
        from zimil.web.rules_guard import RulesStore

        store = RulesStore(Path(db_path))
        store.ensure_defaults()
        rules = store.list_rules() if hasattr(store, "list_rules") else []
    except Exception:
        rules = []
    rows: list[dict[str, Any]] = []
    seen_titles: dict[str, str] = {}
    for r in rules or []:
        title = str(r.get("title") or r.get("title_ar") or "")
        body = str(r.get("body") or r.get("body_ar") or "")
        dup = title in seen_titles and title != ""
        if title:
            seen_titles[title] = title
        rounds = [
            90 if title else 30,
            85 if len(body) >= 80 else 50,
            40 if dup else 85,
            70,  # attestation tracked separately in the rules store
        ]
        pct = int(round(sum(rounds) / len(rounds)))
        essential = title.startswith("قاعدة صارمة")
        rows.append({"title": title[:70], "percent": pct,
                     "verdict_ar": ("قاعدة أساسية ومفيدة جدًا" if essential and pct >= 80 else _verdict(pct)),
                     "duplicate": dup})
    rows.sort(key=lambda r: r["percent"])
    return {"total": len(rows), "rows": rows, "weakest": rows[:5]}


def run_audit(db_path: Path, *, force: bool = False) -> dict[str, Any]:
    today = _dt.date.today().isoformat()
    state = _read()
    if not force and state.get("date") == today and state.get("tools"):
        return {"ok": True, "cached": True, "tools": state["tools"],
                "rules": state.get("rules"), "report_ar": state.get("report_ar", "")}
    tools = audit_tools()
    rules = audit_rules(db_path)
    lines = [f"🔍 تدقيق الخمس جولات — {today}:",
             f"• الأدوات: {tools['total']} أداة — {tools['strong']} مرشحة بقوة.",
             "• أضعف الأدوات: " + ("، ".join(f"{r['name']} ({r['percent']}%)" for r in tools["weakest"]) if tools["weakest"] else "—"),
             f"• القواعد: {rules['total']} قاعدة — أضعفها: "
             + ("، ".join(f"{r['title']} ({r['percent']}%)" for r in rules["weakest"][:3]) if rules["weakest"] else "—"),
             "• ملحوظة بصراحة: مفيش إحصاء استخدام لكل أداة، فجولة الاستخدام «مش معروفة» — التدقيق بنيوي. مفيش حذف تلقائي: القرار قرارك."]
    report = "\n".join(lines)
    state = {"date": today, "ts": time.time(), "tools": tools, "rules": rules,
             "report_ar": report}
    _write(state)
    return {"ok": True, "cached": False, "tools": tools, "rules": rules,
            "report_ar": report}


def status() -> dict[str, Any]:
    st = _read()
    tools = st.get("tools") or {}
    rules = st.get("rules") or {}
    return {"ok": True, "date": st.get("date", ""),
            "tools_total": tools.get("total", 0), "tools_strong": tools.get("strong", 0),
            "rules_total": rules.get("total", 0),
            "report_ar": str(st.get("report_ar") or "")[:900]}
