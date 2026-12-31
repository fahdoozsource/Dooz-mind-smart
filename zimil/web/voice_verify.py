"""Giant-file split step 3 (Record 54): owner-voice verification
helpers moved out of web_app.py. web_app re-imports them, so every
existing caller keeps working unchanged. Behavior identical."""
from __future__ import annotations

from typing import Any

from zimil.voice.voice_guard import extract_wav_features


def _voice_feats_from_b64(audio_b64: str) -> dict[str, Any] | None:
    """Record 33: decode a voice clip (ogg/m4a/webm) to features once.
    Returns None when undecodable; {} when too short to judge."""
    try:
        import base64 as _b64

        from zimil.web.telegram_bot import convert_audio_to_wav16

        raw = _b64.b64decode(str(audio_b64 or ""))
        if not raw:
            return None
        wav = b""
        for _ext in (".ogg", ".m4a", ".webm", ".wav"):
            wav = convert_audio_to_wav16(raw, _ext)
            if wav:
                break
        if not wav:
            return None
        feats = extract_wav_features(wav)
        if float(feats.get("duration_s") or 0.0) < 1.2:
            return {}
        return feats
    except Exception:
        return None


def _enrolled_voice_user_ids(app_state: Any, owner_id: str) -> list[str]:
    """Record 33: every account with an enrolled voiceprint (owner first)."""
    ids: list[str] = []
    try:
        if app_state.voice.list_samples(owner_id):
            ids.append(owner_id)
    except Exception:
        pass
    try:
        for user in app_state.auth.list_users() or []:
            uid = str(user.get("id") or "")
            if uid and uid != owner_id and uid not in ids:
                try:
                    if app_state.voice.list_samples(uid):
                        ids.append(uid)
                except Exception:
                    pass
    except Exception:
        pass
    return ids


def _verify_any_voice_b64(app_state: Any, owner_id: str, audio_b64: str) -> tuple[str, float, str]:
    """Record 33: wake-gate verification for the OWNER and every enrolled
    user account. Noise, music, crowds and strangers match nobody (silent);
    any enrolled voice proceeds. Returns (decision, score, matched_user_id)
    with decision in owner|user|not_owner|unavailable."""
    try:
        if not audio_b64:
            return "unavailable", 0.0, ""
        candidates = _enrolled_voice_user_ids(app_state, owner_id)
        if not candidates:
            return "unavailable", 0.0, ""
        feats = _voice_feats_from_b64(audio_b64)
        if feats is None:
            return "unavailable", 0.0, ""
        if not feats:
            return "not_owner", 0.0, ""
        best_uid, best_score = "", -1.0
        for uid in candidates:
            try:
                res = app_state.voice.verify(feats, uid)
            except Exception:
                continue
            sc = float(res.get("score") or 0.0)
            if res.get("speaker_is_owner") and sc > best_score:
                best_uid, best_score = uid, sc
            elif sc > best_score and not best_uid:
                best_score = sc
        if best_uid:
            return ("owner" if best_uid == owner_id else "user"), best_score, best_uid
        return "not_owner", max(best_score, 0.0), ""
    except Exception:
        return "unavailable", 0.0, ""


def _verify_owner_voice_b64(app_state: Any, owner_id: str, audio_b64: str) -> tuple[str, float]:
    """Record 18 (the owner): is this Telegram voice note REALLY the owner?

    Returns (decision, score) with decision in:
    - "owner"       — enrolled voiceprint matched the speaker threshold;
    - "not_owner"   — a voiceprint exists and this speaker is below it
                      (short blips count as not proven → not_owner);
    - "unavailable" — no voiceprint enrolled yet, audio missing, or the
                      .ogg could not be decoded (ffmpeg absent on the
                      server) — the caller may fall back to the
                      owner-chat rule, never to silent execution.
    """
    try:
        if not audio_b64:
            return "unavailable", 0.0
        samples = app_state.voice.list_samples(owner_id)
        if not samples:
            return "unavailable", 0.0
        import base64 as _b64

        from zimil.web.telegram_bot import convert_audio_to_wav16

        raw = _b64.b64decode(str(audio_b64))
        wav = convert_audio_to_wav16(raw, ".ogg")
        if not wav:
            return "unavailable", 0.0
        feats = extract_wav_features(wav)
        if float(feats.get("duration_s") or 0.0) < 1.2:
            return "not_owner", 0.0
        res = app_state.voice.verify(feats, owner_id)
        score = float(res.get("score") or 0.0)
        if res.get("speaker_is_owner"):
            return "owner", score
        return "not_owner", score
    except Exception:
        return "unavailable", 0.0


def _guest_scope_for_path(path: str, method: str) -> str | None:
    """Record 17: map a request path to its guest-mode scope (None = unmapped)."""
    p = path or ""
    if p in ("/chat", "/chat/stream") or p.startswith("/api/chats"):
        return "chat"
    if p.startswith("/api/voice") or p.startswith("/api/tts") or p.startswith("/api/live"):
        return "voice"
    if p.startswith("/api/memory") or p.startswith("/api/owner-memory") or p.startswith("/api/lessons") or p.startswith("/api/profile"):
        return "memory"
    if p.startswith(("/api/tools", "/api/github", "/api/system", "/api/search", "/api/agents", "/api/connectors", "/api/providers", "/api/backups")):
        return "tools"
    if method == "GET" and p.endswith(".html"):
        return "pages"
    return None
