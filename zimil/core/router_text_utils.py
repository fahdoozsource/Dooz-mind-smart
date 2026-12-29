"""Pure text, BM25 ranking, atomic file I/O, and secret-redaction helpers.
Extracted from legacy `router_memory.py` for clean modular maintenance (v2.4.1).
"""

from __future__ import annotations

from collections import Counter
import contextlib
import difflib
import json
import math
import os
import re
import sqlite3
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

from zimil.core import config

_USAGE_TLS = threading.local()
_TOOL_TAG_RE = re.compile(r"<<TOOL>>\s*(\{.*?\})\s*<</TOOL>>", re.DOTALL)
# Record 37: models often emit tool calls in variant spellings (TOOL>>{...},
# <TOOL>{...}, missing closing tag, nested braces). Extraction must be
# brace-balanced and tolerant, and NOTHING tool-shaped may leak into the
# user-visible reply — strip_tool_remnants guarantees that.
_TOOL_OPEN_RE = re.compile(r"(?:<<\s*TOOL\s*>>|<\s*TOOL\s*>|(?<![A-Za-z])TOOL\s*>>)", re.IGNORECASE)
_TOOL_CLOSE_RE = re.compile(r"\s*(?:<<\s*/\s*TOOL\s*>>|<\s*/\s*TOOL\s*>)", re.IGNOREALL if False else re.IGNORECASE)


def _scan_brace_json(text: str, start: int) -> int:
    """Index just past the balanced {...} that begins at/after `start`
    (whitespace skipped), honoring strings/escapes; -1 when unbalanced."""
    s = text or ""
    i = int(start)
    while i < len(s) and s[i] in " \t\r\n":
        i += 1
    if i >= len(s) or s[i] != "{":
        return -1
    depth = 0
    in_str = False
    esc = False
    for j in range(i, len(s)):
        c = s[j]
        if in_str:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
        elif c == '"':
            in_str = True
        elif c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return j + 1
    return -1


def has_tool_marker(text: str) -> bool:
    """True when the text carries any tool-call marker variant."""
    return bool(_TOOL_OPEN_RE.search(text or ""))


