"""Record 32h: «الصيّاد» — a draft-only, human-approved outreach hunter.

The owner asked for a hunter that finds potential clients and talks to them.
The safe, lawful shape (and the one built here): ZiMiL prepares ONE
personalised draft at a time and saves it as a CANDIDATE for the owner's
review. Nothing is ever sent by the tool — the owner reads, edits, approves,
and sends (or not) himself. Bulk blasting is refused by design.

Compliance guardrails baked into every draft:
- a named recipient + a concrete, honest reason ("why you") are required;
- an explicit opt-out line is always included;
- claims must come from the owner's own value proposition — no invented
  prices, guarantees, or results;
- one draft per call (deliberate, personalised outreach, not spam volume).

The draft is saved via MemoryStore.save_lesson(status="candidate",
tags="hunter,draft") so it shows up in the memory mirror for approval.
"""

from __future__ import annotations

from typing import Any

MAX_DRAFT_CHARS = 1800


def _clean(v: Any, cap: int) -> str:
    return " ".join(str(v or "").split())[:cap].strip()


def compliance_check(target: dict[str, Any], offer: dict[str, Any]) -> list[str]:
    """Return a list of problems (empty = compliant draft)."""
    problems: list[str] = []
    name = _clean(target.get("name") or target.get("company"), 80)
    if len(name) < 2:
        problems.append("لازم اسم الشخص أو الشركة (name/company).")
    if len(_clean(target.get("why_relevant"), 400)) < 8:
        problems.append("لازم سبب حقيقي ومحدد ليه الشخص ده بالذات (why_relevant) — من غيره تبقى رسالة عامة (سبام).")
    if len(_clean(offer.get("value_prop"), 400)) < 8:
        problems.append("لازم عرض واضح مختصر (value_prop): إيه اللي هتقدمهوله فعلاً.")
    if len(_clean(offer.get("sender_name"), 80)) < 2:
        problems.append("لازم اسم المُرسل (sender_name).")
    channel = _clean(target.get("channel"), 30).lower()
    if channel and channel not in ("email", "whatsapp", "telegram", "linkedin", "other"):
        problems.append("قناة التواصل (channel) لازم تكون: email أو whatsapp أو telegram أو linkedin.")
    return problems


def draft_outreach(target: dict[str, Any], offer: dict[str, Any]) -> dict[str, Any]:
    """Build one personalised draft. Returns ok/draft/problems."""
    target = target or {}
    offer = offer or {}
    # Bulk lists are refused outright — one deliberate draft at a time.
    batch = target.get("targets") or target.get("list")
    if isinstance(batch, list) and len(batch) > 1:
        return {
            "ok": False,
            "problems": ["الصيّاد بيعمل مسودة واحدة في المرة — القوائم الجماعية مرفوضة (منع السبام). اطلب مسودة لكل شخص لوحده."],
        }
    problems = compliance_check(target, offer)
    if problems:
        return {"ok": False, "problems": problems}

    name = _clean(target.get("name") or target.get("company"), 80)
    why = _clean(target.get("why_relevant"), 400)
    value = _clean(offer.get("value_prop"), 400)
    sender = _clean(offer.get("sender_name"), 80)
    proof = _clean(offer.get("proof"), 300)
    cta = _clean(offer.get("cta"), 200) or "لو مناسب، رد عليّا ونتفق على مكالمة قصيرة."
    lang = _clean(offer.get("lang") or target.get("lang"), 10).lower()
    channel = _clean(target.get("channel"), 30).lower() or "email"

    if lang.startswith("en"):
        lines = [
            f"Hi {name},",
            "",
            f"I noticed {why} — that's exactly why I'm writing to you personally.",
            "",
            f"{value}",
        ]
        if proof:
            lines.append(proof)
        lines += ["", cta, "", f"— {sender}", "", "Not interested? Just reply \"no thanks\" and I won't message again."]
    else:
        lines = [
            f"أهلاً {name}،",
            "",
            f"لاحظت إن {why} — وعشان كده بكتبلك شخصياً مش رسالة جماعية.",
            "",
            f"{value}",
        ]
        if proof:
            lines.append(proof)
        lines += ["", cta, "", f"— {sender}", "", "لو مش مناسب، رد بـ«لا شكراً» ومش هبعت تاني."]

    draft = "\n".join(lines)[:MAX_DRAFT_CHARS]
    return {
        "ok": True,
        "draft": draft,
        "channel": channel,
        "target": name,
        "status": "candidate-awaiting-owner-approval",
        "problems": [],
    }


def save_draft(result: dict[str, Any], memory: Any) -> dict[str, Any]:
    """Persist the draft as a candidate lesson for owner approval."""
    if not result.get("ok") or memory is None:
        return {"saved": False}
    target = str(result.get("target") or "هدف")[:70]
    try:
        ok = memory.save_lesson(
            kind="skill",
            title=f"[الصيّاد] مسودة تواصل إلى {target} — بانتظار اعتماد المالك",
            root_cause="Record 32h: مسودة الصيّاد (draft-only — لا تُرسل تلقائياً أبداً)",
            fix=str(result.get("draft") or "")[:MAX_DRAFT_CHARS],
            status="candidate",
            source_model="hunter",
            confidence=0.5,
            evidence="hunter:draft-only",
            tags="hunter,draft,pending-owner",
        )
        return {"saved": bool(ok)}
    except Exception as exc:
        return {"saved": False, "error": str(exc)[:160]}


def hunter_draft(target: dict[str, Any], offer: dict[str, Any], memory: Any = None) -> dict[str, Any]:
    """Full flow: compliance → draft → save as candidate for owner approval."""
    result = draft_outreach(target, offer)
    if not result.get("ok"):
        return {"ok": False, "problems": result.get("problems") or [], "sent": False}
    saved = save_draft(result, memory) if memory is not None else {"saved": False}
    return {
        "ok": True,
        "draft": result["draft"],
        "channel": result["channel"],
        "target": result["target"],
        "saved_as_candidate": saved.get("saved", False),
        "sent": False,
        "note": (
            "المسودة محفوظة كمرشحة في ذاكرة زميل (تبويب الذاكرة ← الصيّاد). "
            "لم يُرسل شيء — راجعها وعدّلها ووافق، والإرسال يدوي منك أو بأمر صريح."
        ),
    }
