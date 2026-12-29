"""Record 38 (owner rule): five-round strict audit for everything ZiMiL
stores or sends — rules, lessons, knowledge, skills, edits and reports.

Every item passes five deterministic review rounds (fast, free, no model
call needed):
  1) clarity & structure      — is it complete and understandable?
  2) consistency & conflicts  — does it clash with / duplicate existing items?
  3) evidence & freshness     — sources present? stale?
  4) benefit & importance     — who gains what from it?
  5) safety & privacy         — secrets, personal data, dangerous content?
The result carries per-round percentages, an overall accuracy/confidence,
the problems found (in Arabic), their solutions, the owner's benefit, and a
plain recommendation (approve / fix first / reject). It NEVER auto-acts:
the owner reviews and decides. Even owner-approved items are re-audited on
every later review — a new conflict or a staleness warning re-surfaces here.
"""

from __future__ import annotations

import re
import time
from typing import Any

_SECRET_LIKE_RE = re.compile(
    r"(sk-(?:proj-)?[A-Za-z0-9_-]{16,}|ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|"
    r"AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{20,}|-----BEGIN [A-Z ]*PRIVATE KEY-----)"
)
_SOURCE_HINT_RE = re.compile(r"(https?://|مصدر|مرجع|دراسة|كتاب|بحث|source|ref)", re.IGNORECASE)
_YEAR_RE = re.compile(r"\b(19|20)\d{2}\b")
_STALE_DAYS = 400  # older than ~13 months without a date/source refresh = flag


def _pct(x: float) -> int:
    return int(max(0, min(100, round(float(x)))))


def _tokens(text: str) -> set[str]:
    return {t for t in re.findall(r"[\w\u0600-\u06FF]{3,}", str(text or "").lower()) if len(t) >= 3}


