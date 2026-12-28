"""Lightweight, pure-Python Owner Voiceprint & Acoustic Prosody Engine (v2.3.3).

Design goals:
- ZERO heavy native dependencies (runs cleanly on Termux & low-RAM phones).
- Supports BOTH browser-extracted WebAudio acoustic features AND raw 16-bit PCM WAV bytes.
- Stores multiple voice-state samples per owner (normal, tired, happy, calm, loud) so
  mood shifts, fatigue, or louder speech still match the owner accurately.
- Provides a toggleable "Owner Voice Lock" (ON/OFF) convenience filter to ignore distant
  chatter or different speakers while remaining honest that on-device acoustic matching
  is a smart convenience filter — not bank-grade cryptographic biometrics.
- Tone/prosody labels are strictly acoustic/behavioral (NEVER medical diagnosis).
"""

from __future__ import annotations

import contextlib
import io
import json
import math
import sqlite3
import struct
import threading
import time
import wave
from pathlib import Path
from typing import Any

_VOICE_LOCK = threading.Lock()

VALID_MOODS = ("normal", "tired", "happy", "calm", "loud")
MOOD_LABELS_AR = {
    "normal": "طبيعي ومتزن",
    "tired": "تعبان أو مجهود",
    "happy": "مبسوط أو متحمس",
    "calm": "هادي أو حزين",
    "loud": "بصوت عالي / سريع",
}


def _connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=15)
    conn.row_factory = sqlite3.Row
    return conn


def _norm_vec(vec: list[float]) -> list[float]:
    if not vec:
        return []
    mag = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [float(v) / mag for v in vec]


def _cosine(a: list[float], b: list[float]) -> float:
    n = min(len(a), len(b))
    if n == 0:
        return 0.0
    na = _norm_vec(a[:n])
    nb = _norm_vec(b[:n])
    return max(0.0, min(1.0, sum(x * y for x, y in zip(na, nb))))


