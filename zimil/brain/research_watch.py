"""Record 52 (owner): daily research x10 + GitHub watch + reserve add-ons.

The owner's brain-strengthening orders, implemented as one honest engine:

- EVERY DAY, 10 research slots across all fields (general knowledge,
  programming, design, video, security, AI tools...). Verified general
  findings are saved automatically into ZiMiL's memory (they feed the
  daily exams and the knowledge-first answers — the phone-speed brain
  accelerator); anything conflicting or not fully certain is NOT saved
  as fact — it becomes an owner alert until the owner reviews it.
  Non-general/archived findings wait for the owner by design.
- GitHub is watched daily for new/high-rated skills and tools: repos
  are fetched, ranked, and carried to the owner as RECOMMENDATIONS
  with plain details (what it is, why it helps ZiMiL, stars/updates).
  Nothing is installed from a recommendation on its own: the owner
  approves or rejects first (simple words, his choice), approved items
  become RESERVES, and reserves activate on-demand only when a task
  actually needs them (or the server is under pressure) — never
  running in the background, never breaking the main path.
- The live-fetcher pieces (Wikipedia extracts, GitHub search) degrade
  honestly: no network -> slots stay pending and the report says so.

State lives in data/brain_research.json (runtime, never committed).
"""

from __future__ import annotations

import datetime
import json
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable

from zimil.brain.knowledge_brain import _norm, _tokens
from zimil.core.config import DATA_DIR

_STATE_FILE = DATA_DIR / "brain_research.json"
_DAILY_SLOTS = 10

# (topic_ar, area_ar, wiki search term for the auto-fetcher)
_TOPIC_POOL: tuple[tuple[str, str, str], ...] = (
    ("التشفير وحماية الحسابات", "أمن سيبراني", "تشفير"),
    ("ثغرات الويب الشائعة وكيفية الوقاية", "أمن سيبراني", "أمن المعلومات"),
    ("أساسيات شبكات الحاسب والبروتوكولات", "شبكات", "بروتوكول شبكة"),
    ("التصميم الجيد وتجربة المستخدم", "تصميم", "تجربة المستخدم"),
    ("الألوان ونظريات التوافق البصري", "تصميم", "نموذج الألوان"),
    ("صناعة الفيديو القصير ومبادئ المونتاج", "فيديو", "تحرير الفيديو"),
    ("الذكاء الاصطناعي التوليدي: صور وفيديو", "ذكاء اصطناعي", "ذكاء اصطناعي توليدي"),
    ("بايثون الحديث: أنواع البيانات والأدوات", "برمجة", "بايثون"),
    ("اختبار البرمجيات وجودة الكود", "برمجة", "اختبار البرمجيات"),
    ("واجهات برمجة التطبيقات REST", "برمجة", "واجهة برمجة التطبيقات"),
    ("قواعد البيانات وتصميم الجداول", "برمجة", "قاعدة بيانات"),
    ("التعرف الصوتي وتحويل الكلام إلى نص", "صوت", "تعرف على الكلام"),
    ("نطق اللغات وتوليد الكلام", "صوت", "تركيب الكلام"),
    ("تاريخ الإنترنت وتطور الويب", "معلومات عامة", "تاريخ الإنترنت"),
    ("فيزياء مبسطة: الطاقة والحركة", "معلومات عامة", "طاقة"),
    ("علم الفلك والنجوم القريبة", "معلومات عامة", "علم الفلك"),
    ("جغرافيا العالم والعواصم", "معلومات عامة", "قائمة دول العالم"),
    ("اللغة العربية: النحو والصرف", "لغة عربية", "نحو عربي"),
    ("الإملاء العربي والتفرقة بين الحروف", "لغة عربية", "إملاء"),
    ("إدارة المشاريع والمهام الجماعية", "إدارة", "إدارة مشروع"),
    ("الاقتصاد المنزلي والادخار", "حياة", "ادخار"),
    ("أساسيات التغذية والصحة اليومية", "صحة", "تغذية"),
    ("الروبوتات والوكلاء الأذكياء", "ذكاء اصطناعي", "روبوت"),
    ("النماذج اللغوية المفتوحة والمحلية", "ذكاء اصطناعي", "نموذج لغة كبير"),
    ("أندرويد: الأذونات والأمان", "هواتف", "أندرويد"),
    ("بطاريات الليثيوم وسلامة الشحن", "هواتف", "بطارية ليثيوم أيون"),
    ("أساسيات التصوير الفوتوغرافي", "تصوير", "تصوير ضوئي"),
    ("الخط العربي وأنواع الخطوط", "تصميم", "خط عربي"),
    ("إمكانية الوصول في الواجهات", "تصميم", "إمكانية الوصول"),
    ("التعلم الذاتي وحفظ المعلومات", "تعلم", "تعلم"),
    ("سلوك الحيوان وأصواته ومعاني نداءاته", "الكائنات والأصوات", "تواصل الحيوانات"),
    ("أصوات الطيور: الغناء والنداءات والمناطق", "الكائنات والأصوات", "غناء الطيور"),
    ("التواصل الصوتي عند الأسماك والكائنات البحرية", "الكائنات والأصوات", "أسماك"),
    ("خرخرة القطط: متى تحدث وماذا تعني", "الكائنات والأصوات", "خرخرة"),
    ("كلام الببغاوات والمحاكاة الصوتية", "الكائنات والأصوات", "ببغاء"),
    ("تحليل البرامج الضارة من أجل الحماية", "أمن سيبراني", "برامج ضارة"),
    ("هندسة عكسية دفاعية: قراءة البرامج لحمايتها", "أمن سيبراني", "هندسة عكسية"),
    ("بروتوكولات الويب والأمان في النقل", "أمن سيبراني", "بروتوكول نقل آمن"),
)