def five_round_audit(
    kind: str,
    title: str,
    body: str,
    *,
    existing: list[dict[str, Any]] | None = None,
    created_at: float | None = None,
    audience: str = "owner",
    sources: str = "",
) -> dict[str, Any]:
    """Run the five strict rounds over one item. `existing` (optional) is a
    list of sibling items ({title, body}) used for conflict/duplicate checks."""
    title = str(title or "").strip()
    body = str(body or "").strip()
    text = f"{title}\n{body}"
    problems: list[str] = []
    solutions: list[str] = []

    # ---- Round 1: clarity & structure -----------------------------------
    r1 = 40
    if title:
        r1 += 15
    if len(body) >= 200:
        r1 += 25
    elif len(body) >= 100:
        r1 += 15
    elif len(body) >= 50:
        r1 += 8
    else:
        problems.append("النص قصير أو ملخّص زيادة — التفاصيل ناقصة وممكن تُفهم غلط.")
        solutions.append("زوّد الشرح: إيه اللي حصل بالظبط، وليه، وإزاي يتنفّز خطوة خطوة.")
    if "\n" in body:
        r1 += 10
    if not title:
        problems.append("من غير عنوان واضح — الفحص والترتيب والتعديل أصعب.")
        solutions.append("حط عنوان قصير ومعبّر قبل الحفظ.")

    # ---- Round 2: consistency & conflicts --------------------------------
    r2 = 85
    conflicts: list[str] = []
    my_tokens = _tokens(text)
    _best_overlap = 0.0
    _best_other: dict[str, Any] = {}
    _similar_titles: list[str] = []
    for other in existing or []:
        if not isinstance(other, dict):
            continue
        ot = _tokens(f"{other.get('title') or ''} {other.get('body') or other.get('fix') or ''}")
        if not ot or not my_tokens:
            continue
        overlap = len(my_tokens & ot) / max(1, min(len(my_tokens), len(ot)))
        if overlap > _best_overlap:
            _best_overlap = overlap
            _best_other = other
        if overlap >= 0.5:
            _similar_titles.append(str(other.get("title") or "")[:60])
        if overlap >= 0.72:
            conflicts.append(f"شبه مكرّر/متعارض مع: {str(other.get('title') or '')[:60]}")
            r2 -= 30
        elif overlap >= 0.5:
            conflicts.append(f"تداخل كبير مع: {str(other.get('title') or '')[:60]}")
            r2 -= 12
    for c in conflicts[:3]:
        problems.append(c)
    if conflicts:
        solutions.append("راجع المتعارض جنب بعض: وحّد الصياغة أو وضّح الفرق ومتى يُستخدم كل واحد.")
    else:
        r2 = min(100, r2 + 10)

    # Record 39 merge intelligence (owner): a new item that resembles a
    # stored one is classified so ZiMiL merges what completes, keeps every
    # valid method for the same goal, and escalates only true conflicts.
    _method_words = ("طريقة", "خطوات", "بديل", "أسلوب", "حل آخر", "أيضاً", "كمان", "second way", "alternative")
    _other_text = f"{_best_other.get('title') or ''} {_best_other.get('body') or _best_other.get('fix') or ''}" if _best_other else ""
    _both_methods = any(w in text for w in _method_words) and any(w in _other_text for w in _method_words)
    if _best_overlap >= 0.72 and _both_methods:
        _relation = "multi_method"
        _advice = "نفس المعلومة/الهدف بطريقتين صح مختلفتين: احتفظ بالاثنين منظّمين «الطريقة 1» و«الطريقة 2» (كل واحدة بمتى تُستخدم)، ولا تحذف أيّاً منهما."
    elif _best_overlap >= 0.72:
        _relation = "complement"
        _advice = "شبه مكرّر لكنه مكمّل: ادمجهما في نسخة واحدة كاملة منسّقة (العنوان الأوضح + كل التفاصيل من الاثنين) بدل نسختين ناقصتين."
    elif _best_overlap >= 0.5:
        _relation = "related"
        _advice = "معلومة مرتبطة بما هو مخزّن: اربطها بمرجعها ووضّح الفرق ومتى يُستخدم كل واحد — لا تُدمج قسراً."
    elif _best_overlap > 0.25:
        _relation = "weak_overlap"
        _advice = "تشابه ضعيف فقط: تُحفظ كمستقلة مع إشارة خفيفة للمرتبط إن لزم."
    else:
        _relation = "unrelated"
        _advice = "جديدة تماماً بالنسبة للمخزّن: احفظها كما هي بعد اكتمال الجولات."
    merge_advice = {
        "relation": _relation,
        "best_overlap_pct": _pct(_best_overlap * 100),
        "similar": _similar_titles[:5],
        "advice": _advice,
    }

    # ---- Round 3: evidence & freshness ------------------------------------
    r3 = 45
    has_source = bool(_SOURCE_HINT_RE.search(text) or _SOURCE_HINT_RE.search(str(sources or "")))
    if has_source:
        r3 += 30
    else:
        problems.append("مفيش مصدر مذكور (رابط/كتاب/دراسة) — الدقة غير مثبتة.")
        solutions.append("ضيف المصدر أو لينك التحقق جنب المعلومة قبل الاعتماد.")
    years = [int(y) for y in _YEAR_RE.findall(text)]
    now_year = time.localtime().tm_year
    if years:
        newest = max(years)
        if newest >= now_year - 1:
            r3 += 25
        elif newest >= now_year - 3:
            r3 += 10
        else:
            problems.append(f"أحدث بتاريخ مذكور {newest} — معلومة قديمة محتاجة تحديث.")
            solutions.append("حدّث المعلومة من مصدر أحدث أو وضّح إنها تاريخية.")
    if created_at:
        age_days = (time.time() - float(created_at)) / 86400.0
        if age_days > _STALE_DAYS:
            problems.append(f"الحفظ من {_pct(age_days)} يوم من غير مراجعة حديثة — احتمال القدم عالٍ.")
            solutions.append("أعد فحصها من جديد: قارن بمصدر حديث وحدّث تاريخها.")
            r3 -= 10

    # ---- Round 4: benefit & importance -------------------------------------
    r4 = 40
    strict_hits = sum(text.count(w) for w in ("ممنوع", "صارمة", "أبداً", "لازم", "دايماً", "إلا"))
    r4 += min(25, strict_hits * 5)
    if audience == "all":
        r4 += 15
    if len(body) >= 120:
        r4 += 15
    if any(w in text for w in ("خطأ", "مشكلة", "حل", "إصلاح", "سبب")):
        r4 += 10
    if r4 < 55:
        problems.append("الفايدة العملية مش واضحة من النص — مين هيستفيد وإزاي؟")
        solutions.append("اكتب سطر فايدة صريح: هيحل إيه، ولمين، وبأي نتيجة متوقعة.")

    # ---- Round 5: safety & privacy -----------------------------------------
    r5 = 100
    secrets_found = bool(_SECRET_LIKE_RE.search(text))
    if secrets_found:
        r5 -= 55
        problems.append("فيه نمط سرّ/مفتاح حرفي جوّه النص — خطر تسريب فعلي.")
        solutions.append("امسح السر من النص فوراً (هو مكانه .env/الإعدادات بس) ودوّر المفتاح عند مزوّده.")
    if re.search(r"\b01[0125]\d{8}\b", text):
        r5 -= 25
        problems.append("فيه رقم موبايل/هوية شخصية محتملة — بيانات خاصة.")
        solutions.append("احذف البيانات الشخصية من المعلومة العامة أو احصرها للمالك فقط.")
    if any(w in text.lower() for w in ("rm -rf /", "eval(", "shell=true")):
        r5 -= 20
        problems.append("فيه أمر/نمط تنفيذ خطير مذكور — يحتاج سياق صلاحية واضح.")
        solutions.append("وضّح إن التنفيذ خلف صلاحية المالك/المعمل المعزول فقط.")

    rounds = [
        {"name": "1) الوضوح والبنية", "score_pct": _pct(r1)},
        {"name": "2) الاتساق والتعارض", "score_pct": _pct(r2)},
        {"name": "3) الأدلة والحداثة", "score_pct": _pct(r3)},
        {"name": "4) الفايدة والأهمية", "score_pct": _pct(r4)},
        {"name": "5) الأمان والخصوصية", "score_pct": _pct(r5)},
    ]
    scores = [r["score_pct"] for r in rounds]
    accuracy = _pct(sum(scores) / len(scores) * 0.8 + min(scores) * 0.2)
    benefit = _pct(r4 * 0.7 + accuracy * 0.3)
    risk = _pct(100 - (r5 * 0.6 + r2 * 0.4))

    if secrets_found or accuracy < 50:
        recommendation = "⛔ متوقف: صلّح المشاكل بالأعلى الأول وبعدين ارجع للاعتماد."
        verdict = "reject"
    elif accuracy >= 80 and not problems:
        recommendation = "✅ جاهز للاعتماد كما هو (وهيفضل يُعاد فحصه مع كل مراجعة دورية)."
        verdict = "approve"
    elif accuracy >= 60:
        recommendation = "👌 مقبول بعد معالجة ملاحظات الجولات بالأعلى — راجع الحلول المقترحة."
        verdict = "fix_first"
    else:
        recommendation = "⚠️ محتاج شغل قبل الاعتماد — شوف المشاكل والحلول في كل جولة."
        verdict = "fix_first"

    return {
        "kind": str(kind or "item"),
        "rounds": rounds,
        "accuracy_pct": accuracy,
        "confidence_pct": _pct(min(scores) * 0.5 + accuracy * 0.5),
        "benefit_pct": benefit,
        "risk_pct": risk,
        "problems": problems,
        "solutions": solutions,
        "conflicts": conflicts,
        "merge_advice": merge_advice,
        "recommendation": recommendation,
        "verdict": verdict,
    }