def extract_wav_features(wav_bytes: bytes) -> dict[str, Any]:
    """Extract real lightweight acoustic features from 16-bit PCM WAV bytes."""
    with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
        ch = wf.getnchannels()
        sr = wf.getframerate()
        sw = wf.getsampwidth()
        nframes = wf.getnframes()
        if sw != 2 or sr < 4000 or nframes < 400:
            raise ValueError("أرسل مقطع WAV (16-bit PCM) بطول كافٍ (ثانية على الأقل).")
        raw = wf.readframes(min(nframes, sr * 8))
    samples_all = struct.unpack(f"<{len(raw) // 2}h", raw)
    if ch > 1:
        samples = [float(samples_all[i]) / 32768.0 for i in range(0, len(samples_all), ch)]
    else:
        samples = [float(x) / 32768.0 for x in samples_all]

    n = len(samples)
    rms = math.sqrt(sum(x * x for x in samples) / max(1, n))
    # Zero-crossing rate (proxy for breathiness / sharpness / consonant energy)
    zc = sum(1 for i in range(1, n) if (samples[i] >= 0) != (samples[i - 1] >= 0))
    zcr = zc / max(1, n - 1)

    # Fundamental pitch F0 via fast bounded autocorrelation on an active center window
    win = min(n, max(1024, sr // 3))
    start = max(0, (n - win) // 2)
    seg = samples[start : start + win]

    def _f0_probe(part: list[float]) -> tuple[float, float]:
        if len(part) < 128:
            return 0.0, 0.0
        min_lag = max(16, int(sr / 380))
        max_lag = min(len(part) // 2, int(sr / 70))
        if max_lag <= min_lag:
            return 0.0, 0.0
        energy = sum(x * x for x in part) or 1.0
        best_lag = 0
        best_corr = -1.0
        step = 2 if len(part) > 3000 else 1
        for lag in range(min_lag, max(min_lag + 1, max_lag), 2):
            c = 0.0
            for i in range(0, len(part) - lag, step):
                c += part[i] * part[i + lag]
            if c > best_corr:
                best_corr = c
                best_lag = lag
        f0 = float(sr) / best_lag if best_lag > 0 and best_corr > 0 else 0.0
        periodicity = max(0.0, best_corr / energy) if best_corr > 0 else 0.0
        return f0, periodicity

    # Three probes (start/middle/end of the active window): median pitch plus a
    # stability score — a real single speaker holds a steadier pitch track than
    # spliced or mismatched audio, which sharpens same-vs-different decisions.
    _pw = max(512, len(seg) // 3)
    _probes = []
    for _off in (0, max(0, len(seg) - _pw) // 2, max(0, len(seg) - _pw)):
        _probes.append(_f0_probe(seg[_off : _off + _pw]))
    _f0s = sorted(p[0] for p in _probes if p[0] > 40)
    f0_hz = round(_f0s[len(_f0s) // 2], 1) if _f0s else 0.0
    periodicity = round(sum(p[1] for p in _probes) / max(1, len(_probes)), 4)
    if len(_f0s) >= 2 and f0_hz > 0:
        _mean = sum(_f0s) / len(_f0s)
        _var = sum((x - _mean) ** 2 for x in _f0s) / len(_f0s)
        pitch_stability = round(max(0.0, min(1.0, 1.0 - (math.sqrt(_var) / max(_mean, 1.0)))), 4)
    else:
        pitch_stability = 0.5

    # 12-band energy envelope profile (rough timbre / vocal-tract signature via temporal stride Goertzel)
    bands: list[float] = []
    probe = seg[: min(len(seg), 1024)]
    pn = len(probe)
    for freq in (100, 160, 240, 340, 470, 630, 820, 1050, 1330, 1660, 2050, 2500, 3000, 3600, 4300, 5100):
        if freq >= sr / 2:
            bands.append(0.0)
            continue
        k = 2.0 * math.cos(2.0 * math.pi * freq / sr)
        s1 = 0.0
        s2 = 0.0
        for x in probe:
            s0 = x + k * s1 - s2
            s2 = s1
            s1 = s0
        power = max(0.0, s1 * s1 + s2 * s2 - k * s1 * s2)
        bands.append(round(math.log1p(power / max(1, pn)), 4))

    total_b = sum(bands) or 1.0
    freqs = (120, 220, 340, 500, 720, 1000, 1350, 1800, 2350, 3000, 3700, 4400)
    centroid_hz = round(sum(f * b for f, b in zip(freqs, bands)) / total_b, 1)

    # Syllable-rate proxy from short-window RMS peaks
    chunk = max(160, sr // 25)
    envs = [
        math.sqrt(sum(samples[i + j] * samples[i + j] for j in range(min(chunk, n - i))) / chunk)
        for i in range(0, n, chunk)
    ]
    thr = (sum(envs) / max(1, len(envs))) * 1.15
    peaks = sum(1 for i in range(1, len(envs) - 1) if envs[i] > thr and envs[i] >= envs[i - 1] and envs[i] >= envs[i + 1])
    dur = max(0.2, n / sr)
    syllables_per_sec = round(peaks / dur, 2)

    return {
        "f0_hz": f0_hz,
        "zcr": round(zcr, 4),
        "rms": round(rms, 4),
        "centroid_hz": centroid_hz,
        "bands": bands,
        "syllables_per_sec": syllables_per_sec,
        "duration_s": round(dur, 2),
        "periodicity": periodicity,
        "pitch_stability": pitch_stability,
    }


def sanitize_features(raw: dict[str, Any]) -> dict[str, Any]:
    bands_raw = raw.get("bands") or []
    bands = [max(0.0, min(50.0, float(x))) for x in bands_raw[:16]]
    if len(bands) < 4:
        raise ValueError("بيانات البصمة الصوتية غير مكتملة.")
    return {
        "f0_hz": max(0.0, min(500.0, float(raw.get("f0_hz") or 0.0))),
        "zcr": max(0.0, min(1.0, float(raw.get("zcr") or 0.0))),
        "rms": max(0.0, min(2.0, float(raw.get("rms") or 0.0))),
        "centroid_hz": max(0.0, min(12000.0, float(raw.get("centroid_hz") or 0.0))),
        "bands": [round(b, 4) for b in bands],
        "syllables_per_sec": max(0.0, min(15.0, float(raw.get("syllables_per_sec") or 0.0))),
        "duration_s": max(0.1, min(60.0, float(raw.get("duration_s") or 1.0))),
        "periodicity": max(0.0, min(1.0, float(raw.get("periodicity") or 0.0))),
        "pitch_stability": max(0.0, min(1.0, float(raw.get("pitch_stability") or 0.0))),
    }


def classify_voice_state(feat: dict[str, Any]) -> dict[str, str]:
    """Strictly non-medical acoustic tone & energy reading."""
    rms = float(feat.get("rms") or 0.0)
    rate = float(feat.get("syllables_per_sec") or 0.0)
    cent = float(feat.get("centroid_hz") or 0.0)
    if rms >= 0.22 or rate >= 5.2:
        return {
            "state": "loud",
            "label": "طاقة صوت عالية / كلام سريع",
            "tip": "نبرة متحمسة أو سريعة — هرد عليك مباشرة وبإيجاز.",
        }
    if rms <= 0.055 and rate <= 2.4:
        return {
            "state": "calm",
            "label": "صوت هادئ أو إيقاع بطيء",
            "tip": "ملاحظة صوتية غير طبية: النبرة هادئة أو فيها إجهاد خفيف — تحب أختصر الرد؟",
        }
    if cent >= 1750 and rate >= 3.2:
        return {
            "state": "happy",
            "label": "نبرة واضحة ونشيطة",
            "tip": "طاقة صوت متفائلة وواضحة.",
        }
    return {
        "state": "normal",
        "label": "نبرة طبيعية ومتزنة",
        "tip": "قراءة صوتية مستقرة.",
    }


def compare_features(probe: dict[str, Any], ref: dict[str, Any]) -> float:
    """Weighted acoustic similarity (0..1) comparing timbre bands, pitch, centroid & ZCR."""
    band_sim = _cosine(list(probe.get("bands") or []), list(ref.get("bands") or []))
    pf, rf = float(probe.get("f0_hz") or 0.0), float(ref.get("f0_hz") or 0.0)
    if pf > 40 and rf > 40:
        pitch_sim = max(0.0, 1.0 - abs(pf - rf) / max(rf, 100.0))
    else:
        pitch_sim = 0.65
    pc, rc = float(probe.get("centroid_hz") or 0.0), float(ref.get("centroid_hz") or 0.0)
    cent_sim = max(0.0, 1.0 - abs(pc - rc) / max(rc, 600.0)) if (pc > 0 and rc > 0) else 0.65
    pz, rz = float(probe.get("zcr") or 0.0), float(ref.get("zcr") or 0.0)
    zcr_sim = max(0.0, 1.0 - abs(pz - rz) / 0.25)
    pp, rp = float(probe.get("periodicity") or 0.0), float(ref.get("periodicity") or 0.0)
    per_sim = max(0.0, 1.0 - abs(pp - rp) / 0.5) if (pp or rp) else 0.65
    ps, rs = float(probe.get("pitch_stability") or 0.0), float(ref.get("pitch_stability") or 0.0)
    stab_sim = max(0.0, 1.0 - abs(ps - rs) / 0.5) if (ps or rs) else 0.65
    score = (
        0.38 * band_sim + 0.22 * pitch_sim + 0.12 * per_sim + 0.08 * stab_sim
        + 0.12 * cent_sim + 0.08 * zcr_sim
    )
    return round(max(0.0, min(1.0, score)), 4)


class VoiceProfileStore:
    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self._init_db()

    def _ensure_learning_columns(self, conn: Any) -> None:
        """Record 34: 120-min voiceprint lifecycle timestamps (idempotent)."""
        for col in ("learning_notified_at REAL", "learning_refreshed_at REAL"):
            try:
                conn.execute(f"ALTER TABLE voice_settings ADD COLUMN {col}")
            except Exception:
                pass

    def _init_db(self) -> None:
        with _VOICE_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                conn.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS voice_profiles (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        owner_id TEXT NOT NULL DEFAULT 'owner',
                        mood TEXT NOT NULL DEFAULT 'normal',
                        label TEXT NOT NULL DEFAULT '',
                        features_json TEXT NOT NULL,
                        created_at REAL NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS voice_settings (
                        owner_id TEXT PRIMARY KEY,
                        lock_enabled INTEGER NOT NULL DEFAULT 0,
                        threshold REAL NOT NULL DEFAULT 0.78,
                        updated_at REAL NOT NULL
                    );
                    """
                )
                self._ensure_learning_columns(conn)
                conn.commit()

    def get_settings(self, owner_id: str = "owner") -> dict[str, Any]:
        with _VOICE_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                # Record 31 migration: approval timestamp for the voice gate.
                try:
                    conn.execute("ALTER TABLE voice_settings ADD COLUMN approved_at REAL")
                except Exception:
                    pass
                total_s = 0.0
                try:
                    for (fj,) in conn.execute(
                        "SELECT features_json FROM voice_profiles WHERE owner_id = ?",
                        (owner_id,),
                    ):
                        try:
                            total_s += float((json.loads(fj or "{}") or {}).get("duration_s") or 0.0)
                        except Exception:
                            pass
                except Exception:
                    pass
                corpus_minutes = round(total_s / 60.0, 1)
                extra = {
                    "corpus_minutes": corpus_minutes,
                    "analysis_complete": corpus_minutes >= 120.0,
                }
                row = conn.execute("SELECT * FROM voice_settings WHERE owner_id = ?", (owner_id,)).fetchone()
                if not row:
                    return {"owner_id": owner_id, "lock_enabled": False, "threshold": 0.78, "approved": False, **extra}
                try:
                    approved = row["approved_at"] is not None
                except (IndexError, KeyError):
                    approved = False
                return {
                    "owner_id": row["owner_id"],
                    "lock_enabled": bool(row["lock_enabled"]),
                    "threshold": float(row["threshold"]),
                    "approved": bool(approved),
                    **extra,
                }

    def approve(self, owner_id: str = "owner") -> dict[str, Any]:
        """Record 31: explicit user approval gates the voiceprint controls."""
        now = time.time()
        with _VOICE_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                try:
                    conn.execute("ALTER TABLE voice_settings ADD COLUMN approved_at REAL")
                except Exception:
                    pass
                conn.execute(
                    """
                    INSERT INTO voice_settings (owner_id, lock_enabled, threshold, approved_at, updated_at)
                    VALUES (?, 0, 0.78, ?, ?)
                    ON CONFLICT(owner_id) DO UPDATE SET
                        approved_at = excluded.approved_at,
                        updated_at = excluded.updated_at
                    """,
                    (owner_id, now, now),
                )
                conn.commit()
        return self.get_settings(owner_id)


    def set_lock(self, enabled: bool, threshold: float | None = None, owner_id: str = "owner") -> dict[str, Any]:
        cur = self.get_settings(owner_id)
        thr = max(0.55, min(0.95, float(threshold if threshold is not None else cur["threshold"])))
        now = time.time()
        with _VOICE_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                conn.execute(
                    """
                    INSERT INTO voice_settings (owner_id, lock_enabled, threshold, updated_at)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(owner_id) DO UPDATE SET
                        lock_enabled = excluded.lock_enabled,
                        threshold = excluded.threshold,
                        updated_at = excluded.updated_at
                    """,
                    (owner_id, 1 if enabled else 0, thr, now),
                )
                conn.commit()
        return self.get_settings(owner_id)

    def enroll(self, features: dict[str, Any], mood: str = "normal", label: str = "", owner_id: str = "owner") -> dict[str, Any]:
        clean = sanitize_features(features)
        m = mood if mood in VALID_MOODS else "normal"
        lbl = (label or MOOD_LABELS_AR.get(m, m)).strip()[:80]
        now = time.time()
        with _VOICE_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                cur = conn.execute(
                    "INSERT INTO voice_profiles (owner_id, mood, label, features_json, created_at) VALUES (?, ?, ?, ?, ?)",
                    (owner_id, m, lbl, json.dumps(clean), now),
                )
                conn.commit()
                sid = int(cur.lastrowid or 0)
        return {"id": sid, "mood": m, "label": lbl, "features": clean, "created_at": now}

    def list_samples(self, owner_id: str = "owner") -> list[dict[str, Any]]:
        with _VOICE_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                rows = conn.execute(
                    "SELECT id, mood, label, features_json, created_at FROM voice_profiles WHERE owner_id = ? ORDER BY created_at DESC LIMIT 300",
                    (owner_id,),
                ).fetchall()
        out = []
        for r in rows:
            try:
                f = json.loads(r["features_json"])
            except Exception:
                f = {}
            out.append({"id": int(r["id"]), "mood": r["mood"], "label": r["label"], "features": f, "created_at": r["created_at"]})
        return out

    def training_status(self, owner_id: str = "owner") -> dict[str, Any]:
        """the owner directive: the voiceprint is 'fully learned' only when samples
        cover EVERY mood/degree (normal, tired, happy, calm, loud) — then ZiMiL
        tells him exactly: «تمام صوتك معروف ومميز جدا»."""
        samples = self.list_samples(owner_id)
        covered = sorted({str(s.get("mood") or "normal") for s in samples})
        missing = [m for m in VALID_MOODS if m not in covered]
        # Quality gate: a degree only counts when at least one sample of it is a
        # real spoken stretch (>=1.2s) — short blips don't teach ZiMiL his voice.
        short_moods = [
            m for m in VALID_MOODS
            if m in covered
            and max(float(((s.get("features") or {}).get("duration_s") or 0.0)) for s in samples if str(s.get("mood")) == m) < 1.2
        ]
        ready = not missing and not short_moods and len(samples) >= len(VALID_MOODS)
        if ready:
            _msg = "تمام صوتك معروف ومميز جدا ✅"
        elif missing:
            _msg = (
                f"بنحفظ درجات صوتك ({len(covered)}/5) — باقي: "
                + "، ".join(MOOD_LABELS_AR.get(m, m) for m in missing)
            )
        else:
            _msg = (
                "درجات صوتك محفوظة بس قصيرة — سجّلها أطول شوية (ثانيتين+) لكل درجة: "
                + "، ".join(MOOD_LABELS_AR.get(m, m) for m in short_moods)
            )
        return {
            "ready": ready,
            "samples_count": len(samples),
            "covered_moods": covered,
            "missing_moods": missing,
            "short_moods": short_moods,
            "required_moods": list(VALID_MOODS),
            "mood_labels_ar": {m: MOOD_LABELS_AR[m] for m in VALID_MOODS},
            "message": _msg,
        }

    # Record 34: the 120-minute voiceprint learning lifecycle. Only REAL
    # analysed speech counts (>=1.2s quality samples); raw audio is never
    # stored, only acoustic features. Ready requires BOTH 120 quality
    # minutes AND every mood/degree covered with a quality sample.
    LEARNING_TARGET_SECONDS = 120 * 60

    def learning_status(self, owner_id: str = "owner") -> dict[str, Any]:
        total_s = 0.0
        quality_s = 0.0
        count = 0
        quality_count = 0
        covered: set[str] = set()
        with _VOICE_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                rows = conn.execute(
                    "SELECT mood, features_json FROM voice_profiles WHERE owner_id = ?", (owner_id,)
                ).fetchall()
                self._ensure_learning_columns(conn)
                srow = conn.execute("SELECT * FROM voice_settings WHERE owner_id = ?", (owner_id,)).fetchone()
        for r in rows:
            count += 1
            try:
                fj = json.loads(r["features_json"] or "{}") or {}
            except Exception:
                fj = {}
            dur = float(fj.get("duration_s") or 0.0)
            total_s += dur
            if dur >= 1.2:
                quality_s += dur
                quality_count += 1
                covered.add(str(r["mood"] or "normal"))
        minutes = round(quality_s / 60.0, 1)
        percent = int(max(0.0, min(100.0, quality_s / self.LEARNING_TARGET_SECONDS * 100))) if self.LEARNING_TARGET_SECONDS else 0
        ready = quality_s >= self.LEARNING_TARGET_SECONDS and all(m in covered for m in VALID_MOODS)
        notified_at = None
        refreshed_at = None
        try:
            if srow is not None:
                notified_at = srow["learning_notified_at"]
                refreshed_at = srow["learning_refreshed_at"]
        except Exception:
            pass
        return {
            "owner_id": owner_id,
            "ready": bool(ready),
            "quality_seconds": round(quality_s, 1),
            "total_seconds": round(total_s, 1),
            "minutes": minutes,
            "target_minutes": 120,
            "percent": percent,
            "samples_count": count,
            "quality_samples": quality_count,
            "covered_moods": sorted(covered),
            "required_moods": list(VALID_MOODS),
            "notified_at": notified_at,
            "refreshed_at": refreshed_at,
            "message": (
                "🎙️ بصمة صوتك جاهزة ومكتملة — فعّلها دلوقتي من مكانها."
                if ready else
                f"🎙️ بنتعلّم بصمة صوتك: {minutes} من 120 دقيقة ({percent}%) — درجات محفوظة ({len(covered)}/5). كمّل تسجيلك بصوتك وهتتكمل لوحدها."
            ),
        }

    def _mark_learning(self, owner_id: str, column: str) -> None:
        with _VOICE_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                self._ensure_learning_columns(conn)
                conn.execute(
                    f"INSERT INTO voice_settings (owner_id, lock_enabled, threshold, updated_at, {column}) "
                    "VALUES (?, 0, 0.78, ?, ?) ON CONFLICT(owner_id) DO UPDATE SET "
                    f"{column} = excluded.{column}, updated_at = excluded.updated_at",
                    (owner_id, time.time(), time.time()),
                )
                conn.commit()

    def mark_learning_notified(self, owner_id: str = "owner") -> None:
        self._mark_learning(owner_id, "learning_notified_at")

    def mark_learning_refreshed(self, owner_id: str = "owner") -> None:
        self._mark_learning(owner_id, "learning_refreshed_at")

    def prune_samples(self, owner_id: str = "owner", *, keep_per_mood: int = 60) -> dict[str, Any]:
        """Record 34 weekly cleanup: drop too-short blips and keep only the
        longest/clearest samples per mood so the stored voiceprint stays
        sharp. Returns deleted/kept counts. Never called implicitly."""
        with _VOICE_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                self._ensure_learning_columns(conn)
                rows = conn.execute(
                    "SELECT id, mood, features_json, created_at FROM voice_profiles WHERE owner_id = ? ORDER BY created_at DESC",
                    (owner_id,),
                ).fetchall()
                scored: list[tuple[int, str, float, float]] = []
                for r in rows:
                    try:
                        fj = json.loads(r["features_json"] or "{}") or {}
                    except Exception:
                        fj = {}
                    scored.append((int(r["id"]), str(r["mood"] or "normal"), float(fj.get("duration_s") or 0.0), float(r["created_at"] or 0.0)))
                keep: set[int] = set()
                per_mood: dict[str, int] = {}
                kept_seconds = 0.0
                # longest first; ties -> newest first (rows already newest-first)
                for sid, mood, dur, _ts in sorted(scored, key=lambda x: (-x[2], -x[3])):
                    if dur < 1.2:
                        continue
                    if per_mood.get(mood, 0) >= max(1, int(keep_per_mood or 60)):
                        continue
                    keep.add(sid)
                    per_mood[mood] = per_mood.get(mood, 0) + 1
                    kept_seconds += dur
                # Record 34: a completed 120-min voiceprint must never fall
                # below the target because of pruning — top up with the next
                # longest quality samples until 120 minutes are retained.
                if kept_seconds < self.LEARNING_TARGET_SECONDS:
                    for sid, _mood, dur, _ts in sorted(scored, key=lambda x: (-x[2], -x[3])):
                        if kept_seconds >= self.LEARNING_TARGET_SECONDS:
                            break
                        if sid in keep or dur < 1.2:
                            continue
                        keep.add(sid)
                        kept_seconds += dur
                delete_ids = [sid for sid, _m, _d, _t in scored if sid not in keep]
                for sid in delete_ids:
                    conn.execute("DELETE FROM voice_profiles WHERE id = ? AND owner_id = ?", (sid, owner_id))
                conn.commit()
        return {"owner_id": owner_id, "deleted": len(delete_ids), "kept": len(keep)}

    def clear_owner(self, owner_id: str = "owner") -> None:
        with _VOICE_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                conn.execute("DELETE FROM voice_profiles WHERE owner_id = ?", (str(owner_id),))
                conn.execute("DELETE FROM voice_settings WHERE owner_id = ?", (str(owner_id),))
                conn.commit()

    def delete_sample(self, sample_id: int, owner_id: str = "owner") -> bool:
        with _VOICE_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                cur = conn.execute("DELETE FROM voice_profiles WHERE id = ? AND owner_id = ?", (int(sample_id), owner_id))
                conn.commit()
                return bool(cur.rowcount)

    def verify(self, probe_features: dict[str, Any], owner_id: str = "owner") -> dict[str, Any]:
        clean = sanitize_features(probe_features)
        settings = self.get_settings(owner_id)
        samples = self.list_samples(owner_id)
        tone = classify_voice_state(clean)
        if not samples:
            return {
                "ok": True,
                "enrolled": False,
                "lock_enabled": settings["lock_enabled"],
                "matched": True,
                "score": 0.0,
                "threshold": settings["threshold"],
                "best_mood": None,
                "tone": tone,
                "note": "لسه ما سجّلتش بصمة صوتك — احفظ عينة واحدة على الأقل لتفعيل القفل.",
            }
        best_score = -1.0
        best_sample = samples[0]
        for s in samples:
            sc = compare_features(clean, s["features"])
            if sc > best_score:
                best_score = sc
                best_sample = s
        matched = (not settings["lock_enabled"]) or (best_score >= settings["threshold"])
        return {
            "ok": True,
            "enrolled": True,
            "lock_enabled": settings["lock_enabled"],
            "matched": matched,
            "speaker_is_owner": best_score >= settings["threshold"],
            "score": round(best_score, 3),
            "threshold": settings["threshold"],
            "best_mood": best_sample["mood"],
            "best_label": best_sample["label"],
            "tone": tone,
            "note": (
                f"تطابق {int(best_score * 100)}% مع حالة ({best_sample['label']})."
                if best_score >= settings["threshold"]
                else f"صوت غير مطابق للمالك ({int(best_score * 100)}%) — تم تجاهل الأمر لحماية الخصوصية."
            ),
        }
