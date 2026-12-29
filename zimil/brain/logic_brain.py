"""ZiMiL v2.4.2 Reasoning & Logic Brain (`logic_brain.py`):
1) Multi-round Forward-Chaining (`إذا [شروط] ← إذن [نتيجة]`).
2) Domain-Agnostic Cause-Effect Concept Graph (`concept_edges`): works across ALL domains
   (coding, security, business/sales, mobile repair, finance/contracts, learning, habits, home)
   — traces BOTH backward (`root_causes`) and forward (`downstream_impacts`).
3) Contradiction Checker & Ranked Options (`check_rule_contradictions`): catches conflicting
   rules/lessons before saving and explains clearly which option is stronger and WHY.
4) Evidence-Gated Pattern Predictor (`zimil_user_patterns`): stays silent unless a real pattern
   occurred >= 3 times with >= 85% measured consistency (honest probability capped <= 99% —
   never fabricates fake "200%" certainty!).
"""

from __future__ import annotations

import contextlib
import re
import sqlite3
import time
from pathlib import Path
from typing import Any

# Practical starter logic rules across diverse domains
_SEED_RULES: list[tuple[str, str, str, str, str]] = [
    ("عطل شحن وموت جهاز", "mobile_repair", "موبايل,فاصل,شاحن",
     "الخلل المرجح في دايرة الشحن أو البطارية أو سوكيت الشحن قبل افتراض تلف المعالج.",
     "ابدأ بتنظيف سوكيت الشحن ثم قياس البطارية وأمبير الشحن بالترتيب."),
    ("سخونة مع تهنيج وتفريغ بطارية", "mobile_repair", "سخونة,بطارية",
     "يوجد استهلاك طاقة غير طبيعي (تطبيق في الخلفية أو شورت جزئي في الهاردوير).",
     "راجع استهلاك التطبيقات أولاً ثم قِس السحب على الباور سبلاي إن استمرت السخونة."),
    ("تسريب محتمل لمفاتيح API", "security", "مفتاح,github",
     "المفتاح معرض للاستغلال ويجب اعتباره مكشوفاً فوراً.",
     "قم بتدوير المفتاح (Rotate) من لوحة المزوّد واحفظ الجديد عبر dooz key بصلاحية chmod 600."),
    ("تعارض مسار قديم في Termux", "termux", "dooz,not found",
     "غالباً يوجد غلاف أو اختصار قديم في $PREFIX/bin يسبق ~/.local/bin في PATH.",
     "افحص بـ type -a dooz وامسح النسخة القديمة ثم اربط ~/.local/bin/dooz بـ ~/zimil/scripts/dooz.sh."),
    ("قرار كبير بدون معلومات كافية", "logic", "قرار,مستعجل",
     "القرارات السريعة عند نقص البيانات تزيد احتمالية الخطأ والندم.",
     "افصل بين الحقائق المؤكدة والافتراضات، ثم اختبر أصغر خطوة قابلة للتراجع قبل الالتزام الكامل."),
    ("ضغط مهام وتشتيت", "productivity", "تشتت,مهام",
     "تعدد المهام المتزامنة يرفع الحمل الذهني ويؤخر الإنجاز الفعلي.",
     "اختر أولوية واحدة فقط لمدة 25 دقيقة (Pomodoro) وأغلق الإشعارات مؤقتاً."),
    ("استقلالية السيرفر المنزلي", "architecture", "موبايل,سيرفر",
     "الموبايل القديم مع Termux:Boot وcloudflared يعمل كسيرفر شخصي مجاني 24/7.",
     "فعّل Termux:Boot وألغِ تحسين البطارية وتأكد من نسخ SQLite الاحتياطي اليومي."),
    ("انخفاض المبيعات رغم وجود زيارات", "business", "مبيعات,زيارات",
     "المشكلة غالباً في العرض أو السعر أو ثقة العميل وليس في جلب الزوار.",
     "راجع صفحة العرض والرد السريع على أسئلة العملاء وضمان الخدمة قبل زيادة الإعلانات."),
    ("خطأ برمجي بعد تعديل مباشر", "software", "خطأ,تعديل",
     "السبب الأرجح تغيّر واجهة استدعاء أو import مفقود أو متغير غير مهيأ.",
     "شغّل أصغر اختبار يعيد إنتاج الخطأ وقارن git diff للتعديل الأخير فقط."),
]