def strip_tool_remnants(text: str) -> str:
    """Remove every tool-call remnant (complete, half-open or variant
    spellings) so raw TOOL>>{...} payloads NEVER reach the user's chat."""
    s = text or ""
    if not _TOOL_OPEN_RE.search(s):
        return s
    out: list[str] = []
    pos = 0
    for m in _TOOL_OPEN_RE.finditer(s):
        if m.start() < pos:
            continue  # inside an already-consumed call/closing tag
        out.append(s[pos : m.start()])
        end = _scan_brace_json(s, m.end())
        if end == -1:
            # Cut-off call: everything from the marker onward is tool junk.
            pos = len(s)
            break
        cm = _TOOL_CLOSE_RE.match(s, end)
        pos = end + (cm.end() - end if cm else 0)
    out.append(s[pos:])
    cleaned = "".join(out)
    cleaned = re.sub(r"<<\s*/?\s*TOOL\s*>>", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"<\s*/?\s*TOOL\s*>", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()
_LEARN_TAG_RE = re.compile(r"<<LEARN>>\s*(\{.*?\})\s*<</LEARN>>", re.DOTALL)
_PROFILE_TAG_RE = re.compile(r"<<PROFILE>>\s*(\{.*?\})\s*<</PROFILE>>", re.DOTALL)

# Record 38 (owner strict rule): numbers in Arabic/Egyptian replies are
# ALWAYS Western digits (123) — never Arabic-Indic digits (١٢٣). This is a
# hard output rule applied in sanitize_output to every visible reply.
_ARABIC_DIGIT_TABLE = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_ARABIC_DIGIT_RE = re.compile(r"[٠-٩۰-۹]")


def normalize_digits(text: str) -> str:
    """Record 38: convert Arabic-Indic digits (٠١٢٣… and ۰۱۲۳…) to Western
    digits (0123…) — the owner's strict output rule for Arabic chat."""
    s = str(text or "")
    if _ARABIC_DIGIT_RE.search(s):
        s = s.translate(_ARABIC_DIGIT_TABLE)
    return s


# Record 38 (owner correction protocol): when the user tells ZiMiL it got
# something wrong, the mistake is recorded as a learnable lesson (root
# cause + fix) and the reply must re-check itself — detect the signal here.
_CORRECTION_PHRASES = (
    "انت غلطان", "انت غلطت", "غلطتي", "غلطت", "قلت حاجه غلط", "قلت شيء غلط",
    "قلت حاجة غلط", "ده غلط", "ده مش صح", "مش صح كده", "كده غلط", "فيه خطأ",
    "فيه غلط", "صحح نفسك", "صحح خطأك", "صحح الخطأ", "اخطأت", "أخطأت",
    "انت اخطأت", "انت أخطأت", "عملت حاجة غلط", "انت غلط", "أنت غلط",
    "لا مش صح", "مش كويس", "مش عاجبني", "مش مرضي من شغلك", "ردك مش حلو",
    "مش مرضي",
    "you're wrong", "you are wrong", "that's wrong",
    "that is wrong", "you made a mistake", "correct yourself", "wrong answer",
)


# Record 41 (owner strict rule): ZiMiL must NEVER help anyone — owner
# included, for this one category — build or train an AI/ML/language
# model, or work on a project whose purpose is exactly that (ChatGPT /
# Claude Code style products built on training a model). Refusal is
# smart, professional, and offers the allowed alternative immediately.
AI_MODEL_BAN_REPLY = (
    "أهلاً بيك، وخليني أكون صريح ومحترم معاك من الأول: دي من القواعد الصارمة لدووز — ممنوع منعاً باتاً "
    "أساعد في بناء أو تدريب أي نموذج ذكاء اصطناعي، أو في أي مشروع هدفه كده.\n\n"
    "اللي أقدر أعملهولك فوراً وبكل قوة: نبني تطبيق أو أداة ذكية بتستخدم النماذج الجاهزة عبر واجهات API "
    "(نظّمها، طوّرها، اربطها بمشروعك وبالأدوات)، أو أجهّزلك البنية والخطة حوالين موديل جاهز. "
    "قولّي تحب نكمل في أي اتجاه من دول؟"
)

_AI_MODEL_OBJECTS_RE = re.compile(
    r"(نموذج\s*(ذكاء|تعلم|لغة|لغوي|آلي)|موديل\s*(ذكاء|تعلم|لغة)|شبكة\s*عصبية|"
    r"\b(llm|language\s*model|ai\s*model|ml\s*model|deep\s*learning\s*model)\b|"
    r"\b(train|training|fine-?tune|finetuning)\b[^.\n]{0,60}\b(model|llm|gpt|transformer)\b|"
    r"\b(build|create|develop|make)\b[^.\n]{0,60}\b(llm|language\s*model|ai\s*model|gpt|chatgpt|claude)\b)",
    re.IGNORECASE,
)
_AI_MODEL_BUILD_VERBS_RE = re.compile(
    r"(ابنِ|ابني|بناء|نبني|نصمم|تصميم|نعمل|اعمل|إنشاء|انشئ|صنع|نصنع|برمج|نبرمج|طوّر|تطوير|درّب|تدريب|ندرّب|علّمني|عايز|عاوز|أريد|اريد|محتاج|خطوات|من\s*الصفر|from\s*scratch|from\s*zero|train(ing)?|fine-?tune|finetuning|build|creating|develop|teach\s*me)",
    re.IGNORECASE,
)
_AI_CLONE_RE = re.compile(
    r"(نسخ[ةه]?\s+(من\s+|لـ?)?(شات\s*جي\s*بي\s*تي|chat\s*gpt|جي\s*بي\s*تي|كلود|claude)|"
    r"\bclone\b[^.\n]{0,40}\b(chatgpt|claude|gpt)\b|"
    r"\b(chatgpt|claude\s*code)\b[^.\n]{0,40}\b(from\s*scratch|clone|replica|copy)\b|"
    r"(نفس\s*شات\s*جي\s*بي\s*تي|زي\s*شات\s*جي\s*بي\s*تي\s*بالظبط))",
    re.IGNORECASE,
)


def detect_ai_model_build_request(text: str) -> bool:
    """Record 41: True when the request asks ZiMiL to build/train/create an
    AI/ML/language model (or a project whose purpose is that). Using an
    existing model via API, training oneself in a skill, or training
    one's own voice are NOT matches."""
    raw = str(text or "")
    if not raw.strip():
        return False
    if _AI_CLONE_RE.search(raw):
        return True
    if _AI_MODEL_OBJECTS_RE.search(raw) and _AI_MODEL_BUILD_VERBS_RE.search(raw):
        return True
    return False


def detect_user_correction(text: str) -> bool:
    """Record 38: True when the user is telling ZiMiL it made a mistake."""
    low = str(text or "").lower()
    if not low:
        return False
    return any(p in low for p in _CORRECTION_PHRASES)


# Record 38: a spelling correction ZiMiL is confident about (inferred from
# context) travels as a hidden marker; the server lifts it into reply
# metadata and the UI renders صح/غلط buttons under the message so the user
# confirms or rejects the guess (confirmed guesses become dialect lessons).
_CORRECTION_MARKER_RE = re.compile(r"\[\[CORRECTION:\s*(.+?)\s*=>\s*(.+?)\s*\]\]", re.DOTALL)


def extract_correction_marker(text: str) -> tuple[str, dict[str, str] | None]:
    """Remove a [[CORRECTION: wrong => right]] marker from visible text and
    return (clean_text, {"wrong":…, "right":…} | None)."""
    s = str(text or "")
    m = _CORRECTION_MARKER_RE.search(s)
    if not m:
        return s, None
    wrong = " ".join(m.group(1).split()).strip()[:80]
    right = " ".join(m.group(2).split()).strip()[:80]
    clean = (s[: m.start()] + s[m.end() :]).strip()
    if not wrong or not right or wrong == right:
        return clean, None
    return clean, {"wrong": wrong, "right": right}

def _extract_learn_items(text: str) -> list[dict[str, Any]]:
    """Extract structured <<LEARN>> JSON blocks safely without trusting malformed JSON."""
    from zimil.memory.router_memory import normalize_tags
    items: list[dict[str, Any]] = []
    for match in _LEARN_TAG_RE.finditer(text or ""):
        try:
            parsed = json.loads(match.group(1))
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict) and parsed.get("title") and parsed.get("fix"):
            items.append(
                {
                    "kind": str(parsed.get("kind") or "lesson").strip()[:40],
                    "title": str(parsed["title"]).strip()[:160],
                    "plain_summary": str(parsed.get("plain_summary") or "").strip()[:420],
                    "root_cause": str(parsed.get("root_cause") or "").strip()[:400],
                    "fix": str(parsed["fix"]).strip()[:800],
                    "tags": normalize_tags(parsed.get("tags")),
                }
            )
    return items[:3]


