"""ZiMiL's own thinking time (Record 32c, the owner's request).

ZiMiL thinks ON HIS OWN — with no specific request from the owner — while
the server is running on the owner's device. Periodically he reviews what's
new (fresh lessons, standing rules, open user reports, recent alerts) and,
only if something is genuinely worth saying, he pings the owner through the
owner_notify tool (the 🔔 bell). If there's nothing new, he stays quiet.

Honest bounds: thinking happens while the ZiMiL server process is alive
(e.g. Termux open on the phone) — it is not a cloud daemon. It is rate
limited (min gap between thoughts + material-change signature) so it never
spams the owner or burns API quota pointlessly. Kill switch: ZIMIL_THINK_LOOP=0.
"""

from __future__ import annotations

import contextlib
import hashlib
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Callable

_LOCK = threading.RLock()


def _connect(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path), timeout=10.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


class _Meta:
    """Tiny key/value state for the think loop (last thought ts + signature)."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        with _LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                conn.execute(
                    "CREATE TABLE IF NOT EXISTS proactive_meta (k TEXT PRIMARY KEY, v TEXT NOT NULL DEFAULT '')"
                )
                conn.commit()

    def get(self, key: str, default: str = "") -> str:
        with _LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                row = conn.execute("SELECT v FROM proactive_meta WHERE k = ?", (key,)).fetchone()
        return str(row["v"]) if row else default

    def set(self, key: str, value: str) -> None:
        with _LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                conn.execute(
                    "INSERT INTO proactive_meta (k, v) VALUES (?, ?) ON CONFLICT(k) DO UPDATE SET v = excluded.v",
                    (key, str(value)),
                )
                conn.commit()


class ProactiveThinker:
    """Periodic autonomous thinking sessions for ZiMiL (owner-gated pings)."""

    def __init__(
        self,
        *,
        db_path: Path,
        memory: Any,
        notify: Any,
        rules: Any,
        reports: Any,
        generate_fn: Callable[[list, str, Any], dict[str, Any]],
        ctx_factory: Callable[[], Any],
        check_seconds: int = 600,
        min_gap_hours: float = 1.5,
        first_delay_seconds: int = 90,
    ) -> None:
        self.memory = memory
        self.notify = notify
        self.rules = rules
        self.reports = reports
        self.generate_fn = generate_fn
        self.ctx_factory = ctx_factory
        self.check_seconds = max(60, int(check_seconds or 600))
        self.min_gap_hours = float(min_gap_hours) if min_gap_hours is not None else 1.5
        self.first_delay_seconds = max(5, int(first_delay_seconds or 90))
        self.meta = _Meta(Path(db_path))
        self._thread: threading.Thread | None = None

    # -- material ---------------------------------------------------------
    def _material_signature(self) -> str:
        parts: list[str] = []
        try:
            parts.append(f"reports:{len(self.reports.list_reports(limit=50))}")
        except Exception:
            pass
        try:
            titles = [str(r.get("title") or "") for r in self.rules.list_rules()]
            parts.append("rules:" + ",".join(sorted(titles)[:40]))
        except Exception:
            pass
        try:
            lessons = self.memory.list_lessons(limit=8) or []
            parts.append("lessons:" + ",".join(str(x.get("id")) for x in lessons))
        except Exception:
            pass
        return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()[:24]

    def should_think(self, now: float | None = None) -> bool:
        try:
            if int(self.notify.pending_count() or 0) > 0:
                return False
        except Exception:
            return False
        moment = time.time() if now is None else float(now)
        try:
            last_ts = float(self.meta.get("last_think_ts", "0") or 0)
        except Exception:
            last_ts = 0.0
        if last_ts and (moment - last_ts) < self.min_gap_hours * 3600:
            return False
        last_sig = self.meta.get("last_sig", "")
        if last_sig and self._material_signature() == last_sig:
            return False
        return True

    def _think_prompt(self) -> str:
        lines: list[str] = []
        try:
            recent = self.memory.list_lessons(limit=6) or []
            lt = "؛ ".join(str(x.get("title") or "") for x in recent if x.get("title"))
            if lt:
                lines.append(f"أحدث الدروس المحفوظة: {lt}")
        except Exception:
            pass
        try:
            rt = [str(r.get("title") or "") for r in self.rules.list_rules()][:10]
            if rt:
                lines.append("قواعدك الثابتة الحالية: " + "؛ ".join(rt))
        except Exception:
            pass
        try:
            reps = self.reports.list_reports(limit=5) or []
            if reps:
                lines.append(
                    f"عندك {len(reps)} شكوى مستخدم مفتوحة، أحدثها: {str((reps[0] or {}).get('note') or '—')[:160]}"
                )
        except Exception:
            pass
        try:
            notes = self.notify.list_items(limit=4) or []
            nt = "؛ ".join(str(x.get("title") or "") for x in notes if x.get("title"))
            if nt:
                lines.append(f"آخر تنبيهات بعتها للمالك (متكررش نفس الكلام): {nt}")
        except Exception:
            pass
        context = ("\n".join(lines) + "\n") if lines else ""
        return (
            "🧠 دي جلستك الخاصة للتفكير يا زميل — من غير ما المالك يطلب منك حاجة محددة. "
            "فكّر زي البشر: راجِع اللي عندك، ودور على حاجة تستاهل تقولها للمالك (فكرة تحسين، "
            "سؤال، ملاحظة من الشكاوى أو الدروس، حاجة ناقصة في قواعدك).\n"
            f"{context}"
            "لو وصلت لحاجة حقيقية تستاهل، ابعت تنبيه واحد بس بأداة owner_notify "
            "(عنوان قصير بالمصري + محتوى يشرح إنت فكرت في إيه وعايز إيه بالظبط) — "
            "واكتب في ردك هنا برضه ملخص تفكيرك. ولو مفيش حاجة تستاهل دلوقتي، رد بكلمة واحدة: «مفيش جديد». "
            "ممنوع تنفّذ أي تغيير من نفسك — التفكير والتنبيه بس، والتنفيذ بعد موافقة المالك."
        )

    # -- run --------------------------------------------------------------
    def run_once(self) -> dict[str, Any]:
        if not self.should_think():
            return {"thought": False}
        ctx = self.ctx_factory()
        prompt = self._think_prompt()
        res = self.generate_fn([], prompt, ctx) or {}
        self.meta.set("last_think_ts", str(time.time()))
        self.meta.set("last_sig", self._material_signature())
        return {"thought": True, "reply": str(res.get("reply") or "")[:600]}

    def start(self) -> threading.Thread:
        if self._thread and self._thread.is_alive():
            return self._thread

        def _loop() -> None:
            time.sleep(self.first_delay_seconds)
            while True:
                try:
                    self.run_once()
                except Exception:
                    pass
                time.sleep(self.check_seconds)

        self._thread = threading.Thread(target=_loop, name="zimil-thinker", daemon=True)
        self._thread.start()
        return self._thread
