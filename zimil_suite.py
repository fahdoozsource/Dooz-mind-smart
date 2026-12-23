"""Zimil Ai v2.3.0 Suite: Multi-provider free guide, model quality benchmark, per-agent memory & voting, Practice Mode, Periodic Auditor, and Video Storyboard generator."""

from __future__ import annotations

import contextlib
import difflib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any

import config

_SUITE_LOCK = threading.RLock()

# Free / trial LLM providers beyond Gemini & OpenRouter (user-connectable in 1 minute).
FREE_PROVIDER_GUIDE: list[dict[str, str]] = [
    {
        "id": "groq",
        "name": "Groq Cloud",
        "env_key": "GROQ_API_KEY",
        "signup_url": "https://console.groq.com/keys",
        "free_note": "سرعة خارقة + حصة يومية مجانية سخية (Llama 3.3 / Qwen / DeepSeek)",
        "best_for": "الدردشة الفورية والمحادثة المباشرة الصوتية",
    },
    {
        "id": "mistral",
        "name": "Mistral La Plateforme",
        "env_key": "MISTRAL_API_KEY",
        "signup_url": "https://console.mistral.ai/api-keys/",
        "free_note": "باقة Experiment مجانية ممتازة لـ Codestral وMistral Small",
        "best_for": "كتابة ومراجعة الكود والتحليل المنطقي",
    },
    {
        "id": "cloudflare",
        "name": "Cloudflare Workers AI",
        "env_key": "CLOUDFLARE_API_TOKEN",
        "signup_url": "https://dash.cloudflare.com/profile/api-tokens",
        "free_note": "10,000 Neurons يومياً مجاناً (يدعم Llama + توليد الصور FLUX.1!)",
        "best_for": "توليد الصور المجاني + احتياطي طوارئ",
    },
    {
        "id": "cohere",
        "name": "Cohere Trial",
        "env_key": "COHERE_API_KEY",
        "signup_url": "https://dashboard.cohere.com/api-keys",
        "free_note": "حصة تجربة مجانية شهرية لـ Command-A / Command-R",
        "best_for": "التلخيص والبحث واستخراج الحقائق",
    },
    {
        "id": "cerebras",
        "name": "Cerebras Inference",
        "env_key": "CEREBRAS_API_KEY",
        "signup_url": "https://cloud.cerebras.ai/",
        "free_note": "أسرع Inference متاح مجاناً (حصة يومية مجانية عالية)",
        "best_for": "الردود الفورية السريعة والتحليل البرمجي",
    },
    {
        "id": "sambanova",
        "name": "SambaNova Cloud",
        "env_key": "SAMBANOVA_API_KEY",
        "signup_url": "https://cloud.sambanova.ai/apis",
        "free_note": "رصيد مجاني لتجربة Llama 3.3 70B وDeepSeek R1",
        "best_for": "التفكير العميق وحل المسائل المعقدة",
    },
    {
        "id": "huggingface",
        "name": "Hugging Face Inference",
        "env_key": "HF_TOKEN",
        "signup_url": "https://huggingface.co/settings/tokens",
        "free_note": "توكن مجاني لتجربة مئات النماذج المفتوحة (Qwen / Gemma / FLUX)",
        "best_for": "تجربة نماذج مفتوحة المصدر وصور/فيديو سحابي",
    },
]


def get_providers_setup_guide() -> list[dict[str, Any]]:
    """Return free-provider connection guide enriched with live configured status (no secrets exposed!)."""
    out: list[dict[str, Any]] = []
    for item in FREE_PROVIDER_GUIDE:
        env_key = item["env_key"]
        configured = bool((os.environ.get(env_key) or "").strip())
        if item["id"] == "cloudflare":
            configured = configured and bool((os.environ.get("CLOUDFLARE_ACCOUNT_ID") or "").strip())
        out.append({**item, "configured": configured})
    return out


PRACTICE_PLATFORMS: list[dict[str, str]] = [
    {"id": "codeforces", "name": "Codeforces", "url": "https://codeforces.com/problemset", "focus": "خوارزميات ومسابقات برمجية مجانية 100%"},
    {"id": "leetcode", "name": "LeetCode", "url": "https://leetcode.com/problemset/", "focus": "مقابلات العمل وهياكل البيانات"},
    {"id": "hackerrank", "name": "HackerRank", "url": "https://www.hackerrank.com/domains/python", "focus": "تدريب عملي من الصفر في Python/SQL/Linux"},
    {"id": "cses", "name": "CSES Problem Set", "url": "https://cses.fi/problemset/", "focus": "300 مسألة أساسية نظيفة بدون تعقيد"},
    {"id": "atcoder", "name": "AtCoder", "url": "https://atcoder.jp/", "focus": "مسائل رياضيات وبرمجة واضحة ومنظمة"},
    {"id": "exercism", "name": "Exercism", "url": "https://exercism.org/tracks", "focus": "تمارين لغات برمجة متعددة + مراجعة مجانية"},
    {"id": "projecteuler", "name": "Project Euler", "url": "https://projecteuler.net/archives", "focus": "رياضيات × برمجة عميقة"},
]


def _call_single_model_text(model_id: str, prompt: str, timeout: int = 15) -> tuple[bool, str, int, str]:
    """Run one lightweight completion against a model ID without touching chat history."""
    from providers_extra import call_cloudflare_chat, call_cohere_chat, call_mistral_chat
    from router_memory import _call_gemini, _call_openai_compatible

    t0 = time.monotonic()
    mid = (model_id or "").strip()
    prov = config.infer_provider(mid)
    try:
        if prov == "gemini":
            key = (os.environ.get("GEMINI_API_KEY") or "").strip()
            if not key:
                return False, "", 0, "GEMINI_API_KEY غير مضبوط"
            res = _call_gemini(mid, "Reply concisely.", [], prompt, 0.0, 220, key, None, "minimal", False, [], [], timeout)
            txt = str(res.get("text") or "")
        elif prov == "groq":
            key = (os.environ.get("GROQ_API_KEY") or "").strip()
            if not key:
                return False, "", 0, "GROQ_API_KEY غير مضبوط"
            res = _call_openai_compatible("https://api.groq.com/openai/v1/chat/completions", key, mid, "Reply concisely.", [], prompt, 0.0, 220, timeout)
            txt = str(res.get("text") or "")
        elif prov == "openrouter":
            key = (os.environ.get("OPENROUTER_API_KEY") or "").strip()
            if not key:
                return False, "", 0, "OPENROUTER_API_KEY غير مضبوط"
            res = _call_openai_compatible("https://openrouter.ai/api/v1/chat/completions", key, mid, "Reply concisely.", [], prompt, 0.0, 220, timeout)
            txt = str(res.get("text") or "")
        elif prov == "mistral":
            res = call_mistral_chat(mid, "Reply concisely.", [], prompt, 0.0, 220, timeout=timeout)
            txt = str(res.get("text") or "")
        elif prov == "cohere":
            res = call_cohere_chat(mid, "Reply concisely.", [], prompt, 0.0, 220, timeout=timeout)
            txt = str(res.get("text") or "")
        elif prov == "cloudflare":
            res = call_cloudflare_chat(mid, "Reply concisely.", [], prompt, 0.0, 220, timeout=timeout)
            txt = str(res.get("text") or "")
        else:
            return False, "", 0, f"مزود غير مدعوم بعد للاختبار: {prov}"
        ms = int((time.monotonic() - t0) * 1000)
        return True, txt.strip(), ms, ""
    except Exception as exc:
        ms = int((time.monotonic() - t0) * 1000)
        return False, "", ms, str(exc)[:180]


def benchmark_model_quality(model_id: str, timeout: int = 15) -> dict[str, Any]:
    """Run a real 3-part quality card (speed, Arabic clarity, strict JSON/logic) before adding a model."""
    mid = (model_id or "").strip()
    if not mid:
        return {"ok": False, "error": "model_id مطلوب"}

    ok1, ar_txt, ms1, err1 = _call_single_model_text(
        mid,
        "اشرح في جملة عربية واحدة فقط ما الفرق بين القائمة List والمجموعة Set في بايثون.",
        timeout=timeout,
    )
    if not ok1:
        return {
            "ok": False,
            "id": mid,
            "provider": config.infer_provider(mid),
            "latency_ms": ms1,
            "error": err1 or "فشل اختبار الاتصال",
        }

    # Arabic quality heuristic: actually replied in Arabic with core concepts.
    has_arabic = bool(re.search(r"[\u0600-\u06FF]{4,}", ar_txt))
    mentions_diff = any(w in ar_txt.lower() for w in ("مكرر", "تكرار", "ترتيب", "فريد", "مرتب", "duplicate", "unique", "order"))
    arabic_score = 10 if (has_arabic and mentions_diff and len(ar_txt) >= 20) else (6 if has_arabic else 3)

    ok2, json_txt, ms2, _err2 = _call_single_model_text(
        mid,
        'Return ONLY valid JSON with no markdown: {"sum": 17, "is_prime": true} for 9+8.',
        timeout=timeout,
    )
    code_score = 0
    if ok2 and json_txt:
        cleaned = re.sub(r"^```[a-z]*\s*|\s*```$", "", json_txt.strip(), flags=re.I)
        try:
            parsed = json.loads(cleaned)
            if parsed.get("sum") == 17 and parsed.get("is_prime") is True:
                code_score = 10
            elif parsed.get("sum") == 17:
                code_score = 7
            else:
                code_score = 4
        except Exception:
            code_score = 6 if ("17" in json_txt and "true" in json_txt.lower()) else 2

    avg_ms = int((ms1 + (ms2 or ms1)) / 2)
    speed_score = 10 if avg_ms <= 1200 else (8 if avg_ms <= 2800 else (6 if avg_ms <= 5500 else 4))
    speed_label = "سريع جداً ⚡" if avg_ms <= 1200 else ("سريع 👍" if avg_ms <= 2800 else ("متوسط ⏱" if avg_ms <= 5500 else "بطيء 🐢"))
    overall = round((arabic_score * 0.4) + (code_score * 0.4) + (speed_score * 0.2), 1)
    verdict = (
        "ممتاز — مناسب كاحتياطي أول!" if overall >= 8.5
        else ("جيد — مناسب كاحتياطي تاني" if overall >= 6.5 else "ضعيف — الأفضل تجاهله")
    )
    return {
        "ok": True,
        "id": mid,
        "provider": config.infer_provider(mid),
        "latency_ms": avg_ms,
        "speed_label": speed_label,
        "arabic_score": arabic_score,
        "code_score": code_score,
        "speed_score": speed_score,
        "overall_score": overall,
        "verdict": verdict,
        "sample_ar": ar_txt[:160],
    }


def _connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=20.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=15000")
    return conn


