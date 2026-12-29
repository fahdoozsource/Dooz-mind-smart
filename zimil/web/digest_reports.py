"""ZiMiL periodic project digest reports (Record 32e, the owner's request).

Every N days at a set hour (default: every 3 days at 02:00) ZiMiL writes a
full report of everything that happened on the project since the last one:
new lessons saved to memory, rules added, owner corrections, user reports,
tool proposals/installs, proactive notifications — every detail. The owner
reviews it: pressing «إخفاء» means all good; anything wrong can simply be
discussed with ZiMiL in the owner-private room and fixed together.

The schedule is owner-editable (interval days + hour/minute, or an explicit
next-run timestamp). Kill switch: ZIMIL_DIGEST=0.
"""

from __future__ import annotations

import json
import re
import sqlite3
import threading
import time
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable

_LOCK = threading.RLock()


def compute_next_due(after_ts: float, interval_days: int, hour: int, minute: int) -> float:
    """Next run: (date of after_ts + interval_days) at hour:minute local time,
    always strictly after after_ts (snaps to the exact hour, no drift)."""
    interval_days = max(1, int(interval_days or 1))
    hour = min(23, max(0, int(hour or 0)))
    minute = min(59, max(0, int(minute or 0)))
    anchor = datetime.fromtimestamp(float(after_ts or time.time()))
    target = datetime.combine(anchor.date() + timedelta(days=interval_days), datetime.min.time()).replace(hour=hour, minute=minute)
    while target.timestamp() <= float(after_ts or 0):
        target += timedelta(days=1)
    return target.timestamp()


