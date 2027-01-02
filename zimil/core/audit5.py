"""Record 38 (owner rule): five-round strict audit for everything ZiMiL
stores or sends — rules, lessons, knowledge, skills, edits and reports.

Every item passes five deterministic review rounds (fast, free, no model
call needed):
  1) clarity & structure      — is it complete and understandable?
  2) consistency & conflicts  — does it clash with / duplicate existing items?
  3) evidence & freshness     — sources present? stale?
  4) benefit & importance     — who gains what from it?
  5) safety & privacy         — secrets, personal data, dangerous content?
The result carries per-round review-completion scores and a separate evidence-backed reliability status,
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
_STALE_DAYS = 400


def _pct(x: float) -> int:
    return int(max(0, min(100, round(float(x)))))


def _tokens(text: str) -> set[str]:
    return {t for t in re.findall(r"[\w\u0600-\u06FF]{3,}", str(text or "").lower()) if len(t) >= 3}



def format_five_round_report(audit: dict[str, Any]) -> str:
    """Human-readable round-by-round audit summary for owner-facing reports."""
    rows = audit.get("rounds") if isinstance(audit, dict) else []
    lines = ["\n🔎 نتيجة التدقيق الخماسي:"]
    for row in rows if isinstance(rows, list) else []:
        if isinstance(row, dict):
            lines.append(
                f"• {row.get('name') or 'جولة'}: {int(row.get('score_pct') or 0)}% "
                f"— {'اكتملت' if row.get('completed') else 'غير مكتملة'}"
            )
    status = str(audit.get("factual_reliability_status") or "unresolved")
    status_ar = {
        "verified": "موثوقة بأدلة مسجلة",
        "unresolved": "غير محسومة — الأدلة لا تكفي لإثباتها",
        "not_applicable": "غير منطبق على هذا النوع من السجلات",
    }.get(status, status)
    lines.append(
        f"• اكتمال الجولات: {int(audit.get('audit_completeness_pct') or 0)}% "
        f"— موثوقية المعلومة: {status_ar}"
    )
    problems = [str(x).strip() for x in (audit.get("problems") or []) if str(x).strip()]
    solutions = [str(x).strip() for x in (audit.get("solutions") or []) if str(x).strip()]
    if problems:
        lines.append("• ملاحظات التدقيق:")
        lines.extend(f"  - {item[:240]}" for item in problems[:6])
    if solutions:
        lines.append("• الحلول المقترحة:")
        lines.extend(f"  - {item[:240]}" for item in solutions[:6])
    lines.append(f"• التوصية: {audit.get('recommendation') or 'مراجعة المالك مطلوبة.'}")
    return "\n".join(lines)


def audit_report(
    kind: str, title: str, body: str, *,
    existing: list[dict[str, Any]] | None = None,
    sources: str = "",
    evidence: list[dict[str, Any]] | None = None,
    verification_status: str = "unverified",
    audience: str = "owner",
) -> tuple[dict[str, Any], str]:
    """Audit an owner-facing report and return its data plus visible five-round summary."""
    audit = five_round_audit(
        kind, title, body, existing=existing, audience=audience,
        sources=sources, evidence=evidence,
        verification_status=verification_status,
    )
    return audit, str(body or "") + format_five_round_report(audit)

def five_round_audit(
    kind: str,
    title: str,
    body: str,
    *,
    existing: list[dict[str, Any]] | None = None,
    created_at: float | None = None,
    audience: str = "owner",
    sources: str = "",
    evidence: list[dict[str, Any]] | None = None,
    verification_status: str = "unverified",
    reviewer: str = "",
    freshness_max_age_days: int = 365,
) -> dict[str, Any]:
    """Run the five strict rounds over one item. `existing` (optional) is a
    list of sibling items ({title, body}) used for conflict/duplicate checks."""
    title = str(title or "").strip()
    body = str(body or "").strip()
    text = f"{title}\n{body}"
    problems: list[str] = []
    solutions: list[str] = []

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

    r3 = 35
    evidence_rows = [e for e in (evidence or []) if isinstance(e, dict)]
    from zimil.core.change_policy import freshness_check

    freshness = freshness_check({"evidence": evidence_rows, "freshness_max_age_days": freshness_max_age_days})
    valid_evidence = [
        e for e in evidence_rows
        if str(e.get("source") or e.get("url") or "").strip()
        and str(e.get("passage") or e.get("snippet") or "").strip()
        and freshness_check({"evidence": [e], "freshness_max_age_days": freshness_max_age_days})["freshness_status"] != "unknown"
    ]
    if valid_evidence:
        r3 += 25
    else:
        problems.append("لا توجد أدلة قابلة للمراجعة بتاريخ وصول صالح ومقطع داعم — صحة المعلومة غير محسومة.")
        solutions.append("أرفق المصدر وتاريخ الوصول الصحيح والمقطع الذي يدعم الادعاء.")
    verified_review = str(verification_status or "").lower() == "verified" and bool(str(reviewer or "").strip())
    if verified_review and valid_evidence:
        r3 += 20
    else:
        problems.append("لا يوجد اعتماد تحقق مسجل باسم مراجع — وجود رابط وحده لا يكفي.")
        solutions.append("سجّل المراجع الذي فحص الادعاء والمقاطع الداعمة بصورة مستقلة.")
    if freshness["freshness_valid"] and valid_evidence:
        r3 += 25
    elif freshness["freshness_status"] == "stale":
        problems.append("الأدلة المسجلة قديمة وفق سياسة حداثة المعرفة.")
        solutions.append("أعد فحص المصدر وسجّل تاريخ وصول حديثًا قبل إعادة الاستخدام.")
    else:
        problems.append("حداثة الأدلة غير معروفة — لا يمكن اعتماد إعادة الاستخدام.")
        solutions.append("سجّل تاريخ وصول صالحًا لكل مقطع داعم.")
    years = [int(y) for y in _YEAR_RE.findall(text)]
    now_year = time.localtime().tm_year
    if years and max(years) < now_year - 3:
        problems.append(f"النص يتضمن تاريخًا قديمًا ({max(years)}) — راجع هل هو تاريخي أم يحتاج تحديثًا.")
    if created_at:
        age_days = (time.time() - float(created_at)) / 86400.0
        if age_days > _STALE_DAYS:
            problems.append(f"مرّ {_pct(age_days)} يومًا على إنشاء السجل دون مراجعة حديثة.")
            solutions.append("أعد فحصه وقارن الأدلة بمصدر حديث أو صنّفه كمعلومة تاريخية.")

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

    round_values = [
        ("1) الوضوح والبنية", r1),
        ("2) الاتساق والتعارض", r2),
        ("3) الأدلة والحداثة", r3),
        ("4) الفايدة والأهمية", r4),
        ("5) الأمان والخصوصية", r5),
    ]
    rounds = [
        {"name": name, "score_pct": _pct(score), "completed": True,
         "findings": ([p for p in problems] if idx == 3 else [])}
        for idx, (name, score) in enumerate(round_values, start=1)
    ]
    scores = [r["score_pct"] for r in rounds]
    heuristic_quality = _pct(sum(scores) / len(scores) * 0.8 + min(scores) * 0.2)
    benefit = _pct(r4 * 0.7 + heuristic_quality * 0.3)
    risk = _pct(100 - (r5 * 0.6 + r2 * 0.4))
    factual_status = "verified" if verified_review and valid_evidence and freshness["freshness_valid"] else "unresolved"
    audit_completeness = _pct(sum(1 for r in rounds if r["completed"]) / 5 * 100)

    if secrets_found:
        recommendation = "⛔ مرفوض أمنيًا: عالج مشكلة السر/البيانات الحساسة قبل أي اعتماد."
        verdict = "reject"
    elif factual_status == "unresolved":
        recommendation = "⚠️ غير محسوم: اكتمل الفحص الشكلي، لكن الأدلة لا تثبت صحة الادعاء."
        verdict = "unresolved"
    elif heuristic_quality >= 80 and not problems:
        recommendation = "✅ اجتاز المراجعة المسجلة؛ راجع الحداثة والتعارض دوريًا."
        verdict = "approve"
    elif heuristic_quality >= 60:
        recommendation = "👌 يحتاج معالجة الملاحظات قبل الاعتماد."
        verdict = "fix_first"
    else:
        recommendation = "⚠️ يحتاج مراجعة إضافية قبل الاعتماد."
        verdict = "fix_first"

    return {
        "kind": str(kind or "item"),
        "rounds": rounds,
        "audit_completeness_pct": audit_completeness,
        "heuristic_quality_pct": heuristic_quality,
        "factual_reliability_status": factual_status,
        "evidence_freshness_status": freshness["freshness_status"],
        "evidence_age_days": freshness["age_days"],
        "reviewer": str(reviewer or "").strip(),
        "evidence_records_count": len(valid_evidence),
        # Deprecated compatibility aliases: these are heuristic quality only,
        # never factual accuracy or calibrated confidence.
        "accuracy_pct": heuristic_quality,
        "confidence_pct": None,
        "accuracy_metric_deprecated": True,
        "benefit_pct": benefit,
        "risk_pct": risk,
        "problems": problems,
        "solutions": solutions,
        "conflicts": conflicts,
        "merge_advice": merge_advice,
        "recommendation": recommendation,
        "verdict": verdict,
    }