_SEED_FACTS: list[tuple[str, str]] = [
    ("architecture", "هاتف المستخدم هو السيرفر الأساسي لبياناته الخاصة ومفاتيحه."),
    ("security", "العقل المشترك الآمن يقبل المعرفة العامة المفلترة فقط بعد إزالة الأرقام والإيميلات والمفاتيح."),
    ("reasoning", "كل استنتاج منطقي لازم يظهر دليله وخطواته، ولو البيانات ناقصة زميل يقول بصراحة إيه اللي ناقص."),
    ("prediction", "الاحتمالات العلمية الحقيقية لا تصل إلى 200% — الدقة الصادقة تُحسب من التكرار الفعلي وتُسقف تحت 100%."),
]

# Domain-agnostic cause -> effect concept edges: (domain, cause, effect, note)
_SEED_EDGES: list[tuple[str, str, str, str]] = [
    ("mobile_repair", "شاحن بايظ", "شحن بطيء", "جهد أو أمبير غير مستقر يضعف سرعة الشحن"),
    ("mobile_repair", "شحن بطيء", "بطارية بتفصل", "دورات شحن ناقصة تجهد البطارية"),
    ("software", "كود مكدس في ملف واحد", "بطء التعديل وكثرة الأخطاء", "تداخل المسؤوليات يصعّب العثور على السبب"),
    ("software", "نقص الاختبارات", "رجوع نفس الخطأ", "أي تعديل جديد قد يكسر ميزة قديمة بصمت"),
    ("software", "رجوع نفس الخطأ", "تراجع ثقة المستخدم", "الأخطاء المتكررة تبطئ المشروع وتزعج المستخدم"),
    ("security", "رفع ملف env", "تسريب مفاتيح api", "البوتات تفحص GitHub العام في ثوانٍ"),
    ("security", "تسريب مفاتيح api", "استهلاك الكوتا أو اختراق الحساب", "أي شخص يستطيع استخدام المفتاح فوراً"),
    ("business", "بطء الرد على العملاء", "خسارة الطلب", "العميل ينتقل لمنافس أسرع"),
    ("business", "غياب عرض واضح", "انخفاض المبيعات", "الزائر لا يفهم القيمة الحقيقية فيتردد"),
    ("finance", "توقيع عقد بدون قراءة البنود", "شرط جزائي مفاجئ", "الشروط المخفية تسبب خسارة مالية"),
    ("productivity", "تعدد المهام", "تشتت الانتباه", "التبديل المستمر يستهلك وقتاً ذهنياً إضافياً"),
    ("productivity", "تشتت الانتباه", "تأخر الإنجاز", "لا تُنهى مهمة واحدة كاملة"),
    ("habits", "قلة النوم", "ضعف التركيز", "انخفاض جودة القرارات والذاكرة اليومية"),
    ("home", "انسداد الفلتر", "ضعف التبريد وارتفاع الكهرباء", "الجهاز يعمل بجهد مضاعف لتعويض ضعف الهواء"),
]

_NEG_WORDS = ("لا", "مش", "ممنوع", "بلاش", "تجنب", "غير", "بدون", "never", "don't", "avoid", "stop", "no ")


def _norm(text: str) -> str:
    t = str(text or "").strip().lower()
    t = re.sub(r"[أإآ]", "ا", t)
    t = re.sub(r"ى", "ي", t)
    t = re.sub(r"ة", "ه", t)
    t = re.sub(r"[\u064b-\u065f]", "", t)
    return re.sub(r"\s+", " ", t)