class DigestStore:
    """project_digests + digest_schedule tables in the shared memory DB."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        with _LOCK, closing(sqlite3.connect(str(self.db_path))) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS project_digests (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL DEFAULT '',
                    body TEXT NOT NULL DEFAULT '',
                    period_start REAL NOT NULL DEFAULT 0,
                    period_end REAL NOT NULL DEFAULT 0,
                    stats_json TEXT NOT NULL DEFAULT '{}',
                    status TEXT NOT NULL DEFAULT 'pending',
                    created_at REAL NOT NULL DEFAULT 0
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS daily_state (
                    k TEXT PRIMARY KEY,
                    v TEXT NOT NULL DEFAULT ''
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS digest_schedule (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    interval_days INTEGER NOT NULL DEFAULT 3,
                    hour INTEGER NOT NULL DEFAULT 2,
                    minute INTEGER NOT NULL DEFAULT 0,
                    next_due REAL NOT NULL DEFAULT 0,
                    updated_at REAL NOT NULL DEFAULT 0
                )
                """
            )
            conn.commit()

    def get_daily_state(self, key: str) -> str:
        with _LOCK, closing(self._conn()) as conn:
            conn.execute("CREATE TABLE IF NOT EXISTS daily_state (k TEXT PRIMARY KEY, v TEXT NOT NULL DEFAULT '')")
            row = conn.execute("SELECT v FROM daily_state WHERE k = ?", (str(key),)).fetchone()
            return str(row[0]) if row else ""

    def set_daily_state(self, key: str, value: str) -> None:
        with _LOCK, closing(self._conn()) as conn:
            conn.execute("CREATE TABLE IF NOT EXISTS daily_state (k TEXT PRIMARY KEY, v TEXT NOT NULL DEFAULT '')")
            conn.execute(
                "INSERT INTO daily_state (k, v) VALUES (?, ?) ON CONFLICT(k) DO UPDATE SET v = excluded.v",
                (str(key), str(value)),
            )
            conn.commit()

    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    # -- schedule ---------------------------------------------------------
    def get_schedule(self) -> dict[str, Any]:
        with _LOCK, closing(self._conn()) as conn:
            row = conn.execute("SELECT * FROM digest_schedule WHERE id = 1").fetchone()
            if row is None:
                now = time.time()
                nxt = compute_next_due(now, 3, 2, 0)
                conn.execute(
                    "INSERT INTO digest_schedule (id, interval_days, hour, minute, next_due, updated_at) VALUES (1, 3, 2, 0, ?, ?)",
                    (nxt, now),
                )
                conn.commit()
                row = conn.execute("SELECT * FROM digest_schedule WHERE id = 1").fetchone()
            return dict(row)

    def set_schedule(
        self,
        *,
        interval_days: int | None = None,
        hour: int | None = None,
        minute: int | None = None,
        next_due: float | None = None,
    ) -> dict[str, Any]:
        cur = self.get_schedule()
        iv = cur["interval_days"] if interval_days is None else int(interval_days)
        hr = cur["hour"] if hour is None else int(hour)
        mn = cur["minute"] if minute is None else int(minute)
        if not (1 <= iv <= 30):
            raise ValueError("الفاصل بالأيام يجب أن يكون بين 1 و30")
        if not (0 <= hr <= 23):
            raise ValueError("الساعة يجب أن تكون بين 0 و23")
        if not (0 <= mn <= 59):
            raise ValueError("الدقائق يجب أن تكون بين 0 و59")
        now = time.time()
        if next_due is not None:
            nxt = float(next_due)
            if nxt <= 0:
                raise ValueError("وقت التقرير القادم غير صحيح")
        else:
            nxt = compute_next_due(now, iv, hr, mn)
        with _LOCK, closing(self._conn()) as conn:
            conn.execute(
                "UPDATE digest_schedule SET interval_days=?, hour=?, minute=?, next_due=?, updated_at=? WHERE id=1",
                (iv, hr, mn, nxt, now),
            )
            conn.commit()
        return self.get_schedule()

    # -- reports ----------------------------------------------------------
    def save_report(self, *, title: str, body: str, period_start: float, period_end: float, stats: dict[str, Any]) -> dict[str, Any]:
        now = time.time()
        with _LOCK, closing(self._conn()) as conn:
            cur = conn.execute(
                "INSERT INTO project_digests (title, body, period_start, period_end, stats_json, status, created_at) VALUES (?, ?, ?, ?, ?, 'pending', ?)",
                (str(title or ""), str(body or ""), float(period_start), float(period_end), json.dumps(stats or {}, ensure_ascii=False), now),
            )
            conn.commit()
            rid = cur.lastrowid
        got = self.get_report(rid)
        assert got is not None
        return got

    def get_report(self, report_id: int) -> dict[str, Any] | None:
        with _LOCK, closing(self._conn()) as conn:
            row = conn.execute("SELECT * FROM project_digests WHERE id=?", (int(report_id),)).fetchone()
        return self._row(row) if row else None

    @staticmethod
    def _row(row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        try:
            d["stats"] = json.loads(d.pop("stats_json") or "{}")
        except Exception:
            d["stats"] = {}
        return d

    def list_reports(self, *, limit: int = 20, status: str | None = None) -> list[dict[str, Any]]:
        q = "SELECT * FROM project_digests"
        args: list[Any] = []
        if status:
            q += " WHERE status=?"
            args.append(str(status))
        q += " ORDER BY id DESC LIMIT ?"
        args.append(max(1, min(100, int(limit or 20))))
        with _LOCK, closing(self._conn()) as conn:
            rows = conn.execute(q, args).fetchall()
        return [self._row(r) for r in rows]

    def hide_report(self, report_id: int) -> dict[str, Any] | None:
        with _LOCK, closing(self._conn()) as conn:
            conn.execute("UPDATE project_digests SET status='hidden' WHERE id=?", (int(report_id),))
            conn.commit()
        return self.get_report(report_id)

    def pending_count(self) -> int:
        with _LOCK, closing(self._conn()) as conn:
            row = conn.execute("SELECT COUNT(*) AS c FROM project_digests WHERE status='pending'").fetchone()
        return int(row["c"]) if row else 0

    def last_period_end(self) -> float:
        with _LOCK, closing(self._conn()) as conn:
            row = conn.execute("SELECT MAX(period_end) AS m FROM project_digests").fetchone()
        return float(row["m"] or 0) if row else 0.0


def _in_range(ts: Any, since: float, until: float) -> bool:
    try:
        t = float(ts or 0)
    except Exception:
        return False
    return since <= t <= until


def _titles(rows: list[dict[str, Any]], key: str, cap: int = 25) -> list[str]:
    out: list[str] = []
    for r in rows[:cap]:
        v = str(r.get(key) or r.get("title") or r.get("title_ar") or r.get("name") or "").strip()
        if v:
            out.append(v[:110])
    return out


def collect_digest_facts(
    *,
    memory: Any,
    rules: Any,
    reports: Any,
    notify: Any,
    proposals: Any,
    since: float,
    until: float,
) -> dict[str, Any]:
    """Everything that happened on the project inside [since, until].
    Each source is guarded — a broken source never sinks the whole report."""
    facts: dict[str, Any] = {"since": float(since), "until": float(until)}
    # lessons (new knowledge saved) + owner corrections subset
    try:
        lessons = [r for r in (memory.list_lessons(limit=300) or []) if _in_range(r.get("created_at"), since, until)]
        facts["lessons_new"] = {"count": len(lessons), "items": _titles(lessons, "title")}
        corr = [r for r in lessons if "owner-correction" in str(r.get("tags") or "")]
        facts["owner_corrections"] = {"count": len(corr), "items": _titles(corr, "title")}
    except Exception as exc:  # pragma: no cover - defensive
        facts["lessons_new"] = {"count": 0, "items": [], "error": str(exc)[:120]}
    # rules added/changed
    try:
        rr = [r for r in (rules.list_rules() or []) if _in_range(r.get("created_at"), since, until)]
        facts["rules_new"] = {"count": len(rr), "items": _titles(rr, "title")}
    except Exception:
        facts["rules_new"] = {"count": 0, "items": []}
    # user reports (mistakes/problems flagged)
    try:
        rp = [r for r in (reports.list_reports(limit=300) or []) if _in_range(r.get("created_at"), since, until)]
        facts["user_reports"] = {"count": len(rp), "items": [str(r.get("note") or r.get("reply_excerpt") or "")[:90] for r in rp[:25]]}
    except Exception:
        facts["user_reports"] = {"count": 0, "items": []}
    # proactive notifications ZiMiL sent the owner
    try:
        nt = [r for r in (notify.list_items(limit=300) or []) if _in_range(r.get("created_at"), since, until)]
        facts["owner_notifications"] = {"count": len(nt), "items": _titles(nt, "title")}
    except Exception:
        facts["owner_notifications"] = {"count": 0, "items": []}
    # tool proposals lifecycle (proposed/installed/rejected...)
    try:
        props = [r for r in (proposals.list_proposals(limit=300) or []) if _in_range(r.get("created_at"), since, until) or _in_range(r.get("updated_at"), since, until)]
        installed = [r for r in props if str(r.get("status") or "") == "installed"]
        facts["tools_activity"] = {
            "count": len(props),
            "installed": len(installed),
            "items": [f"{str(r.get('title_ar') or r.get('name') or '')[:80]} — {r.get('status') or ''}" for r in props[:25]],
        }
    except Exception:
        facts["tools_activity"] = {"count": 0, "installed": 0, "items": []}
    # totals snapshot
    try:
        facts["memory_totals"] = memory.stats() or {}
    except Exception:
        facts["memory_totals"] = {}
    # Record 33: archivist (الأرشيفنجي) knowledge coverage snapshot
    try:
        from zimil.knowledge.book_brain import field_coverage as _bb_coverage

        _cov = _bb_coverage(memory)
        facts["archivist"] = {
            "total_verified": _cov.get("total_verified", 0),
            "fields_total": _cov.get("fields_total", 0),
            "covered_counts": _cov.get("covered_counts") or {},
            "missing_fields": (_cov.get("missing_fields") or [])[:10],
        }
    except Exception:
        facts["archivist"] = {"total_verified": 0, "fields_total": 0, "covered_counts": {}, "missing_fields": []}
    # Record 33: items still waiting the owner's audience decision
    # (للمالك فقط أم للجميع؟) — resurfaced in EVERY report until decided.
    try:
        _cand = memory.list_lessons(limit=300, status="candidate") or []
        _aud = [r for r in _cand if "needs-audience" in str(r.get("tags") or "")]
        facts["audience_decisions_pending"] = {"count": len(_aud), "items": _titles(_aud, "title")}
    except Exception:
        facts["audience_decisions_pending"] = {"count": 0, "items": []}
    # Record 33: hunter drafts still awaiting the owner's approval
    try:
        _hd = memory.list_lessons(limit=300, status="candidate") or []
        _hunter = [r for r in _hd if "hunter" in str(r.get("tags") or "")]
        facts["hunter_drafts_pending"] = {"count": len(_hunter), "items": _titles(_hunter, "title")}
    except Exception:
        facts["hunter_drafts_pending"] = {"count": 0, "items": []}
    # Record 34: voiceprints whose 120-min learning completed but are not
    # yet activated (owner sees them in every periodic report until active).
    try:
        import sqlite3 as _sq

        from zimil.voice.voice_guard import VoiceProfileStore as _VPS

        _vdb = getattr(memory, "db_path", None)
        _pending_vp: list[str] = []
        _quality_vp: list[str] = []
        if _vdb is not None:
            _vstore = _VPS(Path(_vdb))
            _conn = _sq.connect(str(_vdb), timeout=5)
            try:
                _uids = [str(r[0]) for r in _conn.execute(
                    "SELECT DISTINCT owner_id FROM voice_profiles").fetchall()]
            finally:
                _conn.close()
            for _uid in _uids:
                _st = _vstore.learning_status(_uid)
                _set = _vstore.get_settings(_uid)
                _cov = _st.get("covered_moods") or []
                _quality_vp.append(
                    f"جودة بصمة {_uid}: {_st.get('minutes') or 0} دقيقة تعلّم ({_st.get('percent') or 0}%)"
                    f" • درجات الصوت {len(_cov)}/5 • {'جاهزة للتفعيل ✓' if _st.get('ready') else 'لسه بتتعلم'}"
                )
                if _st.get("ready") and not _set.get("lock_enabled"):
                    _pending_vp.append(f"بصمة صوت أكاونت {_uid}: خلصت 120 دقيقة ومنتظرة التفعيل")
        facts["voiceprint_pending_activation"] = {"count": len(_pending_vp), "items": _pending_vp}
        facts["voiceprint_quality"] = {"count": len(_quality_vp), "items": _quality_vp}
    except Exception:
        facts["voiceprint_pending_activation"] = {"count": 0, "items": []}
        facts["voiceprint_quality"] = {"count": 0, "items": []}
    return facts


def digest_fallback_body(facts: dict[str, Any]) -> str:
    """Plain templated report — used when the model is unreachable so a
    report is NEVER lost (zero-error rule)."""
    def sec(label: str, key: str) -> str:
        block = facts.get(key) or {}
        items = block.get("items") or []
        head = f"{label}: {block.get('count', 0)}"
        if items:
            head += "\n" + "\n".join(f"• {x}" for x in items)
        return head

    parts = [
        "🗞️ تقرير المشروع الدوري",
        "",
        sec("📚 دروس جديدة اتحفظت في الذاكرة", "lessons_new"),
        "",
        sec("✏️ تصحيحات من المالك", "owner_corrections"),
        "",
        sec("📜 قواعد جديدة", "rules_new"),
        "",
        sec("🔔 إشعارات وصلت للمالك", "owner_notifications"),
        "",
        sec("🛠️ نشاط الأدوات", "tools_activity"),
        "",
        sec("⚠️ بلاغات/مشاكل من المستخدمين", "user_reports"),
        "",
        sec("🎙️ بصمات صوت جاهزة ومنتظرة التفعيل", "voiceprint_pending_activation"),
        "",
        sec("🎚️ جودة بصمات الصوت (تعلّم/تغطية الدرجات)", "voiceprint_quality"),
    ]
    return "\n".join(parts)


def digest_voice_text(title: str, body: str) -> str:
    """Record 32h: a short spoken version of the digest for the owner's
    Telegram voice note — plain sentences, no markup, hard-capped length."""
    clean = re.sub(r"\s+", " ", str(body or "")).strip()
    clean = re.sub(r"[#*`_>\[\](){}]", "", clean)
    spoken = f"تقرير زميل الدوري جاهز. {clean}"[:700]
    return spoken


def digest_lesson_payload(row: dict[str, Any]) -> dict[str, str]:
    """Record 32f: when the owner hides a reviewed digest, ZiMiL archives it
    as a dated lesson (date + time + short name) in its memory."""
    stats = row.get("stats") if isinstance(row.get("stats"), dict) else {}

    def _count(key: str) -> int:
        v = stats.get(key)
        return int(v.get("count") or 0) if isinstance(v, dict) else 0

    stamp = datetime.fromtimestamp(float(row.get("created_at") or time.time())).strftime("%Y-%m-%d %H:%M")
    _ln0 = stats.get("lessons_new") if isinstance(stats.get("lessons_new"), dict) else {}
    _items0 = [str(x) for x in (_ln0.get("items") or [])] if isinstance(_ln0, dict) else []
    # Short name = the period's top lesson (also keeps dated titles distinct
    # enough for the memory near-duplicate guard across periods).
    short = (_items0[0][:28] if _items0 else f"دروس {_count('lessons_new')} · قواعد {_count('rules_new')}")
    title = f"تقرير المشروع {stamp} — {short}"[:160]
    counts_line = (
        f"دروس جديدة: {_count('lessons_new')} (منها تصحيحات مالك: {_count('owner_corrections')})، "
        f"قواعد جديدة: {_count('rules_new')}، بلاغات مستخدمين: {_count('user_reports')}، "
        f"إشعارات مالك: {_count('owner_notifications')}، نشاط أدوات: {_count('tools_activity')}."
    )
    body_excerpt = " ".join(str(row.get("body") or "").split())[:300]
    _ln = stats.get("lessons_new") if isinstance(stats.get("lessons_new"), dict) else {}
    _items = [str(x)[:60] for x in (_ln.get("items") or [])][:4] if isinstance(_ln, dict) else []
    _period = ""
    try:
        _ps = datetime.fromtimestamp(float(row.get("period_start") or 0)).strftime("%Y-%m-%d")
        _pe = datetime.fromtimestamp(float(row.get("created_at") or time.time())).strftime("%Y-%m-%d")
        _period = f"فترة التقرير: {_ps} ← {_pe}. "
    except Exception:
        _period = ""
    _top = ("أهم دروس الفترة: " + "، ".join(_items) + ". ") if _items else ""
    fix = (_period + counts_line + " " + _top + body_excerpt)[:800]
    return {
        "kind": "report",
        "title": title,
        "root_cause": (
            "تقرير مشروع دوري مجمّع تلقائياً من وقائع الفترة (ذاكرة/قواعد/بلاغات/أدوات)، "
            "راجعه المالك وأخفاه — يُحفظ كدرس مؤرشف بالتاريخ والساعة (Record 32f)."
        ),
        "fix": fix,
        "plain_summary": f"تقرير مشروع دوري بتاريخ {stamp} — {counts_line}"[:420],
        "tags": "project-digest,period-report",
    }


class ProjectDigestScheduler:
    """Background thread: generate-due-check every minute (owner request)."""

    def __init__(
        self,
        *,
        store: DigestStore,
        memory: Any,
        rules: Any,
        reports: Any,
        notify: Any,
        proposals: Any,
        generate_fn: Callable[[list, str, Any], dict[str, Any]],
        ctx_factory: Callable[[], Any],
        telegram_fn: Callable[[str], Any] | None = None,
        voice_fn: Callable[[str], Any] | None = None,
        daily_fn: Callable[[], Any] | None = None,
        tick_seconds: int = 60,
    ) -> None:
        self.store = store
        self.memory = memory
        self.rules = rules
        self.reports = reports
        self.notify = notify
        self.proposals = proposals
        self.generate_fn = generate_fn
        self.ctx_factory = ctx_factory
        self.telegram_fn = telegram_fn
        self.voice_fn = voice_fn
        self.daily_fn = daily_fn
        self.tick_seconds = max(15, int(tick_seconds or 60))
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()

    def due(self, now: float | None = None) -> bool:
        try:
            nxt = float(self.store.get_schedule().get("next_due") or 0)
        except Exception:
            return False
        return bool(nxt) and (time.time() if now is None else float(now)) >= nxt

    def generate_now(self, reason: str = "manual") -> dict[str, Any] | None:
        now = time.time()
        sched = self.store.get_schedule()
        last_end = self.store.last_period_end()
        since = last_end or (now - int(sched.get("interval_days") or 3) * 86400)
        facts = collect_digest_facts(
            memory=self.memory,
            rules=self.rules,
            reports=self.reports,
            notify=self.notify,
            proposals=self.proposals,
            since=since,
            until=now,
        )
        stamp = datetime.fromtimestamp(now).strftime("%Y-%m-%d %H:%M")
        title = f"تقرير المشروع الدوري — {stamp}"
        body = ""
        try:
            prompt = (
                "اكتب تقريراً دورياً كاملاً وواضحاً للمالك عن كل اللي حصل في مشروع ZiMiL "
                f"في الفترة من {datetime.fromtimestamp(since).strftime('%Y-%m-%d %H:%M')} إلى {stamp}، "
                "بناءً على البيانات الحقيقية دي فقط (ممنوع اختلاق أي واقعة غير موجودة فيها):\n\n"
                + json.dumps(facts, ensure_ascii=False, indent=1)[:9000]
                + "\n\nقسّم التقرير لأقسام واضحة بالعربي: (1) أهم ما اتحفظ جديداً في الذاكرة "
                "(2) أدوات واستخدام (3) معلومات ومشاكل وحلول (4) أرقام سريعة "
                "(5) أي حاجة غلط أو محتاجة انتباه وإصلاح من المالك — ولو مفيش نشاط في فترة ما قل كده بوضوح. "
                "(6) قرارات مطلوبة من المالك لم يُحسم بعد: معلومات أو قواعد جديدة منتظرة قراره (للمالك فقط أم للجميع؟) — اذكرها بالاسم وما زال منتظراً، "
                "وكذلك حالة الأرشيفنجي (كم معلومة موثقة، كم مجالاً مغطى، وكم مجالاً لسه بيتعمر) ومسودات الصيّاد المنتظرة اعتماده."
            )
            ctx = self.ctx_factory()
            res = self.generate_fn([{"role": "user", "content": prompt}], prompt, ctx) or {}
            body = str(res.get("reply") or "").strip()
        except Exception:
            body = ""
        if not body:
            body = digest_fallback_body(facts)
        row = self.store.save_report(title=title, body=body, period_start=since, period_end=now, stats=facts)
        # advance the schedule (snaps back to the chosen hour — no drift)
        try:
            self.store.set_schedule(
                interval_days=int(sched.get("interval_days") or 3),
                hour=int(sched.get("hour") or 2),
                minute=int(sched.get("minute") or 0),
            )
        except Exception:
            pass
        # Record 32f: bell + Telegram ping so the owner never misses a report.
        try:
            if self.notify is not None:
                self.notify.create(
                    title="🗞️ تقرير المشروع الدوري جاهز",
                    body="راجع التقرير من مركز التحكم ← تبويب «تقرير المشروع». «إخفاء» بعد المراجعة، أو «ناقش مع زميل» لأي مشكلة أو خطأ.",
                    kind="digest",
                    chat_id="owner-digest",
                )
        except Exception:
            pass
        try:
            if self.telegram_fn is not None:
                self.telegram_fn(
                    f"🗞️ تقرير المشروع الدوري جاهز — {title}. "
                    "افتح زميل: مركز التحكم ← تقرير المشروع. "
                    "راجعته؟ اخفِه من هناك، أو ناقش أي مشكلة مع زميل من نفس التقرير."
                )
        except Exception:
            pass
        # Record 32h: a spoken voice note of the digest on the same owner chat.
        try:
            if self.voice_fn is not None:
                self.voice_fn(digest_voice_text(title, body))
        except Exception:
            pass
        return row

    def _maybe_daily(self) -> None:
        """Record 33: once per calendar day run the owner's daily jobs
        (archivist research cycle + private-repo reminder seed)."""
        if self.daily_fn is None:
            return
        try:
            from datetime import date as _date

            today = _date.today().isoformat()
            if self.store.get_daily_state("last_daily_date") != today:
                try:
                    self.daily_fn()
                except Exception:
                    pass
                self.store.set_daily_state("last_daily_date", today)
        except Exception:
            pass

    def _loop(self) -> None:
        while not self._stop.wait(self.tick_seconds):
            try:
                self._maybe_daily()
                if self.due():
                    self.generate_now("schedule")
            except Exception:
                pass

    def start(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._loop, name="zimil-digest", daemon=True)
        self._thread.start()