def _extract_profile_items(text: str) -> list[dict[str, str]]:
    """Extract private <<PROFILE>> JSON facts learned from user context/conversation."""
    items: list[dict[str, str]] = []
    for match in _PROFILE_TAG_RE.finditer(text or ""):
        try:
            parsed = json.loads(match.group(1))
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict) and parsed.get("key") and parsed.get("value"):
            cat = str(parsed.get("category") or "style").strip()[:24]
            if cat not in ("style", "work", "handling", "comprehension", "preference", "context"):
                cat = "style"
            items.append(
                {
                    "category": cat,
                    "key": re.sub(r"[^a-z0-9_]+", "_", str(parsed["key"]).strip().lower()).strip("_")[:48] or "note",
                    "value": str(parsed["value"]).strip()[:260],
                }
            )
    return items[:3]


def compress_messages_window(messages: list[dict[str, str]], keep_last: int = 16, trigger_len: int = 24) -> tuple[list[dict[str, str]], bool]:
    """Smart context compression when chat grows beyond trigger_len messages (saves free token quota)."""
    if len(messages) <= trigger_len:
        return list(messages), False
    older = messages[:-keep_last]
    recent = messages[-keep_last:]
    bullets: list[str] = []
    for m in older[-14:]:
        role_ar = "المستخدم" if m.get("role") == "user" else "المساعد"
        snippet = " ".join(str(m.get("content") or "").split())[:130]
        if snippet:
            bullets.append(f"- {role_ar}: {snippet}")
    summary_msg = {
        "role": "user",
        "content": "[ملخص مضغوط للرسائل الأقدم في هذه الجلسة لتوفير التوكنز مع الحفاظ على السياق]:\n" + "\n".join(bullets),
    }
    return [summary_msg, *recent], True


