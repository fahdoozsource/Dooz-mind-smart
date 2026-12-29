"""Owner face-confirmation engine (`owner_biometrics.py`) — camera-first gate.

Design (the owner directive, development record 12 — December 2026):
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
FRAME_MIN_SCORE = 0.66
# Record 18: MediaPipe FaceEmbedder (computed on the device) deep-reference
# bar — applied ONLY when both enrollment and probe carry a vector.
FACE_EMBEDDING_THRESHOLD = 0.60
MOTION_MIN = 0.0012
CHALLENGE_TTL_SECONDS = 180
MAX_FAILURES = 3
EMAIL_CODE_TTL_SECONDS = 600
EMAIL_CODE_COOLDOWN_SECONDS = 60

VALID_ACTIONS = ("owner_on", "passphrase_set", "owner_update", "owner_reset", "voice_train")


def _connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=15)
    conn.row_factory = sqlite3.Row
    return conn


def _hash_token(token: str) -> str:
    return hashlib.sha256(str(token or "").encode("utf-8")).hexdigest()


def sanitize_frame_full(raw: Any) -> tuple[list[float], int, int]:
    """Validate + normalize one grayscale frame; returns (unit vector, w, h)."""
    vec = _sanitize_pixels(raw)
    if isinstance(raw, dict) and raw.get("w") and raw.get("h"):
        return vec, int(raw["w"]), int(raw["h"])
    side = int(math.sqrt(len(vec))) or 0
    return vec, side, side


def sanitize_frame(raw: Any) -> list[float]:
    return sanitize_frame_full(raw)[0]


def _sanitize_pixels(raw: Any) -> list[float]:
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


def _regional_score(a: list[float], aw: int, ah: int, b: list[float], bw: int, bh: int) -> float:
    """Weighted face similarity: full frame + eye/brow band (upper ~45%) + lower face.

    The eye band carries the most identity detail at webcam resolution, so it is
    weighted explicitly ('بصمة العين والملامح' at selfie scale — honest limits in
    the module docstring: this is a lightweight matcher, not iris recognition).
    """
    full = _cosine(a, b)
    if not aw or not ah or not bw or not bh or aw != bw or ah != bh:
        return full
    # Emphasize the eye/brow band by scaling it up BEFORE one renormalized cosine:
    # stable (no fragile per-slice renormalization), and a different eye region
    # drags the whole score down even if the rest of the frame vaguely matches.
    split = int(ah * 0.45) * aw
    weight = 1.8

    def _emphasize(vec: list[float]) -> list[float]:
        scaled = [(v * weight if i < split else v) for i, v in enumerate(vec)]
        mag = math.sqrt(sum(v * v for v in scaled)) or 1.0
        return [v / mag for v in scaled]

    return round(max(0.0, min(1.0, 0.4 * full + 0.6 * _cosine(_emphasize(a), _emphasize(b)))), 4)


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
                        consumed_at REAL,
                        face_failures INTEGER NOT NULL DEFAULT 0,
                        voice_failures INTEGER NOT NULL DEFAULT 0,
                        email_ok INTEGER NOT NULL DEFAULT 0
                    );
                    CREATE TABLE IF NOT EXISTS face_embedder_refs (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        owner_id TEXT NOT NULL DEFAULT 'owner',
                        embedding_json TEXT NOT NULL,
                        created_at REAL NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS email_codes (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        owner_id TEXT NOT NULL,
                        email TEXT NOT NULL,
                        code_hash TEXT NOT NULL,
                        attempts INTEGER NOT NULL DEFAULT 0,
                        created_at REAL NOT NULL,
                        expires_at REAL NOT NULL,
                        used_at REAL
                    );
                    """
                )
                # Migrations for databases created before failure-counters/email existed.
                cols = {r[1] for r in conn.execute("PRAGMA table_info(biometric_challenges)").fetchall()}
                for col, ddl in (
                    ("face_failures", "INTEGER NOT NULL DEFAULT 0"),
                    ("voice_failures", "INTEGER NOT NULL DEFAULT 0"),
                    ("email_ok", "INTEGER NOT NULL DEFAULT 0"),
                ):
                    if col not in cols:
                        conn.execute(f"ALTER TABLE biometric_challenges ADD COLUMN {col} {ddl}")
                conn.commit()

    # ---------- face references ----------

    def has_face(self, owner_id: str) -> bool:
        with _BIO_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                row = conn.execute(
                    "SELECT COUNT(*) AS c FROM face_profiles WHERE owner_id = ?", (str(owner_id),)
                ).fetchone()
                return bool(row and row["c"])

    @staticmethod
    def _clean_embedding(raw: Any) -> list[float] | None:
        """Validate a client-computed FaceEmbedder vector (512-d typical).
        Returns a plain float list or None — never raises."""
        try:
            if not isinstance(raw, (list, tuple)) or not (16 <= len(raw) <= 4096):
                return None
            vals = [float(x) for x in raw]
            if not all(math.isfinite(v) for v in vals):
                return None
            if sum(v * v for v in vals) <= 0:
                return None
            return vals
        except Exception:
            return None

    def enroll_face(self, owner_id: str, frames: list[Any], label: str = "", embedding: Any = None) -> dict[str, Any]:
        if not isinstance(frames, list) or not frames:
            raise ValueError("أرسل إطارات الكاميرا (frames) لتسجيل بصمة الوجه.")
        now = time.time()
        with _BIO_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                for fr in frames[:4]:
                    vec, fw, fh = sanitize_frame_full(fr)
                    conn.execute(
                        "INSERT INTO face_profiles (owner_id, label, embedding_json, created_at) VALUES (?, ?, ?, ?)",
                        (str(owner_id), str(label or "")[:80], json.dumps({"w": fw, "h": fh, "v": vec}), now),
                    )
                _emb_clean = self._clean_embedding(embedding)
                _emb_stored = False
                if _emb_clean:
                    conn.execute(
                        "INSERT INTO face_embedder_refs (owner_id, embedding_json, created_at) VALUES (?, ?, ?)",
                        (str(owner_id), json.dumps(_emb_clean), now),
                    )
                    # keep the newest 3 deep references per owner
                    conn.execute(
                        "DELETE FROM face_embedder_refs WHERE owner_id = ? AND id NOT IN "
                        "(SELECT id FROM face_embedder_refs WHERE owner_id = ? ORDER BY created_at DESC, id DESC LIMIT 3)",
                        (str(owner_id), str(owner_id)),
                    )
                    _emb_stored = True
                conn.commit()
                row = conn.execute(
                    "SELECT COUNT(*) AS c FROM face_profiles WHERE owner_id = ?", (str(owner_id),)
                ).fetchone()
        return {"ok": True, "owner_id": str(owner_id), "references": int(row["c"]) if row else 0, "embedding_stored": _emb_stored, "created_at": now}

    def list_faces(self, owner_id: str) -> list[dict[str, Any]]:
        """Metadata only — reference vectors are never sent back to any device."""
        with _BIO_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                rows = conn.execute(
                    "SELECT id, label, created_at FROM face_profiles WHERE owner_id = ? ORDER BY created_at DESC LIMIT 12",
                    (str(owner_id),),
                ).fetchall()
        return [{"id": int(r["id"]), "label": r["label"], "created_at": r["created_at"]} for r in rows]

    def verify_face(self, owner_id: str, frames: list[Any], embedding: Any = None) -> dict[str, Any]:
        if not isinstance(frames, list) or not frames:
            raise ValueError("أرسل إطارات الكاميرا (frames) للتحقق من الوجه.")
        probes = [sanitize_frame_full(fr) for fr in frames[:4]]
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
        refs: list[tuple[list[float], int, int]] = []
        for r in rows:
            try:
                parsed = json.loads(r["embedding_json"])
                if isinstance(parsed, dict):  # current format {w,h,v}
                    vec = [float(x) for x in parsed.get("v") or []]
                    rw, rh = int(parsed.get("w") or 0), int(parsed.get("h") or 0)
                else:  # legacy plain-vector format
                    vec = [float(x) for x in parsed]
                    rw = rh = int(math.sqrt(len(vec))) if vec else 0
                if vec:
                    refs.append((vec, rw, rh))
            except Exception:
                continue
        frame_scores: list[float] = []
        for pvec, pw, ph in probes:
            best_p = 0.0
            for rvec, rw, rh in refs:
                sc = _regional_score(pvec, pw, ph, rvec, rw, rh)
                if sc > best_p:
                    best_p = sc
            frame_scores.append(round(best_p, 3))
        best = max(frame_scores) if frame_scores else 0.0
        worst = min(frame_scores) if frame_scores else 0.0
        # the owner record 16: a stranger crossing the frame (or one noisy capture)
        # must not fail the real owner — the MAJORITY of frames must look like
        # him (best clears the strict bar; >=60% of frames good, at least 2;
        # real motion between two GOOD frames). A swapped-in majority still
        # fails, and a still photo still fails the motion check.
        good_idx = [i for i, sc in enumerate(frame_scores) if sc >= FRAME_MIN_SCORE]
        need_good = max(2, math.ceil(0.6 * len(frame_scores))) if frame_scores else 2
        motion: float | None = None
        move_ok = False
        if len(good_idx) >= 2:
            motion = frame_motion(probes[good_idx[0]][0], probes[good_idx[1]][0])
            move_ok = motion >= MOTION_MIN
        matched = best >= FACE_THRESHOLD and len(good_idx) >= need_good and move_ok
        # Record 18 (the owner's professional-upgrade ask): when the device computed
        # a MediaPipe FaceEmbedder vector AND an enrollment stored one, the
        # deep embedding must ALSO clear its bar — strictly stronger than the
        # pixel rule. Devices without the embedder keep today's pixel-only
        # decision (never weaker, never a lockout).
        emb_score: float | None = None
        emb_checked = False
        emb_ok = True
        _probe_emb = self._clean_embedding(embedding)
        if _probe_emb is not None:
            with _BIO_LOCK:
                with contextlib.closing(_connect(self.db_path)) as conn:
                    _erows = conn.execute(
                        "SELECT embedding_json FROM face_embedder_refs WHERE owner_id = ? ORDER BY created_at DESC LIMIT 3",
                        (str(owner_id),),
                    ).fetchall()
            _eref_vecs: list[list[float]] = []
            for _er in _erows:
                try:
                    _v = json.loads(_er["embedding_json"])
                    if isinstance(_v, list) and len(_v) == len(_probe_emb):
                        _eref_vecs.append([float(x) for x in _v])
                except Exception:
                    continue
            if _eref_vecs:
                def _unit(v: list[float]) -> list[float]:
                    _n = math.sqrt(sum(x * x for x in v)) or 1.0
                    return [x / _n for x in v]

                _probe_u = _unit(_probe_emb)
                emb_score = max(_cosine(_probe_u, _unit(rv)) for rv in _eref_vecs)
                emb_checked = True
                emb_ok = emb_score >= FACE_EMBEDDING_THRESHOLD
        _pixel_matched = matched
        matched = matched and emb_ok
        return {
            "ok": True,
            "enrolled": True,
            "matched": matched,
            "score": round(best, 3),
            "frame_scores": frame_scores,
            "min_frame_score": round(worst, 3),
            "good_frames": len(good_idx),
            "frames_needed": need_good,
            "threshold": FACE_THRESHOLD,
            "frame_threshold": FRAME_MIN_SCORE,
            "motion": round(motion, 4) if motion is not None else None,
            "move_ok": move_ok,
            "embedding_score": round(emb_score, 4) if emb_score is not None else None,
            "embedding_checked": emb_checked,
            "embedding_threshold": FACE_EMBEDDING_THRESHOLD,
            "pixel_matched": _pixel_matched,
            "note": (
                f"تطابق الوجه {int(best * 100)}% ✓"
                if matched
                else (
                    "بصمة الوجه العميقة (FaceEmbedder) مش مطابقة للمسجلة — قرّب وشك للكاميرا في إضاءة واضحة وجرّب تاني."
                    if _pixel_matched and emb_checked and not emb_ok
                    else (
                        "الصورة ثابتة زيادة — حرّك وشك شوية بين اللقطتين وجرّب تاني (حماية من صورة ثابتة)."
                        if best >= FACE_THRESHOLD and not move_ok
                        else f"الوش مش مطابق ({int(best * 100)}%) — تأكد إنك قدام الكاميرا في إضاءة كويسة."
                    )
                )
            ),
        }

    def wipe_owner(self, owner_id: str) -> None:
        with _BIO_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                conn.execute("DELETE FROM face_profiles WHERE owner_id = ?", (str(owner_id),))
                conn.execute("DELETE FROM face_embedder_refs WHERE owner_id = ?", (str(owner_id),))
                conn.execute("DELETE FROM biometric_challenges WHERE owner_id = ?", (str(owner_id),))
                conn.execute("DELETE FROM email_codes WHERE owner_id = ?", (str(owner_id),))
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
        chal["email_ok"] = bool(chal.get("email_ok"))
        chal["face_failures"] = int(chal.get("face_failures") or 0)
        chal["voice_failures"] = int(chal.get("voice_failures") or 0)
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

    def mark_email(self, token: str) -> bool:
        with _BIO_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                cur = conn.execute(
                    "UPDATE biometric_challenges SET email_ok = 1 WHERE token_hash = ? AND consumed_at IS NULL",
                    (_hash_token(token),),
                )
                conn.commit()
                return cur.rowcount > 0

    def bump_failure(self, token: str, kind: str) -> int:
        """Count a failed face/voice attempt; returns the new failure count (0 if gone)."""
        col = "face_failures" if kind == "face" else "voice_failures"
        with _BIO_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                conn.execute(
                    f"UPDATE biometric_challenges SET {col} = {col} + 1 WHERE token_hash = ? AND consumed_at IS NULL",
                    (_hash_token(token),),
                )
                row = conn.execute(
                    f"SELECT {col} AS c FROM biometric_challenges WHERE token_hash = ?", (_hash_token(token),)
                ).fetchone()
                conn.commit()
                return int(row["c"]) if row else 0

    # ---------- recovery-email codes (reset-only second channel) ----------

    def last_email_code_at(self, owner_id: str) -> float:
        with _BIO_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                row = conn.execute(
                    "SELECT MAX(created_at) AS m FROM email_codes WHERE owner_id = ?", (str(owner_id),)
                ).fetchone()
                return float(row["m"]) if row and row["m"] else 0.0

    def create_email_code(self, owner_id: str, email: str) -> str:
        code = f"{secrets.randbelow(1_000_000):06d}"
        now = time.time()
        with _BIO_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                conn.execute(
                    "INSERT INTO email_codes (owner_id, email, code_hash, created_at, expires_at) VALUES (?, ?, ?, ?, ?)",
                    (str(owner_id), str(email), _hash_token(code), now, now + EMAIL_CODE_TTL_SECONDS),
                )
                conn.commit()
        return code

    def verify_email_code(self, owner_id: str, code: str) -> bool:
        """Single-use, expiring, max-3-attempts check against the LATEST live code."""
        clean = str(code or "").strip()
        if not clean:
            return False
        now = time.time()
        with _BIO_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                row = conn.execute(
                    """
                    SELECT id, code_hash, attempts, expires_at FROM email_codes
                    WHERE owner_id = ? AND used_at IS NULL ORDER BY created_at DESC LIMIT 1
                    """,
                    (str(owner_id),),
                ).fetchone()
                if not row:
                    return False
                if float(row["expires_at"]) < now or int(row["attempts"]) >= MAX_FAILURES:
                    return False
                if _hash_token(clean) == row["code_hash"]:
                    conn.execute("UPDATE email_codes SET used_at = ? WHERE id = ?", (now, row["id"]))
                    conn.commit()
                    return True
                conn.execute("UPDATE email_codes SET attempts = attempts + 1 WHERE id = ?", (row["id"],))
                conn.commit()
                return False

    def consume(self, token: str) -> bool:
        with _BIO_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                cur = conn.execute(
                    "UPDATE biometric_challenges SET consumed_at = ? WHERE token_hash = ? AND consumed_at IS NULL",
                    (time.time(), _hash_token(token)),
                )
                conn.commit()
                return cur.rowcount > 0