class AgentMemoryHub:
    """SQLite store for per-agent private memories, majority-vote peer review, Practice Mode, and Periodic Audit."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self._init_schema()

    def _init_schema(self) -> None:
        with _SUITE_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                conn.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS agent_memories (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        agent_id TEXT NOT NULL,
                        kind TEXT NOT NULL DEFAULT 'lesson',
                        note TEXT NOT NULL,
                        correction TEXT NOT NULL DEFAULT '',
                        rounds INTEGER NOT NULL DEFAULT 1,
                        source TEXT NOT NULL DEFAULT 'self-review',
                        rolled_up INTEGER NOT NULL DEFAULT 0,
                        created_at REAL NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS agent_votes (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        proposal_id TEXT NOT NULL,
                        target_agent TEXT NOT NULL,
                        proposer_agent TEXT NOT NULL,
                        issue TEXT NOT NULL,
                        proposed_fix TEXT NOT NULL DEFAULT '',
                        voter_agent TEXT NOT NULL,
                        vote TEXT NOT NULL,
                        evidence TEXT NOT NULL DEFAULT '',
                        created_at REAL NOT NULL,
                        UNIQUE(proposal_id, voter_agent)
                    );
                    CREATE TABLE IF NOT EXISTS practice_sessions (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        platform TEXT NOT NULL,
                        problem_title TEXT NOT NULL,
                        problem_url TEXT NOT NULL DEFAULT '',
                        verdict TEXT NOT NULL DEFAULT 'pending',
                        notes TEXT NOT NULL DEFAULT '',
                        solution_snippet TEXT NOT NULL DEFAULT '',
                        lesson_id INTEGER,
                        created_at REAL NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS audit_findings (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        kind TEXT NOT NULL,
                        target_ref TEXT NOT NULL,
                        title TEXT NOT NULL,
                        reason TEXT NOT NULL,
                        proposed_action TEXT NOT NULL DEFAULT '',
                        status TEXT NOT NULL DEFAULT 'pending',
                        created_at REAL NOT NULL,
                        resolved_at REAL
                    );
                    CREATE TABLE IF NOT EXISTS playbooks (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        title TEXT NOT NULL,
                        domain TEXT NOT NULL DEFAULT 'general',
                        steps TEXT NOT NULL,
                        triggers TEXT NOT NULL DEFAULT '',
                        verified_by TEXT NOT NULL DEFAULT 'owner',
                        uses INTEGER NOT NULL DEFAULT 0,
                        created_at REAL NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS lesson_relations (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        from_id INTEGER NOT NULL,
                        to_id INTEGER NOT NULL,
                        relation TEXT NOT NULL,
                        score REAL NOT NULL DEFAULT 0.0,
                        note TEXT NOT NULL DEFAULT '',
                        context_note TEXT NOT NULL DEFAULT '',
                        created_at REAL NOT NULL,
                        UNIQUE(from_id, to_id, relation)
                    );
                    CREATE TABLE IF NOT EXISTS regression_checks (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        title TEXT NOT NULL,
                        query TEXT NOT NULL,
                        must_contain TEXT NOT NULL DEFAULT '',
                        must_not_contain TEXT NOT NULL DEFAULT '',
                        last_status TEXT NOT NULL DEFAULT 'pending',
                        last_run_at REAL NOT NULL DEFAULT 0.0,
                        created_at REAL NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS agent_attempts (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        agent_id TEXT NOT NULL,
                        ok_first_try INTEGER NOT NULL DEFAULT 1,
                        attempts INTEGER NOT NULL DEFAULT 1,
                        task_kind TEXT NOT NULL DEFAULT 'general',
                        created_at REAL NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS doc_chunks (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        doc_name TEXT NOT NULL,
                        chunk_index INTEGER NOT NULL DEFAULT 0,
                        content TEXT NOT NULL,
                        created_at REAL NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS smart_routines (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        title TEXT NOT NULL,
                        action_kind TEXT NOT NULL,
                        schedule_hint TEXT NOT NULL DEFAULT 'يدوي أو أسبوعي',
                        last_run_at REAL NOT NULL DEFAULT 0.0,
                        last_summary TEXT NOT NULL DEFAULT '',
                        created_at REAL NOT NULL
                    );
                    """
                )
                # Lightweight migration for older v2.3.2 DBs missing context_note
                cols = {r[1] for r in conn.execute("PRAGMA table_info(lesson_relations)").fetchall()}
                if "context_note" not in cols:
                    conn.execute("ALTER TABLE lesson_relations ADD COLUMN context_note TEXT NOT NULL DEFAULT ''")
                conn.commit()
                return

    # ---- Per-agent private memory ----
    def add_agent_memory(
        self,
        agent_id: str,
        note: str,
        kind: str = "lesson",
        correction: str = "",
        rounds: int = 1,
        source: str = "self-review",
    ) -> dict[str, Any]:
        clean_agent = re.sub(r"[^a-z0-9_]", "", (agent_id or "bashmodeer").lower())[:32] or "bashmodeer"
        clean_note = (note or "").strip()[:500]
        if not clean_note:
            raise ValueError("نص الملاحظة مطلوب")
        now = time.time()
        clamped_rounds = max(1, min(5, int(rounds)))
        with _SUITE_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                cur = conn.execute(
                    "INSERT INTO agent_memories (agent_id, kind, note, correction, rounds, source, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (clean_agent, (kind or "lesson")[:32], clean_note, (correction or "")[:500], clamped_rounds, (source or "self-review")[:48], now),
                )
                conn.commit()
                return {
                    "id": cur.lastrowid,
                    "agent_id": clean_agent,
                    "kind": kind,
                    "note": clean_note,
                    "correction": correction,
                    "rounds": clamped_rounds,
                    "source": source,
                    "created_at": now,
                }

    def list_agent_memories(self, agent_id: str | None = None, limit: int = 60) -> list[dict[str, Any]]:
        with _SUITE_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                if agent_id:
                    rows = conn.execute(
                        "SELECT * FROM agent_memories WHERE agent_id = ? ORDER BY created_at DESC LIMIT ?",
                        (agent_id, max(1, min(200, int(limit)))),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        "SELECT * FROM agent_memories ORDER BY created_at DESC LIMIT ?",
                        (max(1, min(200, int(limit))),),
                    ).fetchall()
                return [dict(r) for r in rows]

    def agent_memory_counts(self) -> dict[str, int]:
        with _SUITE_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                rows = conn.execute("SELECT agent_id, COUNT(*) AS cnt FROM agent_memories GROUP BY agent_id").fetchall()
                return {str(r["agent_id"]): int(r["cnt"]) for r in rows}

    # ---- Majority-vote peer error review ----
    def cast_peer_vote(
        self,
        proposal_id: str,
        target_agent: str,
        proposer_agent: str,
        issue: str,
        proposed_fix: str,
        voter_agent: str,
        vote: str,
        evidence: str = "",
        quorum: int = 3,
    ) -> dict[str, Any]:
        pid = (proposal_id or "").strip()[:64] or f"prop_{uuid.uuid4().hex[:8]}"
        v = "agree" if str(vote).lower() in ("agree", "yes", "approve", "موافق", "1", "true") else "disagree"
        now = time.time()
        with _SUITE_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                conn.execute(
                    """
                    INSERT INTO agent_votes (proposal_id, target_agent, proposer_agent, issue, proposed_fix, voter_agent, vote, evidence, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(proposal_id, voter_agent) DO UPDATE SET vote=excluded.vote, evidence=excluded.evidence, created_at=excluded.created_at
                    """,
                    (pid, target_agent[:32], proposer_agent[:32], issue[:300], proposed_fix[:400], voter_agent[:32], v, evidence[:300], now),
                )
                conn.commit()
                rows = conn.execute("SELECT vote FROM agent_votes WHERE proposal_id = ?", (pid,)).fetchall()
        agree = sum(1 for r in rows if r["vote"] == "agree")
        disagree = sum(1 for r in rows if r["vote"] == "disagree")
        total = agree + disagree
        status = "pending"
        if total >= max(1, quorum):
            status = "approved" if agree > disagree else "rejected"
        return {
            "proposal_id": pid,
            "agree": agree,
            "disagree": disagree,
            "total": total,
            "quorum": quorum,
            "status": status,
        }

    def list_peer_votes(self, limit: int = 30) -> list[dict[str, Any]]:
        with _SUITE_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                rows = conn.execute(
                    """
                    SELECT proposal_id, target_agent, proposer_agent, issue, proposed_fix,
                           SUM(CASE WHEN vote='agree' THEN 1 ELSE 0 END) AS agree,
                           SUM(CASE WHEN vote='disagree' THEN 1 ELSE 0 END) AS disagree,
                           MAX(created_at) AS updated_at
                    FROM agent_votes
                    GROUP BY proposal_id
                    ORDER BY updated_at DESC
                    LIMIT ?
                    """,
                    (max(1, min(100, int(limit))),),
                ).fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            d = dict(r)
            total = int(d["agree"] or 0) + int(d["disagree"] or 0)
            d["status"] = "pending" if total < 3 else ("approved" if d["agree"] > d["disagree"] else "rejected")
            out.append(d)
        return out

    # ---- Practice Mode ----
    def record_practice(
        self,
        platform: str,
        problem_title: str,
        verdict: str,
        problem_url: str = "",
        notes: str = "",
        solution_snippet: str = "",
        memory_store: Any = None,
    ) -> dict[str, Any]:
        clean_plat = (platform or "codeforces").strip().lower()[:32]
        clean_title = (problem_title or "").strip()[:160]
        if not clean_title:
            raise ValueError("عنوان المسألة مطلوب")
        clean_verdict = (verdict or "pending").strip().lower()[:24]
        if clean_verdict not in ("accepted", "wrong_answer", "time_limit", "runtime_error", "pending"):
            clean_verdict = "pending"
        lesson_id: int | None = None
        if memory_store is not None and clean_verdict != "pending":
            kind = "pattern" if clean_verdict == "accepted" else "mistake"
            plain = (
                f"في مسألة ({clean_title}) على {clean_plat}: النتيجة كانت {clean_verdict}. "
                + (f"السبب/الملاحظة: {notes[:180]}" if notes else "راجع الحل وحالات الحدّ القصوى قبل التقديم.")
            )
            saved = memory_store.save_lesson(
                kind=kind,
                title=f"[{clean_plat}] {clean_title} ({clean_verdict})",
                root_cause=(notes or f"Practice judge verdict: {clean_verdict}")[:350],
                fix=(solution_snippet or notes or "Verify edge cases & time complexity in sandbox_verify.")[:700],
                status="candidate",
                source_model="practice-mode",
                confidence=0.9 if clean_verdict == "accepted" else 0.75,
                evidence=problem_url or clean_plat,
                tags=f"practice,{clean_plat},{clean_verdict}",
                plain_summary=plain[:400],
            )
            if saved:
                latest = memory_store.list_lessons(limit=1, status="candidate")
                if latest:
                    lesson_id = int(latest[0]["id"])
        now = time.time()
        with _SUITE_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                cur = conn.execute(
                    """
                    INSERT INTO practice_sessions (platform, problem_title, problem_url, verdict, notes, solution_snippet, lesson_id, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (clean_plat, clean_title, (problem_url or "")[:300], clean_verdict, (notes or "")[:600], (solution_snippet or "")[:1200], lesson_id, now),
                )
                conn.commit()
                pid = int(cur.lastrowid)
        return {
            "id": pid,
            "platform": clean_plat,
            "problem_title": clean_title,
            "problem_url": problem_url,
            "verdict": clean_verdict,
            "lesson_id": lesson_id,
            "created_at": now,
        }

    def list_practice(self, limit: int = 25) -> list[dict[str, Any]]:
        with _SUITE_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                rows = conn.execute(
                    "SELECT * FROM practice_sessions ORDER BY created_at DESC LIMIT ?",
                    (max(1, min(100, int(limit))),),
                ).fetchall()
                return [dict(r) for r in rows]

    # ---- Periodic Auditor (dead models & duplicate/conflicting General Memory lessons) ----
    def list_audit_findings(self, status: str | None = "pending", limit: int = 50) -> list[dict[str, Any]]:
        with _SUITE_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                if status:
                    rows = conn.execute(
                        "SELECT * FROM audit_findings WHERE status = ? ORDER BY created_at DESC LIMIT ?",
                        (status, max(1, min(100, int(limit)))),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        "SELECT * FROM audit_findings ORDER BY created_at DESC LIMIT ?",
                        (max(1, min(100, int(limit))),),
                    ).fetchall()
                return [dict(r) for r in rows]

    def _add_finding_once(self, kind: str, target_ref: str, title: str, reason: str, proposed_action: str) -> bool:
        with _SUITE_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                exists = conn.execute(
                    "SELECT id FROM audit_findings WHERE kind = ? AND target_ref = ? AND status = 'pending' LIMIT 1",
                    (kind, target_ref),
                ).fetchone()
                if exists:
                    return False
                conn.execute(
                    "INSERT INTO audit_findings (kind, target_ref, title, reason, proposed_action, status, created_at) VALUES (?, ?, ?, ?, ?, 'pending', ?)",
                    (kind, target_ref[:160], title[:180], reason[:400], proposed_action[:120], time.time()),
                )
                conn.commit()
                return True

    def run_periodic_audit(
        self,
        memory_store: Any,
        model_health: dict[str, dict[str, Any]],
        fallback_models: list[str],
        interval_hours: int = 72,
        last_run_at: float = 0.0,
        force: bool = False,
    ) -> dict[str, Any]:
        """Audit dead models + duplicate/conflicting General Memory lessons only when due (default every 72h / 3 days)."""
        now = time.time()
        elapsed_h = (now - float(last_run_at or 0.0)) / 3600.0
        if not force and last_run_at and elapsed_h < max(1, int(interval_hours)):
            return {
                "ok": True,
                "skipped": True,
                "next_due_hours": round(max(0.0, interval_hours - elapsed_h), 1),
                "new_findings": 0,
                "findings": self.list_audit_findings("pending"),
            }

        new_cnt = 0
        # 1) Underperforming / dead models (requires owner approval before removing!)
        for mid in list(fallback_models or []):
            st = model_health.get(mid) or {}
            reqs = int(st.get("requests") or 0)
            if "success_rate" in st:
                rate = float(st.get("success_rate") or 0.0)
            else:
                ok_cnt = int(st.get("successes") or st.get("ok") or 0)
                rate = (ok_cnt / reqs * 100.0) if reqs else 100.0
            if reqs >= 5 and rate < 35.0:
                if self._add_finding_once(
                    "dead_model",
                    mid,
                    f"نموذج ضعيف أو متعطل: {mid}",
                    f"نسبة النجاح {rate:.0f}% فقط خلال آخر {reqs} محاولة — بيبطّئ الرد ويزوّد الأخطاء.",
                    "remove_fallback",
                ):
                    new_cnt += 1
            elif any(tok in mid.lower() for tok in ("-latest", "exp-", "preview-0")):
                if self._add_finding_once(
                    "dead_model",
                    mid,
                    f"اسم مكرر/مؤقت: {mid}",
                    "الأسماء اللي بتنتهي بـ latest أو exp بتتغير أو تتوقف فجأة وتستهلك مساحة من الاحتياطي.",
                    "remove_fallback",
                ):
                    new_cnt += 1

        # 2) Duplicate or conflicting lessons in General Memory (verified) + Spaced-Repetition decay
        verified = memory_store.list_lessons(limit=200, status="verified")
        for i in range(len(verified)):
            a = verified[i]
            ta = str(a.get("title") or "").strip().lower()
            # Spaced Repetition: flag verified lessons untouched & unverified for >= 60 days
            ref_ts = max(float(a.get("last_used_at") or 0.0), float(a.get("reviewed_at") or 0.0), float(a.get("created_at") or 0.0))
            if ref_ts and (now - ref_ts) >= (60 * 86400):
                if self._add_finding_once(
                    "stale_review",
                    f"lesson:{a['id']}",
                    f"درس قديم يحتاج تجديد ثقة: {a.get('title','')[:60]}",
                    "مرّ أكثر من 60 يوم بدون مراجعة أو استخدام — يُفضّل تأكيده لضمان حداثته.",
                    f"review_lesson:{a['id']}",
                ):
                    new_cnt += 1
            for j in range(i + 1, min(len(verified), i + 40)):
                b = verified[j]
                tb = str(b.get("title") or "").strip().lower()
                if not ta or not tb:
                    continue
                sim = difflib.SequenceMatcher(None, ta, tb).ratio()
                if sim >= 0.80:
                    target = f"lesson:{b['id']}"
                    if self._add_finding_once(
                        "duplicate_lesson",
                        target,
                        f"درس مكرر بنسبة {sim*100:.0f}%: {b.get('title','')[:60]}",
                        f"يشبه كثيراً الدرس #{a['id']} ({a.get('title','')[:60]}) — يُنصح بدمجه أو حذف النسخة المكررة بعد موافقتك.",
                        f"delete_lesson:{b['id']}",
                    ):
                        new_cnt += 1
        return {
            "ok": True,
            "skipped": False,
            "ran_at": now,
            "interval_hours": interval_hours,
            "new_findings": new_cnt,
            "findings": self.list_audit_findings("pending"),
        }

    def resolve_finding(
        self,
        finding_id: int,
        action: str,
        memory_store: Any = None,
        runtime_cfg: Any = None,
    ) -> dict[str, Any]:
        """Apply owner-approved cleanup (remove dead model / delete duplicate lesson) or reject safely."""
        act = (action or "").strip().lower()
        if act not in ("approve", "reject"):
            return {"ok": False, "error": "action يجب أن يكون approve أو reject"}
        with _SUITE_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                row = conn.execute("SELECT * FROM audit_findings WHERE id = ?", (int(finding_id),)).fetchone()
                if not row:
                    return {"ok": False, "error": "العنصر غير موجود"}
                item = dict(row)
                if act == "approve":
                    if item["kind"] == "dead_model" and runtime_cfg is not None:
                        cur = list(runtime_cfg.get().get("fallback_models") or [])
                        new_fb = [m for m in cur if m != item["target_ref"]]
                        runtime_cfg.update({"fallback_models": new_fb})
                    elif item["kind"] == "duplicate_lesson" and memory_store is not None:
                        m = re.match(r"delete_lesson:(\d+)", str(item.get("proposed_action") or ""))
                        if m:
                            memory_store.delete_lesson(int(m.group(1)))
                new_status = "approved" if act == "approve" else "rejected"
                conn.execute(
                    "UPDATE audit_findings SET status = ?, resolved_at = ? WHERE id = ?",
                    (new_status, time.time(), int(finding_id)),
                )
                conn.commit()
        return {"ok": True, "id": int(finding_id), "status": new_status}


def generate_video_storyboard(
    prompt: str,
    out_dir: Path | None = None,
    duration_sec: int = 5,
    image_path: str | None = None,
) -> dict[str, Any]:
    """Generate a lightweight MP4 video (via Veo API if enabled, else instant local ffmpeg HD animated storyboard)."""
    clean_prompt = (prompt or "").strip()
    if not clean_prompt:
        return {"ok": False, "error": "اكتب وصف الفيديو المطلوب أولاً."}
    target_dir = Path(out_dir) if out_dir else (config.DATA_DIR / "generated_videos")
    target_dir.mkdir(parents=True, exist_ok=True)
    dur = max(3, min(15, int(duration_sec)))
    fname = f"zimil_{int(time.time())}_{uuid.uuid4().hex[:6]}.mp4"
    out_path = target_dir / fname

    # Optional: try Cloudflare FLUX.1 hero frame so ffmpeg animates a real AI-generated visual (Ken Burns zoom!)
    frame_path: Path | None = Path(image_path) if (image_path and Path(image_path).is_file()) else None
    used_mode = "ffmpeg-gradient"
    if frame_path is None and os.environ.get("CLOUDFLARE_API_TOKEN") and os.environ.get("CLOUDFLARE_ACCOUNT_ID"):
        try:
            from providers_extra import generate_image_cloudflare
            img_res = generate_image_cloudflare(clean_prompt, out_dir=config.get_generated_dir())
            candidate = config.get_generated_dir() / str(img_res.get("filename") or "")
            if candidate.is_file():
                frame_path = candidate
                used_mode = "flux+ffmpeg-kenburns"
        except Exception:
            frame_path = None

    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return {"ok": False, "error": "أداة ffmpeg غير متاحة — شغّل: pkg install -y ffmpeg"}

    if frame_path is not None and frame_path.is_file():
        frames = dur * 25
        vf = (
            f"scale=1280:720:force_original_aspect_ratio=increase,"
            f"crop=1280:720,"
            f"zoompan=z='min(zoom+0.0012,1.18)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=1280x720:fps=25"
        )
        cmd = [
            ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
            "-loop", "1", "-i", str(frame_path),
            "-vf", vf, "-t", str(dur),
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
            str(out_path),
        ]
    else:
        # Instant pure-ffmpeg sleek animated dark-cyan motion canvas (zero GPU / zero API cost!)
        cmd = [
            ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi",
            "-i", f"color=c=#081221:s=1280x720:d={dur}:r=25",
            "-vf", "geq=r='10+18*sin(2*PI*(X/W+T/3))':g='22+48*sin(2*PI*(Y/H+T/4))':b='48+90*cos(2*PI*(X/W-T/5))'",
            "-t", str(dur),
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
            str(out_path),
        ]

    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        if proc.returncode != 0 or not out_path.is_file():
            return {"ok": False, "error": f"فشل إنشاء الفيديو عبر ffmpeg: {(proc.stderr or '')[:180]}"}
    except Exception as exc:
        return {"ok": False, "error": f"تعذر تشغيل ffmpeg: {exc}"}

    return {
        "ok": True,
        "filename": fname,
        "url": f"/media/video/{fname}",
        "mode": used_mode,
        "duration_sec": dur,
        "size_bytes": out_path.stat().st_size,
        "note": (
            "تم توليد فيديو متحرك HD باستخدام صورة FLUX.1 + حركة كاميرا ffmpeg!"
            if used_mode == "flux+ffmpeg-kenburns"
            else "تم توليد فيديو تجريبي متحرك بـ ffmpeg محلياً (لتحريك صور AI فعلياً اضبط مفتاح Cloudflare FLUX.1 أو أضف صورة مرفقة)."
        ),
    }


def get_github_diff_summary(repo: str, branch: str = "") -> dict[str, Any]:
    """Fetch live branch diff stats (+adds/-dels & changed files) for the sleek GitHub bar."""
    clean_repo = (repo or "").strip()
    if not clean_repo or "/" not in clean_repo:
        return {"ok": False, "error": "repo غير صالح"}
    gh_bin = shutil.which("gh")
    base_branch = "main"
    if not gh_bin:
        return {"ok": False, "repo": clean_repo, "branch": branch or base_branch, "error": "gh غير مثبت"}
    try:
        if not branch:
            proc_b = subprocess.run([gh_bin, "api", f"repos/{clean_repo}", "--jq", ".default_branch"], capture_output=True, text=True, timeout=10)
            if proc_b.returncode == 0 and proc_b.stdout.strip():
                branch = proc_b.stdout.strip()
        if branch == base_branch:
            return {"ok": True, "repo": clean_repo, "branch": branch, "additions": 0, "deletions": 0, "files": [], "pr_url": ""}
        proc = subprocess.run(
            [gh_bin, "api", f"repos/{clean_repo}/compare/{base_branch}...{branch}"],
            capture_output=True, text=True, timeout=15,
        )
        if proc.returncode != 0:
            return {"ok": False, "repo": clean_repo, "branch": branch, "error": (proc.stderr or "")[:160]}
        data = json.loads(proc.stdout or "{}")
        files_out = []
        adds = 0
        dels = 0
        for f in (data.get("files") or [])[:40]:
            a = int(f.get("additions") or 0)
            d = int(f.get("deletions") or 0)
            adds += a
            dels += d
            files_out.append({"filename": f.get("filename", ""), "status": f.get("status", "modified"), "additions": a, "deletions": d})
        pr_url = ""
        proc_pr = subprocess.run(
            [gh_bin, "pr", "list", "--repo", clean_repo, "--head", branch, "--state", "open", "--json", "url,number"],
            capture_output=True, text=True, timeout=10,
        )
        if proc_pr.returncode == 0:
            prs = json.loads(proc_pr.stdout or "[]")
            if prs:
                pr_url = str(prs[0].get("url") or "")
        return {
            "ok": True,
            "repo": clean_repo,
            "branch": branch,
            "base": base_branch,
            "additions": adds,
            "deletions": dels,
            "files": files_out,
            "pr_url": pr_url,
            "compare_url": f"https://github.com/{clean_repo}/compare/{base_branch}...{branch}",
        }
    except Exception as exc:
        return {"ok": False, "repo": clean_repo, "branch": branch, "error": str(exc)[:160]}


# ==== 🧰 Tool & Cloud Connection Helper (جسر) + HR أفندي Coaching Toolkit ====
HR_COACHING_TOOLS: list[str] = [
    "sandbox_verify",
    "auto_selftest_code_blocks",
    "benchmark_model_quality",
    "search_lessons",
    "audit_lesson",
    "github_search_repos",
    "fetch_webpage_clean",
    "web_search_safe",
]

TOOL_HELPER_CATALOG: list[dict[str, str]] = [
    {
        "id": "poppler",
        "name": "قراءة ملفات PDF (poppler)",
        "kind": "termux",
        "command": "pkg install -y poppler",
        "why": "يخلي Zimil يقرأ الكتب والمستندات بصيغة PDF بسرعة بدون تجميد.",
        "auth_needed": "none",
        "link": "",
    },
    {
        "id": "tesseract",
        "name": "قراءة الكلام من الصور OCR (tesseract)",
        "kind": "termux",
        "command": "pkg install -y tesseract",
        "why": "يستخرج النص المكتوب جوه الصور والمستندات المصوّرة بالكاميرا.",
        "auth_needed": "none",
        "link": "",
    },
    {
        "id": "imagemagick",
        "name": "تعديل وتحويل الصور (imagemagick)",
        "kind": "termux",
        "command": "pkg install -y imagemagick",
        "why": "تغيير حجم الصور وقصّها وتحويل صيغها فوراً على الموبايل.",
        "auth_needed": "none",
        "link": "",
    },
    {
        "id": "yt-dlp",
        "name": "تفريغ روابط YouTube (yt-dlp)",
        "kind": "termux",
        "command": "pkg install -y yt-dlp",
        "why": "يسحب النص/المعلومات من فيديوهات يوتيوب عشان رسّام يلخّصها لك.",
        "auth_needed": "none",
        "link": "",
    },
    {
        "id": "pandoc",
        "name": "تحويل الملفات (pandoc)",
        "kind": "termux",
        "command": "pkg install -y pandoc",
        "why": "يحوّل بين Word وHTML وMarkdown وPDF بضغطة واحدة.",
        "auth_needed": "none",
        "link": "",
    },
    {
        "id": "rclone",
        "name": "النسخ الاحتياطي السحابي (rclone)",
        "kind": "termux",
        "command": "pkg install -y rclone && rclone config",
        "why": "يرفع نسخة احتياطية آمنة من ذاكرة Zimil لحساب Google Drive الخاص بيك.",
        "auth_needed": "login",
        "link": "https://rclone.org/drive/",
    },
    {
        "id": "python-numpy",
        "name": "حسابات numpy الجاهزة (pkg لا pip!)",
        "kind": "termux",
        "command": "pkg install -y python-numpy",
        "why": "لو احتجت numpy في مشروعك، النسخة الجاهزة من pkg بتنزل في ثواني بدون خطأ cmake.",
        "auth_needed": "none",
        "link": "",
    },
    {
        "id": "remotion",
        "name": "فيديوهات موشن بالكود (Remotion)",
        "kind": "github_cloud",
        "command": "git clone https://github.com/remotion-dev/remotion",
        "why": "صناعة فيديوهات أنيميشن احترافية بالكود (يفضّل تشغيله على سيرفر أو GitHub Codespaces مش معالج الموبايل).",
        "auth_needed": "github",
        "link": "https://github.com/remotion-dev/remotion",
    },
    {
        "id": "huggingface-video",
        "name": "توليد فيديو AI سحابي (Wan2.1 / LTX-Video / CogVideoX)",
        "kind": "cloud_key",
        "command": "HF_TOKEN=ضع_التوكن_في_ملف_.env",
        "why": "نماذج فيديو قوية بتشتغل على كروت سحابية (Hugging Face) ببلاش/تجربة بدون تحميل على هاتفك.",
        "auth_needed": "login",
        "link": "https://huggingface.co/settings/tokens",
    },
    {
        "id": "cloudflare-flux",
        "name": "توليد صور وفيديو FLUX.1 مجاناً (Cloudflare)",
        "kind": "cloud_key",
        "command": "CLOUDFLARE_API_TOKEN + CLOUDFLARE_ACCOUNT_ID",
        "why": "يدّي رسّام 10,000 Neurons يومياً مجاناً لتوليد صور عالية الجودة وتحويلها لفيديو HD بـ ffmpeg.",
        "auth_needed": "login",
        "link": "https://dash.cloudflare.com/profile/api-tokens",
    },
    {
        "id": "threejs",
        "name": "تصاميم ومشاهد 3D حديثة (Three.js / WebGL)",
        "kind": "github_cloud",
        "command": "npm install three (لمشاريع الويب فقط — لا يحتاج تثبيت في Termux)",
        "why": "يمكّن خوارزمي ورسّام من بناء مشاهد وتصاميم 3D تفاعلية حديثة تشتغل داخل المتصفح على الموبايل.",
        "auth_needed": "none",
        "link": "https://github.com/mrdoob/three.js",
    },
    {
        "id": "phaser",
        "name": "محرك ألعاب 2D حديث (Phaser 3 / Canvas)",
        "kind": "github_cloud",
        "command": "npm install phaser (أو CDN مباشرة داخل ملف HTML)",
        "why": "بناء ألعاب موبايل ومتصفح سريعة وحديثة بدون تثبيت برامج ثقيلة على الهاتف.",
        "auth_needed": "none",
        "link": "https://github.com/phaserjs/phaser",
    },
    {
        "id": "godot",
        "name": "محرك ألعاب 2D/3D متكامل مجاني (Godot Engine)",
        "kind": "github_cloud",
        "command": "يُستخدم على الكمبيوتر/سحابة لتصدير ألعاب APK/Web",
        "why": "أقوى محرك ألعاب مجاني مفتوح المصدر لبناء ألعاب 3D احترافية ونشرها على Android وWeb.",
        "auth_needed": "none",
        "link": "https://github.com/godotengine/godot",
    },
]


def get_missing_tool_helper(name: str = "") -> list[dict[str, Any]]:
    """Return friendly Termux/GitHub/Cloud install helper cards (with login guidance when needed)."""
    q = (name or "").strip().lower()
    items = []
    for item in TOOL_HELPER_CATALOG:
        if q and q not in item["id"] and q not in item["name"].lower() and q not in item["why"].lower():
            continue
        installed = bool(shutil.which(item["id"])) if item["kind"] == "termux" and item["id"] != "python-numpy" else False
        if item["id"] == "huggingface-video":
            installed = bool((os.environ.get("HF_TOKEN") or "").strip())
        elif item["id"] == "cloudflare-flux":
            installed = bool((os.environ.get("CLOUDFLARE_API_TOKEN") or "").strip() and (os.environ.get("CLOUDFLARE_ACCOUNT_ID") or "").strip())
        items.append({**item, "ready": installed})
    return items


def run_deep_maintenance(
    db_path: Path,
    data_dir: Path | None = None,
    interval_hours: int = 240,
    last_cleanup_at: float = 0.0,
    force: bool = False,
) -> dict[str, Any]:
    """غربال 10-day (240h) safe deep cleanup: optimizes SQLite, trims expired cache & temp files.
    NEVER deletes user chats, owner config, or verified lessons!
    """
    now = time.time()
    elapsed_h = (now - float(last_cleanup_at or 0.0)) / 3600.0
    if not force and last_cleanup_at and elapsed_h < max(24, int(interval_hours)):
        return {
            "ok": True,
            "skipped": True,
            "next_due_hours": round(max(0.0, interval_hours - elapsed_h), 1),
            "interval_hours": interval_hours,
        }

    size_before = Path(db_path).stat().st_size if Path(db_path).exists() else 0
    expired_cache_removed = 0
    temp_files_removed = 0
    tags_normalized = 0
    with _SUITE_LOCK:
        with contextlib.closing(_connect(Path(db_path))) as conn:
            # 1) Prune expired response cache entries (safe — re-fetched automatically if needed)
            try:
                cur = conn.execute("DELETE FROM response_cache WHERE expires_at IS NOT NULL AND expires_at < ?", (now,))
                expired_cache_removed = int(cur.rowcount or 0)
            except Exception:
                expired_cache_removed = 0
            # 2) Clean whitespace/duplicates in memory tags without touching lesson content
            try:
                rows = conn.execute("SELECT id, tags FROM memory WHERE tags IS NOT NULL AND tags != ''").fetchall()
                for r in rows:
                    parts = [p.strip().lower() for p in str(r["tags"]).split(",") if p.strip()]
                    dedup = ",".join(dict.fromkeys(parts))
                    if dedup != r["tags"]:
                        conn.execute("UPDATE memory SET tags = ? WHERE id = ?", (dedup, r["id"]))
                        tags_normalized += 1
            except Exception:
                pass
            conn.commit()
            try:
                conn.execute("PRAGMA optimize")
                conn.execute("VACUUM")
            except Exception:
                pass

    # 3) Remove stale temp files older than 10 days inside data/tmp only
    if data_dir is not None:
        tmp_dir = Path(data_dir) / "tmp"
        if tmp_dir.is_dir():
            cutoff = now - (10 * 86400)
            for p in tmp_dir.glob("*"):
                try:
                    if p.is_file() and p.stat().st_mtime < cutoff:
                        p.unlink()
                        temp_files_removed += 1
                except OSError:
                    pass

    size_after = Path(db_path).stat().st_size if Path(db_path).exists() else 0
    return {
        "ok": True,
        "skipped": False,
        "ran_at": now,
        "interval_hours": interval_hours,
        "expired_cache_removed": expired_cache_removed,
        "tags_normalized": tags_normalized,
        "temp_files_removed": temp_files_removed,
        "db_bytes_before": size_before,
        "db_bytes_after": size_after,
        "saved_bytes": max(0, size_before - size_after),
    }


# ==== v2.3.1 Brain Upgrades: Playbooks, JSONL Training Export & Quota Savings Meter ====
def save_playbook(db_path: Path, title: str, steps: str, domain: str = "general", triggers: str = "", verified_by: str = "owner") -> dict[str, Any]:
    clean_title = (title or "").strip()[:140]
    clean_steps = (steps or "").strip()[:2400]
    if not clean_title or not clean_steps:
        raise ValueError("عنوان الوصفة وخطواتها مطلوبان")
    now = time.time()
    with _SUITE_LOCK:
        with contextlib.closing(_connect(Path(db_path))) as conn:
            cur = conn.execute(
                "INSERT INTO playbooks (title, domain, steps, triggers, verified_by, uses, created_at) VALUES (?, ?, ?, ?, ?, 0, ?)",
                (clean_title, (domain or "general")[:40], clean_steps, (triggers or "")[:240], (verified_by or "owner")[:40], now),
            )
            conn.commit()
            pid = int(cur.lastrowid)
    return {"id": pid, "title": clean_title, "domain": domain, "steps": clean_steps, "triggers": triggers, "verified_by": verified_by, "uses": 0, "created_at": now}


def list_playbooks(db_path: Path, limit: int = 40) -> list[dict[str, Any]]:
    with _SUITE_LOCK:
        with contextlib.closing(_connect(Path(db_path))) as conn:
            rows = conn.execute("SELECT * FROM playbooks ORDER BY uses DESC, created_at DESC LIMIT ?", (max(1, min(200, int(limit))),)).fetchall()
            return [dict(r) for r in rows]


def delete_playbook(db_path: Path, playbook_id: int) -> bool:
    with _SUITE_LOCK:
        with contextlib.closing(_connect(Path(db_path))) as conn:
            cur = conn.execute("DELETE FROM playbooks WHERE id = ?", (int(playbook_id),))
            conn.commit()
            return int(cur.rowcount or 0) > 0


def export_brain_jsonl(memory_store: Any, db_path: Path) -> str:
    """Export verified lessons + playbooks as OpenAI/LoRA-ready JSONL so future local models inherit Zimil's brain."""
    lines: list[str] = []
    for l in memory_store.list_lessons(limit=500, status="verified"):
        user_q = f"[{l.get('kind','lesson')}] {l.get('title','')}"
        ans_parts = []
        if l.get("plain_summary"):
            ans_parts.append(str(l["plain_summary"]))
        if l.get("root_cause"):
            ans_parts.append(f"السبب: {l['root_cause']}")
        if l.get("fix"):
            ans_parts.append(f"الحل: {l['fix']}")
        lines.append(json.dumps({"messages": [{"role": "user", "content": user_q}, {"role": "assistant", "content": "\n".join(ans_parts)}]}, ensure_ascii=False))
    for pb in list_playbooks(db_path, limit=200):
        lines.append(json.dumps({"messages": [{"role": "user", "content": f"وصفة مجربة ({pb.get('domain','general')}): {pb.get('title','')}"}, {"role": "assistant", "content": str(pb.get("steps") or "")}]}, ensure_ascii=False))
    return ("\n".join(lines) + ("\n" if lines else ""))


def compute_quota_savings(memory_store: Any, db_path: Path) -> dict[str, Any]:
    """Estimate API quota saved by Zimil's own verified memory, response cache, and playbooks."""
    st = memory_store.stats()
    verified = int(st.get("verified") or 0)
    mem_uses = int(st.get("total_uses") or 0)
    cache_cnt = int(st.get("cache_entries") or 0)
    pbs = list_playbooks(db_path, limit=200)
    pb_uses = sum(int(p.get("uses") or 0) for p in pbs)
    est_calls = mem_uses + cache_cnt + pb_uses
    est_tokens = (mem_uses * 650) + (cache_cnt * 900) + (pb_uses * 800)
    return {
        "verified_lessons": verified,
        "playbooks_count": len(pbs),
        "memory_hits": mem_uses,
        "cache_entries": cache_cnt,
        "playbook_hits": pb_uses,
        "estimated_api_calls_saved": est_calls,
        "estimated_tokens_saved": est_tokens,
    }


# ==== v2.3.2 Brain Autonomy: Playbook One-Tap, Knowledge Graph, Contradiction Check & Zero-API Local Recall ====
_POS_CUES = ("استخدم", "فعّل", "فعل", "دايماً", "مسموح", "أسرع", "صح", "always", "use ", "enable", "faster", "recommended")
_NEG_CUES_PAIR = ("لا تستخدم", "تجنب", "ممنوع", "بلاش", "أبطأ", "غلط", "never", "avoid", "disable", "do not", "don't", "slower")
_SKIP_LOCAL_RE = re.compile(
    r"(النهاردة|اليوم|دلوقتي|الوقت|الساعة|تاريخ|طقس|سعر|اخبار|أخبار|today|now|time|weather|price|news|edit|refactor|عدل|عدّل|اكتب كود|اصنع|صمم|ارسم|فيديو|github\.com/)",
    re.I,
)


def increment_playbook_use(db_path: Path, playbook_id: int) -> dict[str, Any] | None:
    with _SUITE_LOCK:
        with contextlib.closing(_connect(Path(db_path))) as conn:
            conn.execute("UPDATE playbooks SET uses = uses + 1 WHERE id = ?", (int(playbook_id),))
            conn.commit()
            row = conn.execute("SELECT * FROM playbooks WHERE id = ?", (int(playbook_id),)).fetchone()
            return dict(row) if row else None


def _polarity(text: str) -> int:
    low = (text or "").lower()
    # Strip purpose clauses like "لتجنب الأخطاء" / "to avoid errors" which describe why a positive rule helps.
    cleaned = re.sub(r"(لتجنب|لمنع|عشان ما|علشان ما|to avoid|to prevent)\s+\S+(?:\s+\S+)?", " ", low)
    neg = any(c in cleaned for c in _NEG_CUES_PAIR)
    pos = any(c in cleaned for c in _POS_CUES)
    if neg and not pos:
        return -1
    if pos and not neg:
        return 1
    return 0


def scan_knowledge_graph(memory_store: Any, db_path: Path) -> dict[str, Any]:
    """Build Knowledge Graph links across verified lessons (`similar`, `complements`, `contradicts`)."""
    from router_memory import _tokenize_query

    lessons = memory_store.list_lessons(limit=200, status="verified")
    links_added = 0
    contradictions = 0
    now = time.time()
    with _SUITE_LOCK:
        with contextlib.closing(_connect(Path(db_path))) as conn:
            for i in range(len(lessons)):
                a = lessons[i]
                ta = str(a.get("title") or "")
                ba = f"{ta} {a.get('fix') or ''} {a.get('plain_summary') or ''}"
                toks_a = set(_tokenize_query(f"{ta} {a.get('tags') or ''}"))
                pol_a = _polarity(ba)
                for j in range(i + 1, len(lessons)):
                    b = lessons[j]
                    tb = str(b.get("title") or "")
                    bb = f"{tb} {b.get('fix') or ''} {b.get('plain_summary') or ''}"
                    toks_b = set(_tokenize_query(f"{tb} {b.get('tags') or ''}"))
                    if not toks_a or not toks_b:
                        continue
                    jaccard = len(toks_a & toks_b) / max(1, len(toks_a | toks_b))
                    sim = max(jaccard, difflib.SequenceMatcher(None, ta.lower(), tb.lower()).ratio())
                    if sim < 0.38:
                        continue
                    pol_b = _polarity(bb)
                    if pol_a != 0 and pol_b != 0 and pol_a != pol_b and sim >= 0.40:
                        rel = "contradicts"
                        note = "نفس الموضوع تقريباً بتوصيتين متعاكستين — راجع السياق قبل الدمج أو التطبيق التلقائي!"
                        contradictions += 1
                    elif sim >= 0.72:
                        rel = "similar"
                        note = "متشابهان جداً — يُفضّل دمجهما لتقوية ذاكرة Zimil."
                    else:
                        rel = "complements"
                        note = "درسان متكاملان في نفس المجال."
                    cur = conn.execute(
                        "INSERT OR IGNORE INTO lesson_relations (from_id, to_id, relation, score, note, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                        (int(a["id"]), int(b["id"]), rel, round(float(sim), 3), note, now),
                    )
                    links_added += int(cur.rowcount or 0)
            conn.commit()
    return {"ok": True, "links_added": links_added, "contradictions_found": contradictions, "items": list_knowledge_graph(db_path)}


def list_knowledge_graph(db_path: Path, limit: int = 80) -> list[dict[str, Any]]:
    with _SUITE_LOCK:
        with contextlib.closing(_connect(Path(db_path))) as conn:
            try:
                rows = conn.execute(
                    "SELECT * FROM lesson_relations ORDER BY CASE relation WHEN 'contradicts' THEN 0 WHEN 'similar' THEN 1 ELSE 2 END, score DESC LIMIT ?",
                    (max(1, min(200, int(limit))),),
                ).fetchall()
                return [dict(r) for r in rows]
            except Exception:
                return []


def find_local_brain_answer(query: str, memory_store: Any, db_path: Path) -> dict[str, Any] | None:
    """Zero-API-call ultra-fast recall (<5ms) when Zimil already holds a verified, contradiction-free answer."""
    from router_memory import _tokenize_query

    q = (query or "").strip()
    if len(q) < 6 or _SKIP_LOCAL_RE.search(q):
        return None
    q_toks = _tokenize_query(q)
    if len(q_toks) < 2:
        return None
    q_set = set(q_toks)

    # Check contradicting lesson IDs so we never blindly answer an ambiguous rule without an LLM!
    blocked_ids: set[int] = set()
    try:
        for rel in list_knowledge_graph(db_path, limit=200):
            if rel.get("relation") == "contradicts":
                blocked_ids.add(int(rel["from_id"]))
                blocked_ids.add(int(rel["to_id"]))
    except Exception:
        pass

    # 1) Exact / high-overlap match against verified lessons (confidence >= 0.90)
    hits = memory_store.search_lessons(q, limit=3, status="verified", count_use=False)
    for item in hits:
        lid = int(item.get("id") or 0)
        if lid in blocked_ids or float(item.get("confidence") or 0.0) < 0.90:
            continue
        t_toks = set(_tokenize_query(f"{item.get('title') or ''} {item.get('tags') or ''} {item.get('plain_summary') or ''}"))
        if not t_toks:
            continue
        coverage = len(q_set & t_toks) / max(1, len(q_set))
        title_sim = difflib.SequenceMatcher(None, q.lower(), str(item.get("title") or "").lower()).ratio()
        if coverage >= 0.72 or title_sim >= 0.78:
            # Record real reuse so Savings Meter increments!
            memory_store.search_lessons(q, limit=1, status="verified", count_use=True)
            plain = str(item.get("plain_summary") or "").strip()
            cause = str(item.get("root_cause") or "").strip()
            fix = str(item.get("fix") or "").strip()
            lines = [f"🧠 **من ذاكرة Zimil الموثّقة مباشرة (صفر API • أسرع استجابة):**\n"]
            if plain:
                lines.append(plain)
            if cause and cause != plain:
                lines.append(f"**السبب:** {cause}")
            if fix:
                lines.append(f"**الحل المؤكّد:** {fix}")
            lines.append(f"\n*(المرجع الداخلي: درس #{lid} — لو عاوز تحليل إضافي أو تحديث حي اكتب «ابحث من النت».)*")
            return {"kind": "lesson", "id": lid, "reply": "\n\n".join(lines)}

    # 2) High-overlap match against saved Playbooks
    for pb in list_playbooks(db_path, limit=40):
        pb_toks = set(_tokenize_query(f"{pb.get('title') or ''} {pb.get('triggers') or ''} {pb.get('domain') or ''}"))
        if not pb_toks:
            continue
        coverage = len(q_set & pb_toks) / max(1, len(q_set))
        title_sim = difflib.SequenceMatcher(None, q.lower(), str(pb.get("title") or "").lower()).ratio()
        if coverage >= 0.75 or title_sim >= 0.80:
            increment_playbook_use(db_path, int(pb["id"]))
            return {
                "kind": "playbook",
                "id": int(pb["id"]),
                "reply": f"📘 **من دفتر الوصفات المجربة (صفر API):** **{pb['title']}**\n\n{pb['steps']}",
            }
    return None


# ==== v2.3.3: Contextual Conflict Notes ("When to use A vs B"), Auto-Regression & Universal Platform Connectors ====
def set_relation_context(db_path: Path, rel_id: int, context_note: str) -> dict[str, Any] | None:
    clean = (context_note or "").strip()[:500]
    with _SUITE_LOCK:
        with contextlib.closing(_connect(Path(db_path))) as conn:
            conn.execute("UPDATE lesson_relations SET context_note = ? WHERE id = ?", (clean, int(rel_id)))
            conn.commit()
            row = conn.execute("SELECT * FROM lesson_relations WHERE id = ?", (int(rel_id),)).fetchone()
            return dict(row) if row else None


def save_regression_check(
    db_path: Path,
    title: str,
    query: str,
    must_contain: str = "",
    must_not_contain: str = "",
) -> dict[str, Any]:
    t = (title or "").strip()[:140]
    q = (query or "").strip()[:400]
    if not t or not q:
        raise ValueError("اكتب عنوان الاختبار والسؤال المرجعي.")
    now = time.time()
    with _SUITE_LOCK:
        with contextlib.closing(_connect(Path(db_path))) as conn:
            cur = conn.execute(
                "INSERT INTO regression_checks (title, query, must_contain, must_not_contain, created_at) VALUES (?, ?, ?, ?, ?)",
                (t, q, (must_contain or "").strip()[:300], (must_not_contain or "").strip()[:300], now),
            )
            conn.commit()
            rid = int(cur.lastrowid or 0)
            row = conn.execute("SELECT * FROM regression_checks WHERE id = ?", (rid,)).fetchone()
            return dict(row)


def list_regression_checks(db_path: Path, limit: int = 50) -> list[dict[str, Any]]:
    with _SUITE_LOCK:
        with contextlib.closing(_connect(Path(db_path))) as conn:
            try:
                rows = conn.execute(
                    "SELECT * FROM regression_checks ORDER BY created_at DESC LIMIT ?",
                    (max(1, min(200, int(limit))),),
                ).fetchall()
                return [dict(r) for r in rows]
            except Exception:
                return []


def run_regression_checks(db_path: Path, memory_store: Any) -> dict[str, Any]:
    """Re-verify saved Auto-Regression checks against Zimil's current local brain (zero API)."""
    checks = list_regression_checks(db_path, 100)
    passed = 0
    failed = 0
    details: list[dict[str, Any]] = []
    now = time.time()
    for ch in checks:
        hit = find_local_brain_answer(ch["query"], memory_store, db_path)
        text = (hit or {}).get("reply") or ""
        mc = (ch.get("must_contain") or "").strip().lower()
        mnc = (ch.get("must_not_contain") or "").strip().lower()
        ok = bool(hit)
        if ok and mc:
            ok = all(tok.strip() in text.lower() for tok in mc.split(",") if tok.strip())
        if ok and mnc:
            ok = all(tok.strip() not in text.lower() for tok in mnc.split(",") if tok.strip())
        status = "pass" if ok else "fail"
        if ok:
            passed += 1
        else:
            failed += 1
        details.append({"id": ch["id"], "title": ch["title"], "status": status, "matched_source": (hit or {}).get("kind") or "miss"})
        with _SUITE_LOCK:
            with contextlib.closing(_connect(Path(db_path))) as conn:
                conn.execute("UPDATE regression_checks SET last_status = ?, last_run_at = ? WHERE id = ?", (status, now, int(ch["id"])))
                conn.commit()
    return {"ok": True, "total": len(checks), "passed": passed, "failed": failed, "details": details}


PLATFORM_CONNECTOR_BLUEPRINTS: list[dict[str, Any]] = [
    {"id": "github", "name": "GitHub", "env_key": "GITHUB_TOKEN", "scopes": "repo (أو Fine-grained Read/PR فقط)", "url": "https://github.com/settings/tokens", "capabilities": "قراءة المستودعات، فتح PR، قراءة/إنشاء Issues", "steps": "1) أنشئ Fine-grained Token. 2) اختر المستودع فقط بأقل صلاحية. 3) أضف GITHUB_TOKEN في .env ثم اختبر من تبويب الوكلاء/المستودع."},
    {"id": "gdrive", "name": "Google Drive & Docs", "env_key": "rclone remote: gdrive", "scopes": "drive (OAuth عبر المتصفح)", "url": "https://drive.google.com", "capabilities": "نسخ احتياطي، قراءة ورفع مستندات وملفات", "steps": "1) نفّذ rclone config في Termux. 2) اختر n ← الاسم gdrive ← النوع drive. 3) سجّل الدخول من المتصفح."},
    {"id": "cloudflare", "name": "Cloudflare", "env_key": "CLOUDFLARE_API_TOKEN", "scopes": "Workers / Pages / DNS Read (محدود)", "url": "https://dash.cloudflare.com/profile/api-tokens", "capabilities": "ربط Workers، صفحات Pages، فحص DNS، نماذج Workers AI", "steps": "1) Create Custom Token. 2) حدد الحساب والدومين فقط. 3) ضعه في .env ولا ترفعه على GitHub."},
    {"id": "notion", "name": "Notion", "env_key": "NOTION_API_KEY", "scopes": "Read/Update content (للصفحات المشاركة فقط)", "url": "https://www.notion.so/my-integrations", "capabilities": "قراءة وتحديث صفحات وملاحظات وقواعد بيانات Notion", "steps": "1) أنشئ Internal Integration. 2) شارك الصفحة المطلوبة معها فقط. 3) احفظ NOTION_API_KEY في .env."},
    {"id": "telegram", "name": "Telegram Bot", "env_key": "TELEGRAM_BOT_TOKEN", "scopes": "BotFather token", "url": "https://t.me/BotFather", "capabilities": "إرسال تنبيهات، استقبال أوامر المالك عبر بوت خاص", "steps": "1) افتح @BotFather ← /newbot. 2) انسخ التوكن إلى TELEGRAM_BOT_TOKEN في .env. 3) قيّد البوت على Chat ID الخاص بك فقط."},
    {"id": "discord", "name": "Discord Bot / Webhook", "env_key": "DISCORD_WEBHOOK_URL", "scopes": "Webhook أو Bot محدود القنوات", "url": "https://discord.com/developers/applications", "capabilities": "قراءة وإرسال إشعارات أو ملخصات للقنوات", "steps": "1) أنشئ Webhook لقناة واحدة أو Bot بصلاحيات محدودة. 2) احفظ الرابط في .env."},
    {"id": "slack", "name": "Slack", "env_key": "SLACK_BOT_TOKEN", "scopes": "channels:read, chat:write", "url": "https://api.slack.com/apps", "capabilities": "إشعارات وتحديثات فرق العمل", "steps": "1) أنشئ Slack App. 2) فعّل أقل صلاحيات. 3) ضع Bot Token في .env."},
    {"id": "gmail", "name": "Gmail (App Password / OAuth)", "env_key": "GMAIL_APP_PASSWORD", "scopes": "App Password مع 2FA أو Google OAuth", "url": "https://myaccount.google.com/apppasswords", "capabilities": "قراءة وفرز الرسائل أو إرسال تنبيهات", "steps": "1) فعّل التحقق بخطوتين. 2) أنشئ App Password (ممنوع الباسورد الرئيسي!). 3) خزّنه في .env."},
    {"id": "supabase", "name": "Supabase", "env_key": "SUPABASE_URL / SUPABASE_ANON_KEY", "scopes": "Anon key + RLS مفعّل", "url": "https://supabase.com/dashboard", "capabilities": "قاعدة بيانات PostgreSQL ومصادقة وتخزين ملفات", "steps": "1) فعّل Row Level Security دائماً. 2) اربط المشروع بـ URL والمفتاح المناسب في .env."},
    {"id": "firebase", "name": "Firebase", "env_key": "FIREBASE_PROJECT_ID", "scopes": "Security Rules مقيّدة", "url": "https://console.firebase.google.com", "capabilities": "Firestore، Auth، Hosting، Push notifications", "steps": "1) استخدم قواعد أمان مقيدة للمالك/المستخدم. 2) خزّن الإعدادات الحساسة في .env فقط."},
    {"id": "vercel", "name": "Vercel", "env_key": "VERCEL_TOKEN", "scopes": "Scoped project token", "url": "https://vercel.com/account/tokens", "capabilities": "متابعة النشر واللوجات ومتغيرات البيئة", "steps": "1) أنشئ Token محدود لمشروع واحد. 2) ضعه في VERCEL_TOKEN بـ .env."},
    {"id": "wordpress", "name": "WordPress REST API", "env_key": "WP_APP_PASSWORD", "scopes": "Application Password لدور مقيّد", "url": "https://wordpress.org/documentation/", "capabilities": "إنشاء مسودات مقالات وقراءة وتعديل الصفحات", "steps": "1) من لوحة المستخدمين أنشئ Application Password. 2) ابدأ بمسودات (Drafts) قبل النشر التلقائي."},
    {"id": "youtube", "name": "YouTube Data API", "env_key": "YOUTUBE_API_KEY", "scopes": "youtube.readonly", "url": "https://console.cloud.google.com/apis/library/youtube.googleapis.com", "capabilities": "البحث وجلب تفاصيل القنوات والفيديوهات والتعليقات", "steps": "1) فعّل YouTube Data API v3 مجاناً. 2) أنشئ مفتاح API مقيّد واحفظه في .env."},
    {"id": "shopify", "name": "Shopify", "env_key": "SHOPIFY_ADMIN_TOKEN", "scopes": "read_products, read_orders", "url": "https://admin.shopify.com", "capabilities": "قراءة المنتجات والطلبات وتحديث المخزون", "steps": "1) أنشئ Custom App بصلاحيات قراءة أولاً. 2) خزّن التوكن في .env."},
    {"id": "stripe", "name": "Stripe", "env_key": "STRIPE_RESTRICTED_KEY", "scopes": "Restricted key (Read-only أولاً)", "url": "https://dashboard.stripe.com/apikeys", "capabilities": "متابعة المدفوعات والفواتير (قراءة آمنة)", "steps": "1) استخدم Restricted Key وليس Secret Key الكامل. 2) ابدأ دائماً بوضع Test Mode."},
]


def get_connector_guide(query: str = "") -> dict[str, Any]:
    q = (query or "").strip().lower()
    if not q:
        return {"ok": True, "exact": False, "items": PLATFORM_CONNECTOR_BLUEPRINTS}
    matches = [
        p for p in PLATFORM_CONNECTOR_BLUEPRINTS
        if q in p["id"] or q in p["name"].lower() or q in p["capabilities"].lower()
    ]
    if matches:
        return {"ok": True, "exact": True, "items": matches}
    safe_env = re.sub(r"[^A-Z0-9]+", "_", q.upper()).strip("_")[:24] or "CUSTOM"
    return {
        "ok": True,
        "exact": False,
        "items": [{
            "id": "custom",
            "name": f"ربط مخصّص: {query.strip()[:60]}",
            "env_key": f"{safe_env}_API_TOKEN",
            "scopes": "أقل صلاحيات (Read-First قبل التعديل)",
            "url": "",
            "capabilities": "قراءة وجلب بيانات وتعديل بموافقتك بعد إضافة التوكن",
            "steps": (
                f"1) افتح إعدادات المطور/API داخل منصة ({query.strip()[:40]}).\n"
                f"2) أنشئ API Token / OAuth (ممنوع كلمة السر الخام!) بصلاحية قراءة فقط أولاً.\n"
                f"3) أضفه في ملف .env باسم {safe_env}_API_TOKEN (لن يُرفع على GitHub أبداً).\n"
                f"4) ارجع هنا وقل لـ Zimil: «اختبر ربط {query.strip()[:40]}» ليبني جسر الأداة ويجربها."
            ),
        }],
    }


# ==== v2.3.4: Live Drift Guard, 13-Agent Leaderboard & Multi-Voice Catalog ====
_DRIFT_TOPIC_RE = re.compile(
    r"(gemini|gpt|claude|llama|mistral|groq|openrouter|cloudflare|api|pricing|price|free tier|version|release|deprecated|نموذج|إصدار|سعر|تسعير|مجاني|باقة|محدث|تحديث)",
    re.I,
)


def check_memory_drift(memory_store: Any, max_age_days: int = 14) -> dict[str, Any]:
    """Scan verified lessons for fast-changing topics that may need fresh web re-verification."""
    now = time.time()
    cutoff = max(1, int(max_age_days)) * 86400
    items: list[dict[str, Any]] = []
    for row in memory_store.list_lessons(limit=200, status="verified"):
        blob = f"{row.get('title') or ''} {row.get('tags') or ''} {row.get('plain_summary') or ''}"
        if not _DRIFT_TOPIC_RE.search(blob):
            continue
        ref_ts = max(float(row.get("reviewed_at") or 0.0), float(row.get("created_at") or 0.0))
        age_days = round((now - ref_ts) / 86400.0, 1) if ref_ts else 999.0
        if (now - ref_ts) >= cutoff:
            items.append({
                "id": int(row["id"]),
                "title": str(row.get("title") or "")[:90],
                "age_days": age_days,
                "reason": "موضوع تقني سريع التغيّر — مرّ عليه أكثر من أسبوعين بدون مراجعة حية.",
                "status": "needs_refresh",
            })
    return {"ok": True, "max_age_days": max_age_days, "flagged_count": len(items), "items": items}


def record_agent_attempt(db_path: Path, agent_id: str, ok_first_try: bool, attempts: int = 1, task_kind: str = "general") -> dict[str, Any]:
    aid = (agent_id or "bashmodeer").strip()[:40]
    att = max(1, min(10, int(attempts or 1)))
    now = time.time()
    with _SUITE_LOCK:
        with contextlib.closing(_connect(Path(db_path))) as conn:
            conn.execute(
                "INSERT INTO agent_attempts (agent_id, ok_first_try, attempts, task_kind, created_at) VALUES (?, ?, ?, ?, ?)",
                (aid, 1 if ok_first_try else 0, att, (task_kind or "general").strip()[:40], now),
            )
            conn.commit()
    return {"ok": True, "agent_id": aid, "ok_first_try": bool(ok_first_try), "attempts": att}


def get_agent_leaderboard(db_path: Path) -> dict[str, Any]:
    from agents import AGENT_ROSTER

    stats: dict[str, dict[str, Any]] = {}
    with _SUITE_LOCK:
        with contextlib.closing(_connect(Path(db_path))) as conn:
            try:
                rows = conn.execute(
                    """
                    SELECT agent_id,
                           COUNT(*) AS total,
                           SUM(ok_first_try) AS first_ok,
                           AVG(attempts) AS avg_attempts
                    FROM agent_attempts
                    GROUP BY agent_id
                    """
                ).fetchall()
                for r in rows:
                    stats[str(r["agent_id"])] = {
                        "total": int(r["total"] or 0),
                        "first_ok": int(r["first_ok"] or 0),
                        "avg_attempts": round(float(r["avg_attempts"] or 1.0), 2),
                    }
            except Exception:
                pass
    board: list[dict[str, Any]] = []
    for ag in AGENT_ROSTER:
        aid = str(ag.get("id") or "")
        st = stats.get(aid) or {"total": 0, "first_ok": 0, "avg_attempts": 0.0}
        rate = round((st["first_ok"] / st["total"]) * 100, 1) if st["total"] else 100.0
        needs_hr = st["total"] >= 2 and rate < 85.0
        board.append({
            "id": aid,
            "name": str(ag.get("name_ar") or ag.get("name") or aid),
            "role": str(ag.get("role") or ""),
            "total": st["total"],
            "first_try_rate": rate,
            "avg_attempts": st["avg_attempts"],
            "needs_hr_coaching": needs_hr,
        })
    board.sort(key=lambda x: (x["total"] == 0, x["first_try_rate"]))
    coaching_queue = [b["name"] for b in board if b["needs_hr_coaching"]]
    return {"ok": True, "items": board, "coaching_queue": coaching_queue}


VOICE_PRESET_CATALOG: list[dict[str, Any]] = [
    {"id": "ar-eg-salma", "name": "سلمى (مصري — نسائي)", "gender": "female", "lang": "ar-EG", "engine": "browser/edge-tts", "zero_api": True},
    {"id": "ar-eg-shakir", "name": "شاكر (مصري — رجالي)", "gender": "male", "lang": "ar-EG", "engine": "browser/edge-tts", "zero_api": True},
    {"id": "ar-sa-zariyah", "name": "زارية (فصحى حديثة — نسائي)", "gender": "female", "lang": "ar-SA", "engine": "browser/edge-tts", "zero_api": True},
    {"id": "ar-sa-hamed", "name": "حامد (فصحى حديثة — رجالي)", "gender": "male", "lang": "ar-SA", "engine": "browser/edge-tts", "zero_api": True},
    {"id": "en-us-aria", "name": "Aria (English — Female)", "gender": "female", "lang": "en-US", "engine": "browser/edge-tts", "zero_api": True},
    {"id": "en-us-guy", "name": "Guy (English — Male)", "gender": "male", "lang": "en-US", "engine": "browser/edge-tts", "zero_api": True},
    {"id": "sherpa-onnx-selfhost", "name": "Sherpa-ONNX (صوتك الخاص مفتوح المصدر على سيرفر سحابي مجاني)", "gender": "custom", "lang": "multi", "engine": "sherpa-onnx", "zero_api": True},
]


# ==== v2.3.5: Ask My PDFs/Docs, Smart Routines, Telegram Daily Digest, Arena Compare & Zimil Templates ====
def _chunk_text(text: str, size: int = 550, overlap: int = 80) -> list[str]:
    clean = re.sub(r"\r\n?", "\n", text or "").strip()
    if not clean:
        return []
    chunks: list[str] = []
    pos = 0
    while pos < len(clean) and len(chunks) < 120:
        end = min(len(clean), pos + size)
        seg = clean[pos:end].strip()
        if seg:
            chunks.append(seg)
        if end >= len(clean):
            break
        pos = max(pos + 1, end - overlap)
    return chunks


def index_personal_doc(db_path: Path, doc_name: str, content: str) -> dict[str, Any]:
    name = (doc_name or "").strip()[:120]
    chunks = _chunk_text(content)
    if not name or not chunks:
        raise ValueError("اكتب اسم الملف ومحتواه النصي أولاً.")
    now = time.time()
    with _SUITE_LOCK:
        with contextlib.closing(_connect(Path(db_path))) as conn:
            conn.execute("DELETE FROM doc_chunks WHERE lower(doc_name) = lower(?)", (name,))
            for i, ch in enumerate(chunks):
                conn.execute(
                    "INSERT INTO doc_chunks (doc_name, chunk_index, content, created_at) VALUES (?, ?, ?, ?)",
                    (name, i, ch, now),
                )
            conn.commit()
    return {"ok": True, "doc_name": name, "chunks_indexed": len(chunks)}


def list_personal_docs(db_path: Path) -> list[dict[str, Any]]:
    with _SUITE_LOCK:
        with contextlib.closing(_connect(Path(db_path))) as conn:
            try:
                rows = conn.execute(
                    "SELECT doc_name, COUNT(*) AS chunks, MAX(created_at) AS updated_at FROM doc_chunks GROUP BY doc_name ORDER BY updated_at DESC"
                ).fetchall()
                return [dict(r) for r in rows]
            except Exception:
                return []


def delete_personal_doc(db_path: Path, doc_name: str) -> bool:
    with _SUITE_LOCK:
        with contextlib.closing(_connect(Path(db_path))) as conn:
            cur = conn.execute("DELETE FROM doc_chunks WHERE lower(doc_name) = lower(?)", ((doc_name or "").strip(),))
            conn.commit()
            return bool(cur.rowcount)


def ask_personal_docs(db_path: Path, query: str, limit: int = 3) -> dict[str, Any]:
    """Zero-API local search across indexed PDFs/Word/notes/contracts."""
    from router_memory import _tokenize_query

    q_toks = set(_tokenize_query(query or ""))
    if not q_toks:
        return {"ok": True, "hits": [], "reply": "اكتب سؤالاً واضحاً للبحث داخل ملفاتك."}
    with _SUITE_LOCK:
        with contextlib.closing(_connect(Path(db_path))) as conn:
            rows = conn.execute("SELECT doc_name, chunk_index, content FROM doc_chunks LIMIT 500").fetchall()
    scored: list[tuple[float, dict[str, Any]]] = []
    for r in rows:
        txt = str(r["content"] or "")
        t_toks = set(_tokenize_query(txt))
        overlap = len(q_toks & t_toks)
        if overlap <= 0:
            continue
        score = overlap / max(1, len(q_toks))
        scored.append((score, {"doc_name": r["doc_name"], "chunk_index": int(r["chunk_index"]), "score": round(score, 3), "excerpt": txt[:420]}))
    scored.sort(key=lambda x: x[0], reverse=True)
    hits = [x[1] for x in scored[: max(1, min(6, int(limit)))]]
    if not hits:
        return {"ok": True, "hits": [], "reply": "لم أجد فقرة مطابقة داخل ملفاتك المفهرسة."}
    reply = "🧾 **من ملفاتك المحلية مباشرة (صفر API):**\n\n" + "\n\n".join(
        f"• **{h['doc_name']}** (فقرة #{h['chunk_index'] + 1} — {int(h['score'] * 100)}%):\n{h['excerpt']}" for h in hits
    )
    return {"ok": True, "hits": hits, "reply": reply}


_DEFAULT_ROUTINES = [
    ("فحص صحة شامل أسبوعي", "health_full", "كل أسبوع"),
    ("مراجعة وتجديد الذاكرة (Drift + Graph)", "memory_refresh", "كل أسبوعين"),
]


def _ensure_default_routines(db_path: Path) -> None:
    with _SUITE_LOCK:
        with contextlib.closing(_connect(Path(db_path))) as conn:
            cnt = int(conn.execute("SELECT COUNT(*) FROM smart_routines").fetchone()[0] or 0)
            if cnt == 0:
                now = time.time()
                for t, ak, sh in _DEFAULT_ROUTINES:
                    conn.execute(
                        "INSERT INTO smart_routines (title, action_kind, schedule_hint, created_at) VALUES (?, ?, ?, ?)",
                        (t, ak, sh, now),
                    )
                conn.commit()


def list_routines(db_path: Path) -> list[dict[str, Any]]:
    _ensure_default_routines(db_path)
    with _SUITE_LOCK:
        with contextlib.closing(_connect(Path(db_path))) as conn:
            rows = conn.execute("SELECT * FROM smart_routines ORDER BY id ASC").fetchall()
            return [dict(r) for r in rows]


def save_routine(db_path: Path, title: str, action_kind: str = "health_full", schedule_hint: str = "أسبوعي") -> dict[str, Any]:
    t = (title or "").strip()[:120]
    ak = action_kind if action_kind in ("health_full", "memory_refresh", "regression") else "health_full"
    if not t:
        raise ValueError("اكتب اسم البروتوكول أولاً.")
    now = time.time()
    with _SUITE_LOCK:
        with contextlib.closing(_connect(Path(db_path))) as conn:
            cur = conn.execute(
                "INSERT INTO smart_routines (title, action_kind, schedule_hint, created_at) VALUES (?, ?, ?, ?)",
                (t, ak, (schedule_hint or "أسبوعي").strip()[:50], now),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM smart_routines WHERE id = ?", (int(cur.lastrowid or 0),)).fetchone()
            return dict(row)


def delete_routine(db_path: Path, routine_id: int) -> bool:
    with _SUITE_LOCK:
        with contextlib.closing(_connect(Path(db_path))) as conn:
            cur = conn.execute("DELETE FROM smart_routines WHERE id = ?", (int(routine_id),))
            conn.commit()
            return bool(cur.rowcount)


def run_routine(db_path: Path, memory_store: Any, routine_id: int) -> dict[str, Any] | None:
    _ensure_default_routines(db_path)
    with _SUITE_LOCK:
        with contextlib.closing(_connect(Path(db_path))) as conn:
            row = conn.execute("SELECT * FROM smart_routines WHERE id = ?", (int(routine_id),)).fetchone()
    if not row:
        return None
    ak = str(row["action_kind"])
    parts: list[str] = []
    if ak in ("health_full", "memory_refresh"):
        gr = scan_knowledge_graph(memory_store, db_path)
        dr = check_memory_drift(memory_store, 14)
        parts.append(f"خريطة المعرفة: {gr['links_added']} روابط جديدة / {gr['contradictions_found']} تعارض")
        parts.append(f"رادار التحديث: {dr['flagged_count']} درس يحتاج تجديد")
    if ak in ("health_full", "regression"):
        rg = run_regression_checks(db_path, memory_store)
        parts.append(f"اختبارات عدم التكرار: {rg['passed']}/{rg['total']}")
    sav = compute_quota_savings(memory_store, db_path)
    parts.append(f"توفير API: {sav['estimated_api_calls_saved']} استدعاء")
    summary = " • ".join(parts)
    now = time.time()
    with _SUITE_LOCK:
        with contextlib.closing(_connect(Path(db_path))) as conn:
            conn.execute("UPDATE smart_routines SET last_run_at = ?, last_summary = ? WHERE id = ?", (now, summary, int(routine_id)))
            conn.commit()
    return {"ok": True, "id": int(routine_id), "title": str(row["title"]), "summary": summary, "ran_at": now}


def build_daily_digest_text(memory_store: Any, db_path: Path) -> str:
    sav = compute_quota_savings(memory_store, db_path)
    dr = check_memory_drift(memory_store, 14)
    lb = get_agent_leaderboard(db_path)
    docs = list_personal_docs(db_path)
    coach = ", ".join(lb["coaching_queue"]) if lb["coaching_queue"] else "الجميع ممتاز"
    return (
        "📊 ملخص Zimil Ai اليومي\n"
        f"• دروس موثّقة: {sav['verified_lessons']} | وصفات مجربة: {sav['playbooks_count']}\n"
        f"• ملفات مفهرسة محلياً: {len(docs)}\n"
        f"• استدعاءات API موفّرة: {sav['estimated_api_calls_saved']} (~{sav['estimated_tokens_saved']} توكن)\n"
        f"• دروس تحتاج تحديث (>14 يوم): {dr['flagged_count']}\n"
        f"• وكلاء يُحوّلون للتدريب (HR أفندي): {coach}"
    )


def send_telegram_digest(memory_store: Any, db_path: Path) -> dict[str, Any]:
    import os as _os
    import urllib.request

    text = build_daily_digest_text(memory_store, db_path)
    token = (_os.environ.get("TELEGRAM_BOT_TOKEN") or "").strip()
    chat_id = (_os.environ.get("TELEGRAM_CHAT_ID") or "").strip()
    if not token or not chat_id:
        return {
            "ok": False,
            "configured": False,
            "preview": text,
            "error": "أضف TELEGRAM_BOT_TOKEN و TELEGRAM_CHAT_ID في ملف .env لتفعيل الإرسال التلقائي.",
        }
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data=json.dumps({"chat_id": chat_id, "text": text}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            ok = 200 <= resp.status < 300
        return {"ok": ok, "configured": True, "preview": text}
    except Exception as exc:
        return {"ok": False, "configured": True, "preview": text, "error": str(exc)[:200]}


def run_arena_compare(prompt: str, router: Any, user_id: str = "owner") -> dict[str, Any]:
    """Compare local Zimil brain vs primary live router (or strategy B) with مرصاد scoring."""
    from tools.registry import ToolContext

    q = (prompt or "").strip()
    if not q:
        raise ValueError("اكتب السؤال المراد مقارنته أولاً.")
    t0 = time.time()
    local_hit = find_local_brain_answer(q, router.memory, router.memory.db_path)
    t_local = int((time.time() - t0) * 1000)

    t1 = time.time()
    ctx = ToolContext(source="web", allow_write=False, user_id=user_id, user_role="user", session_repo="")
    live_res = router.generate([{"role": "user", "content": q}], q, ctx, allow_cache=False)
    t_live = int((time.time() - t1) * 1000)

    cand_a = {
        "name": "ذاكرة Zimil المحلية (0 API)",
        "reply": (local_hit or {}).get("reply") or "لا يوجد تطابق موثّق كافٍ في الذاكرة المحلية لهذا السؤال.",
        "latency_ms": t_local,
        "has_answer": bool(local_hit),
    }
    cand_b = {
        "name": f"المحرك الأساسي ({live_res.get('model') or 'router'})",
        "reply": str(live_res.get("reply") or ""),
        "latency_ms": t_live,
        "has_answer": bool(live_res.get("reply")),
    }
    winner = cand_a["name"] if (cand_a["has_answer"] and t_local <= t_live) else cand_b["name"]
    return {"ok": True, "winner": winner, "candidates": [cand_a, cand_b], "judge": "مرصاد"}


ZIMIL_TEMPLATES: list[dict[str, str]] = [
    {"id": "cv", "title": "سيرة ذاتية (CV) احترافية", "category": "عمل", "prompt": "ساعدني أكتب سيرة ذاتية (CV) عصرية ومتوافقة مع أنظمة ATS باللغة العربية والإنجليزية بناءً على مهاراتي اللي هكتبها لك الآن."},
    {"id": "budget", "title": "ميزانية شهرية وجدول Excel", "category": "مال", "prompt": "صمم لي خطة ميزانية شهرية منظمة مع معادلات Excel/Google Sheets لحساب المصاريف والادخار."},
    {"id": "marketing", "title": "خطة تسويق وتسعير مشروع صغير", "category": "بيزنس", "prompt": "اعمل لي خطة تسويق عملية لـ 30 يوم ونصائح تسعير واضحة لمشروعي الصغير بأقل تكلفة."},
    {"id": "contract", "title": "تبسيط ومراجعة بنود عقد", "category": "مستندات", "prompt": "اشرح لي بنود العقد ده بالعامية المصرية البسيطة وحدد أي بنود محتاجة انتباه (توضيح عام وليس استشارة قانونية)."},
    {"id": "travel", "title": "خطة سفر وميزانية يوم بيوم", "category": "سفر", "prompt": "رتب لي خطة سفر كاملة وميزانية تقديرية يوم بيوم وقائمة تجهيزات ضرورية."},
    {"id": "study", "title": "مذاكرة وبطاقات مراجعة + اختبار", "category": "تعليم", "prompt": "حول الدرس ده لملخص سهل وبطاقات مراجعة (Flashcards) واختبار تدريبي تفاعلي قصير."},
    {"id": "landing", "title": "موقع هبوط حديث على Cloudflare", "category": "برمجة", "prompt": "صمم لي صفحة هبوط عصرية سريعة ومتجاوبة مع الموبايل جاهزة للنشر على Cloudflare Pages."},
    {"id": "game3d", "title": "فكرة وكود لعبة 3D بـ Three.js", "category": "3D وألعاب", "prompt": "ابني لي لعبة 3D خفيفة وسلسة للموبايل باستخدام Three.js وإضاءة حديثة وتحكم لمس سهل."},
]