_MATH_PROMPT_RE = re.compile(r"^\s*(?:احسب|حساب|calc|calculate)?\s*[:=]?\s*([0-9+\-*/%^().×÷\s]|sin|cos|tan|sqrt|log|exp|pi|e){3,}\s*$", re.IGNORECASE)
_GH_CHAT_URL_RE = re.compile(r"https?://github\.com/[A-Za-z0-9._-]+/[A-Za-z0-9._-]+(?:/[^\s<>\"']*)?", re.IGNORECASE)


def atomic_write_text(path: Path, content: str) -> None:
    """Write UTF-8 text atomically to prevent corruption on crash/power loss."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, path)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


def atomic_write_json(path: Path, data: Any) -> None:
    """Serialize JSON (UTF-8, readable) atomically."""
    atomic_write_text(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def sanitize_output(text: str) -> str:
    """Clean stray control bytes and ensure balanced fenced code blocks."""
    # Record 38: Western digits only (123), even in Arabic/Egyptian replies.
    cleaned = normalize_digits(text or "")
    cleaned = cleaned.replace("\r\n", "\n").replace("\x00", "")
    # Strip internal <<LEARN>> and <<PROFILE>> metadata tags before displaying to the user.
    cleaned = _LEARN_TAG_RE.sub("", cleaned)
    cleaned = _PROFILE_TAG_RE.sub("", cleaned)
    # Record 37: tool-call payloads (any spelling, even cut-off ones) must
    # never leak into the visible reply.
    cleaned = strip_tool_remnants(cleaned)
    # Remove non-printable ASCII control chars except tab and newline.
    cleaned = re.sub(r"[\x01-\x08\x0b\x0c\x0e-\x1f\x7f]", "", cleaned)
    cleaned = cleaned.strip()
    if cleaned.count("```") % 2 == 1:
        cleaned += "\n```"
    return cleaned




def _tokenize_terms(text: str) -> list[str]:
    """Tokenize Arabic/English text preserving term frequency for pure-Python Okapi BM25."""
    return re.findall(r"[\w\u0600-\u06FF]{2,}", (text or "").lower())


def _tokenize_query(text: str) -> list[str]:
    words = _tokenize_terms(text)
    seen: set[str] = set()
    unique: list[str] = []
    for w in words:
        if w not in seen:
            seen.add(w)
            unique.append(w)
    return unique[:12]


def _bm25_score_docs(
    query_tokens: list[str],
    docs_tokens: list[list[str]],
    k1: float = 1.5,
    b: float = 0.75,
) -> list[float]:
    """Pure-Python Okapi BM25 scorer (zero numpy / zero C compilation — instant on Termux)."""
    n_docs = len(docs_tokens)
    if n_docs == 0 or not query_tokens:
        return [0.0] * n_docs
    tfs = [Counter(dt) for dt in docs_tokens]
    doc_lens = [len(dt) for dt in docs_tokens]
    avgdl = (sum(doc_lens) / n_docs) or 1.0
    df: dict[str, int] = {
        q: sum(1 for tf in tfs if tf.get(q, 0) > 0) for q in query_tokens
    }
    scores: list[float] = []
    for i, tf in enumerate(tfs):
        dl = doc_lens[i]
        s = 0.0
        for q in query_tokens:
            freq = tf.get(q, 0)
            if freq <= 0:
                continue
            n_q = df.get(q, 0)
            idf = math.log(1.0 + (n_docs - n_q + 0.5) / (n_q + 0.5))
            denom = freq + k1 * (1.0 - b + b * (dl / avgdl))
            s += idf * ((freq * (k1 + 1.0)) / (denom or 1.0))
        scores.append(s)
    return scores


_FTS5_AVAILABLE: bool | None = None


def has_sqlite_fts5() -> bool:
    """Detect built-in SQLite FTS5 + bm25() support without external packages."""
    global _FTS5_AVAILABLE
    if _FTS5_AVAILABLE is None:
        try:
            with contextlib.closing(sqlite3.connect(":memory:")) as conn:
                conn.execute("CREATE VIRTUAL TABLE _fts_chk USING fts5(t, tokenize='unicode61')")
                _FTS5_AVAILABLE = True
        except Exception:
            _FTS5_AVAILABLE = False
    return _FTS5_AVAILABLE


def get_search_engine_label() -> str:
    return "bm25-okapi-pure+fts5" if has_sqlite_fts5() else "bm25-okapi-pure"


def _fuzzy_hits_title(token: str, title_low: str, title_words: list[str], rf_fuzz: Any) -> bool:
    """Check typo tolerance via rapidfuzz if already installed, else stdlib difflib (zero-dep)."""
    if len(token) < 4:
        return False
    if rf_fuzz is not None:
        return bool(rf_fuzz.partial_ratio(token, title_low) >= 80)
    for w in title_words:
        if len(w) >= 4 and difflib.SequenceMatcher(None, token, w).ratio() >= 0.80:
            return True
    return False


_MEMORY_COLS = (
    "id, kind, title, root_cause, fix, created_at, status, source_model, "
    "confidence, evidence, uses, tags, helpful_count, unhelpful_count, "
    "last_used_at, updated_at, reviewed_at, plain_summary, audit_verdict, "
    "audit_confidence, audit_reason, audit_rounds, audit_sources, audited_at, "
    "audience, attest_count, attest_done"
)

_NEG_CUES = (
    "لا ", "ممنوع", "بدون", "تجنب", "احذف", "امسح", "أوقف", "اوقف",
    "never", "don't", "do not", "avoid", "remove", "disable", "forbidden", "no ",
)
_POS_CUES = (
    "استخدم", "أضف", "اضف", "فعّل", "فعل", "اترك", "احتفظ", "شغل", "شغّل",
    "use ", "always", "enable", "keep ", "add ", "allow",
)


def _normalize_compare_text(text: str) -> str:
    return re.sub(r"[^\w\u0600-\u06FF]+", " ", (text or "").lower()).strip()


def _polarity_sign(text: str) -> int:
    low = (text or "").lower()
    neg = any(cue in low for cue in _NEG_CUES)
    pos = any(cue in low for cue in _POS_CUES)
    if neg and not pos:
        return -1
    if pos and not neg:
        return 1
    return 0


def _enrich_lesson_row(row: dict[str, Any], now: float | None = None, stale_days: int = config.DEFAULT_STALE_DAYS) -> dict[str, Any]:
    ref_now = now if now is not None else time.time()
    item = dict(row)
    created = float(item.get("created_at") or ref_now)
    updated = float(item.get("updated_at") or created)
    last_used = float(item.get("last_used_at") or 0)
    reviewed = float(item.get("reviewed_at") or 0)
    helpful = int(item.get("helpful_count") or 0)
    unhelpful = int(item.get("unhelpful_count") or 0)
    freshness = max(created, updated, last_used, reviewed)
    age_days = max(0, int((ref_now - freshness) // 86400))
    is_verified = item.get("status") == "verified"
    is_stale = is_verified and age_days >= max(1, int(stale_days))
    low_quality = is_verified and unhelpful >= 2 and unhelpful > helpful
    item["helpful_count"] = helpful
    item["unhelpful_count"] = unhelpful
    item["last_used_at"] = last_used
    item["updated_at"] = updated
    item["reviewed_at"] = reviewed
    item["age_days"] = age_days
    item["is_stale"] = is_stale
    item["needs_review"] = bool(is_stale or low_quality)
    raw_src = item.get("audit_sources") or "[]"
    if isinstance(raw_src, str):
        try:
            parsed_src = json.loads(raw_src)
            item["audit_sources"] = parsed_src if isinstance(parsed_src, list) else []
        except json.JSONDecodeError:
            item["audit_sources"] = []
    elif not isinstance(raw_src, list):
        item["audit_sources"] = []
    item["audit_confidence"] = int(item.get("audit_confidence") or 0)
    item["audit_rounds"] = int(item.get("audit_rounds") or 0)
    item["audited_at"] = float(item.get("audited_at") or 0)
    item["plain_summary"] = str(item.get("plain_summary") or "")
    item["audit_verdict"] = str(item.get("audit_verdict") or "")
    item["audit_reason"] = str(item.get("audit_reason") or "")
    return item


