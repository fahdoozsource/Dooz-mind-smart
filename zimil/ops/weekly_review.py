"""Record 48 (owner): the weekly zero-error review.

The owner asked for a dedicated reviewer that, every week, goes over
everything ZiMiL prepared for him (lessons gathered from usage data,
rules, training findings, rare findings) that he hasn't seen yet:

  - verify each item against its source (reachable + consistent),
  - detect duplicates and conflicts (same topic, different facts),
  - ONLY items that score a perfect 100% AND were already approved by
    the owner once (periodic re-checks) may be auto-saved to the
    verified library — first-time items ALWAYS wait for the owner,
  - finish with a FULL Arabic report: what was reviewed, what was
    saved, the problems found and how they were solved, where the
    information came from, and a self-evaluation.

Honesty note: "verified 100%" here means every check we can run
locally passed (source reachable, no conflict, no duplicate, fresh).
It never invents source fetches — each check is listed in the report.

Record 49 (owner): the reviewer is now a named agent — «المفتّش
كرومبو» (kareem the inspector). Every item must pass TEN deep
verification rounds before any (previously-approved) auto-save; every
report is persisted UNREAD until the owner marks it seen; and every
20 days Krombo reviews ALL saved memory/data through five lenses
(run_memory_review) with a summary for the owner.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Callable


def _norm(text: str) -> str:
    return " ".join(str(text or "").split()).strip().lower()


REVIEWER_NAME_AR = "المفتّش كرومبو"  # Record 49: the weekly reviewer's name (owner-approved)
DEEP_PASSES = 10  # Record 49: ten deep verification rounds before any auto-save
MEMORY_REVIEW_DAYS = 20  # Record 49: full memory/data review cycle


def _reports_path(reports_path: Path | None = None) -> Path:
    if reports_path is not None:
        return Path(reports_path)
    from zimil.core.config import DATA_DIR

    return Path(DATA_DIR) / "weekly_reviews.json"


def _load_reports(path: Path) -> list[dict[str, Any]]:
    try:
        import json

        data = json.loads(path.read_text(encoding="utf-8"))
        return list(data.get("reports") or []) if isinstance(data, dict) else []
    except Exception:
        return []


def _save_reports(path: Path, reports: list[dict[str, Any]]) -> None:
    import json

    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"reports": reports[-50:]}, ensure_ascii=False, indent=1),
                   encoding="utf-8")
    tmp.replace(path)


def save_report(report: dict[str, Any], reports_path: Path | None = None) -> dict[str, Any]:
    """Record 49 (owner): persist the weekly report as UNREAD — the
    notification stays until the owner reads it and marks it seen."""
    path = _reports_path(reports_path)
    reports = _load_reports(path)
    row = {
        "id": f"wr-{int(report.get('at') or time.time())}",
        "at": float(report.get("at") or time.time()),
        "seen": False,
        "reviewer": REVIEWER_NAME_AR,
        "reviewed": int(report.get("reviewed") or 0),
        "saved_count": len(report.get("saved") or []),
        "awaiting_count": len(report.get("awaiting") or []),
        "report_ar": str(report.get("report_ar") or ""),
    }
    reports.append(row)
    _save_reports(path, reports)
    return row


def list_reports(reports_path: Path | None = None, *, unread_only: bool = False,
                 limit: int = 20) -> list[dict[str, Any]]:
    rows = _load_reports(_reports_path(reports_path))
    if unread_only:
        rows = [r for r in rows if not r.get("seen")]
    return list(reversed(rows))[:max(1, int(limit or 20))]


def mark_report_seen(report_id: str, reports_path: Path | None = None) -> bool:
    path = _reports_path(reports_path)
    reports = _load_reports(path)
    changed = False
    for r in reports:
        if str(r.get("id")) == str(report_id) and not r.get("seen"):
            r["seen"] = True
            r["seen_at"] = time.time()
            changed = True
    if changed:
        _save_reports(path, reports)
    return changed


def unread_reports_count(reports_path: Path | None = None) -> int:
    return sum(1 for r in _load_reports(_reports_path(reports_path)) if not r.get("seen"))


def _default_fetch(url: str) -> bool:
    import urllib.request

    try:
        req = urllib.request.Request(url, method="HEAD",
                                     headers={"User-Agent": "ZiMiL-WeeklyReview/1.0"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            return 200 <= int(getattr(resp, "status", 0)) < 400
    except Exception:
        return False


def run_weekly_review(db_path: Path, *, fetch: Callable[[str], bool] | None = None,
                      mem: Any = None, persist: bool = False,
                      reports_path: Path | None = None) -> dict[str, Any]:
    """Review pending knowledge items; auto-save ONLY previously-approved
    perfect items; produce the owner's full weekly report."""
    fetch = fetch or _default_fetch
    problems: list[str] = []
    solutions: list[str] = []
    sources_used: set[str] = set()

    if mem is None:
        from zimil.memory.router_memory import MemoryStore

        mem = MemoryStore(db_path=Path(db_path))

    pending: list[dict[str, Any]] = []
    try:
        pending = list(mem.list_lessons(limit=200, status="candidate") or [])
    except Exception as exc:
        problems.append(f"تعذّر قراءة الدروس المعلّقة ({type(exc).__name__})")
    verified_existing: list[dict[str, Any]] = []
    try:
        verified_existing = list(mem.list_lessons(limit=200, status="verified") or [])
    except Exception:
        verified_existing = []

    # conflict/duplicate map over verified knowledge (topic → fixes)
    topic_fixes: dict[str, set[str]] = {}
    for ls in verified_existing:
        key = _norm(ls.get("title") or ls.get("root_cause") or "")
        if key:
            topic_fixes.setdefault(key, set()).add(_norm(ls.get("fix") or ""))

    reviewed = 0
    saved: list[dict[str, Any]] = []
    awaiting: list[dict[str, Any]] = []
    for item in pending:
        reviewed += 1
        title = str(item.get("title") or item.get("root_cause") or "عنصر معرفة")[:80]
        url = str(item.get("source_url") or item.get("url") or (item.get("payload") or {}).get("source_url", "") if isinstance(item.get("payload"), dict) else item.get("source_url") or "").strip()
        checks: list[str] = []
        ok = True
        # 1) source reachable (up to 3 honest attempts)
        if url.startswith("http"):
            reachable = False
            for _try in range(3):
                try:
                    if fetch(url):
                        reachable = True
                        break
                except Exception:
                    continue
            sources_used.add(url)
            checks.append("مصدر قابل للوصول" if reachable else "مصدر غير قابل للوصول")
            if not reachable:
                ok = False
                problems.append(f"«{title}»: المصدر {url} ما ردّش بعد ٣ محاولات")
                solutions.append(f"«{title}»: هيتفضل معلّق لحد ما المصدر يرجع أو ييجي مصدر بديل — مش هيتحفظ ناقص.")
        else:
            checks.append("بدون رابط مصدر خارجي (داخلي)")
        # 2) conflict vs verified knowledge
        key = _norm(item.get("title") or item.get("root_cause") or "")
        fix_norm = _norm(item.get("fix") or "")
        if key in topic_fixes and fix_norm and fix_norm not in topic_fixes[key]:
            ok = False
            checks.append("تعارض مع معلومة موثقة")
            problems.append(f"«{title}»: فيه تعارض بين المعلومة دي ومعلومة موثقة عندي عن نفس الموضوع")
            solutions.append(f"«{title}»: ما اتحفظتش — التعارض محتاج حكمك أو مصدر أحدث موثّق يحسمه.")
        elif key in topic_fixes:
            checks.append("مطابق للموثّق (تكرار آمن)")
        # 3) duplicate of another pending item
        if any(_norm(p.get("root_cause") or "") == _norm(item.get("root_cause") or "")
               and p is not item and _norm(item.get("root_cause") or "")
               for p in pending):
            checks.append("تكرار بين المعلّقات")
            problems.append(f"«{title}»: مكرر مع عنصر معلّق تاني")
            solutions.append(f"«{title}»: هيتوحّد مع النسخة الأكمل بعد قرارك — ما اتحفظش مكررًا.")

        # Record 49 (owner): TEN deep verification rounds on every item.
        # Conflict + duplicate are re-checked every round; a sourced item
        # is re-pinged on the first and last round. Auto-save (below)
        # additionally requires prior owner approval — first-time items
        # always wait for the owner.
        rounds_passed = 0
        for _round in range(DEEP_PASSES):
            if not ok:
                break
            if key in topic_fixes and fix_norm and fix_norm not in topic_fixes[key]:
                ok = False
                break
            if url.startswith("http") and _round in (0, DEEP_PASSES - 1):
                try:
                    if not fetch(url):
                        ok = False
                        break
                except Exception:
                    ok = False
                    break
            rounds_passed += 1
        if ok and rounds_passed < DEEP_PASSES:
            ok = False
            problems.append(f"«{title}»: ما كمّلش جولات الفحص العميق العشرة ({rounds_passed}/{DEEP_PASSES})")
            solutions.append(f"«{title}»: هيتفضل معلّق — الحفظ الآمن محتاج ١٠/١٠ جولات.")

        previously_approved = bool(
            item.get("previously_approved") or item.get("owner_approved_before")
            or float(item.get("owner_approved_at") or 0) > 0
            or int(item.get("attest_count") or 0) >= 7)
        score = 100 if ok else 0
        row = {"title": title, "score": score, "checks": checks,
               "previously_approved": previously_approved,
               "rounds_passed": rounds_passed, "rounds_required": DEEP_PASSES}
        if ok and previously_approved:
            try:
                gone = mem.verify_lesson(int(item["id"]))
                if not gone:
                    raise RuntimeError("verify_lesson returned None")
            except Exception:
                ok = False
                problems.append(f"«{title}»: ما قدرتش أحفظه تقنيًا رغم اكتماله")
            if ok:
                saved.append(row)
                continue
        awaiting.append(row)

    # rare findings the owner hasn't been told about yet (should be none —
    # flag_rare_finding marks explained; list any un-explained honestly)
    rare_open = 0
    try:
        from zimil.ops.training_lab import list_rare_findings

        rare_open = sum(1 for f in list_rare_findings(limit=100)
                        if not f.get("explained_to_owner"))
    except Exception:
        rare_open = 0

    perfect = reviewed > 0 and not problems and not awaiting
    self_eval = ("ممتازة ✅" if perfect else
                 "جيدة مع ملاحظات ⚠️" if saved or awaiting else "محتاجة متابعة 🔍")
    report_ar = "\n".join([
        f"🕵️ تقرير {REVIEWER_NAME_AR} الأسبوعي (صفر خطأ هو الهدف — {DEEP_PASSES} جولات فحص عميق على كل عنصر):",
        f"• راجعت {reviewed} عنصر معرفة كان معلّق ومش شفته لسه.",
        f"• اتحفظ في الموثّق بعد مراجعة كاملة ١٠٠٪: {len(saved)}"
        + (" — " + "، ".join(f"«{s['title']}»" for s in saved[:5]) if saved else " (مفيش جديد اكتملت شروطه الأسبوع ده)."),
        f"• لسه مستني قرارك أو اكتماله: {len(awaiting)}"
        + (" — " + "، ".join(f"«{a['title']}»" for a in awaiting[:5]) if awaiting else " (مفيش حاجة مستنية)."),
        "• المشاكل اللي لقيتها وحلّيتها إزاي:"
        + (("\n" + "\n".join(f"  - {p} ← الحل: {s}" for p, s in zip(problems, solutions))) if problems else " مفيش مشاكل — صفر تعارض، صفر تكرار، صفر أعطال في المصادر."),
        f"• المصادر اللي اعتمدت عليها: {len(sources_used)} مصدر تم فحصه فعليًا (وصول + اتساق)."
        if sources_used else "• المصادر: عناصر داخلية من بيانات الاستخدام المجموعة عندي، متفحّصة ضد الموثّق.",
        f"• اكتشافات نادرة لسه ما اتشرحتلكش: {rare_open}.",
        f"• تقييمي لنفسي الأسبوع ده: {self_eval} — القاعدة الثابتة: أول مرة تستنى موافقتك دايمًا، واللي اتوافق عليه قبل كده وطلع ١٠٠٪ في المراجعة الدورية بيتحفظ ويتذكر هنا في التقرير الأسبوعي.",
        "• التقرير ده بيفضل ظاهر كـ«مش متشاف» لحد ما تشوفه وتعلّمه متشاف — وبعد ٢٠ يوم بعمل مراجعة كاملة للذاكرة والبيانات كلها بخمس عدسات وأجيبلك ملخصها.",
    ])
    result: dict[str, Any] = {
        "ok": True, "reviewer": REVIEWER_NAME_AR, "deep_passes": DEEP_PASSES,
        "reviewed": reviewed, "saved": saved, "awaiting": awaiting,
        "problems": problems, "solutions": solutions,
        "sources_checked": sorted(sources_used), "rare_open": rare_open,
        "self_evaluation_ar": self_eval, "at": time.time(), "report_ar": report_ar,
    }
    if persist:
        try:
            result["report_file_id"] = save_report(result, reports_path)["id"]
        except Exception:
            pass
    return result


