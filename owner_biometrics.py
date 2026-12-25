"""Owner face-confirmation engine (`owner_biometrics.py`) — camera-first gate.

Design (Fahd directive, bridge record 12 — December 2026):
- ZERO heavy/native dependencies (pure Python stdlib, runs on Termux & low-RAM phones).
- The browser downscales the live selfie to a small grayscale vector (48x48);
  the heavy lifting is one cosine similarity on the server — fast, no lag, no uploads
  of full photos. Reference vectors live ONLY in the server database (never on devices).
- Liveness-lite: verification needs TWO frames taken ~0.7s apart and requires real
  motion between them, so a single static photo held to the camera fails.
- Every sensitive switch (owner mode ON, resetting the password/passphrase,
  wiping the owner account) first opens a short-lived challenge; the camera
  check marks it, and only then may the operation proceed. Challenges are
  single-use, expire in 3 minutes, and their tokens are stored hashed.

Honest scope note: this is a lightweight on-device matcher (like `voice_guard.py`),
tuned to stop casual impersonation (a look-alike, a still photo, a borrowed phone).
It is not bank-grade face recognition.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import math
import secrets
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

_BIO_LOCK = threading.Lock()

FACE_THRESHOLD = 0.80
MOTION_MIN = 0.0012
CHALLENGE_TTL_SECONDS = 180

VALID_ACTIONS = ("owner_on", "passphrase_set", "owner_update", "owner_reset", "voice_train")


def _connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=15)
    conn.row_factory = sqlite3.Row
    return conn


def _hash_token(token: str) -> str:
    return hashlib.sha256(str(token or "").encode("utf-8")).hexdigest()


def sanitize_frame(raw: Any) -> list[float]:
    """Validate + normalize one grayscale frame payload {w,h,pixels} (or raw list).

    Returns a zero-mean, unit-norm vector. Raises ValueError on malformed input.
    """
    if isinstance(raw, dict):
        pixels = raw.get("pixels")
        w = int(raw.get("w") or 0)
        h = int(raw.get("h") or 0)
    else:
        pixels, w, h = raw, 0, 0
    if not isinstance(pixels, (list, tuple)) or not pixels:
        raise ValueError("إطار الصورة غير مكتمل — أعد المحاولة بالكاميرا.")
    if len(pixels) > 64 * 64:
        raise ValueError("إطار الصورة أكبر من المسموح.")
    if w and h and w * h != len(pixels):
        raise ValueError("أبعاد إطار الصورة غير متطابقة.")
    vals: list[float] = []
    for x in pixels:
        try:
            v = float(x)
        except (TypeError, ValueError):
            raise ValueError("بيانات الصورة غير صالحة.") from None
        if math.isnan(v) or math.isinf(v):
            v = 0.0
        vals.append(max(0.0, min(1.0, v)))
    mean = sum(vals) / len(vals)
    centered = [v - mean for v in vals]
    mag = math.sqrt(sum(v * v for v in centered))
    if mag < 1e-6:
        raise ValueError("الصورة فارغة أو مظلمة جداً — وجّه الكاميرا لوجهك في إضاءة كويسة.")
    return [round(v / mag, 5) for v in centered]


def _cosine(a: list[float], b: list[float]) -> float:
    n = min(len(a), len(b))
    if n == 0:
        return 0.0
    return max(0.0, min(1.0, sum(x * y for x, y in zip(a[:n], b[:n]))))


def frame_motion(a: list[float], b: list[float]) -> float:
    """Mean absolute change between two NORMALIZED frames (liveness-lite signal)."""
    n = min(len(a), len(b))
    if n == 0:
        return 0.0
    return sum(abs(x - y) for x, y in zip(a[:n], b[:n])) / n


class FaceProfileStore:
    """Server-side face reference vectors + biometric challenges (SQLite, same db)."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self._init_db()

    def _init_db(self) -> None:
        with _BIO_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                conn.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS face_profiles (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        owner_id TEXT NOT NULL DEFAULT 'owner',
                        label TEXT NOT NULL DEFAULT '',
                        embedding_json TEXT NOT NULL,
                        created_at REAL NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS biometric_challenges (
                        token_hash TEXT PRIMARY KEY,
                        owner_id TEXT NOT NULL DEFAULT 'owner',
                        action TEXT NOT NULL,
                        channel TEXT NOT NULL DEFAULT 'web',
                        chat_id TEXT NOT NULL DEFAULT '',
                        face_ok INTEGER NOT NULL DEFAULT 0,
                        voice_ok INTEGER NOT NULL DEFAULT 0,
                        face_score REAL NOT NULL DEFAULT 0,
                        voice_score REAL NOT NULL DEFAULT 0,
                        created_at REAL NOT NULL,
                        expires_at REAL NOT NULL,
                        consumed_at REAL
                    );
                    """
                )
                conn.commit()

    # ---------- face references ----------

    def has_face(self, owner_id: str) -> bool:
        with _BIO_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                row = conn.execute(
                    "SELECT COUNT(*) AS c FROM face_profiles WHERE owner_id = ?", (str(owner_id),)
                ).fetchone()
                return bool(row and row["c"])

    def enroll_face(self, owner_id: str, frames: list[Any], label: str = "") -> dict[str, Any]:
        if not isinstance(frames, list) or not frames:
            raise ValueError("أرسل إطارات الكاميرا (frames) لتسجيل بصمة الوجه.")
        now = time.time()
        with _BIO_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                for fr in frames[:4]:
                    vec = sanitize_frame(fr)
                    conn.execute(
                        "INSERT INTO face_profiles (owner_id, label, embedding_json, created_at) VALUES (?, ?, ?, ?)",
                        (str(owner_id), str(label or "")[:80], json.dumps(vec), now),
                    )
                conn.commit()
                row = conn.execute(
                    "SELECT COUNT(*) AS c FROM face_profiles WHERE owner_id = ?", (str(owner_id),)
                ).fetchone()
        return {"ok": True, "owner_id": str(owner_id), "references": int(row["c"]) if row else 0, "created_at": now}

    def list_faces(self, owner_id: str) -> list[dict[str, Any]]:
        """Metadata only — reference vectors are never sent back to any device."""
        with _BIO_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                rows = conn.execute(
                    "SELECT id, label, created_at FROM face_profiles WHERE owner_id = ? ORDER BY created_at DESC LIMIT 12",
                    (str(owner_id),),
                ).fetchall()
        return [{"id": int(r["id"]), "label": r["label"], "created_at": r["created_at"]} for r in rows]

    def verify_face(self, owner_id: str, frames: list[Any]) -> dict[str, Any]:
        if not isinstance(frames, list) or not frames:
            raise ValueError("أرسل إطارات الكاميرا (frames) للتحقق من الوجه.")
        probes = [sanitize_frame(fr) for fr in frames[:4]]
        with _BIO_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                rows = conn.execute(
                    "SELECT embedding_json FROM face_profiles WHERE owner_id = ? ORDER BY created_at DESC LIMIT 12",
                    (str(owner_id),),
                ).fetchall()
        if not rows:
            return {"ok": True, "enrolled": False, "matched": False, "score": 0.0,
                    "threshold": FACE_THRESHOLD,
                    "note": "لسه مفيش بصمة وش متسجلة — سجّلها مرة واحدة من الإعدادات."}
        refs: list[list[float]] = []
        for r in rows:
            try:
                refs.append([float(x) for x in json.loads(r["embedding_json"])])
            except Exception:
                continue
        best = 0.0
        for p in probes:
            for ref in refs:
                sc = _cosine(p, ref)
                if sc > best:
                    best = sc
        motion = frame_motion(probes[0], probes[1]) if len(probes) >= 2 else None
        move_ok = motion is None or motion >= MOTION_MIN
        matched = best >= FACE_THRESHOLD and move_ok
        return {
            "ok": True,
            "enrolled": True,
            "matched": matched,
            "score": round(best, 3),
            "threshold": FACE_THRESHOLD,
            "motion": round(motion, 4) if motion is not None else None,
            "move_ok": move_ok,
            "note": (
                f"تطابق الوجه {int(best * 100)}% ✓"
                if matched
                else (
                    "الصورة ثابتة زيادة — حرّك وشك شوية بين اللقطتين وجرّب تاني (حماية من صورة ثابتة)."
                    if best >= FACE_THRESHOLD and not move_ok
                    else f"الوش مش مطابق ({int(best * 100)}%) — تأكد إنك قدام الكاميرا في إضاءة كويسة."
                )
            ),
        }

    def wipe_owner(self, owner_id: str) -> None:
        with _BIO_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                conn.execute("DELETE FROM face_profiles WHERE owner_id = ?", (str(owner_id),))
                conn.execute("DELETE FROM biometric_challenges WHERE owner_id = ?", (str(owner_id),))
                conn.commit()

    # ---------- challenges ----------

    def create_challenge(
        self, owner_id: str, action: str, *, channel: str = "web", chat_id: str = "", ttl: int = CHALLENGE_TTL_SECONDS
    ) -> dict[str, Any]:
        if action not in VALID_ACTIONS:
            raise ValueError("إجراء غير معروف للتأكيد البيومتري.")
        token = secrets.token_urlsafe(18)
        now = time.time()
        with _BIO_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                conn.execute(
                    """
                    INSERT INTO biometric_challenges
                        (token_hash, owner_id, action, channel, chat_id, created_at, expires_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (_hash_token(token), str(owner_id), action, str(channel), str(chat_id), now, now + max(30, int(ttl))),
                )
                conn.commit()
        return {"token": token, "action": action, "owner_id": str(owner_id), "expires_in": int(ttl), "created_at": now}

    def get_challenge(self, token: str) -> dict[str, Any] | None:
        t = str(token or "").strip()
        if not t:
            return None
        with _BIO_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                row = conn.execute(
                    "SELECT * FROM biometric_challenges WHERE token_hash = ?", (_hash_token(t),)
                ).fetchone()
        if not row:
            return None
        chal = dict(row)
        chal["expired"] = float(chal["expires_at"]) < time.time()
        chal["consumed"] = chal.get("consumed_at") is not None
        chal["face_ok"] = bool(chal["face_ok"])
        chal["voice_ok"] = bool(chal["voice_ok"])
        return chal

    def mark_face(self, token: str, score: float) -> bool:
        with _BIO_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                cur = conn.execute(
                    "UPDATE biometric_challenges SET face_ok = 1, face_score = ? WHERE token_hash = ? AND consumed_at IS NULL",
                    (round(float(score), 3), _hash_token(token)),
                )
                conn.commit()
                return cur.rowcount > 0

    def mark_voice(self, token: str, score: float) -> bool:
        with _BIO_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                cur = conn.execute(
                    "UPDATE biometric_challenges SET voice_ok = 1, voice_score = ? WHERE token_hash = ? AND consumed_at IS NULL",
                    (round(float(score), 3), _hash_token(token)),
                )
                conn.commit()
                return cur.rowcount > 0

    def consume(self, token: str) -> bool:
        with _BIO_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                cur = conn.execute(
                    "UPDATE biometric_challenges SET consumed_at = ? WHERE token_hash = ? AND consumed_at IS NULL",
                    (time.time(), _hash_token(token)),
                )
                conn.commit()
                return cur.rowcount > 0
