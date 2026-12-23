"""Zimil Ai v2.4.1 Modular Engine:
- Local Logical Reasoning & Forward-Chaining Brain (`logic_brain.py`):
  Lets Zimil genuinely understand rules, connect facts, derive multi-step conclusions,
  spot missing information, and explain its reasoning chain step by step from local memory
  + verified shared brain — 100% pure Python stdlib, zero hallucinations, honest uncertainty.
"""

from __future__ import annotations

import contextlib
import re
import sqlite3
import time
from pathlib import Path
from typing import Any

# Practical starter logic rules: ("title", "domain", "condition_tokens_comma", "conclusion", "advice")
_SEED_RULES: list[tuple[str, str, str, str, str]] = [
    (
        "عطل شحن وموت جهاز",
        "mobile_repair",
        "موبايل,فاصل,شاحن",
        "الخلل المرجح في دايرة الشحن أو البطارية أو سوكيت الشحن قبل افتراض تلف المعالج.",
        "ابدأ بتنظيف سوكيت الشحن ثم قياس البطارية وأمبير الشحن بالترتيب.",
    ),
    (
        "سخونة مع تهنيج وتفريغ بطارية",
        "mobile_repair",
        "سخونة,بطارية",
        "يوجد استهلاك طاقة غير طبيعي (تطبيق في الخلفية أو شورت جزئي في الهاردوير).",
        "راجع استهلاك التطبيقات أولاً ثم قِس السحب على الباور سبلاي إن استمرت السخونة.",
    ),
    (
        "تسريب محتمل لمفاتيح API",
        "security",
        "مفتاح,github",
        "المفتاح معرض للاستغلال ويجب اعتباره مكشوفاً فوراً.",
        "قم بتدوير المفتاح (Rotate) من لوحة المزوّد واحفظ الجديد عبر dooz key بصلاحية chmod 600.",
    ),
    (
        "تعارض مسار قديم في Termux",
        "termux",
        "dooz,not found",
        "غالباً يوجد غلاف أو اختصار قديم في $PREFIX/bin يسبق ~/.local/bin في PATH.",
        "افحص بـ type -a dooz وامسح النسخة القديمة ثم اربط ~/.local/bin/dooz بـ ~/zimil/scripts/dooz.sh.",
    ),
    (
        "قرار كبير بدون معلومات كافية",
        "logic",
        "قرار,مستعجل",
        "القرارات السريعة عند نقص البيانات تزيد احتمالية الخطأ والندم.",
        "افصل بين الحقائق المؤكدة والافتراضات، ثم اختبر أصغر خطوة قابلة للتراجع قبل الالتزام الكامل.",
    ),
    (
        "ضغط مهام وتشتيت",
        "productivity",
        "تشتت,مهام",
        "تعدد المهام المتزامنة يرفع الحمل الذهني ويؤخر الإنجاز الفعلي.",
        "اختر أولوية واحدة فقط لمدة 25 دقيقة (Pomodoro) وأغلق الإشعارات مؤقتاً.",
    ),
    (
        "استقلالية السيرفر المنزلي",
        "architecture",
        "موبايل,سيرفر",
        "الموبايل القديم مع Termux:Boot وcloudflared يعمل كسيرفر شخصي مجاني 24/7.",
        "فعّل Termux:Boot وألغِ تحسين البطارية وتأكد من نسخ SQLite الاحتياطي اليومي.",
    ),
]

_SEED_FACTS: list[tuple[str, str]] = [
    ("architecture", "هاتف المستخدم هو السيرفر الأساسي لبياناته الخاصة ومفاتيحه."),
    ("security", "العقل المشترك الآمن يقبل المعرفة العامة المفلترة فقط بعد إزالة الأرقام والإيميلات والمفاتيح."),
    ("reasoning", "كل استنتاج منطقي لازم يظهر دليله وخطواته، ولو البيانات ناقصة زميل يقول بصراحة إيه اللي ناقص."),
]


def _norm(text: str) -> str:
    t = str(text or "").strip().lower()
    t = re.sub(r"[أإآ]", "ا", t)
    t = re.sub(r"ى", "ي", t)
    t = re.sub(r"ة", "ه", t)
    t = re.sub(r"[\u064b-\u065f]", "", t)
    return re.sub(r"\s+", " ", t)