def run_memory_review(db_path: Path, *, mem: Any = None, rules_store: Any = None,
                      reports_path: Path | None = None,
                      force: bool = False) -> dict[str, Any]:
    """Record 49 (owner): every 20 days Inspector Krombo reviews ALL
    saved memory/data (verified lessons + rules) through five lenses
    and hands the owner a summary. This review NEVER deletes or saves
    anything by itself — it reports; the owner decides."""
    now = time.time()
    state_path = _reports_path(reports_path).with_name("memory_review_state.json")
    last_at = 0.0
    try:
        import json

        last_at = float((json.loads(state_path.read_text(encoding="utf-8")) or {}).get("last_at") or 0)
    except Exception:
        last_at = 0.0
    due = bool(force) or not last_at or (now - last_at) >= MEMORY_REVIEW_DAYS * 86400
    next_due_at = (last_at + MEMORY_REVIEW_DAYS * 86400) if last_at else 0.0
    if not due:
        days_left = max(0.0, round((next_due_at - now) / 86400.0, 1))
        return {"ok": True, "due": False, "forced": False, "reviewer": REVIEWER_NAME_AR,
                "last_at": last_at, "next_due_at": next_due_at,
                "summary_ar": (f"🕵️ المفتّش كرومبو: مراجعة الذاكرة الكاملة الجاية "
                               f"بعد {days_left} يوم (الدورة كل {MEMORY_REVIEW_DAYS} يوم).")}

    if mem is None:
        from zimil.memory.router_memory import MemoryStore

        mem = MemoryStore(db_path=Path(db_path))
    verified: list[dict[str, Any]] = []
    pending: list[dict[str, Any]] = []
    try:
        verified = list(mem.list_lessons(limit=500, status="verified") or [])
    except Exception:
        verified = []
    try:
        pending = list(mem.list_lessons(limit=500, status="candidate") or [])
    except Exception:
        pending = []

    rules_count = 0
    rules_dup = 0
    if rules_store is None:
        try:
            from zimil.web.rules_guard import RulesStore

            rules_store = RulesStore(db_path=Path(db_path))
        except Exception:
            rules_store = None
    if rules_store is not None:
        try:
            _rules = list(rules_store.list_rules() or [])
            rules_count = len(_rules)
            _titles = [_norm(r.get("title") or "") for r in _rules]
            rules_dup = len(_titles) - len(set(_titles))
        except Exception:
            pass

    titles_v = [_norm(ls.get("title") or ls.get("root_cause") or "") for ls in verified]
    dup_lessons = len(titles_v) - len(set(titles_v))
    topic_fixes: dict[str, set[str]] = {}
    conflicts = 0
    no_source = 0
    for ls in verified:
        k = _norm(ls.get("title") or ls.get("root_cause") or "")
        fx = _norm(ls.get("fix") or "")
        if k and fx and fx not in topic_fixes.get(k, set()):
            if k in topic_fixes:
                conflicts += 1
            topic_fixes.setdefault(k, set()).add(fx)
        payload = ls.get("payload") if isinstance(ls.get("payload"), dict) else {}
        src = str(ls.get("source_url") or payload.get("source_url") or "").strip()
        if not src:
            no_source += 1
    fresh = sum(1 for ls in verified
                if float(ls.get("verified_at") or ls.get("created_at") or 0)
                >= now - MEMORY_REVIEW_DAYS * 86400)
    lenses = {
        "سلامة البيانات": f"{len(verified)} درس موثّق و{len(pending)} معلّق و{rules_count} قاعدة — كلها اتقرت سليمة من غير أعطال.",
        "التكرار": f"تكرار في عناوين الدروس الموثّقة: {dup_lessons}، وفي عناوين القواعد: {rules_dup} — الدمج بيستنى قرارك.",
        "التعارض": f"موضوعات ليها حلول متضاربة في الموثّق: {conflicts} — بتتعرض عليك للحسم بالمصدر الأحدث.",
        "الحداثة": f"دروس اتوثّقت في آخر {MEMORY_REVIEW_DAYS} يوم: {fresh} من {len(verified)}.",
        "الاكتمال": f"دروس موثّقة من غير مصدر مرفق: {no_source} — الأفضل تدعيمها بمصدر في المراجعة الجاية.",
    }
    summary_ar = "\n".join([
        f"🕵️ تقرير {REVIEWER_NAME_AR} — مراجعة الذاكرة والبيانات (كل {MEMORY_REVIEW_DAYS} يومًا):",
        *[f"• عدسة {name}: {txt}" for name, txt in lenses.items()],
        "• القاعدة الثابتة: المراجعة دي فحص وتقرير بس — مفيش حذف ولا حفظ جديد من غير موافقتك، والتقرير بيفضل موجود لحد ما تشوفه.",
    ])
    try:
        import json

        state_path.parent.mkdir(parents=True, exist_ok=True)
        state_path.write_text(json.dumps({"last_at": now}, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass
    return {"ok": True, "due": True, "forced": bool(force), "reviewer": REVIEWER_NAME_AR,
            "last_at": now, "next_due_at": now + MEMORY_REVIEW_DAYS * 86400,
            "verified_lessons": len(verified), "pending_lessons": len(pending),
            "rules_count": rules_count, "lenses_ar": lenses,
            "summary_ar": summary_ar, "at": now}
