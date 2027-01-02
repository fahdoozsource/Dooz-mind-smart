"""Telegram webhook handler — extracted from web_app.py (Record 61
split): the whole POST /api/telegram/webhook flow (secret gate,
guest-dictation detection, voiceprint checks, bot commands, owner
chat with quota + pending-confirmation + voice enrollment + TTS
voice replies). web_app.py keeps a 4-line call site; behavior is
identical, only the home changed. The two web_app module helpers it
needs (secret gate, voice verify) and the shared guest rate-limit
state are imported lazily to avoid a circular import.
"""

from __future__ import annotations

import base64
import time
from typing import Any

from tools.registry import ToolContext
from zimil.providers.router_providers import synthesize_tts_gemini
from zimil.voice.voice_guard import extract_wav_features


def handle_telegram_webhook(handler: Any, app_state: Any, path: str, body: dict) -> bool:
    from web_app import _GUEST_RATE_BUCKETS, _GUEST_RATE_LOCK, _telegram_webhook_gate, _verify_owner_voice_b64

    import os as _os
    from zimil.web.telegram_bot import (
        extract_telegram_input,
        get_chat_prefs,
        handle_bot_command,
        send_telegram_reply,
        send_telegram_voice_bytes,
    )
    from zimil.providers.provider_health import record_provider_call
    expected_sec = (_os.environ.get("TELEGRAM_WEBHOOK_SECRET") or "").strip()
    got_sec = str(handler.headers.get("X-Telegram-Bot-Api-Secret-Token") or "").strip()
    _wg_ok, _wg_err = _telegram_webhook_gate(expected_sec, got_sec, str(handler.client_address[0] or ""))
    if not _wg_ok:
        handler._send_json({"ok": False, "error": _wg_err}, 403)
        return True
    msg_obj = body.get("message") or body.get("edited_message") or {}
    tok_tg = (_os.environ.get("TELEGRAM_BOT_TOKEN") or "").strip()
    parsed_tg = extract_telegram_input(msg_obj, tok_tg)
    if not parsed_tg.get("ok"):
        chat_err = str(parsed_tg.get("chat_id") or "")
        err_reply = str(parsed_tg.get("error_reply") or "")
        if tok_tg and chat_err and err_reply:
            send_telegram_reply(tok_tg, chat_err, err_reply)
        handler._send_json({"ok": True, "ignored": bool(parsed_tg.get("ignored")), "input_type": parsed_tg.get("input_type", "unknown")})
        return True
    txt_tg = str(parsed_tg["text"])
    chat_id_tg = str(parsed_tg["chat_id"])
    if parsed_tg.get("input_type") == "voice":
        from zimil.web.unified_commands import detect_guest_dictation as _detect_gdict
        from zimil.web.unified_commands import detect_guest_mode_phrase as _detect_gphrase

        if _detect_gdict(txt_tg) or _detect_gphrase(txt_tg):
            from zimil.core.privacy_shield import is_owner_telegram as _is_owner_tg_early

            _v_dec, _v_score = _verify_owner_voice_b64(
                app_state, handler._canonical_owner_id(), str(parsed_tg.get("audio_b64") or "")
            )
            _owner_chat_early = _is_owner_tg_early(chat_id_tg)
            if _v_dec == "not_owner":
                _refuse = "⛔ الصوت ده مش صوت المالك — ما نفّذتش وضع الضيف. لو أنت المالك: سجّل بصمة صوتك من ZiMiL (بصمة الوجه + الصوت) أو ابعت الأمر كتابةً من شات المالك."
                send_telegram_reply(tok_tg, chat_id_tg, _refuse)
                handler._send_json({"ok": True, "chat_id": chat_id_tg, "input_type": "voice", "guest_voice": "refused", "reply": _refuse})
                return True
            if _v_dec == "unavailable" and not _owner_chat_early:
                _refuse2 = "⛔ ما قدرتش أتأكد إن الصوت صوت المالك (بصمة الصوت لسه مش مفعّلة أو الصوت قصير/مش مفهوم) — فعّل «بصمة الوجه + الصوت» في ZiMiL الأول وبعدين ابعت تاني، أو اكتب الأمر من شات المالك."
                send_telegram_reply(tok_tg, chat_id_tg, _refuse2)
                handler._send_json({"ok": True, "chat_id": chat_id_tg, "input_type": "voice", "guest_voice": "unverified", "reply": _refuse2})
                return True
            from zimil.web.unified_commands import handle_unified_command as _huc_guest

            _gres = _huc_guest(
                txt_tg,
                db_path=app_state.memory.db_path,
                channel="telegram",
                user_id=chat_id_tg,
                is_owner=(_v_dec == "owner") or _owner_chat_early,
                voice_verified=True if _v_dec == "owner" else None,
            )
            _greply = str((_gres or {}).get("reply") or "تم.")
            if _v_dec == "owner":
                _greply = "🎙️ تم التحقق بالصوت: الصوت صوت المالك ✅\n" + _greply
            elif _v_dec == "unavailable":
                _greply = "⚠️ ملحوظة: بصمة الصوت لسه مش مفعّلة على السيرفر — نفّذت بناءً على شات المالك. فعّل بصمة صوتك في ZiMiL لتأكيد إضافي بالصوت قبل أي تنفيذ عن بُعد.\n" + _greply
            send_telegram_reply(tok_tg, chat_id_tg, _greply)
            handler._send_json({"ok": True, "chat_id": chat_id_tg, "input_type": "voice", "guest_voice": _v_dec, "reply": _greply})
            return True
    cmd_res = handle_bot_command(txt_tg, chat_id_tg, app_state.memory.db_path)
    if cmd_res is not None:
        send_telegram_reply(tok_tg, chat_id_tg, cmd_res["reply"])
        handler._send_json({
            "ok": True,
            "chat_id": chat_id_tg,
            "input_type": "command",
            "command": cmd_res["command"],
            "reply": cmd_res["reply"],
        })
        return True
    if parsed_tg.get("input_type") == "voice":
        from zimil.voice.wake_intent import evaluate_wake_intent
        wv_tg = evaluate_wake_intent(txt_tg)
        if not wv_tg.get("should_reply"):
            handler._send_json({"ok": True, "ignored": True, "input_type": "voice", "wake": "silenced"})
            return True
        if wv_tg.get("mode") == "ack":
            ack_tg = str(wv_tg.get("ack_reply") or "سامعك، أمرك.")
            send_telegram_reply(tok_tg, chat_id_tg, ack_tg)
            handler._send_json({"ok": True, "chat_id": chat_id_tg, "input_type": "voice", "reply": ack_tg, "wake": "ack"})
            return True
        txt_tg = str(wv_tg.get("command_tail") or txt_tg)[:600]
    from zimil.core.privacy_shield import enforce_public_privacy, guard_identity_reply, is_owner_telegram
    from zimil.voice.greeting_engine import format_turn_reply
    from zimil.ops.quota_guard import record_and_check_quota
    from zimil.memory.conversation_memory import (
        consume_pending_confirmation,
        get_history,
        maybe_set_pending_action,
        save_turn,
    )
    tg_is_owner = is_owner_telegram(chat_id_tg)
    if tg_is_owner and parsed_tg.get("input_type") == "voice" and parsed_tg.get("audio_b64"):
        try:
            # A normal voice message is not consent to create/update an identity
            # voiceprint. Only the separately approved voiceprint setting opens
            # this optional owner learning path.
            _voice_uid = handler._canonical_owner_id()
            _voice_settings = app_state.voice.get_settings(_voice_uid)
            if _voice_settings.get("approved"):
                from zimil.web.telegram_bot import convert_audio_to_wav16
                from zimil.voice.voice_guard import classify_voice_state

                _raw = base64.b64decode(str(parsed_tg["audio_b64"]))
                _wav = convert_audio_to_wav16(_raw, ".ogg")
                if _wav:
                    _feats = extract_wav_features(_wav)
                    if float(_feats.get("duration_s") or 0.0) >= 1.2:
                        _mood = str((classify_voice_state(_feats) or {}).get("state") or "normal")
                        if _mood not in ("normal", "tired", "happy", "calm", "loud"):
                            _mood = "normal"
                        app_state.voice.enroll(
                            _feats, mood=_mood, label="محادثة صوتية",
                            owner_id=_voice_uid,
                        )
        except Exception:
            pass
    conf_tg = consume_pending_confirmation(app_state.memory.db_path, chat_id_tg, txt_tg)
    if conf_tg is not None:
        rep_cf = enforce_public_privacy(conf_tg["reply"], is_owner=tg_is_owner)
        save_turn(app_state.memory.db_path, chat_id_tg, "user", txt_tg)
        save_turn(app_state.memory.db_path, chat_id_tg, "assistant", rep_cf)
        send_telegram_reply(tok_tg, chat_id_tg, rep_cf)
        handler._send_json({
            "ok": True,
            "chat_id": chat_id_tg,
            "input_type": parsed_tg.get("input_type", "text"),
            "reply": rep_cf,
            "source": "pending-confirm",
        })
        return True
    guarded_tg = guard_identity_reply(txt_tg, chat_id_tg, app_state.memory.db_path, is_owner=tg_is_owner)
    if guarded_tg is not None:
        send_telegram_reply(tok_tg, chat_id_tg, guarded_tg)
        handler._send_json({
            "ok": True,
            "chat_id": chat_id_tg,
            "input_type": parsed_tg.get("input_type", "text"),
            "reply": guarded_tg,
            "source": "privacy-shield",
        })
        return True
    now_ts = time.time()
    bkey = f"tg:{chat_id_tg}"
    with _GUEST_RATE_LOCK:
        bucket = [t for t in _GUEST_RATE_BUCKETS.get(bkey, []) if now_ts - t < 60.0]
        if len(bucket) >= 12:
            handler._send_json({"ok": True, "rate_limited": True})
            return True
        bucket.append(now_ts)
        _GUEST_RATE_BUCKETS[bkey] = bucket
    q_info = record_and_check_quota(app_state.memory.db_path, bkey, "messages")
    turn_idx = max(0, q_info["used"] - 1)
    t0_tg = time.time()
    tg_ctx = ToolContext(
        source="web" if tg_is_owner else "guest",
        allow_write=bool(tg_is_owner),
        memory_api=app_state.memory if tg_is_owner else None,
        chats_api=None,
        session_repo="",
        user_id="owner" if tg_is_owner else bkey,
        user_role="owner" if tg_is_owner else "user",
        assistant_name=app_state.auth.assistant_name("owner") if tg_is_owner else "",
    )
    tg_msgs = get_history(app_state.memory.db_path, chat_id_tg, limit=8) + [{"role": "user", "content": txt_tg}]
    res_tg = app_state.router.generate(tg_msgs, txt_tg, tg_ctx, allow_cache=True)
    ms_tg = int((time.time() - t0_tg) * 1000)
    src_tg = str(res_tg.get("source") or res_tg.get("model") or "local").split(":")[0]
    record_provider_call(app_state.memory.db_path, src_tg, ok=True, latency_ms=ms_tg)
    _steps_tg = res_tg.get("steps") or []
    _steps_txt = ""
    if tg_is_owner and isinstance(_steps_tg, list) and _steps_tg:
        _titles: list[str] = []
        for _st in _steps_tg:
            if isinstance(_st, dict):
                _t = str(_st.get("title") or _st.get("detail") or "").strip()
                if _t and _t not in _titles:
                    _titles.append(_t)
        if _titles:
            _steps_txt = "🧠 خطوات تفكيري:\n" + "\n".join(f"• {t}" for t in _titles[:6]) + "\n\n"
    reply_tg = format_turn_reply(txt_tg, str(res_tg.get("reply") or ""), turn_index=turn_idx, seed=bkey)
    if _steps_txt:
        reply_tg = (_steps_txt + reply_tg)[:3800]
    reply_tg = enforce_public_privacy(reply_tg, is_owner=tg_is_owner)[:3800]
    save_turn(app_state.memory.db_path, chat_id_tg, "user", txt_tg)
    save_turn(app_state.memory.db_path, chat_id_tg, "assistant", reply_tg)
    maybe_set_pending_action(app_state.memory.db_path, chat_id_tg, txt_tg, reply_tg)
    if q_info["warning"]:
        reply_tg = (reply_tg + "\n\n" + q_info["warning"])[:3800]
    if parsed_tg.get("input_type") == "voice":
        reply_tg = f"🎙️ سمعتك: «{txt_tg[:140]}»\n\n{reply_tg}"[:3800]
    try:
        from zimil.memory.offline_vault import record_vault_entry
        record_vault_entry("telegram_" + parsed_tg.get("input_type", "text"), txt_tg, reply_tg, source=src_tg, vault_path=app_state.memory.db_path.parent / "learning_vault.jsonl")
    except Exception:
        pass
    prefs_tg = get_chat_prefs(app_state.memory.db_path, chat_id_tg)
    sent_voice_tg = False
    if tg_is_owner and prefs_tg["voice_reply"] and reply_tg and len(reply_tg) <= 600:
        try:
            cfg_tts = app_state.runtime_cfg.get()
            audio_tg, mime_tg, _meta_tg = synthesize_tts_gemini(
                text=reply_tg,
                model_id=str(cfg_tts.get("tts_model") or "").strip() or None,
                voice=str(cfg_tts.get("tts_voice") or "").strip() or None,
                style_key=str(cfg_tts.get("tts_style") or "zimil_voice").strip(),
            )
            if audio_tg:
                sent_voice_tg = send_telegram_voice_bytes(
                    tok_tg, chat_id_tg, audio_tg,
                    filename="zimil_reply.wav", mime_type=mime_tg,
                )
        except Exception:
            sent_voice_tg = False
    if not sent_voice_tg:
        send_telegram_reply(tok_tg, chat_id_tg, reply_tg)
    handler._send_json({
        "ok": True,
        "chat_id": chat_id_tg,
        "input_type": parsed_tg.get("input_type", "text"),
        "stt": parsed_tg.get("stt", "none"),
        "voice_reply_pref": prefs_tg["voice_reply"],
        "voice_sent": sent_voice_tg,
        "reply": reply_tg,
        "source": str(res_tg.get("source") or res_tg.get("model") or "local"),
    })
    return True

    return True