def _ensure_tables(db_path: Path) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        with conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS logic_rules (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    owner_id TEXT NOT NULL DEFAULT 'system',
                    title TEXT NOT NULL,
                    domain TEXT NOT NULL DEFAULT 'general',
                    conditions_csv TEXT NOT NULL,
                    conclusion TEXT NOT NULL,
                    advice TEXT NOT NULL DEFAULT '',
                    uses_count INTEGER NOT NULL DEFAULT 0,
                    created_at INTEGER NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS logic_facts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    owner_id TEXT NOT NULL DEFAULT 'system',
                    domain TEXT NOT NULL DEFAULT 'general',
                    fact_text TEXT NOT NULL,
                    created_at INTEGER NOT NULL
                )
                """
            )
            if int(conn.execute("SELECT COUNT(*) FROM logic_rules WHERE owner_id = 'system'").fetchone()[0]) == 0:
                now = int(time.time())
                for title, dom, cond, conc, adv in _SEED_RULES:
                    conn.execute(
                        "INSERT INTO logic_rules (owner_id, title, domain, conditions_csv, conclusion, advice, created_at) VALUES ('system', ?, ?, ?, ?, ?, ?)",
                        (title, dom, cond, conc, adv, now),
                    )
            if int(conn.execute("SELECT COUNT(*) FROM logic_facts WHERE owner_id = 'system'").fetchone()[0]) == 0:
                now = int(time.time())
                for dom, ft in _SEED_FACTS:
                    conn.execute(
                        "INSERT INTO logic_facts (owner_id, domain, fact_text, created_at) VALUES ('system', ?, ?, ?)",
                        (dom, ft, now),
                    )


def add_logic_rule(
    db_path: Path,
    owner_id: str,
    title: str,
    conditions: str,
    conclusion: str,
    advice: str = "",
    domain: str = "general",
) -> dict[str, Any]:
    """Teach Zimil a new structured IF (conditions) -> THEN (conclusion) logic rule."""
    _ensure_tables(db_path)
    ttl = str(title or "").strip()[:80]
    raw_conds = [c.strip() for c in re.split(r"[,،+]", str(conditions or "")) if c.strip()]
    conc = str(conclusion or "").strip()[:400]
    adv = str(advice or "").strip()[:300]
    dom = re.sub(r"[^a-zA-Z0-9_\-\u0600-\u06ff]+", "", str(domain or "general"))[:24] or "general"
    if not raw_conds or not conc:
        raise ValueError("اكتب شرط واحد على الأقل ونتيجة واضحة للقاعدة المنطقية.")
    if not ttl:
        ttl = f"قاعدة: {' + '.join(raw_conds[:2])}"
    cond_csv = ",".join(raw_conds[:8])
    now = int(time.time())
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        with conn:
            cur = conn.execute(
                "INSERT INTO logic_rules (owner_id, title, domain, conditions_csv, conclusion, advice, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (str(owner_id), ttl, dom, cond_csv, conc, adv, now),
            )
            rid = int(cur.lastrowid)
    return {"id": rid, "title": ttl, "domain": dom, "conditions": raw_conds[:8], "conclusion": conc, "advice": adv, "uses_count": 0}


def add_logic_fact(db_path: Path, owner_id: str, fact_text: str, domain: str = "general") -> dict[str, Any]:
    _ensure_tables(db_path)
    ft = str(fact_text or "").strip()[:400]
    if len(ft) < 5:
        raise ValueError("اكتب حقيقة واضحة (5 حروف على الأقل).")
    dom = re.sub(r"[^a-zA-Z0-9_\-\u0600-\u06ff]+", "", str(domain or "general"))[:24] or "general"
    now = int(time.time())
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        with conn:
            cur = conn.execute(
                "INSERT INTO logic_facts (owner_id, domain, fact_text, created_at) VALUES (?, ?, ?, ?)",
                (str(owner_id), dom, ft, now),
            )
            fid = int(cur.lastrowid)
    return {"id": fid, "domain": dom, "fact": ft, "created_at": now}


def list_logic_knowledge(db_path: Path, owner_id: str) -> dict[str, Any]:
    _ensure_tables(db_path)
    uid = str(owner_id)
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        rules = conn.execute(
            "SELECT id, owner_id, title, domain, conditions_csv, conclusion, advice, uses_count FROM logic_rules WHERE owner_id IN ('system', ?) ORDER BY owner_id = 'system', id DESC LIMIT 60",
            (uid,),
        ).fetchall()
        facts = conn.execute(
            "SELECT id, owner_id, domain, fact_text, created_at FROM logic_facts WHERE owner_id IN ('system', ?) ORDER BY id DESC LIMIT 60",
            (uid,),
        ).fetchall()
    return {
        "rules": [
            {
                "id": r[0], "is_system": r[1] == "system", "title": r[2], "domain": r[3],
                "conditions": [x.strip() for x in r[4].split(",") if x.strip()],
                "conclusion": r[5], "advice": r[6], "uses_count": int(r[7] or 0),
            }
            for r in rules
        ],
        "facts": [
            {"id": f[0], "is_system": f[1] == "system", "domain": f[2], "fact": f[3], "created_at": f[4]}
            for f in facts
        ],
    }


def delete_logic_rule(db_path: Path, owner_id: str, rule_id: int) -> bool:
    _ensure_tables(db_path)
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        with conn:
            cur = conn.execute("DELETE FROM logic_rules WHERE id = ? AND owner_id = ?", (int(rule_id), str(owner_id)))
            return cur.rowcount > 0


def run_forward_chaining(problem_text: str, rules: list[dict[str, Any]], max_rounds: int = 3) -> dict[str, Any]:
    """Multi-round forward chaining: fired rules enrich the working memory so downstream rules can chain!"""
    working = _norm(problem_text)
    fired_ids: set[int] = set()
    chain: list[dict[str, Any]] = []
    partial: list[dict[str, Any]] = []

    for round_no in range(1, max_rounds + 1):
        progressed = False
        for r in rules:
            rid = int(r["id"])
            if rid in fired_ids:
                continue
            conds = [_norm(c) for c in (r.get("conditions") or []) if c.strip()]
            if not conds:
                continue
            matched = [c for c in conds if c in working]
            if len(matched) == len(conds):
                fired_ids.add(rid)
                progressed = True
                chain.append({
                    "round": round_no,
                    "rule_id": rid,
                    "title": r["title"],
                    "domain": r["domain"],
                    "matched_conditions": r["conditions"],
                    "conclusion": r["conclusion"],
                    "advice": r.get("advice") or "",
                })
                working += " " + _norm(r["conclusion"]) + " " + _norm(r.get("advice") or "")
            elif round_no == 1 and len(matched) > 0:
                missing = [r["conditions"][i] for i, cn in enumerate(conds) if cn not in matched]
                partial.append({
                    "title": r["title"],
                    "matched": len(matched),
                    "total": len(conds),
                    "missing_conditions": missing,
                })
        if not progressed:
            break
    return {"chain": chain, "partial_matches": partial[:4], "rounds_run": max_rounds if chain else 1}


def analyze_problem_locally(db_path: Path, owner_id: str, question: str) -> dict[str, Any]:
    """Transparent local analytical synthesis combining rules, forward-chaining, facts & shared brain."""
    _ensure_tables(db_path)
    q = str(question or "").strip()
    if len(q) < 4:
        raise ValueError("اكتب سؤالك أو مشكلتك بوضوح عشان زميل يحللها خطوة بخطوة.")
    kb = list_logic_knowledge(db_path, owner_id)
    fc = run_forward_chaining(q, kb["rules"])

    # Update hit counters on fired rules
    if fc["chain"]:
        with contextlib.closing(sqlite3.connect(db_path)) as conn:
            with conn:
                for step in fc["chain"]:
                    conn.execute("UPDATE logic_rules SET uses_count = uses_count + 1 WHERE id = ?", (step["rule_id"],))

    q_norm = _norm(q)
    q_tokens = [w for w in re.split(r"[^\w\u0600-\u06ff]+", q_norm) if len(w) >= 3]
    matched_facts = [
        f["fact"] for f in kb["facts"]
        if any(t in _norm(f["fact"]) for t in q_tokens)
    ][:4]

    shared_hits: list[dict[str, Any]] = []
    try:
        from shared_brain import query_shared_brain
        shared_hits = query_shared_brain(db_path, q, limit=3)
    except Exception:
        shared_hits = []

    missing_gaps: list[str] = []
    for pm in fc["partial_matches"]:
        missing_gaps.append(f"قاعدة «{pm['title']}» شبه منطبقة — ناقص التأكد من: {' و '.join(pm['missing_conditions'])}")

    if fc["chain"]:
        confidence = "high" if len(fc["chain"]) >= 2 else "medium"
        summary_lines = [f"الاستنتاج المنطقي ({i+1}): {s['conclusion']}" for i, s in enumerate(fc["chain"])]
        advice_lines = [s["advice"] for s in fc["chain"] if s.get("advice")]
        synthesis = "\n".join(summary_lines + ([f"الخطوة العملية المقترحة: {advice_lines[0]}"] if advice_lines else []))
    elif shared_hits:
        confidence = "medium"
        synthesis = f"مفيش قاعدة منطقية مباشرة اتفعّلت، لكن أقرب معرفة موثّقة في العقل المشترك بتقول: {shared_hits[0]['answer']}"
    else:
        confidence = "low"
        synthesis = (
            "البيانات الموجودة في ذاكرتي المنطقية لسه مش كافية للوصول لاستنتاج قاطع — "
            "دي خطة التحليل الآمنة: (1) حدّد السبب/العرض بدقة، (2) قسّم المشكلة لأصغر جزء قابل للاختبار، "
            "(3) علّمني القاعدة الجديدة تحت لو عرفت الحل عشان أحفظها وأستنتج بيها بعد كده!"
        )

    return {
        "question": q,
        "confidence": confidence,
        "synthesis": synthesis,
        "reasoning_chain": fc["chain"],
        "matched_facts": matched_facts,
        "shared_brain_refs": [{"question": h["question"], "answer": h["answer"]} for h in shared_hits],
        "missing_gaps": missing_gaps,
        "engine": "local-forward-chaining-v1",
        "honest_note": "تحليل منطقي شفاف من قواعدك وذاكرتك المحلية بدون ادعاء يقين مطلق أو هلوسة.",
    }