def _polarity(text: str) -> int:
    nt = _norm(text)
    hits = sum(1 for w in _NEG_WORDS if w in nt)
    return -1 if hits % 2 == 1 else 1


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
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS concept_edges (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    owner_id TEXT NOT NULL DEFAULT 'system',
                    domain TEXT NOT NULL DEFAULT 'general',
                    cause_node TEXT NOT NULL,
                    effect_node TEXT NOT NULL,
                    note TEXT NOT NULL DEFAULT '',
                    created_at INTEGER NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS zimil_user_patterns (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    owner_id TEXT NOT NULL,
                    pattern_key TEXT NOT NULL,
                    outcome_label TEXT NOT NULL,
                    hit_count INTEGER NOT NULL DEFAULT 0,
                    miss_count INTEGER NOT NULL DEFAULT 0,
                    updated_at INTEGER NOT NULL,
                    UNIQUE(owner_id, pattern_key, outcome_label)
                )
                """
            )
            now = int(time.time())
            if int(conn.execute("SELECT COUNT(*) FROM logic_rules WHERE owner_id = 'system'").fetchone()[0]) == 0:
                for title, dom, cond, conc, adv in _SEED_RULES:
                    conn.execute(
                        "INSERT INTO logic_rules (owner_id, title, domain, conditions_csv, conclusion, advice, created_at) VALUES ('system', ?, ?, ?, ?, ?, ?)",
                        (title, dom, cond, conc, adv, now),
                    )
            if int(conn.execute("SELECT COUNT(*) FROM logic_facts WHERE owner_id = 'system'").fetchone()[0]) == 0:
                for dom, ft in _SEED_FACTS:
                    conn.execute(
                        "INSERT INTO logic_facts (owner_id, domain, fact_text, created_at) VALUES ('system', ?, ?, ?)",
                        (dom, ft, now),
                    )
            if int(conn.execute("SELECT COUNT(*) FROM concept_edges WHERE owner_id = 'system'").fetchone()[0]) == 0:
                for dom, cnode, enode, note in _SEED_EDGES:
                    conn.execute(
                        "INSERT INTO concept_edges (owner_id, domain, cause_node, effect_node, note, created_at) VALUES ('system', ?, ?, ?, ?, ?)",
                        (dom, cnode, enode, note, now),
                    )


# ── Contradiction Checker & Ranked Options ───────────────────────────────────

def check_rule_contradictions(
    db_path: Path,
    owner_id: str,
    conditions: str,
    conclusion: str,
) -> dict[str, Any]:
    """Compare a candidate rule against existing rules to flag conflicts & rank options honestly."""
    _ensure_tables(db_path)
    kb = list_logic_knowledge(db_path, owner_id)
    new_conds = {_norm(c) for c in re.split(r"[,،+]", str(conditions or "")) if c.strip()}
    new_pol = _polarity(conclusion)
    new_words = {w for w in re.split(r"[^\w\u0600-\u06ff]+", _norm(conclusion)) if len(w) >= 3}

    conflicts: list[dict[str, Any]] = []
    for r in kb["rules"]:
        r_conds = {_norm(c) for c in r["conditions"]}
        overlap = new_conds & r_conds
        if not overlap:
            continue
        ratio = len(overlap) / max(1, min(len(new_conds), len(r_conds)))
        if ratio < 0.5:
            continue
        r_pol = _polarity(r["conclusion"])
        r_words = {w for w in re.split(r"[^\w\u0600-\u06ff]+", _norm(r["conclusion"])) if len(w) >= 3}
        sim = len(new_words & r_words) / max(1, len(new_words | r_words))
        if r_pol != new_pol or sim < 0.35:
            existing_score = min(95, 55 + int(r["uses_count"]) * 6 + (15 if r["is_system"] else 5))
            new_score = 52 + (10 if len(conclusion.strip()) >= 35 else 0) + (8 if len(new_conds) >= 2 else 0)
            preferred = "existing" if existing_score >= new_score else "new"
            conflicts.append({
                "existing_id": r["id"],
                "existing_title": r["title"],
                "existing_conclusion": r["conclusion"],
                "existing_uses": r["uses_count"],
                "overlap_conditions": sorted(overlap),
                "conflict_type": "قطبية متعاكسة (إيجاب مقابل نفي)" if r_pol != new_pol else "توصية مختلفة لنفس الشروط",
                "options": [
                    {
                        "choice": "existing",
                        "label": f"القاعدة الحالية: {r['title']}",
                        "score": existing_score,
                        "why": "مُختبرة واستُخدمت فعلياً أكثر" if r["uses_count"] > 0 else "قاعدة مرجعية محفوظة مسبقاً",
                    },
                    {
                        "choice": "new",
                        "label": "القاعدة الجديدة المقترحة",
                        "score": new_score,
                        "why": "أكثر تحديداً لحالة خاصة جديدة — الأفضل حفظها بشرط إضافي يميّز متى تُستخدم",
                    },
                ],
                "recommended": preferred,
                "recommendation_reason": (
                    "القاعدة الحالية أقوى كمرجع افتراضي؛ لو الجديدة خاصة بسيناريو معين ضِف شرطاً يفرّق بينهما."
                    if preferred == "existing"
                    else "القاعدة الجديدة أدق وأشمل — راجع إن كانت تستبدل القديمة أو تُضاف لحالة محددة."
                ),
            })

    return {
        "has_conflicts": bool(conflicts),
        "conflicts": conflicts[:5],
        "verdict": (
            f"تنبيه منطقي: تم رصد {len(conflicts)} تعارض/اختلاف محتمل مع قواعد محفوظة — راجع الاختيار الأفضل قبل الحفظ."
            if conflicts
            else "ممتاز: مفيش تعارض واضح مع القواعد الحالية."
        ),
    }


def add_logic_rule(
    db_path: Path,
    owner_id: str,
    title: str,
    conditions: str,
    conclusion: str,
    advice: str = "",
    domain: str = "general",
    force: bool = False,
) -> dict[str, Any]:
    _ensure_tables(db_path)
    ttl = str(title or "").strip()[:80]
    raw_conds = [c.strip() for c in re.split(r"[,،+]", str(conditions or "")) if c.strip()]
    conc = str(conclusion or "").strip()[:400]
    adv = str(advice or "").strip()[:300]
    dom = re.sub(r"[^a-zA-Z0-9_\-\u0600-\u06ff]+", "", str(domain or "general"))[:24] or "general"
    if not raw_conds or not conc:
        raise ValueError("اكتب شرط واحد على الأقل ونتيجة واضحة للقاعدة المنطقية.")
    conflict_report = check_rule_contradictions(db_path, owner_id, ",".join(raw_conds), conc)
    if conflict_report["has_conflicts"] and not force:
        return {
            "saved": False,
            "requires_decision": True,
            **conflict_report,
        }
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
    return {
        "saved": True,
        "id": rid,
        "title": ttl,
        "domain": dom,
        "conditions": raw_conds[:8],
        "conclusion": conc,
        "advice": adv,
        "uses_count": 0,
        "conflict_check": conflict_report,
    }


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


# ── Domain-Agnostic Cause-Effect Concept Graph ───────────────────────────────

def add_concept_edge(
    db_path: Path,
    owner_id: str,
    cause: str,
    effect: str,
    domain: str = "general",
    note: str = "",
) -> dict[str, Any]:
    _ensure_tables(db_path)
    c = str(cause or "").strip()[:100]
    e = str(effect or "").strip()[:100]
    if len(c) < 2 or len(e) < 2:
        raise ValueError("اكتب السبب والنتيجة بشكل واضح.")
    dom = re.sub(r"[^a-zA-Z0-9_\-\u0600-\u06ff]+", "", str(domain or "general"))[:24] or "general"
    nt = str(note or "").strip()[:240]
    now = int(time.time())
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        with conn:
            cur = conn.execute(
                "INSERT INTO concept_edges (owner_id, domain, cause_node, effect_node, note, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (str(owner_id), dom, c, e, nt, now),
            )
            eid = int(cur.lastrowid)
    return {"id": eid, "domain": dom, "cause": c, "effect": e, "note": nt}


def list_concept_edges(db_path: Path, owner_id: str) -> list[dict[str, Any]]:
    _ensure_tables(db_path)
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        rows = conn.execute(
            "SELECT id, owner_id, domain, cause_node, effect_node, note FROM concept_edges WHERE owner_id IN ('system', ?) ORDER BY owner_id = 'system', id DESC LIMIT 120",
            (str(owner_id),),
        ).fetchall()
    return [{"id": r[0], "is_system": r[1] == "system", "domain": r[2], "cause": r[3], "effect": r[4], "note": r[5]} for r in rows]


def trace_concept_chain(query: str, edges: list[dict[str, Any]], max_depth: int = 4) -> dict[str, Any]:
    """Trace BOTH backward (root causes) and forward (downstream impacts) for ANY topic/domain."""
    qn = _norm(query)
    if not qn:
        return {"root_causes": [], "downstream_impacts": [], "matched_nodes": []}

    matched_nodes: list[str] = []
    for ed in edges:
        cn, en = _norm(ed["cause"]), _norm(ed["effect"])
        if cn and (cn in qn or any(t in cn for t in qn.split() if len(t) >= 4)):
            if ed["cause"] not in matched_nodes:
                matched_nodes.append(ed["cause"])
        if en and (en in qn or any(t in en for t in qn.split() if len(t) >= 4)):
            if ed["effect"] not in matched_nodes:
                matched_nodes.append(ed["effect"])

    root_causes: list[dict[str, Any]] = []
    impacts: list[dict[str, Any]] = []
    seen_back: set[str] = set()
    seen_fwd: set[str] = set()

    # Walk backward: effect -> cause
    frontier = list(matched_nodes[:6])
    for depth in range(1, max_depth + 1):
        nxt: list[str] = []
        for node in frontier:
            nn = _norm(node)
            for ed in edges:
                if _norm(ed["effect"]) == nn and ed["cause"] not in seen_back:
                    seen_back.add(ed["cause"])
                    root_causes.append({"depth": depth, "domain": ed["domain"], "cause": ed["cause"], "leads_to": ed["effect"], "note": ed["note"]})
                    nxt.append(ed["cause"])
        if not nxt:
            break
        frontier = nxt

    # Walk forward: cause -> effect
    frontier = list(matched_nodes[:6])
    for depth in range(1, max_depth + 1):
        nxt = []
        for node in frontier:
            nn = _norm(node)
            for ed in edges:
                if _norm(ed["cause"]) == nn and ed["effect"] not in seen_fwd:
                    seen_fwd.add(ed["effect"])
                    impacts.append({"depth": depth, "domain": ed["domain"], "from": ed["cause"], "effect": ed["effect"], "note": ed["note"]})
                    nxt.append(ed["effect"])
        if not nxt:
            break
        frontier = nxt

    return {"matched_nodes": matched_nodes[:6], "root_causes": root_causes[:8], "downstream_impacts": impacts[:8]}


# ── Evidence-Gated Pattern Predictor (ZERO fake "200%"!) ─────────────────────

def record_user_pattern(db_path: Path, owner_id: str, pattern_key: str, outcome_label: str, matched: bool = True) -> dict[str, Any]:
    """Record a real user action/feedback event so predictions rest strictly on measured history."""
    _ensure_tables(db_path)
    pk = _norm(pattern_key)[:60] or "general"
    ol = str(outcome_label or "").strip()[:80] or "ok"
    now = int(time.time())
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        with conn:
            conn.execute(
                """
                INSERT INTO zimil_user_patterns (owner_id, pattern_key, outcome_label, hit_count, miss_count, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(owner_id, pattern_key, outcome_label) DO UPDATE SET
                    hit_count = hit_count + excluded.hit_count,
                    miss_count = miss_count + excluded.miss_count,
                    updated_at = excluded.updated_at
                """,
                (str(owner_id), pk, ol, 1 if matched else 0, 0 if matched else 1, now),
            )
            row = conn.execute(
                "SELECT hit_count, miss_count FROM zimil_user_patterns WHERE owner_id = ? AND pattern_key = ? AND outcome_label = ?",
                (str(owner_id), pk, ol),
            ).fetchone()
    hits, misses = int(row[0]), int(row[1])
    total = hits + misses
    # Laplace-smoothed realistic probability capped strictly at 99% (never fake 100%/200%!)
    prob = min(99, int(round(((hits + 1) / (total + 2)) * 100)))
    return {"pattern_key": pk, "outcome_label": ol, "hits": hits, "misses": misses, "total": total, "probability_pct": prob}


def predict_next_action(db_path: Path, owner_id: str, pattern_key: str = "") -> dict[str, Any]:
    """Strict Silence Gate: returns predictions ONLY when real evidence >= 3 occurrences & >= 85% consistency."""
    _ensure_tables(db_path)
    pk = _norm(pattern_key)[:60]
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        if pk:
            rows = conn.execute(
                "SELECT pattern_key, outcome_label, hit_count, miss_count FROM zimil_user_patterns WHERE owner_id = ? AND pattern_key = ? ORDER BY hit_count DESC LIMIT 10",
                (str(owner_id), pk),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT pattern_key, outcome_label, hit_count, miss_count FROM zimil_user_patterns WHERE owner_id = ? ORDER BY hit_count DESC LIMIT 20",
                (str(owner_id),),
            ).fetchall()

    strong: list[dict[str, Any]] = []
    for rpk, out, hits, misses in rows:
        total = int(hits) + int(misses)
        if total < 3:
            continue
        consistency = int(hits) / total
        if consistency < 0.85:
            continue
        # Honest Laplace-smoothed confidence capped at 99%
        prob = min(99, int(round(((int(hits) + 1) / (total + 2)) * 100)))
        strong.append({
            "pattern_key": rpk,
            "predicted_outcome": out,
            "evidence": f"{hits}/{total}",
            "consistency_pct": int(round(consistency * 100)),
            "honest_probability_pct": prob,
        })

    return {
        "silent": len(strong) == 0,
        "predictions": strong[:3],
        "gate_rule": "لا يتم عرض أي توقع إلا بعد تكرار فعلي 3 مرات على الأقل بثبات ≥ 85% (والنسبة الواقعية تُسقف تحت 100% — مفيش رقم وهمي زي 200%).",
    }


def list_logic_knowledge(db_path: Path, owner_id: str) -> dict[str, Any]:
    _ensure_tables(db_path)
    uid = str(owner_id)
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        rules = conn.execute(
            "SELECT id, owner_id, title, domain, conditions_csv, conclusion, advice, uses_count FROM logic_rules WHERE owner_id IN ('system', ?) ORDER BY owner_id = 'system', id DESC LIMIT 80",
            (uid,),
        ).fetchall()
        facts = conn.execute(
            "SELECT id, owner_id, domain, fact_text, created_at FROM logic_facts WHERE owner_id IN ('system', ?) ORDER BY id DESC LIMIT 80",
            (uid,),
        ).fetchall()
    edges = list_concept_edges(db_path, uid)
    return {
        "rules": [
            {
                "id": r[0], "is_system": r[1] == "system", "title": r[2], "domain": r[3],
                "conditions": [x.strip() for x in r[4].split(",") if x.strip()],
                "conclusion": r[5], "advice": r[6], "uses_count": int(r[7] or 0),
            }
            for r in rules
        ],
        "facts": [{"id": f[0], "is_system": f[1] == "system", "domain": f[2], "fact": f[3], "created_at": f[4]} for f in facts],
        "edges": edges,
    }


def delete_logic_rule(db_path: Path, owner_id: str, rule_id: int) -> bool:
    _ensure_tables(db_path)
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        with conn:
            cur = conn.execute("DELETE FROM logic_rules WHERE id = ? AND owner_id = ?", (int(rule_id), str(owner_id)))
            return cur.rowcount > 0


def run_forward_chaining(problem_text: str, rules: list[dict[str, Any]], max_rounds: int = 3) -> dict[str, Any]:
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
                partial.append({"title": r["title"], "matched": len(matched), "total": len(conds), "missing_conditions": missing})
        if not progressed:
            break
    return {"chain": chain, "partial_matches": partial[:4], "rounds_run": max_rounds if chain else 1}


def analyze_problem_locally(db_path: Path, owner_id: str, question: str) -> dict[str, Any]:
    """Full transparent analysis: Forward-Chaining + Concept Graph + Facts + Shared Brain + Prediction Gate."""
    _ensure_tables(db_path)
    q = str(question or "").strip()
    if len(q) < 4:
        raise ValueError("اكتب سؤالك أو مشكلتك بوضوح عشان زميل يحللها خطوة بخطوة.")
    kb = list_logic_knowledge(db_path, owner_id)
    fc = run_forward_chaining(q, kb["rules"])
    cg = trace_concept_chain(q, kb["edges"])

    if fc["chain"]:
        with contextlib.closing(sqlite3.connect(db_path)) as conn:
            with conn:
                for step in fc["chain"]:
                    conn.execute("UPDATE logic_rules SET uses_count = uses_count + 1 WHERE id = ?", (step["rule_id"],))

    q_norm = _norm(q)
    q_tokens = [w for w in re.split(r"[^\w\u0600-\u06ff]+", q_norm) if len(w) >= 3]
    matched_facts = [f["fact"] for f in kb["facts"] if any(t in _norm(f["fact"]) for t in q_tokens)][:4]

    shared_hits: list[dict[str, Any]] = []
    try:
        from zimil.brain.shared_brain import query_shared_brain
        shared_hits = query_shared_brain(db_path, q, limit=3)
    except Exception:
        shared_hits = []

    missing_gaps = [
        f"قاعدة «{pm['title']}» شبه منطبقة — ناقص التأكد من: {' و '.join(pm['missing_conditions'])}"
        for pm in fc["partial_matches"]
    ]

    parts: list[str] = []
    if fc["chain"]:
        confidence = "high" if len(fc["chain"]) >= 2 else "medium"
        parts.extend([f"الاستنتاج المنطقي ({i+1}): {s['conclusion']}" for i, s in enumerate(fc["chain"])])
        if fc["chain"][0].get("advice"):
            parts.append(f"الخطوة العملية المقترحة: {fc['chain'][0]['advice']}")
    elif cg["root_causes"] or cg["downstream_impacts"]:
        confidence = "medium"
        if cg["root_causes"]:
            parts.append(f"أصل السبب المحتمل (من خريطة العلاقات): {cg['root_causes'][0]['cause']} ← {cg['root_causes'][0]['leads_to']}")
        if cg["downstream_impacts"]:
            parts.append(f"الأثر المترتب لو ماتحلش: {cg['downstream_impacts'][0]['from']} ← {cg['downstream_impacts'][0]['effect']}")
    elif shared_hits:
        confidence = "medium"
        parts.append(f"أقرب معرفة موثّقة في العقل المشترك: {shared_hits[0]['answer']}")
    else:
        confidence = "low"
        parts.append(
            "البيانات الموجودة في ذاكرتي المنطقية لسه مش كافية للوصول لاستنتاج قاطع — "
            "دي خطة التحليل الآمنة: (1) حدّد السبب/العرض بدقة، (2) قسّم المشكلة لأصغر جزء قابل للاختبار، "
            "(3) علّمني القاعدة أو العلاقة الجديدة تحت عشان أحفظها وأستنتج بيها بعد كده!"
        )

    pred = predict_next_action(db_path, owner_id, pattern_key=q_tokens[0] if q_tokens else "")
    return {
        "question": q,
        "confidence": confidence,
        "synthesis": "\n".join(parts),
        "reasoning_chain": fc["chain"],
        "concept_graph": cg,
        "matched_facts": matched_facts,
        "shared_brain_refs": [{"question": h["question"], "answer": h["answer"]} for h in shared_hits],
        "missing_gaps": missing_gaps,
        "prediction": pred,
        "engine": "local-logic-graph-v2",
        "honest_note": "تحليل منطقي شفاف من قواعدك وخريطة العلاقات وذاكرتك بدون هلوسة أو نسب يقين وهمية.",
    }