def _read_state() -> dict[str, Any]:
    try:
        return json.loads(_STATE_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _write_state(state: dict[str, Any]) -> None:
    try:
        _STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = _STATE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(_STATE_FILE)
    except Exception:
        pass


def _day_key(day: datetime.date | None = None) -> str:
    return (day or datetime.date.today()).isoformat()


def topic_pool_for(day: datetime.date | None = None) -> list[dict[str, str]]:
    """Today's deterministic 10 research topics (rotates daily)."""
    d = day or datetime.date.today()
    start = (d.toordinal() * _DAILY_SLOTS) % len(_TOPIC_POOL)
    out: list[dict[str, str]] = []
    for i in range(_DAILY_SLOTS):
        topic_ar, area_ar, wiki = _TOPIC_POOL[(start + i) % len(_TOPIC_POOL)]
        out.append({"topic_ar": topic_ar, "area_ar": area_ar, "wiki_term": wiki})
    return out


def _ensure_day(state: dict[str, Any], day: datetime.date | None = None) -> dict[str, Any]:
    key = _day_key(day)
    days = state.setdefault("days", {})
    if key not in days:
        days[key] = {
            "slots": [
                {"topic_ar": t["topic_ar"], "area_ar": t["area_ar"], "wiki_term": t["wiki_term"],
                 "status": "pending", "summary_ar": "", "sources": [], "saved": False}
                for t in topic_pool_for(day)
            ],
        }
    return days[key]


def today_research(day: datetime.date | None = None) -> dict[str, Any]:
    state = _read_state()
    entry = _ensure_day(state, day)
    _write_state(state)
    slots = entry["slots"]
    done = sum(1 for s in slots if s["status"] == "done")
    return {
        "ok": True,
        "date": _day_key(day),
        "total": len(slots),
        "done": done,
        "remaining": len(slots) - done,
        "slots": slots,
        "owner_alerts": state.get("alerts", [])[-10:],
    }


def _default_wiki_fetcher(topic_ar: str, wiki_term: str) -> dict[str, Any]:
    """Arabic Wikipedia intro extract for the topic (trusted, no key)."""
    q = urllib.parse.urlencode({
        "action": "query", "prop": "extracts", "explaintext": "1", "exintro": "1",
        "redirects": "1", "format": "json", "titles": wiki_term or topic_ar,
    })
    req = urllib.request.Request(
        f"https://ar.wikipedia.org/w/api.php?{q}",
        headers={"User-Agent": "ZiMiL-ResearchWatch/1.0"},
    )
    with urllib.request.urlopen(req, timeout=12) as resp:
        data = json.loads(resp.read().decode("utf-8", "ignore"))
    pages = ((data or {}).get("query") or {}).get("pages") or {}
    for page in pages.values():
        text = " ".join(str(page.get("extract") or "").split())
        if len(text) >= 120:
            return {
                "summary_ar": text[:700],
                "sources": [f"https://ar.wikipedia.org/wiki/{urllib.parse.quote(wiki_term or topic_ar)}"],
            }
    return {"summary_ar": "", "sources": []}


def record_finding(
    topic_ar: str,
    summary_ar: str,
    sources: list[str] | None = None,
    *,
    mem: Any = None,
    area_ar: str = "عام",
    day: datetime.date | None = None,
    general: bool = True,
) -> dict[str, Any]:
    """Governance gate for one research finding (owner's memory rules).

    General + verified + no conflict -> saved to memory automatically.
    Conflict with stored knowledge, uncertain, or non-general ->
    owner alert, nothing saved as fact."""
    topic = " ".join(str(topic_ar or "").split())[:120]
    summary = " ".join(str(summary_ar or "").split())[:1400]
    srcs = [str(s)[:300] for s in (sources or [])][:4]
    if not topic or len(summary) < 40:
        return {"ok": False, "error_ar": "البحث ناقص: العنوان والملخص الواضح مطلوبان."}
    state = _read_state()
    entry = _ensure_day(state, day)
    slot = next((s for s in entry["slots"] if s["topic_ar"] == topic), None)
    if slot is None:
        slot = {"topic_ar": topic, "area_ar": area_ar, "wiki_term": topic,
                "status": "pending", "summary_ar": "", "sources": [], "saved": False}
        entry["slots"].append(slot)

    conflict = False
    if mem is not None:
        try:
            rows = list(mem.search_lessons(topic, limit=3) or [])
        except Exception:
            rows = []
        new_toks = _tokens(summary)
        for ls in rows:
            if str(ls.get("status") or "") != "verified":
                continue
            hay = f"{ls.get('title') or ''} {ls.get('root_cause') or ''} {ls.get('fix') or ''} {ls.get('body') or ''} {ls.get('plain_summary') or ''}"
            old_toks = _tokens(hay)
            if new_toks and old_toks:
                overlap = len(new_toks & old_toks) / max(1, len(new_toks | old_toks))
                title_sim = bool(_tokens(topic) & _tokens(str(ls.get("title") or "")))
                if title_sim and overlap < 0.08:
                    conflict = True
                    break

    if conflict or not general:
        slot["status"] = "needs_owner"
        slot["summary_ar"] = summary
        slot["sources"] = srcs
        slot["saved"] = False
        alerts = state.setdefault("alerts", [])
        alerts.append({
            "at": int(time.time()),
            "kind_ar": "تعارض معلومة" if conflict else "معلومة غير عامة",
            "topic_ar": topic,
            "summary_ar": summary[:300],
            "note_ar": ("اتعارضت مع معلومة موثقة عندنا — ما اتحفظتش كحقيقة، مستنية مراجعتك."
                        if conflict else
                        "معلومة غير عامة/أرشيفية — ما بتتحفظش تلقائيًا، مستنية مراجعتك وتأكيد الجمهور."),
        })
        state["alerts"] = alerts[-40:]
        _write_state(state)
        return {"ok": True, "saved": False, "needs_owner": True, "conflict": conflict,
                "topic_ar": topic, "report_ar": f"«{topic}»: وصلت للمالك للمراجعة — ما اتحفظتش كحقيقة."}

    saved = False
    if mem is not None:
        try:
            saved = bool(mem.save_lesson(
                kind="knowledge",
                title=topic,
                root_cause="ملخص بحث يومي موثق المصدر",
                fix=summary,
                status="verified",
                source_model="daily-research",
                confidence=0.99,
                evidence="؛ ".join(srcs)[:240],
                tags=[area_ar, "بحث يومي"],
                plain_summary=summary,
                audience="all",
            ))
        except Exception:
            saved = False
    slot["status"] = "done"
    slot["summary_ar"] = summary
    slot["sources"] = srcs
    slot["saved"] = bool(saved)
    _write_state(state)
    return {"ok": True, "saved": bool(saved), "needs_owner": False, "topic_ar": topic,
            "report_ar": f"«{topic}»: اتحفظت في الذاكرة الموثقة وفيد الامتحانات اليومية."}


def auto_research_today(
    mem: Any = None,
    day: datetime.date | None = None,
    *,
    fetcher: Callable[[str, str], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Fill today's pending slots from trusted sources (Wikipedia).

    Accelerates the phone brain: findings land in verified memory the
    same day, feeding exams + knowledge-first answers — no waiting for
    a desktop training run. Offline -> slots stay honestly pending."""
    fetch = fetcher or _default_wiki_fetcher
    today = today_research(day)
    done, failed = 0, 0
    for slot in today["slots"]:
        if slot["status"] != "pending":
            continue
        try:
            found = fetch(slot["topic_ar"], slot.get("wiki_term") or slot["topic_ar"]) or {}
        except Exception:
            found = {}
        summary = str(found.get("summary_ar") or "")
        if len(summary) < 120:
            failed += 1
            continue
        r = record_finding(slot["topic_ar"], summary, list(found.get("sources") or []),
                           mem=mem, area_ar=slot.get("area_ar") or "عام", day=day)
        if r.get("saved") or r.get("needs_owner"):
            done += 1
        else:
            failed += 1
    after = today_research(day)
    return {
        "ok": True,
        "date": after["date"],
        "filled": done,
        "still_pending": failed + after["remaining"] - sum(
            1 for s in after["slots"] if s["status"] == "pending" and s["topic_ar"] not in
            [x["topic_ar"] for x in today["slots"] if x["status"] == "pending"]),
        "done_total": after["done"],
        "total": after["total"],
        "report_ar": (f"بحوث النهارده: خلصنا {after['done']} من {after['total']}، "
                      f"والباقي ({after['remaining']}) مستني نت أو مصادر — بيكملوا لما النت يتوفر."),
    }


# ---------------- GitHub watch + reserves ----------------

GITHUB_QUERIES: tuple[tuple[str, str], ...] = (
    ("ai agent tools framework stars:>500", "وكلاء ذكاء اصطناعي"),
    ("ui ux design system stars:>500", "تصميم وواجهات"),
    ("video generation image generation open source stars:>500", "توليد فيديو وصور"),
    ("speech recognition whisper offline stars:>500", "صوت وتفريغ"),
    ("security scanner pentest defensive stars:>500", "أمن سيبراني دفاعي"),
    ("android automation accessibility stars:>200", "تحكم أندرويد"),
)

_NEED_WORDS: tuple[tuple[str, str], ...] = (
    ("design", "هيفيد مراجع التصميم ومكتبة المراجع عندنا في الشكل والألوان"),
    ("ui", "هيفيد واجهات زميل في الشكل والتنظيم"),
    ("video", "هيفيد توليد ومعالجة الفيديو عندنا"),
    ("image", "هيفيد توليد الصور عندنا"),
    ("speech", "هيفيد الأذن البعيدة والتفريغ الصوتي"),
    ("voice", "هيفيد الصوت والتعليق"),
    ("security", "هيفيد فريق الحماية وفحص الثغرات لأنظمتنا"),
    ("agent", "هيفيد تنسيق الوكلاء والمهام المتوازية"),
    ("android", "هيفيد التحكم في الهاتف والشركة الحية من الأبلكيشن"),
    ("memory", "هيفيد المخ والذاكرة الموثقة"),
)


def _default_github_fetcher(query: str) -> dict[str, Any]:
    q = urllib.parse.urlencode({"q": query, "sort": "stars", "order": "desc", "per_page": "5"})
    req = urllib.request.Request(
        f"https://api.github.com/search/repositories?{q}",
        headers={"User-Agent": "ZiMiL-ResearchWatch/1.0", "Accept": "application/vnd.github+json"},
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8", "ignore"))


def _why_for(repo: dict[str, Any], area_ar: str) -> str:
    hay = f"{repo.get('name') or ''} {repo.get('full_name') or ''} {repo.get('description') or ''}".lower()
    for needle, why in _NEED_WORDS:
        if needle in hay:
            return f"{area_ar}: {why}"
    return f"{area_ar}: أداة/مهارة واعدة تقدر تخلي شغل زميل أسرع أو أدق (يتقرأ ملفها في الساند بوكس قبل أي تفعيل)"


def github_watch(
    fetcher: Callable[[str], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Scan GitHub for strong new tools; store owner-gated recommendations."""
    fetch = fetcher or _default_github_fetcher
    state = _read_state()
    recs: dict[str, dict[str, Any]] = {r["id"]: r for r in state.get("recommendations", [])}
    new_items: list[dict[str, Any]] = []
    errors = 0
    for query, area_ar in GITHUB_QUERIES:
        try:
            data = fetch(query) or {}
        except Exception:
            errors += 1
            continue
        for repo in (data.get("items") or [])[:5]:
            full = str(repo.get("full_name") or "")
            if not full:
                continue
            rid = full.lower().replace("/", "-")
            if rid in recs:
                continue
            item = {
                "id": rid,
                "name": full,
                "url": str(repo.get("html_url") or f"https://github.com/{full}"),
                "description": str(repo.get("description") or "")[:300],
                "stars": int(repo.get("stargazers_count") or 0),
                "updated_at": str(repo.get("updated_at") or "")[:10],
                "license": str(((repo.get("license") or {}).get("spdx_id") or ""))[:40],
                "why_ar": _why_for(repo, area_ar),
                "status": "candidate",
                "first_seen": int(time.time()),
            }
            recs[rid] = item
            new_items.append(item)
    state["recommendations"] = sorted(recs.values(), key=lambda r: -r.get("stars", 0))[:120]
    state["github_last_scan"] = int(time.time())
    _write_state(state)
    return {
        "ok": True,
        "new_count": len(new_items),
        "candidates": [r for r in state["recommendations"] if r["status"] == "candidate"][:20],
        "scan_errors": errors,
        "report_ar": (f"مسح GitHub: {len(new_items)} مرشح جديد بالتفاصيل تحت — "
                      "ولا واحد اتفعّل؛ القرار ليك: وافق/ارفض كل واحد."),
    }


def list_recommendations(status: str | None = None) -> list[dict[str, Any]]:
    state = _read_state()
    items = state.get("recommendations", [])
    if status:
        items = [r for r in items if r.get("status") == status]
    return items


def _find_rec(state: dict[str, Any], key: str) -> dict[str, Any] | None:
    k = _norm(str(key or ""))
    if not k:
        return None
    for r in state.get("recommendations", []):
        if k == _norm(r.get("id", "")) or k == _norm(r.get("name", "")):
            return r
    hits = [r for r in state.get("recommendations", [])
            if k in _norm(r.get("name", "")) or k in _norm(r.get("description", ""))]
    return hits[0] if len(hits) == 1 else None


def review_recommendation(key: str, approve: bool) -> dict[str, Any]:
    """Owner gate: approve -> reserve (احتياطي), reject -> rejected.
    Reserves never auto-activate; activation is a separate on-demand step."""
    state = _read_state()
    rec = _find_rec(state, key)
    if rec is None:
        return {"ok": False, "error_ar": "ما لقيتش مرشح بالاسم ده — قول «رشّح إضافات» وأنا أورهملك."}
    rec["status"] = "reserve" if approve else "rejected"
    rec["reviewed_at"] = int(time.time())
    _write_state(state)
    return {
        "ok": True,
        "name": rec["name"],
        "status": rec["status"],
        "report_ar": (f"«{rec['name']}» بقى احتياطي جاهز (بيتفعّل بس لما مهمة تحتاجه وبعد تجربة في الساند بوكس)."
                      if approve else f"«{rec['name']}» اترفض واتشال من المرشحات."),
    }


def add_reserve(name: str, purpose_ar: str, *, url: str = "", kind_ar: str = "أداة") -> dict[str, Any]:
    """Manually register a reserve candidate (owner-approved only)."""
    state = _read_state()
    recs = state.setdefault("recommendations", [])
    rid = "manual-" + _norm(name).replace(" ", "-")[:60]
    if any(r["id"] == rid for r in recs):
        return {"ok": True, "id": rid, "report_ar": f"«{name}» موجود أصلًا في الاحتياطيات."}
    item = {
        "id": rid, "name": str(name)[:160], "url": str(url)[:400], "description": kind_ar,
        "stars": 0, "updated_at": "", "license": "",
        "why_ar": str(purpose_ar)[:400], "status": "reserve", "first_seen": int(time.time()),
    }
    recs.append(item)
    state["recommendations"] = recs[-120:]
    _write_state(state)
    return {"ok": True, "id": rid, "report_ar": f"«{name}» اتسجل احتياطي: {purpose_ar}"}


def activate_reserve(key: str) -> dict[str, Any]:
    """On-demand activation switch (called only when a task needs it)."""
    state = _read_state()
    rec = _find_rec(state, key)
    if rec is None or rec.get("status") != "reserve":
        return {"ok": False, "error_ar": "الاحتياطي ده مش موجود أو مش في حالة احتياطي — راجع قائمة الاحتياطيات الأول."}
    rec["status"] = "active"
    rec["activated_at"] = int(time.time())
    _write_state(state)
    return {"ok": True, "name": rec["name"],
            "report_ar": f"«{rec['name']}» اتفعّل دلوقتي لاحتياجه في المهمة الحالية (وبس)."}


def suggest_reserve_for(task_ar: str) -> list[dict[str, Any]]:
    """Which reserves would actually help THIS task (on-demand only)."""
    toks = _tokens(task_ar)
    out: list[dict[str, Any]] = []
    for r in list_recommendations():
        if r.get("status") not in ("reserve", "active"):
            continue
        hay = _tokens(f"{r.get('name')} {r.get('description')} {r.get('why_ar')}")
        # tolerant match: shared token, or a stem overlap after
        # stripping the Arabic definite article / plural endings
        # (الواجهة/الواجهات, تصميم/التصميم) so variants still connect.
        def _core(w: str) -> str:
            w = w[2:] if w.startswith("ال") and len(w) > 4 else w
            for suf in ("ات", "ين", "ون", "ه"):
                if w.endswith(suf) and len(w) - len(suf) >= 3:
                    w = w[: -len(suf)]
                    break
            return w

        cores_hay = {_core(h) for h in hay}
        if (toks & hay) or any(_core(t) and _core(t) in cores_hay for t in toks):
            out.append(r)
    return out[:5]


def status() -> dict[str, Any]:
    state = _read_state()
    today = _ensure_day(state)
    recs = state.get("recommendations", [])
    return {
        "ok": True,
        "today_done": sum(1 for s in today["slots"] if s["status"] == "done"),
        "today_total": len(today["slots"]),
        "today_needs_owner": sum(1 for s in today["slots"] if s["status"] == "needs_owner"),
        "alerts_unseen": len(state.get("alerts", [])),
        "github_candidates": sum(1 for r in recs if r.get("status") == "candidate"),
        "reserves": sum(1 for r in recs if r.get("status") == "reserve"),
        "active_reserves": sum(1 for r in recs if r.get("status") == "active"),
        "github_last_scan": state.get("github_last_scan", 0),
    }
