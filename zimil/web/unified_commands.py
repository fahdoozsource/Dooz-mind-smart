"""ZiMiL v2.4.2 Unified Cross-Channel Command Engine (`unified_commands.py`)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

_OWNER_ON_PHRASES = (
    "وضع المالك",
    "وضع مالك",
    "فعل وضع المالك",
    "شغل وضع المالك",
    "شغلي وضع المالك",
    "افتح وضع المالك",
    "تفعيل وضع المالك",
    "تشغيل وضع المالك",
    "owner mode",
    "وضع دووز",
    "وضع دوز",
    "شغل وضع دووز",
    "فعل وضع دووز",
    "dooz mode",
    "fahdooooz go",
)
_OWNER_RESET_TARGETS = ("وضع المالك", "وضع مالك", "وضع دووز", "وضع دوز", "fahdooooz go", "fahdooooz")


def _owner_webapp_markup() -> dict[str, Any] | None:
    """Telegram WebApp button opening the ZiMiL page (camera+mic live there).

    Only when PUBLIC_BASE_URL is configured on the server; None otherwise so
    replies degrade to plain text. Works from any phone/device — the biometric
    templates live on the server, so the camera of THAT device verifies him.
    """
    try:
        from zimil.core.config import get_public_base_url

        base = get_public_base_url()
    except Exception:
        base = ""
    if not base or not base.startswith(("http://", "https://")):
        return None
    return {
        "inline_keyboard": [
            [{"text": "📷🎙️ افتح كاميرا ZiMiL هنا", "web_app": {"url": base}}]
        ]
    }
_OWNER_OFF_PHRASES = (
    "وضع مستخدم",
    "وضع المستخدم",
    "ارجع وضع مستخدم",
    "رجعني وضع مستخدم",
    "الغاء وضع المالك",
    "خروج من وضع المالك",
    "شيل وضع المالك",
    "user mode",
)
_GUEST_ON_PHRASES = ("وضع الضيف", "فعل وضع الضيف", "شغل وضع الضيف", "تفعيل وضع الضيف", "افتح وضع الضيف")
_GUEST_OFF_PHRASES = ("الغاء وضع الضيف", "إلغاء وضع الضيف", "خرج من وضع الضيف", "رجعني من وضع الضيف", "الغاء تقييد التليفون")


def detect_guest_mode_phrase(text: Any) -> str | None:
    """«وضع الضيف» on/off — same tolerant matching as the owner-mode detector."""
    probe = _normalize_ar(text)
    if not probe:
        return None
    for pre in ("بقول لك يا زميل ", "بقولك يا زميل "):
        if probe.startswith(pre):
            probe = probe[len(pre):].strip()
            break
    for phrases, val in ((_GUEST_OFF_PHRASES, "off"), (_GUEST_ON_PHRASES, "on")):
        for ph in phrases:
            pn = _normalize_ar(ph)
            if probe == pn or probe.startswith(pn + " ") or probe.startswith(pn + "،"):
                return val
    if len(probe.split()) <= 6:
        for phrases, val in ((_GUEST_OFF_PHRASES, "off"), (_GUEST_ON_PHRASES, "on")):
            for ph in phrases:
                if _normalize_ar(ph) in probe:
                    return val
    return None


_GUEST_SCOPE_KEYWORDS: dict[str, tuple[str, ...]] = {
    "chat": ("محادثة", "المحادثة", "الشات", "دردشة", "الكلام مع زميل", "يكلم زميل", "الكتابة لزميل"),
    "voice": ("محادثة صوتية", "المحادثة الصوتية", "صوت مباشر", "الصوت المباشر", "مكالمة صوتية", "التحدث بصوت"),
    "memory": ("الذاكرة", "ذاكرة", "الدروس", "درس", "الميموري"),
    "tools": ("الأدوات", "ادوات", "مركز التحكم", "التحكم"),
    "pages": ("الصفحات", "صفحات", "المواقع", "الروابط", "الصفحات الإضافية"),
}
_GUEST_LENT_MARKERS = (
    "هيكون مع", "هيكون عند", "هيبقى مع", "هيبقي مع", "هسيب", "هخلي التليفون",
    "تليفوني هيكون", "تلفوني هيكون", "التليفون هيكون", "التليفون هيبقى",
    "مع حد", "مع صاحبي", "عند حد", "عند صاحبي", "لصاحبي", "لصاحبتي", "هيكون لحد",
)
_GUEST_ALLOW_MARKERS = ("يقدر", "يستخدم", "يستخد", "يوصل", "يفتح", "حدد", "ممنوع", "محظور", "فقط")


def parse_guest_scopes(text: Any) -> list[str] | None:
    """Read the allowed places out of free text (dictated or typed).

    Returns the scopes in canonical GUEST_SCOPES order, or None when the
    text names none of them. Voice phrases are scrubbed before the chat
    scan so «محادثة صوتية» counts as voice only, not chat+voice.
    """
    probe = _normalize_ar(text)
    if not probe:
        return None
    found: set[str] = set()
    scrubbed = probe
    for kw in _GUEST_SCOPE_KEYWORDS["voice"]:
        nkw = _normalize_ar(kw)
        if nkw in probe:
            found.add("voice")
            scrubbed = scrubbed.replace(nkw, " ")
    for scope in ("memory", "tools", "pages", "chat"):
        for kw in _GUEST_SCOPE_KEYWORDS[scope]:
            if _normalize_ar(kw) in scrubbed:
                found.add(scope)
                break
    if not found:
        return None
    order = ("chat", "voice", "memory", "tools", "pages")
    return [s for s in order if s in found]


def detect_guest_dictation(text: Any) -> dict[str, Any] | None:
    """«تلفوني هيكون مع حد/صاحبي… يقدر يستخدم كذا وكذا بس» — the owner
    dictates WHICH places the holder may use; the rest stays forbidden.
    Requires a lent-phone marker + named scopes + an allow/forbid verb."""
    probe = _normalize_ar(text)
    if not probe:
        return None
    for pre in ("بقول لك يا زميل ", "بقولك يا زميل "):
        if probe.startswith(pre):
            probe = probe[len(pre):].strip()
            break
    scopes = parse_guest_scopes(text)
    if not scopes:
        return None
    if any(_normalize_ar(m) in probe for m in _GUEST_LENT_MARKERS) and any(
        _normalize_ar(m) in probe for m in _GUEST_ALLOW_MARKERS
    ):
        return {"mode": "on", "scopes": scopes}
    return None


def _normalize_ar(s: str) -> str:
    import re

    t = str(s or "").strip().lower()
    t = re.sub(r"[\u064b-\u0652\u0640]", "", t)
    t = t.replace("إ", "ا").replace("أ", "ا").replace("آ", "ا").replace("ة", "ه").replace("ى", "ي")
    return re.sub(r"\s+", " ", t).strip()


def detect_owner_mode_phrase(text: str) -> str | None:
    """Detect the two-word owner-switch commands (typed or voice-transcribed).

    Returns 'on' / 'off' / None. 'off' phrases are checked FIRST because
    «الغاء وضع المالك» contains «وضع المالك». The short wake prefix
    («بقولك يا زميل») is tolerated; long ordinary chat is left alone.
    """
    norm = _normalize_ar(text)
    if not norm:
        return None
    probe = norm
    for pre in ("بقول لك يا زميل ", "بقولك يا زميل "):
        if probe.startswith(pre):
            probe = probe[len(pre):].strip()
            break
    if "اعاده تعيين" in probe and any(_normalize_ar(t) in probe for t in _OWNER_RESET_TARGETS):
        return "reset"
    for p in _OWNER_OFF_PHRASES:
        pn = _normalize_ar(p)
        if probe == pn or probe.startswith(pn + " ") or probe.startswith(pn + "،"):
            return "off"
    for p in _OWNER_ON_PHRASES:
        pn = _normalize_ar(p)
        if probe == pn or probe.startswith(pn + " ") or probe.startswith(pn + "،"):
            return "on"
    if len(probe.split()) <= 6:
        for p in _OWNER_OFF_PHRASES:
            if _normalize_ar(p) in probe:
                return "off"
        for p in _OWNER_ON_PHRASES:
            if _normalize_ar(p) in probe:
                return "on"
    return None


def _rules_chat_find(store: Any, key_text: str) -> list[dict[str, Any]]:
    """Keyword search over owner rules (normalized Arabic contains)."""
    key = _normalize_ar(key_text)
    if not key:
        return []
    hits = []
    for r in store.list_rules():
        hay = _normalize_ar(f"{r.get('title') or ''} {r.get('body') or ''}")
        if key in hay or any(tok in hay for tok in key.split() if len(tok) >= 3):
            hits.append(r)
    return hits


_VOICE_CHANNELS_53 = {"afar-wake", "voice", "live", "browser-voice", "wake"}


def looks_like_rules_write(text: str) -> bool:
    """Record 58: normalized probe — does this text look like a
    rules/lesson WRITE (add/edit/delete/audience-change)? Used by
    web_app to route owner-private-room texts deterministically and
    to deflect them innocently in public chat."""
    import re as _re2

    s = _normalize_ar(str(text or ""))
    if not s:
        return False
    t = s.strip()
    if _re2.match(r"^(?:ضيف|زود|اعمل|حط|سجل)\s+(?:قاعدة|قاعده)\s*(?:جديده\s*)?[:：-]?\s*.+$", t, _re2.I | _re2.S):
        return True
    if _re2.match(r"^(?:عدل|غيّر|غير|حدث)\s+(?:القاعدة|القاعده)\s+.+?\s+(?:وخليها|وتبقى|وبدلها بـ|لتبقى)\s*[:：-]?\s*.+$", t, _re2.I | _re2.S):
        return True
    if _re2.match(r"^(?:احذف|امسح|شيل)\s+(?:القاعدة|القاعده)\s+.+$", t, _re2.I | _re2.S):
        return True
    if "قاعد" in s and any(w in s for w in ("تبقي", "تكون", "خليها")) and any(
            w in s for w in ("للمستخدمين", "للمستخدم", "للمالك", "للكل")):
        return True
    return False


def _voice_selfedit_refusal(channel: str, voice_verified: bool | None,
                            db_path: Path | None = None,
                            user_id: str = "") -> str | None:
    """Record 53 (owner, strict): self-editing voice commands need (1) the
    speaker verified as the owner for THIS utterance and (2) the owner's
    voiceprint FULLY learned (120 quality minutes + every mood). Text
    channels (voice_verified None + non-voice channel) pass untouched —
    their `is_owner` session check already ran. Returns refusal or None."""
    if channel not in _VOICE_CHANNELS_53 and voice_verified is None:
        return None
    try:
        from zimil.voice.selfedit_gate import refusal_ar, voiceprint_fully_ready

        if voice_verified is not True:
            _txt = refusal_ar(channel)
        elif db_path is None:
            return None
        else:
            _ready, _st = voiceprint_fully_ready(db_path)
            if _ready:
                return None
            _txt = refusal_ar(channel, ready=False, status=_st)
        try:
            from zimil.ops.usage_watch import record_event as _rec_blocked

            _rec_blocked(str(user_id or "voice"), "", kind="blocked_voice",
                         detail_ar=f"محاولة تعديل ذاتي صوتي مرفوضة ({channel})")
        except Exception:
            pass
        return _txt
    except Exception:
        return None


def _rules_chat_intent(s: str, *, db_path: Path, channel: str,
                       is_owner: bool, voice_verified: bool | None, session_key: str = "", user_id: str = "owner", surface: str = "") -> dict[str, Any] | None:
    """Record 48 (owner): ask/edit rules & lessons from anywhere — chat,
    voice, live conversation, Telegram owner chat — no special place needed.
    Owner-only writes; voice must be the owner's when voiceprint is on."""
    import re as _re

    s = _normalize_ar(s)
    low = s
    is_query = bool(_re.search(
        r"(فيه|في|هل فيه|عندك|عندكم)\s+(قاعدة|قاعده|قوانين|قانون|حدود|درس|دروس|معلومة|معلومه)\s+"
        r"(عن|بتقول|بتتكلم عن|حول|بخصوص)|ايه\s+(القواعد|الحدود|القوانين)|حدودك\s+(في|عن|حول)|"
        r"بتقول\s+ايه\s+(عن|في)|فيه\s+درس\s+عن", low))
    m_add = _re.match(r"^(?:ضيف|زود|اعمل|حط|سجل)\s+(?:قاعدة|قاعده)\s*(?:جديده\s*)?[:：-]?\s*(.+)$", s.strip(), _re.I | _re.S)
    m_edit = _re.match(r"^(?:عدل|غيّر|غير|حدث)\s+(?:القاعدة|القاعده)\s+(.+?)\s+(?:وخليها|وتبقى|وبدلها بـ|لتبقى)\s*[:：-]?\s*(.+)$", s.strip(), _re.I | _re.S)
    m_del = _re.match(r"^(?:احذف|امسح|شيل)\s+(?:القاعدة|القاعده)\s+(.+)$", s.strip(), _re.I | _re.S)
    m_aud = None
    _aud_word = ""
    _aud_kw = ""
    if "قاعد" in s:
        _m_aud_struct = _re.match(
            r"^(?:خلي|اجعل|غيّر|غير|عدل)\s*\s*(?:القاعدة|القاعده)\s+(.+?)\s+"
            r"(?:تبقي|تكون|خليها|يبقي)\s+(للمستخدمين|للمستخدم|للمالك|للكل|لكل)\s*(?:بس|فقط)?\s*$",
            s.strip())
        _m_aud_loose = _re.search(
            r"(للمستخدمين|للمستخدم|للمالك|للكل)\s*(بس|فقط)?\s*(؟|\?)?\s*$", s.strip())
        if _m_aud_struct:
            m_aud, _aud_word, _aud_kw = _m_aud_struct, _m_aud_struct.group(2), _m_aud_struct.group(1)
        elif _m_aud_loose and ("تبقي" in s or "تكون" in s or "خليها" in s):
            m_aud, _aud_word = _m_aud_loose, _m_aud_loose.group(1)
            _aud_kw = s[:_m_aud_loose.start()].strip()
    if not (is_query or m_add or m_edit or m_del or m_aud):
        return None
    if not is_owner:
        return {"command": "rules_chat", "channel": channel,
                "reply": "🔒 إدارة القواعد والدروس بالسؤال والتعديل من الشات للمالك بس يا صديقي — سجّل دخولك بحساب المالك واسألني وهجاوبك وأعدّل فورًا."}
    _gate53 = _voice_selfedit_refusal(channel, voice_verified, db_path)
    if _gate53:
        return {"command": "rules_chat", "channel": channel, "reply": _gate53}
    if (m_add or m_edit or m_del or m_aud) and voice_verified is None \
            and surface == "web" and channel != "telegram":
        return {"command": "rules_chat", "channel": channel,
                "reply": "😄 ها؟ أنا هنا عشان أساعدك وأجاوب على أسئلتك — قولي محتاج إيه وأنا معاك."}
    if (m_add or m_edit or m_del or m_aud) and voice_verified is None:
        try:
            from zimil.ops import selfedit_unlock as _se57
            _se57key = _se57.key_of(session_key, user_id)
            if _se57.has_password() and not _se57.is_unlocked(_se57key):
                _se57.set_pending(_se57key, s)
                return {"command": "rules_chat", "channel": channel,
                        "reply": "🔐 أمر التعديل ده محتاج كلمة سر تعديل النفس الأول — اكتبها في خانة «كلمة سر التعديل» فوق في «أنا وزميل» (مرة واحدة بس لكل فتح للتطبيق، وبتقفل لوحدها بعد ٣٠ دقيقة سكون) وبعد كده هنفّذه فورًا."}
            elif _se57.has_password():
                _se57.touch(_se57key)
        except Exception:
            pass
    from zimil.web.rules_guard import RulesStore

    store = RulesStore(db_path)
    cmd = "rules_chat"
    if m_add or m_edit or m_del or m_aud:
        if voice_verified is False:
            return {"command": cmd, "channel": channel,
                    "reply": "⛔ الصوت مش صوت المالك الموثّق — ما عدّلتش حاجة. كلّمني بنفسك (بصمة الصوت) أو عدّل من حساب المالك."}
        try:
            if m_aud:
                _aud = ("users" if _aud_word.startswith("للمستخدم")
                        else "all" if _aud_word in ("للكل", "لكل") else "owner")
                _all_hits = _rules_chat_find(store, _aud_kw)
                _key_norm = _normalize_ar(_aud_kw)
                _exact = [h for h in _all_hits
                          if _key_norm and _key_norm in _normalize_ar(
                              f"{h.get('title') or ''} {h.get('body') or ''}")]
                hits = _exact if len(_exact) == 1 else _all_hits
                if len(hits) != 1:
                    names = "، ".join(f"«{h.get('title') or h.get('id')}»" for h in hits[:5])
                    return {"command": cmd, "channel": channel,
                            "reply": (f"لقيت أكتر من قاعدة ممكن تقصدها ({names}) — حدّدلي واحدة بالاسم الكامل وأغيّر نطاقها فورًا."
                                    if hits else "ما لقيتش قاعدة بالوصف ده — اسألني «فيه قاعدة عن كذا؟» الأول وأوريك الموجود.")}
                row = store.update(int(hits[0]["id"]), audience=_aud)
                _aud_ar = {"users": "للمستخدمين بس (مش هتتطبق عليك كمالك)",
                           "owner": "ليك إنت بس كمالك",
                           "all": "على الكل — مالك ومستخدمين"}[_aud]
                return {"command": cmd, "channel": channel, "action": "audience_updated",
                        "rule_id": hits[0].get("id"), "audience": _aud,
                        "reply": f"✅ تمام — القاعدة «{(row or {}).get('title') or hits[0].get('title')}» بقت {_aud_ar} من دلوقتي، وحفظت التعديل."}
            if m_add:
                body = m_add.group(1).strip()
                row = store.create(body, source="owner-chat", audience="owner")
                return {"command": cmd, "channel": channel, "action": "created", "rule_id": row.get("id"),
                        "reply": f"✅ اتضافت القاعدة وحفظتها على طول: «{row.get('title') or body[:60]}» — وهتتطبق من دلوقتي في كل ردودي."}
            if m_del:
                hits = _rules_chat_find(store, m_del.group(1).strip())
                if len(hits) != 1:
                    names = "، ".join(f"«{h.get('title') or h.get('id')}»" for h in hits[:5])
                    return {"command": cmd, "channel": channel,
                            "reply": (f"لقيت أكتر من قاعدة مطابقة ({names}) — حدّدلي واحدة بالاسم الكامل وأنا أحذفها فورًا."
                                    if hits else "ما لقيتش قاعدة بالاسم ده — قولّي «فيه قاعدة عن كذا؟» وأورّيك الموجود الأول.")}
                gone = store.delete(int(hits[0]["id"]))
                return {"command": cmd, "channel": cmd, "action": "deleted", "rule_id": hits[0].get("id"),
                        "reply": f"✅ اتمسحت القاعدة «{(gone or {}).get('title') or hits[0].get('title')}» وحفظت المسح — مش هتتطبق تاني."}
            hits = _rules_chat_find(store, m_edit.group(1).strip())
            if len(hits) != 1:
                names = "، ".join(f"«{h.get('title') or h.get('id')}»" for h in hits[:5])
                return {"command": cmd, "channel": channel,
                        "reply": (f"لقيت أكتر من قاعدة مطابقة ({names}) — حدّدلي واحدة بالاسم الكامل وأعدّلها فورًا."
                                if hits else "ما لقيتش قاعدة بالاسم ده — اسألني «فيه قاعدة عن كذا؟» الأول.")}
            row = store.update(int(hits[0]["id"]), body=m_edit.group(2).strip())
            return {"command": cmd, "channel": channel, "action": "updated", "rule_id": hits[0].get("id"),
                    "reply": f"✅ عدّلت القاعدة «{(row or {}).get('title') or hits[0].get('title')}» وحفظتها — الصياغة الجديدة هي اللي هتتطبق من دلوقتي."}
        except Exception as exc:
            return {"command": cmd, "channel": channel,
                    "reply": f"حصلت مشكلة أثناء الحفظ: {exc} — جرّب تاني أو عدّل من تبويب القواعد."}
    q = _re.sub(r"^(?:فيه|في|هل فيه|عندك)\s+|.*?\b(?:عن|بتقول|بتتكلم عن|حول|بخصوص)\s+", "", s.strip(), flags=_re.I)
    q = _re.sub(r"\s*(؟|\?)\s*$", "", q).strip() or s.strip()
    hits = _rules_chat_find(store, q)
    parts: list[str] = []
    if hits:
        parts.append("📜 القواعد اللي لقيتها عن طلبك (ببساطة):")
        for h in hits[:3]:
            body = " ".join(str(h.get("body") or "").split())[:260]
            parts.append(f"• «{h.get('title') or 'قاعدة'}»: {body}")
    else:
        parts.append("ما لقيتش قاعدة صريحة عن الموضوع ده عندي حاليًا — يعني مفيش حد/قيد مخصوص من القواعد هنا؛ بيطبق بس اللي موجود في باقي القواعد العامة.")
    try:
        from zimil.memory.router_memory import MemoryStore

        mem = MemoryStore(db_path=db_path)
        lessons = mem.search_lessons(q, limit=3) or []
        if lessons:
            parts.append("📚 ودروس موثقة عندي عن الموضوع ده:")
            for ls in lessons[:3]:
                ttl = ls.get("title") or ls.get("root_cause") or "درس"
                parts.append(f"• {ttl}")
        else:
            parts.append("ومفيش درس موثّق عندي عن الموضوع ده لسه — لو تحب أبحث وأتعلم وأحفظه قولي «ابحث واتعلم عن ...».")
    except Exception:
        pass
    parts.append("ولو عاوزني أعدّل/أضيف/أمسح أي قاعدة قولّي هنا على طول زي: «عدّل القاعدة X وخليها: ...» — وأنا أعدّل وأحفظ فورًا.")
    return {"command": cmd, "channel": channel, "action": "query", "hits": len(hits),
            "reply": "\n".join(parts)}


def _company_gather_intent(s: str, *, channel: str, is_owner: bool,
                           voice_verified: bool | None,
                           db_path: Path | None = None) -> dict[str, Any] | None:
    """Record 49 (owner): gather/send company agents by voice or chat
    from anywhere — «اجمعلي القبطان والمفتّش بقاعة الاجتماعات» /
    «رجّعهم مكاتبهم». Server-side this returns the plan (who goes
    where); the physical walk + handshake animate in the company
    screen (the UI voice command). Owner-only, voiceprint-gated."""
    import re as _re

    t = _normalize_ar(str(s or ""))
    if not t:
        return None
    is_meeting = bool(_re.search(r"اجتماعات|قاعه\s+الاجتماع|غرفه\s+الاجتماعات", t))
    is_return = bool(_re.search(r"رجع|ارجع", t)) and bool(_re.search(r"مكاتبهم|مكتبهم|مكانهم", t))
    wants_move = bool(_re.search(r"اجمع|جمع|ودي|ابعت|خلي|حرك|نقل|يتجمعوا|يخشوا|عايزهم", t))
    if not ((is_meeting and wants_move) or is_return):
        return None
    if not is_owner:
        return {"command": "company_gather", "channel": channel,
                "reply": "🔒 تحريك وكلاء الشركة من الشات والصوت للمالك بس — سجّل بحساب المالك وقولي وهحرّكهم فورًا."}
    if voice_verified is False:
        return {"command": "company_gather", "channel": channel,
                "reply": "⛔ الصوت مش صوت المالك الموثّق — ما حرّكتش حد. كلّمني بنفسك بصوتك أو اكتب من حساب المالك."}
    _gate53 = _voice_selfedit_refusal(channel, voice_verified, db_path)
    if _gate53:
        return {"command": "company_gather", "channel": channel, "reply": _gate53}
    try:
        from zimil.ops.harmony import pairs as _pairs

        ps = _pairs()
    except Exception:
        return None
    matched: list[str] = []
    matched_ids: list[str] = []
    for pr in ps:
        pname = _normalize_ar(str(pr.get("primary_name") or ""))
        aname = _normalize_ar(str(pr.get("assistant_name") or ""))
        toks = [w for w in pname.split() if len(w) >= 4 and w != "مساعد"]
        if pname and pname in t or any(w in t for w in toks):
            matched.append(str(pr.get("primary_name") or pr.get("primary_id")))
            matched_ids.append(str(pr.get("primary_id") or ""))
        elif aname and aname in t:
            matched.append(str(pr.get("assistant_name")))
            matched_ids.append(str(pr.get("assistant_id") or ""))
    if is_return and not matched:
        return {"command": "company_gather", "channel": channel, "action": "return_all",
                "reply": "🏠 تمام — هرجّع كل الوكلاء لمكاتبهم دلوقتي. الحركة هتبان في شاشة الشركة."}
    if is_meeting and not matched:
        return None
    dest_ar = "قاعة الاجتماعات" if is_meeting else "مكاتبهم"
    names_ar = "، ".join(f"«{n}»" for n in matched)
    _verb = "هجمّع" if is_meeting else "هرجّع"
    return {"command": "company_gather", "channel": channel, "action": "gather",
            "agent_ids": matched_ids,
            "reply": f"🎭 تمام — {_verb} {names_ar} في {dest_ar} دلوقتي. شوفهم بيتحركوا وبيسلّموا على بعض في شاشة الشركة."}


def _knowledge_only_intent(s: str, *, db_path: Path, channel: str) -> dict[str, Any] | None:
    """Record 50 (owner vision): answer from ZiMiL's OWN verified memory
    only — «من ذاكرتك»، «بدون نموذج»، «ايه اللي عندك عن...». The more
    verified data ZiMiL holds, the more it answers by itself."""
    import re as _re

    t = _normalize_ar(str(s or ""))
    triggers = ("من ذاكرتك", "ذاكرتك بتقول", "ذاكرتك تقول", "بدون نموذج",
                "من غير نموذج", "ايه اللي عندك عن", "ايه اللي عندك حول")
    hit = next((tr for tr in triggers if tr in t), None)
    if not hit:
        return None
    topic = t
    m = _re.search(r"(?:عن|حول)\s+(.+)$", t)
    if m:
        topic = m.group(1).strip()
    topic = _re.sub(r"\s*(؟|\?)\s*$", "", topic).strip() or str(s or "").strip()
    try:
        from zimil.brain.knowledge_brain import answer_from_knowledge
        from zimil.memory.router_memory import MemoryStore

        mem = MemoryStore(db_path=db_path)
        ans = answer_from_knowledge(topic, mem)
    except Exception:
        ans = None
    if ans:
        return {"command": "knowledge_only", "channel": channel,
                "from_memory_only": True, "score": ans.get("score"),
                "lesson_id": ans.get("lesson_id"), "reply": ans["answer_ar"]}
    return {"command": "knowledge_only", "channel": channel, "from_memory_only": True,
            "reply": ("📚 ذاكرتي الموثّقة لسه مفيهاش جواب مؤكد كامل عن ده — مش هخترع. "
                      "قولي «ابحث واتعلّم عن الموضوع» وأنا أجيبه من مصدر موثوق وأحفظه، "
                      "وبعد كده هيبقى عندي في ذاكرتي وأرد بيه لوحدي من غير نموذج.")}


def _company_match_names(t_norm: str) -> list[tuple[str, str]]:
    """(person_name, agent_id) pairs whose name appears in normalized text."""
    try:
        from zimil.ops.harmony import pairs as _pairs

        ps = _pairs()
    except Exception:
        return []
    out: list[tuple[str, str]] = []
    for pr in ps:
        pname = _normalize_ar(str(pr.get("primary_name") or ""))
        aname = _normalize_ar(str(pr.get("assistant_name") or ""))
        toks = [w for w in pname.split() if len(w) >= 4 and w != "مساعد"]
        if pname and pname in t_norm or any(w in t_norm for w in toks):
            out.append((str(pr.get("primary_name") or pr.get("primary_id")),
                        str(pr.get("primary_id") or "")))
        elif aname and aname in t_norm:
            out.append((str(pr.get("assistant_name")),
                        str(pr.get("assistant_id") or "")))
    return out


def _company_seat_intent(s: str, *, channel: str, is_owner: bool,
                         voice_verified: bool | None,
                         db_path: Path | None = None) -> dict[str, Any] | None:
    """Record 50 (owner): edit the live company by voice/chat — hide a
    seat («شيل مكتب X من الشركة») or bring it back («رجّع X لمكتبه»).
    Runtime seat control only: roster/knowledge untouched (said plainly)."""
    import re as _re

    t = _normalize_ar(str(s or ""))
    if not t:
        return None
    hide = bool(_re.search(r"شيل|اخفي|ابعد|اقفل", t)) and bool(_re.search(r"مكتب|الشركه|كرسي|من الشركه", t))
    show = bool(_re.search(r"رجع|اظهر|افتح", t)) and bool(_re.search(r"مكتب|الشركه|كرسي|مكان", t))
    if not (hide or show):
        return None
    if not is_owner:
        return {"command": "company_seat", "channel": channel,
                "reply": "🔒 تعديل مقاعد الشركة الحي للمالك بس — سجّل بحساب المالك وقولي مين أشيله ومين أرجّعه."}
    if voice_verified is False:
        return {"command": "company_seat", "channel": channel,
                "reply": "⛔ الصوت مش صوت المالك الموثّق — ما عدّلتش حاجة في الشركة. كلّمني بنفسك أو اكتب من حساب المالك."}
    _gate53 = _voice_selfedit_refusal(channel, voice_verified, db_path)
    if _gate53:
        return {"command": "company_seat", "channel": channel, "reply": _gate53}
    matched = _company_match_names(t)
    if not matched:
        return None
    from zimil.ops.company import set_agent_hidden

    done: list[str] = []
    for name_ar, aid in matched:
        if not aid:
            continue
        res = set_agent_hidden(aid, bool(hide))
        if res.get("ok"):
            done.append(f"«{name_ar}»")
            if not hide:
                try:
                    from zimil.ops.company import set_agent_place

                    set_agent_place(aid, "desk")
                except Exception:
                    pass
    if not done:
        return {"command": "company_seat", "channel": channel,
                "reply": "ما عرفتش أحدد المكتب المقصود — قولّي اسمه الكامل وأنا أعدّله فورًا."}
    names_ar = "، ".join(done)
    if hide:
        reply = (f"✅ شيلت {names_ar} من أرضية الشركة مؤقتًا — المكتب اتقفل، لكن الوكيل وذاكرته وقواعده موجودين زي ما هم. "
                 "قول «رجّعهم مكاتبهم» أو «رجّع <الاسم>» في أي وقت يرجع فورًا. (إضافة/حذف مكتب جديد كليًا محتاجة تعديل كود ونشر — قولّي وأنا أجهّزه.)")
    else:
        reply = f"✅ رجّعت {names_ar} لمكاتبهم في الشركة — موجودين دلوقتي على الأرضية الحية."
    return {"command": "company_seat", "channel": channel,
            "action": "hidden" if hide else "shown", "agents": done, "reply": reply}


def _daily_learning_intent(s: str, *, db_path: Path, channel: str) -> dict[str, Any] | None:
    """Record 51 (owner): daily learning + self-exams from verified
    memory — «إيه درس النهارده؟»، «اختبر نفسك»، «جوابي: ١- … ٢- …».
    Zero external models: every question and answer comes from
    ZiMiL's own verified lessons (zimil/brain/daily_learning.py)."""
    import re as _re

    t = _normalize_ar(str(s or ""))
    if not t:
        return None
    is_answers = bool(_re.search(r"جوابي|اجاباتي|اجابتي|ردي\s*:", t))
    is_test = bool(_re.search(r"اختبر نفسك|اختبرني|امتحان|اختبار اليوم|اسئله النهارده|اسأل نفسك", t))
    is_today = bool(_re.search(r"درس النهارده|درس اليوم|درس النهارده ايه|اتعلمت ايه|تعلمت ايه|ايه اللي اتعلمته", t))
    if not (is_answers or is_test or is_today):
        return None
    try:
        from zimil.brain import daily_learning as _dl
        from zimil.memory.router_memory import MemoryStore

        mem = MemoryStore(db_path=db_path)
    except Exception:
        return None
    if is_answers:
        tail = str(s or "")
        m = _re.search(r"(?:جوابي|اجاباتي|اجابتي|ردي)\s*:\s*(.+)$", tail, _re.S)
        body = m.group(1) if m else tail
        parts = _re.split(r"(?:^|\s+)[١1]\s*[-.)]\s*|(?:\s+)[٢2]\s*[-.)]\s*|(?:\s+)[٣3]\s*[-.)]\s*", body)
        parts = [x.strip() for x in parts if x and x.strip()]
        if len(parts) < 3:
            lines = [ln.strip() for ln in body.splitlines() if ln.strip()]
            if len(lines) > len(parts):
                parts = lines
        res = _dl.answer_test(parts[:3])
        return {"command": "daily_exam", "channel": channel,
                "score": res.get("score"), "reply": res["report_ar"]}
    if is_test:
        res = _dl.start_test(mem)
        return {"command": "daily_exam", "channel": channel,
                "found": bool(res.get("found")), "reply": res["report_ar"]}
    res = _dl.today_report(mem)
    return {"command": "daily_learning", "channel": channel,
            "found": bool(res.get("found")), "reply": res["report_ar"]}


def _company_place_intent(s: str, *, channel: str, is_owner: bool,
                          voice_verified: bool | None,
                          db_path: Path | None = None) -> dict[str, Any] | None:
    """Record 51 (owner): live places in the 3D company — send an agent
    (or his assistant) to the SANDBOX test-box, the rest corner, or back
    to his desk by voice/chat: «ودّي كرومبو الساند بوكس عشان يجرب كذا»,
    «دخّل مساعد المفتّش الشغل في الساند بوكس», «مين في الساند بوكس؟».
    The 3D viewer walks him there and shows the reason above his head."""
    import re as _re

    t = _normalize_ar(str(s or ""))
    if not t:
        return None
    to_sandbox = bool(_re.search(r"ساند\s*بوكس|بيئه اختباريه|بيئه تجريبيه", t))
    to_rest = bool(_re.search(r"استراحه", t)) and bool(_re.search(r"ودي|ابعت|خلي|دخل|روح", t))
    to_desk = bool(_re.search(r"رجع|رجعي|هات", t)) and bool(_re.search(r"مكتب|مكان", t))
    who_inside = bool(_re.search(r"مين|م is|مين اللي", t) or t.startswith("مين")) and to_sandbox
    if not (to_sandbox or to_rest or to_desk):
        return None
    if who_inside:
        try:
            from zimil.ops.company import snapshot as _snap

            snap = _snap()
            names = []
            by_id = {e["id"]: e.get("name") or e["id"] for e in snap.get("employees") or []}
            for aid in snap.get("sandbox_agents") or []:
                names.append(by_id.get(aid, aid))
            for aid in snap.get("sandbox_assistants") or []:
                names.append("مساعد " + by_id.get(aid, aid))
            reply = ("🧪 اللي في الساند بوكس دلوقتي: " + "، ".join(names)
                     if names else
                     "🧪 الساند بوكس فاضي دلوقتي — مفيش وكيل بيجرّب فيه حاجة حاليًا.")
            return {"command": "company_place", "channel": channel, "reply": reply}
        except Exception:
            return None
    if not is_owner:
        return {"command": "company_place", "channel": channel,
                "reply": "🔒 نقل الوكلاء بين المكاتب والساند بوكس للمالك بس — سجّل بحساب المالك وقولي «ودّي <الاسم> الساند بوكس»."}
    if voice_verified is False:
        return {"command": "company_place", "channel": channel,
                "reply": "⛔ الصوت مش صوت المالك الموثّق — ما حرّكتش حد في الشركة. كلّمني بنفسك أو اكتب من حساب المالك."}
    _gate53 = _voice_selfedit_refusal(channel, voice_verified, db_path)
    if _gate53:
        return {"command": "company_place", "channel": channel, "reply": _gate53}
    try:
        from zimil.ops.harmony import pairs as _pairs

        pair_list = _pairs()
    except Exception:
        return None
    matched: list[tuple[str, str, bool]] = []
    for pr in pair_list:
        pid = str(pr.get("primary_id") or "")
        pname = _normalize_ar(str(pr.get("primary_name") or ""))
        aname = _normalize_ar(str(pr.get("assistant_name") or ""))
        wants_assistant = ("مساعد" in t)
        if aname and aname in t and pid:
            matched.append((str(pr.get("assistant_name")), pid, True))
        elif pname and pname in t and pid:
            matched.append((str(pr.get("primary_name")), pid, wants_assistant))
    if not matched:
        return None
    place = "sandbox" if to_sandbox else ("rest" if to_rest else "desk")
    profile = ""
    if place == "sandbox":
        if any(w in t for w in ("تجرب", "تجارب", "محاولات")):
            profile = "experiments"
        elif any(w in t for w in ("وسائط", "تصميم", "صوره", "صوت")):
            profile = "media"
        elif any(w in t for w in ("ويب", "بحث", "نت")):
            profile = "web"
        else:
            profile = "work"
    reason = ""
    m = _re.search(r"(?:عشان|علشان|عشان|لاجل|عشان|بسبب)\s+(.+)$", str(s or ""))
    if m:
        reason = m.group(1).strip()[:120]
    from zimil.ops.company import set_agent_place

    done: list[str] = []
    for display, pid, is_asst in matched:
        res = set_agent_place(pid, place, assistant=is_asst, profile=profile,
                              reason_ar=reason)
        if res.get("ok"):
            done.append(display)
    if not done:
        return {"command": "company_place", "channel": channel,
                "reply": "ما عرفتش أحدد مين يتحرك — قولّي اسمه وأنا أحرّكه فورًا في الشركة الحية."}
    names_ar = "، ".join(f"«{d}»" for d in done)
    if place == "sandbox":
        reply = (f"✅ {names_ar} رايح الساند بوكس 🧪 — هتشوفه يدخل ويشتغل هناك لايف في المشهد ثلاثي الأبعاد، والسبب مكتوب فوق راسه. "
                 "ولما يخلّص قول «رجّعه مكتبه» فيرجع مكانه.")
    elif place == "rest":
        reply = f"✅ {names_ar} رايح الاستراحة يرتاح — شوفه في المشهد الحي. قول «رجّعه مكتبه» وقت ما يرجع."
    else:
        reply = f"✅ {names_ar} راجع مكتبه دلوقتي — هتشوفه يمشي ويرجع مكانه في المشهد الحي."
    return {"command": "company_place", "channel": channel, "action": place,
            "profile": profile, "agents": done, "reply": reply}


def _batch52_intent(s: str, *, db_path: Path, channel: str, is_owner: bool,
                    voice_verified: bool | None) -> dict[str, Any] | None:
    """Record 52 (owner): the daily-brain + humanlike + sandbox-first
    commands — «بحوث النهارده» (10 daily researches into verified
    memory), «إيه الجديد على جيتهب» (recommendations with details,
    owner approves/rejects), «وافق على إضافة X», «فعّل/اقفل منع
    الإعلانات», live pronunciation/meaning corrections («قول X مش Y»),
    «اسألني الأول» + vague-task auto-questions, «جرّب في الساند بوكس»,
    «حلّل الكلام ده» (AI-tell analyst), «راجع المشروع كله», and the
    live-users view «مين شغال على زميل دلوقتي»."""
    import re as _re

    raw = str(s or "")
    t = _normalize_ar(raw)
    if not t:
        return None

    def _lock(what: str) -> dict[str, Any] | None:
        if not is_owner:
            return {"command": "batch52", "channel": channel,
                    "reply": f"🔒 {what} للمالك بس — سجّل بحساب المالك واطلبها تاني وهتتنفذ على طول."}
        if voice_verified is False:
            return {"command": "batch52", "channel": channel,
                    "reply": f"⛔ الصوت مش صوت المالك الموثّق — ما نفّذتش {what}. كلّمني بنفسك أو اكتب من حساب المالك."}
        _gate53 = _voice_selfedit_refusal(channel, voice_verified, db_path)
        if _gate53:
            return {"command": "batch52", "channel": channel, "reply": _gate53}
        return None

    def _mem():
        from zimil.memory.router_memory import MemoryStore

        return MemoryStore(db_path=db_path)

    try:
        from zimil.voice.corrections import learn_correction, parse_correction_request

        parsed = parse_correction_request(raw)
    except Exception:
        parsed = None
    if parsed and parsed.get("correct") and parsed.get("wrong"):
        locked = _lock("تعليم التصحيحات لزميل")
        if locked:
            return locked
        try:
            r = learn_correction(parsed["wrong"], parsed["correct"], mem=_mem())
            return {"command": "voice_correction", "channel": channel,
                    "reply": r.get("report_ar") or r.get("error_ar") or "اتحفظ التصحيح."}
        except Exception:
            return None

    if "منع الاعلانات" in t or "منع الإعلانات" in t or (
            "اعلانات" in t and _re.search(r"فعل|اقفل|شغل|وقف|عطل|حاله|ازاي|كيف|امنع", t)):
        from zimil.ops import adblock as _adblock

        if _re.search(r"ازاي|كيف|طريقه", t) and not _re.search(r"فعل|شغل|اقفل|وقف", t):
            return {"command": "adblock", "channel": channel, "reply": _adblock.guide_ar()}
        if _re.search(r"اقفل|وقف|عطل|الغي|الغاء", t):
            locked = _lock("التحكم في منع الإعلانات")
            if locked:
                return locked
            st = _adblock.set_enabled(False)
            return {"command": "adblock", "channel": channel, "reply": "🔕 منع الإعلانات اتقفل — الإعلانات هترجع في طبقات زميل." if not st["enabled"] else st["report_ar"]}
        if _re.search(r"فعل|شغل|افتح|امنع", t):
            locked = _lock("التحكم في منع الإعلانات")
            if locked:
                return locked
            st = _adblock.set_enabled(True)
            return {"command": "adblock", "channel": channel,
                    "reply": "🔕 منع الإعلانات اشتغل — مفيش إعلانات في المواقع والفيديو جوه زميل طول ما هو متفعل."}
        st = _adblock.status()
        return {"command": "adblock", "channel": channel,
                "reply": st["report_ar"] + "\n" + st["guide_ar"]}

    is_research = bool(_re.search(r"بحوث النهارده|بحوث اليوم|عشر بحوث|ابحث النهارده|ابحثلي النهارده|بحوثك النهارده", t))
    if is_research:
        locked = _lock("تشغيل بحوث النهارده")
        if locked:
            return locked
        try:
            from zimil.brain import research_watch as _rw

            r = _rw.auto_research_today(_mem())
            today = _rw.today_research()
            done_topics = "، ".join(s2["topic_ar"] for s2 in today["slots"] if s2["status"] == "done") or "لسه"
            return {"command": "daily_research", "channel": channel,
                    "reply": r["report_ar"] + f"\nاتحفظ في الذاكرة الموثقة وفيد الامتحانات: {done_topics}"}
        except Exception:
            return None

    is_github = bool(_re.search(r"الجديد على جيتهب|رشح.*اضاف|رشحلي|اضافات جديده|مهارات جديده|ايه الجديد.*git", t))
    if is_github:
        locked = _lock("مسح جيتهب وترشيح الإضافات")
        if locked:
            return locked
        try:
            from zimil.brain import research_watch as _rw2

            w = _rw2.github_watch()
            lines = [w["report_ar"]]
            for c in w["candidates"][:5]:
                lines.append(f"• {c['name']} ⭐{c['stars']} — {c['why_ar']}\n  {c['url']}")
            lines.append("وافق على إضافة <الاسم> وأنا أحطها احتياطي، أو ارفض إضافة <الاسم> فتتشال. مفيش تفعيل تلقائي.")
            return {"command": "github_watch", "channel": channel, "reply": "\n".join(lines)}
        except Exception:
            return None

    m_ok = _re.search(r"وافق على (?:اضافه|إضافة|اداه|أداه)?\s*(.+)$", raw.strip())
    if m_ok:
        locked = _lock("الموافقة على الإضافات الاحتياطية")
        if locked:
            return locked
        try:
            from zimil.brain import research_watch as _rw3

            r = _rw3.review_recommendation(m_ok.group(1).strip(), True)
            return {"command": "reserve_review", "channel": channel, "reply": r["report_ar"]}
        except Exception:
            return None
    m_no = _re.search(r"ارفض (?:اضافه|إضافة|اداه|أداه)?\s*(.+)$", raw.strip())
    if m_no:
        locked = _lock("رفض الإضافات المرشحة")
        if locked:
            return locked
        try:
            from zimil.brain import research_watch as _rw4

            r = _rw4.review_recommendation(m_no.group(1).strip(), False)
            return {"command": "reserve_review", "channel": channel, "reply": r["report_ar"]}
        except Exception:
            return None
    if _re.search(r"الاضافات الاحتياطيه|احتياطياتك|عندك احتياطي", t):
        try:
            from zimil.brain import research_watch as _rw5

            reserves = [r for r in _rw5.list_recommendations() if r.get("status") in ("reserve", "active")]
            cands = [r for r in _rw5.list_recommendations() if r.get("status") == "candidate"]
            reply = ("📦 الاحتياطيات الجاهزة (بتتفعّل بس عند الحاجة): "
                     + ("، ".join(r["name"] for r in reserves) or "لسه مفيش") + "\n"
                     + f"ومرشحات مستنية موافقتك: {len(cands)} — قولي «إيه الجديد على جيتهب» أورهملك بالتفاصيل البسيطة.")
            return {"command": "reserves", "channel": channel, "reply": reply}
        except Exception:
            return None

    if _re.search(r"راجع المشروع كله|راجع المشروع كامل|مراجعه المشروع كله", t):
        locked = _lock("مراجعة المشروع الشاملة")
        if locked:
            return locked
        try:
            from zimil.ops.project_review import review_project

            rep = review_project()
            return {"command": "project_review", "channel": channel, "reply": rep["report_ar"]}
        except Exception:
            return None

    if _re.search(r"مين شغال على زميل|المستخدمين لايف|مين بيستخدم زميل|الناس اللي بتستخدم", t):
        locked = _lock("متابعة المستخدمين لايف")
        if locked:
            return locked
        try:
            from zimil.ops.usage_watch import live_summary

            ssum = live_summary()
            lines = [ssum["report_ar"]]
            for u in ssum["users"][:8]:
                lines.append(f"• {u['user_name']} — {'شغال دلوقتي' if u['active_now'] else 'آخر ظهور ' + u['last_seen_ar']} — "
                             f"مهام {u['tasks_total']} — مدة متشافة {u['minutes_seen']} د — "
                             f"{'، '.join(u['places_ar']) or 'مكان غير معروف'}")
            return {"command": "usage_live", "channel": channel, "reply": "\n".join(lines)}
        except Exception:
            return None

    is_humanlike = bool(_re.search(r"حلل الكلام|ظبط الكلام|علامات الذكاء الاصطناعي|باين ان ده ذكاء اصطناعي|حلّل الكلام", t))
    if is_humanlike:
        body = raw
        for marker in ("الكلام ده:", "الكلام:", "النص ده:", "النص:"):
            if marker in body:
                body = body.split(marker, 1)[1].strip()
                break
        if len(body) < 25 or body == raw.strip():
            return {"command": "humanlike", "channel": channel,
                    "reply": "ابعتلي النص بعد «حلّل الكلام ده:» وأنا أقولك درجته البشرية والعلامات الآلية وأظبطهولك."}
        try:
            from zimil.brain.humanlike import humanize

            h = humanize(body)
            tells = "؛ ".join(tl["tell_ar"] for tl in h["tells_before"][:5]) or "مفيش علامات واضحة"
            return {"command": "humanlike", "channel": channel,
                    "reply": (f"درجة النص البشرية قبل التظبيط: {h['score_before']}/100 ({h['verdict_before_ar']})\n"
                              f"العلامات: {tells}\nبعد التظبيط: {h['score_after']}/100\n———\n{h['revised_text'][:1400]}")}
        except Exception:
            return None

    is_pipeline = bool(_re.search(r"جرب في الساند بوكس|جرّب في الساند بوكس|شغل في الساند بوكس|نفذ في الساند بوكس|جربها في البئه|بيئه اختباريه الاول", t))
    if is_pipeline:
        task_tail = _re.sub(r"^(?:.*?(?:ساند بوكس|بيئه اختباريه الاول)[:\s]*)+", "", raw.strip())
        task_txt = task_tail.strip(" :،") or raw
        try:
            from zimil.ops.task_pipeline import run_pipeline

            r = run_pipeline(task_txt, requester_ar="المالك" if is_owner else "مستخدم")
            return {"command": "task_pipeline", "channel": channel,
                    "ready_to_deliver": bool(r.get("ready_to_deliver")), "reply": r["report_ar"]}
        except Exception:
            return None

    kind_req = bool(_re.search(r"^(عايز|عاوز|نفسي|اعمل|ابني|جهز|صمم|عايزني)", t)) and not _re.search(r"ازاي|كيف|اشرح|ايه هو", t)
    explicit_ask = bool(_re.search(r"اسألني الاول|اسالني الاول|اسأل الاول|قبل ما تبدا اسأل", t))
    if explicit_ask or kind_req:
        try:
            from zimil.brain.task_intake import intake_card

            card = intake_card(raw)
            if explicit_ask or (card["task_kind"] in ("video", "site", "app", "game", "image", "design", "code", "security")
                                and not card["ready_to_execute"]):
                qs = "\n".join(f"• {q['q_ar']}" for q in card["questions"])
                return {"command": "task_intake", "channel": channel, "task_kind_ar": card["task_kind_ar"],
                        "reply": (f"تمام، قبل ما أبدأ لازم أفهم المطلوب بالحرف — دي أسئلتي الموجهة عن «{card['task_kind_ar']}»:\n{qs}\n"
                                  "جاوبني عليها (أو ابعت «إجاباتي: …») وأنا أكّد معاك النقط وبعدين أنفّذ في الساند بوكس وأراجع بعين بشرية قبل التسليم.")}
        except Exception:
            return None
    return None


def _batch53_intent(s: str, *, db_path: Path, channel: str, is_owner: bool,
                    voice_verified: bool | None = None) -> dict[str, Any] | None:
    """Record 53 (owner): «المقرّ» HQ, users, creature linguist, daily
    model watch, daily design review, reverse-engineering track."""
    text = str(s or "")
    low = text.lower()

    try:
        from zimil.ops.secret_intake import handle_owner_handover as _secret54

        _sec54 = _secret54(text, is_owner=is_owner, channel=channel)
        if _sec54 is not None:
            _sec54 = dict(_sec54)
            _sec54["channel"] = channel
            return _sec54
    except Exception:
        pass

    def _out(cmd: str, reply: str) -> dict[str, Any]:
        return {"command": cmd, "channel": channel, "reply": reply}

    hq_hit = ("المقر" in text and any(w in text for w in (
        "افتح", "صفحة", "روح", "دخول", "دخّلني", "زر", "هات", "المقرّ"))) \
        or text.strip() in ("المقر", "المقرّ", "المقر الرئيسي")
    if hq_hit:
        if not is_owner:
            return _out("hq_open",
                        "«المقرّ» مكان خاص بالمالك ومخفي عن المستخدمين العاديين — لو أنت المالك سجّل دخولك بحساب المالك الأول.")
        return _out("hq_open",
                    "🏠 «المقرّ» جاهز: افتح صفحة /hq من نفس الجهاز (نفس تسجيل دخول المالك) — "
                    "هتلاقي النبض الحي والموظفين والمستخدمين والتقارير اليومية وكل الإعدادات في مكان واحد.")

    if any(w in text for w in ("المستخدمين", "المستخدمون", "حسابات المستخدمين", "مين مسجل", "المسجلين")):
        if not is_owner:
            return _out("hq_users", "قائمة المستخدمين للمالك فقط — وتفاصيلها الكاملة جوه «المقرّ».")
        try:
            from zimil.ops.hq_state import enriched_users

            users = enriched_users(db_path)
            lines = [f"👥 المستخدمون المسجلون: {len(users)} حساب (كلمات المرور مخفية دايمًا ••••••••):"]
            for u in users[:12]:
                lines.append(f"• {u.get('display_name') or u.get('username')} "
                             f"({u.get('role')}) — انضم: {u.get('created_at') or '—'} — "
                             f"آخر ظهور: {u.get('last_seen_label') or '—'} — "
                             f"طلبات موثقة: {u.get('tasks')}")
            lines.append("التفاصيل الكاملة (إيميل/آخر طلبات/إجراءات زميل) في «المقرّ» ← المستخدمون.")
            return _out("hq_users", "\n".join(lines))
        except Exception as exc:
            return _out("hq_users", f"ما قدرتش أجيب قائمة المستخدمين دلوقتي ({str(exc)[:120]}) — جرّب من صفحة «المقرّ».")

    animal_words = ("قطة", "كلب", "عصفور", "طائر", "طيور", "بومة", "حصان", "بقرة",
                    "ضفدع", "دلفين", "أسد", "سمكة", "حيوان", "كائنات", "ببغاء", "لغة الكائنات")
    animal_hit = any(w in text for w in animal_words) and any(
        w in text for w in ("حلّل", "حلل", "تحليل", "معنى", "يعني", "لغة", "صوت", "أصوات", "نداء"))
    if "لغة الكائنات" in text or "لغوي الكائنات" in text or "كائنتجي" in text:
        animal_hit = True
    if animal_hit:
        import re as _re

        url_m = _re.search(r"https?://\S+", text)
        path_m = _re.search(r"[\w\-./]+\.(?:mp3|wav|ogg|m4a|mp4|webm)\b", text)
        if "جلسة" in text or "تقرير" in text and "يوم" in text:
            try:
                from zimil.memory.router_memory import MemoryStore
                from zimil.ops.animal_sounds import daily_animal_session

                sess = daily_animal_session(MemoryStore(db_path=db_path))
                return _out("animal_daily", str(sess.get("report_ar") or "تمت جلسة الكائنات."))
            except Exception as exc:
                return _out("animal_daily", f"جلسة الكائنات وقفت عند: {str(exc)[:160]} — جرّب تاني أو من «المقرّ».")
        source = (url_m.group(0) if url_m else (path_m.group(0) if path_m else ""))
        try:
            from zimil.memory.router_memory import MemoryStore
            from zimil.ops.animal_sounds import analyze_clip, profile_for

            if source:
                mem = MemoryStore(db_path=db_path)
                res = analyze_clip(source, species_hint=text, context_ar=text, mem=mem)
                return _out("animal_analyze", str(res.get("report_ar") or res.get("error_ar") or "حلّلت الصوت."))
            prof = profile_for(text)
            if prof:
                lines = [f"🐾 «{prof['species_ar']}» ({prof['kind_ar']}) — أصواته المعروفة: {'، '.join(prof['sounds_ar'])}."]
                for mm in prof["meanings"]:
                    lines.append(f"• {mm['sound_ar']}: {mm['meaning_ar']} (ثقة: {mm['confidence_ar']})")
                lines.append("ابعتهالي مقطع صوت حقيقي (رابط أو ملف) وهحلّله بالتفصيل — سبيكتروغرام وسلسلة رد فعل وثقة مكتوبة، من غير تخمين.")
                return _out("animal_profile", "\n".join(lines))
            return _out("animal_analyze",
                        "🐾 أقدر أحلّل أي صوت حقيقي لكائن: ابعته رابط مباشر لملف صوت/فيديو أو اسمه مع اسم الكائن، "
                        "وهقولك معناه المحتمل بثقة مكتوبة وسلسلة رد الفعل — من غير ما أخمّن اللي مش متأكد منه.")
        except Exception as exc:
            return _out("animal_analyze", f"التحليل وقف عند: {str(exc)[:160]}")

    if any(w in text for w in ("مراقبة الموديلات", "تقرير الموديلات", "موديلات زميل", "تقاعد الموديلات")):
        if not is_owner:
            return _out("model_watch", "تقرير الموديلات للمالك فقط.")
        try:
            from zimil.brain.model_watch import build_report

            rep = build_report(db_path=db_path)
            return _out("model_watch", str(rep.get("report_ar") or ""))
        except Exception as exc:
            return _out("model_watch", f"مراقبة الموديلات تعثّرت: {str(exc)[:160]}")

    if "مراجعة التصميم" in text or "تصميم اليوم" in text:
        if not is_owner:
            return _out("design_daily", "المراجعة اليومية للتصميم للمالك فقط.")
        try:
            from zimil.ops.design_daily import daily_design_review

            rev = daily_design_review(force=("أعد" in text or "من جديد" in text))
            return _out("design_daily", str(rev.get("report_ar") or ""))
        except Exception as exc:
            return _out("design_daily", f"مراجعة التصميم تعثّرت: {str(exc)[:160]}")

    if "هندسة عكسية" in text or "الهندسة العكسية" in text or "عكس الهندسة" in text:
        if not is_owner:
            return _out("reveng_track", "مسار التعلم ده للمالك فقط.")
        try:
            import datetime as _dt

            from zimil.brain.research_watch import topic_pool_for

            pool = topic_pool_for(_dt.date.today())
            mine = [t for t in pool if t["area_ar"] == "أمن سيبراني"]
            lines = ["🛡️ مسار الهندسة العكسية الدفاعية (فهم وحماية وتوافق فقط — من غير أي تخريب):",
                     "• بيتدرّب أسبوعيًا: تخصص دوّار + بحث موثق + اختبار + تقرير للمالك.",
                     "• موضوعات أمنية النهارده من جدول البحث: " + ("، ".join(t["topic_ar"] for t in mine) or "— (بتتجدول بالتناوب)")]
            return _out("reveng_track", "\n".join(lines))
        except Exception as exc:
            return _out("reveng_track", f"مسار الهندسة العكسية تعثّر: {str(exc)[:160]}")

    if any(w in text for w in ("خطة المذاكرة", "دورة المذاكرة", "المذاكرة اليوم")):
        if not is_owner:
            return _out("study_cycle", "خطة المذاكرة والأبحاث للمالك فقط.")
        try:
            from zimil.brain.study_cycle import run_daily_cycle

            _mem54 = None
            try:
                from zimil.memory.router_memory import MemoryStore

                _mem54 = MemoryStore(db_path=db_path)
            except Exception:
                _mem54 = None
            cyc = run_daily_cycle(_mem54)
            return _out("study_cycle", str(cyc.get("report_ar") or ""))
        except Exception as exc:
            return _out("study_cycle", f"دورة المذاكرة تعثّرت: {str(exc)[:160]}")

    if any(w in text for w in ("نزّل متصفح الفحص", "نزل متصفح الفحص", "ثبّت كروميوم", "نزّل كروميوم", "ثبت كروميوم")):
        if not is_owner:
            return _out("browser_install", "تثبيت الأدوات بأمر المالك فقط.")
        try:
            from zimil.ops.browser_install import install_browser

            inst = install_browser()
            return _out("browser_install", str(inst.get("report_ar") or ""))
        except Exception as exc:
            return _out("browser_install", f"تثبيت متصفح الفحص تعثّر: {str(exc)[:160]}")

    if any(w in text for w in ("هوكات", "خطة قناتي", "خطة القناة", "رد على كومنت",
                                "حلل أداء", "تحليل فيديو", "صوت قناتي", "بيانات قناتي",
                                "عناوين فيديو", "قصات شورتس")):
        if not is_owner:
            return _out("youtube_studio", "استوديو يوتيوب للمالك فقط.")
        try:
            from zimil.ops import youtube_studio as _yt54

            if "خطة قناتي" in text or "خطة القناة" in text:
                _topics54 = [x.strip() for x in text.split(":", 1)[1].split("،")] if ":" in text else []
                if not _topics54 or not any(_topics54):
                    import datetime as _dt54

                    from zimil.brain.research_watch import topic_pool_for as _tpool54

                    _topics54 = [t["topic_ar"] for t in _tpool54(_dt54.date.today())[:4]]
                return _out("youtube_plan", str(_yt54.weekly_plan(_topics54).get("report_ar") or ""))
            if "رد على كومنت" in text:
                _c54 = text.split("رد على كومنت", 1)[1].lstrip(" :：")
                return _out("youtube_reply", str(_yt54.reply_draft(_c54).get("report_ar") or ""))
            if "حلل أداء" in text or "تحليل فيديو" in text:
                _a54 = text.split(":", 1)[1] if ":" in text else text
                return _out("youtube_retention", str(_yt54.retention_notes(_a54).get("report_ar") or ""))
            if "قصات شورتس" in text:
                _t54 = text.split(":", 1)[1] if ":" in text else ""
                return _out("youtube_shorts", str(_yt54.shorts_plan(_t54).get("report_ar") or _yt54.shorts_plan(_t54).get("error_ar") or ""))
            if "صوت قناتي" in text or "بيانات قناتي" in text:
                _st54 = _yt54.status()
                return _out("youtube_profile",
                            f"🎬 قناتك: «{_st54.get('channel_name_ar') or 'بلا اسم'}» — "
                            f"صوت محفوظ: {'أيوه' if _st54.get('has_voice') else 'لسه'} — "
                            f"هوكات محفوظة: {_st54.get('saved_hooks')} — مسودات: {_st54.get('drafts')}")
            if "عناوين فيديو" in text:
                _topic54 = text.split(":", 1)[1].strip() if ":" in text else text.replace("عناوين فيديو", "").strip(" :عن")
                return _out("youtube_titles", str(_yt54.title_variants(_topic54).get("report_ar") or ""))
            _topic54 = text.split(":", 1)[1].strip() if ":" in text else text
            for _sep54 in ("عن فيديو", "لفيديو عن", "عن"):
                if _sep54 in _topic54:
                    _topic54 = _topic54.split(_sep54)[-1].strip()
                    break
            return _out("youtube_hooks", str(_yt54.hook_ideas(_topic54).get("report_ar") or _yt54.hook_ideas(_topic54).get("error_ar") or ""))
        except Exception as exc:
            return _out("youtube_studio", f"استوديو يوتيوب تعثّر: {str(exc)[:160]}")

    if any(w in text for w in ("صوت جديد", "اصنع صوت", "ابني صوت", "اخلط أصوات", "أصوات مبنية", "أصواتك المبنية", "أصوات زميل")):
        if not is_owner:
            return _out("voice_blend", "بناء الأصوات الجديدة للمالك فقط.")
        try:
            from zimil.ops import voice_blend as _vb55

            if any(w in text for w in ("أصوات مبنية", "أصواتك المبنية", "أصوات زميل")) and "اصنع" not in text and "ابني" not in text:
                return _out("voice_blends_list", str(_vb55.list_blends().get("report_ar") or ""))
            _body55 = text.split(":", 1)[1].strip() if ":" in text else text
            _parts55 = [x.strip() for x in _body55.split("|")]
            _name55 = _parts55[0] if _parts55 and _parts55[0] not in ("", text) else ""
            if not _name55:
                return _out("voice_blend_help",
                            "🎙️ اصنع صوت جديد بالصيغة: «اصنع صوت جديد: الاسم | ذكر/أنثى | الشخصية | المزاج (مرح/قوي/هادي)» — أصوات مبنية أصلية من أصوات زميل، مش تقليد لحد.")
            _gender55 = next((x for x in _parts55[1:] if x in ("ذكر", "أنثى")), "")
            _persona55 = next((x for x in _parts55[1:] if x not in ("ذكر", "أنثى")), "")
            _bases55 = _vb55.suggest_bases(_gender55 or "ذكر", _persona55)
            _got55 = _vb55.create_blend(_name55, _gender55, _bases55, persona_ar=_persona55)
            return _out("voice_blend_new", str(_got55.get("report_ar") or _got55.get("error_ar") or ""))
        except Exception as exc:
            return _out("voice_blend", f"بناء الصوت تعثّر: {str(exc)[:160]}")

    if any(w in text for w in ("محتاج ايه", "محتاج إيه", "اقتراحاتك لنفسك", "اقترحاتك", "اقتراحات زميل", "نزّل متصفح", "نزل متصفح")):
        if not is_owner:
            return _out("self_proposals", "اقتراحات زميل لنفسه للمالك فقط.")
        try:
            from zimil.ops import self_proposals as _sp55

            if "متصفح" in text:
                _r55 = _sp55.act("browser_eye", "execute")
                return _out("self_proposal_browser", str(_r55.get("report_ar") or ""))
            _st55 = _sp55.status()
            return _out("self_proposals", str(_st55.get("report_ar") or ""))
        except Exception as exc:
            return _out("self_proposals", f"اقتراحات زميل تعثّرت: {str(exc)[:160]}")

    if any(w in text for w in ("امتحان أعمى", "امتحانات أعمى", "الامتحان الأعمى", "نتائج الامتحانات", "امتحان الوكلاء")):
        if not is_owner:
            return _out("blind_exams", "نتائج الامتحانات العمياء للمالك فقط.")
        try:
            from zimil.brain.blind_exams import exam_status as _ex55
            from zimil.brain.blind_exams import run_exams as _runex55

            _force55 = "شغّل" in text or "اعمل" in text
            _res55 = _runex55(db_path, force=_force55)
            return _out("blind_exams", str(_res55.get("report_ar") or _ex55().get("report_ar") or ""))
        except Exception as exc:
            return _out("blind_exams", f"الامتحانات العمياء تعثّرت: {str(exc)[:160]}")

    if "جاهزية الموقع" in text or "جاهزية موقعي" in text:
        _url55 = ""
        for _tok55 in text.split():
            if _tok55.startswith(("http://", "https://")):
                _url55 = _tok55.strip(" ،.")
                break
        if not _url55:
            return _out("site_readiness", "🌐 ابعت لينك الموقع كده: «فحص جاهزية الموقع: https://...» وأنا أفحص الـ١٥ نقطة.")
        try:
            from zimil.ops.site_readiness import check_url as _sr55

            _got55 = _sr55(_url55)
            return _out("site_readiness", str(_got55.get("report_ar") or _got55.get("error_ar") or ""))
        except Exception as exc:
            return _out("site_readiness", f"فحص الجاهزية تعثّر: {str(exc)[:160]}")

    if any(w in text for w in ("دقق الأدوات", "تدقيق الأدوات", "دقّق الأدوات", "دقق القواعد", "تدقيق شامل")):
        if not is_owner:
            return _out("catalog_audit", "تدقيق الأدوات والقواعد للمالك فقط.")
        try:
            from zimil.ops.catalog_audit import run_audit as _ca55

            _got55 = _ca55(db_path, force=("أعد" in text or "جديد" in text))
            return _out("catalog_audit", str(_got55.get("report_ar") or ""))
        except Exception as exc:
            return _out("catalog_audit", f"التدقيق تعثّر: {str(exc)[:160]}")

    if any(w in text for w in ("نظافة المشروع", "تقرير النظافة", "نضّف المشروع", "نظف المشروع")):
        if not is_owner:
            return _out("project_hygiene", "تقرير نظافة المشروع للمالك فقط.")
        try:
            from zimil.ops.project_hygiene import daily_hygiene as _ph55

            _got55 = _ph55()
            return _out("project_hygiene", str(_got55.get("report_ar") or ""))
        except Exception as exc:
            return _out("project_hygiene", f"نظافة المشروع تعثّرت: {str(exc)[:160]}")

    if any(w in text for w in ("تقرير الليل", "ملخص النهارده", "ملخص اليوم")):
        if not is_owner:
            return _out("night_digest", "تقرير الليل للمالك فقط.")
        try:
            from zimil.ops.night_digest import run_if_due as _nd56
            from zimil.ops.night_digest import status as _nds56

            _got56 = _nd56(db_path)
            _rep56 = str(_got56.get("report_ar") or (_nds56().get("report_ar") or ""))
            return _out("night_digest", _rep56 or "🌙 تقرير الليل بيتجهز ١١:٣٠ بالليل — ولو حابب تشوفه دلوقتي قولي «اعمل تقرير الليل دلوقتي».")
        except Exception as exc:
            return _out("night_digest", f"تقرير الليل تعثّر: {str(exc)[:160]}")

    if "التقرير الشهري" in text:
        if not is_owner:
            return _out("monthly_digest", "التقرير الشهري للمالك فقط.")
        try:
            from zimil.ops.monthly_digest import build_monthly_digest as _md57

            return _out("monthly_digest", str(_md57().get("report_ar") or ""))
        except Exception as exc:
            return _out("monthly_digest", f"التقرير الشهري تعثّر: {str(exc)[:160]}")

    if "افحص التعليقات" in text or "فحص التعليقات" in text:
        if not is_owner:
            return _out("comment_audit", "فحص التعليقات للمالك فقط.")
        try:
            from zimil.ops.comment_audit import propose_cleanup as _ca57

            return _out("comment_audit", str(_ca57().get("report_ar") or ""))
        except Exception as exc:
            return _out("comment_audit", f"فحص التعليقات تعثّر: {str(exc)[:160]}")

    if "اللغات المتاحة" in text or "لغات البرمجة عندك" in text or "كل اللغات" in text:
        try:
            from zimil.ops.lang_runner import available_languages as _al57

            return _out("languages", str(_al57().get("report_ar") or ""))
        except Exception as exc:
            return _out("languages", f"فحص اللغات تعثّر: {str(exc)[:160]}")

    if "اعمل تقرير الليل" in text or "جهّز تقرير الليل" in text:
        if not is_owner:
            return _out("night_digest_now", "تقرير الليل للمالك فقط.")
        try:
            from zimil.ops.night_digest import build_digest as _bd56

            return _out("night_digest_now", str(_bd56(db_path).get("report_ar") or ""))
        except Exception as exc:
            return _out("night_digest_now", f"تجهيز التقرير تعثّر: {str(exc)[:160]}")

    if any(w in text for w in ("وضع التركيز", "ساعات هادية")):
        if not is_owner:
            return _out("focus_mode", "إعدادات وضع التركيز للمالك فقط.")
        try:
            from zimil.ops.night_digest import focus_status as _fs56
            from zimil.ops.night_digest import set_focus as _sf56

            if "اقفل" in text or "عطّل" in text or "اوقف" in text:
                return _out("focus_mode", str(_sf56(False).get("report_ar") or ""))
            if "فعّل" in text or "شغّل" in text or "فعل" in text:
                return _out("focus_mode", str(_sf56(True).get("report_ar") or ""))
            return _out("focus_mode", str(_fs56().get("report_ar") or ""))
        except Exception as exc:
            return _out("focus_mode", f"وضع التركيز تعثّر: {str(exc)[:160]}")

    if any(w in text for w in ("نظّف المرفقات", "نظف المرفقات", "تنظيف الخزنة", "خزنة المرفقات")):
        if not is_owner:
            return _out("attachment_vault", "خزنة المرفقات للمالك فقط.")
        try:
            from zimil.ops.attachment_vault import status as _vs56
            from zimil.ops.attachment_vault import weekly_cleanup as _wc56

            if "نظّف" in text or "نظف" in text or "تنظيف" in text:
                return _out("attachment_cleanup", str(_wc56(force=True).get("report_ar") or ""))
            return _out("attachment_vault", str(_vs56().get("report_ar") or ""))
        except Exception as exc:
            return _out("attachment_vault", f"خزنة المرفقات تعثّرت: {str(exc)[:160]}")

    if any(w in text for w in ("خط إنتاج فيديو", "فيديو جديد", "سجل شخصية", "شخصية جديدة",
                                "دفتر المشاهد", "مرجع الشخصيات")):
        if not is_owner:
            return _out("video_pipeline", "خط إنتاج الفيديو للمالك فقط.")
        try:
            from zimil.ops import video_pipeline as _vp54

            if "دفتر المشاهد" in text or "مرجع الشخصيات" in text:
                return _out("video_ledger", _vp54.scene_ledger_ar())
            if "سجل شخصية" in text or "شخصية جديدة" in text:
                _body54 = text.split(":", 1)[1].strip() if ":" in text else text
                _parts54 = [x.strip() for x in _body54.split("|")]
                _nm54 = _parts54[0] if _parts54 else ""
                _add54 = _vp54.add_character(_nm54,
                                             _parts54[1] if len(_parts54) > 1 else "",
                                             _parts54[2] if len(_parts54) > 2 else "",
                                             _parts54[3] if len(_parts54) > 3 else "")
                return _out("video_character", str(_add54.get("report_ar") or _add54.get("error_ar") or ""))
            _topic54 = text.split(":", 1)[1].strip() if ":" in text else text
            _plan54 = _vp54.plan_video(_topic54)
            return _out("video_plan", str(_plan54.get("report_ar") or _plan54.get("error_ar") or ""))
        except Exception as exc:
            return _out("video_pipeline", f"خط إنتاج الفيديو تعثّر: {str(exc)[:160]}")
    return None


def _rules_diet_intent(s: str, *, db_path: Path, channel: str = "",
                       is_owner: bool = False, surface: str = "") -> dict[str, Any] | None:
    """Record 59 (owner): «اضغط القواعد» — the rules-diet button that
    only exists when the 25k alert fires. Owner surfaces only; lists
    the longest active rules for one-by-one approved compression.
    (The actual rewording is a later stage — no silent truncation.)"""
    if not is_owner:
        return None
    if "اضغط القواعد" not in s and "دايت القواعد" not in s:
        return None
    if surface not in ("ownerchat", "hq") and channel != "telegram":
        return None
    try:
        from zimil.web.rules_guard import RulesStore

        store = RulesStore(db_path)
        rules = [r for r in store.list_rules() if r.get("active", 1)]
        total = sum(len(str(r.get("body") or "")) for r in rules)
        top = sorted(rules, key=lambda r: -len(str(r.get("body") or "")))[:8]
        lines = "\n".join(
            f"• {r.get('title')}: {len(str(r.get('body') or ''))} حرف" for r in top)
        reply = (
            f"📏 دايت القواعد — حجم بلوك القواعد الحالي {total} حرف. أطول القواعد:\n"
            f"{lines}\n"
            "اختار قاعدة باسمها وأنا أجهّز لك صياغة أقصر منها بنفس المعنى — "
            "ومش هتتحفظ إلا بعد موافقتك الصريحة عليها.")
        return {"reply": reply, "handled": True, "intent": "rules_diet"}
    except Exception:
        return None


def _local_reminder_intent(s: str, *, db_path: Path, channel: str, is_owner: bool) -> dict[str, Any] | None:
    """Record 63 (external review suggestion 2): natural-language local
    reminders that work WITHOUT any AI provider key — "ذكّرني بمعاد
    الدكتور بعد ساعتين" is parsed by rules and stored straight into
    the synced reminders store (same backend as /remind). Owner-only,
    mirroring /remind. Returns None when the text is not a reminder
    request so the normal pipeline continues untouched."""
    if not is_owner:
        return None
    import datetime as _dt
    import re as _re

    raw = str(s or "").strip()
    # Strip a leading wake call / politeness so the verb check is simple.
    t = _re.sub(r"^(?:بقولك\s+يا\s+زميل|بقول\s+لك\s+يا\s+زميل|يا\s+زميل|لو\s+سمحت)[،,\s]*", "", raw)
    m = _re.match(r"(?:ذكّرني|ذكرني|ذكّرنى|فكّرني|فكرني)\s*(?:بـ|ب(?!(?:عد|كرة|كره)(?:\s|$)))?\s*(.+)$", t)
    if not m:
        return None
    rest = m.group(1).strip()
    # Arabic-Indic digits -> Western for the number searches below.
    _tr = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")
    dig = rest.translate(_tr)
    now = _dt.datetime.now()
    due_dt = now.replace(hour=9, minute=0, second=0, microsecond=0) + _dt.timedelta(days=1)
    span = None  # (start, end) of the matched time phrase inside dig

    def _set_time(d: _dt.datetime, hh: int, mm: int) -> _dt.datetime:
        out = d.replace(hour=hh, minute=mm)
        if out <= now:
            out += _dt.timedelta(days=1)
        return out

    mdate = _re.search(r"(\d{4})-(\d{2})-(\d{2})", dig)
    mclock = _re.search(r"الساعة\s+(\d{1,2})(?::(\d{2}))?", dig)
    if mdate:
        try:
            due_dt = _dt.datetime(int(mdate.group(1)), int(mdate.group(2)), int(mdate.group(3)), 9, 0)
            span = mdate.span()
        except ValueError:
            due_dt = now.replace(hour=9, minute=0, second=0, microsecond=0) + _dt.timedelta(days=1)
        if mclock and 0 <= int(mclock.group(1)) <= 23:
            due_dt = due_dt.replace(hour=int(mclock.group(1)), minute=int(mclock.group(2) or 0))
    else:
        hit = None
        for pat, kind in (
            (r"بعد\s+(\d+)\s*(?:دقيقة|دقائق|دقايق)", "min"),
            (r"بعد\s+(\d+)\s*(?:ساعة|ساعات)", "hour"),
            (r"بعد\s+(\d+)\s*(?:يوم|أيام|ايام)", "day"),
            (r"بعد\s+(دقيقتين|ساعتين|يومين)", "word"),
            (r"بعد\s+(دقيقة|ساعة|يوم)\b", "one"),
            (r"بعد\s+بكرة|بعد\s+بكره", "d2"),
            (r"الأسبوع\s+الجاي|الاسبوع\s+الجاي|بعد\s+أسبوع|بعد\s+اسبوع", "w1"),
        ):
            mm2 = _re.search(pat, dig)
            if mm2:
                hit = (mm2, kind)
                break
        if hit:
            mm2, kind = hit
            span = mm2.span()
            base = now.replace(second=0, microsecond=0)
            if kind == "min":
                due_dt = base + _dt.timedelta(minutes=int(mm2.group(1)))
            elif kind == "hour":
                due_dt = base + _dt.timedelta(hours=int(mm2.group(1)))
            elif kind == "day":
                due_dt = base.replace(hour=9, minute=0) + _dt.timedelta(days=int(mm2.group(1)))
            elif kind == "word":
                w = mm2.group(1)
                if w == "دقيقتين":
                    due_dt = base + _dt.timedelta(minutes=2)
                elif w == "ساعتين":
                    due_dt = base + _dt.timedelta(hours=2)
                else:  # يومين
                    due_dt = base.replace(hour=9, minute=0) + _dt.timedelta(days=2)
            elif kind == "one":
                w = mm2.group(1)
                due_dt = base + (_dt.timedelta(minutes=1) if w.startswith("دقيق") else _dt.timedelta(hours=1) if w.startswith("ساع") else _dt.timedelta(days=1))
                if w == "يوم":
                    due_dt = base.replace(hour=9, minute=0) + _dt.timedelta(days=1)
            elif kind == "d2":
                due_dt = base.replace(hour=9, minute=0) + _dt.timedelta(days=2)
            elif kind == "w1":
                due_dt = base.replace(hour=9, minute=0) + _dt.timedelta(days=7)
        elif mclock and 0 <= int(mclock.group(1)) <= 23:
            span = mclock.span()
            due_dt = _set_time(now.replace(hour=9, minute=0, second=0, microsecond=0),
                                int(mclock.group(1)), int(mclock.group(2) or 0))
        elif _re.search(r"بعد\s+بكرة|بعد\s+بكره", dig):
            due_dt = now.replace(hour=9, minute=0, second=0, microsecond=0) + _dt.timedelta(days=2)
        elif _re.search(r"\bبكرة\b|\bبكره\b|غدًا|غدا\b", dig):
            due_dt = now.replace(hour=9, minute=0, second=0, microsecond=0) + _dt.timedelta(days=1)
            span = _re.search(r"\bبكرة\b|\bبكره\b|غدًا|غدا\b", dig).span()
        elif _re.search(r"النهاردة|النهارده|اليوم", dig):
            due_dt = _set_time(now, 9, 0) if now.hour >= 9 else now.replace(hour=9, minute=0, second=0, microsecond=0)
            span = _re.search(r"النهاردة|النهارده|اليوم", dig).span()
    # Title = rest minus the matched time phrase (spans computed on dig,
    # which shares offsets with rest after digit translation).
    title_src = dig
    if span:
        title_src = (dig[: span[0]] + dig[span[1]:]).strip()
    title = _re.sub(r"\s+(بعد|الساعة|يوم|في|عند|قبل)\s*$", "", title_src).strip(" .،,؛:«»" + chr(34) + chr(39))
    title = _re.sub(r"^(بعد|في)\s+", "", title).strip()
    if len(title) < 2:
        return {
            "command": "remind-local",
            "channel": channel,
            "reply": "تمام، هفكّرك — بس بإيه؟ قولي مثال: «ذكّرني بمعاد الدكتور بعد ساعتين» أو «ذكّرني بتجديد النت بكرة».",
        }
    from zimil.memory.sync_reminders import create_reminder

    try:
        it = create_reminder(
            db_path,
            "owner",
            title=title[:160],
            due_date=due_dt.strftime("%Y-%m-%d"),
            due_time=due_dt.strftime("%H:%M"),
            source_channel=channel,
        )
    except ValueError as exc:
        return {"command": "remind-local", "channel": channel, "reply": str(exc)}
    return {
        "command": "remind-local",
        "channel": channel,
        "reply": (
            f"⏰ تمام يا زميل، هفكّرك بـ«{it['title']}» "
            f"يوم {it['due_date']} الساعة {it['due_time']} — اتحفظ محليًا "
            "وهيوصلك التنبيه على كل القنوات (من غير ما تحتاج مفتاح ذكاء اصطناعي)."
        ),
    }


def _deep_audit_intent(s: str, *, db_path: Path, channel: str, is_owner: bool) -> dict[str, Any] | None:
    """Record 64 (owner): ZiMiL's own Claude-Code-style deep audit,
    reachable from chat — "افحص المشروع" / "فحص شامل" / "عيوبك
    ومميزاتك" runs the built-in audit and answers in Arabic. Owner
    only; full detail lives in HQ (same endpoint)."""
    if not is_owner:
        return None
    t = str(s or "")
    trig = (
        "فحص شامل" in t
        or "افحص المشروع" in t
        or "افحص الكود" in t
        or "افحص زميل" in t
        or "افحص نفسك" in t
        or ("عيوب" in t and "مميزات" in t)
    )
    if not trig:
        return None
    try:
        from zimil.ops.inspect_security import run_deep_audit

        rep = run_deep_audit()
    except Exception as exc:
        return {"command": "deep-audit", "channel": channel, "reply": f"الفحص الشامل وقف عند خطأ: {type(exc).__name__}: {str(exc)[:140]}"}
    lines = ["🔍 الفحص الشامل لمشروع زميل كله — بنفس أسلوب فحص كلود كود:", str(rep.get("summary_ar") or "")]
    strs = rep.get("strengths_ar") or []
    if strs:
        lines.append("المميزات:")
        lines.extend(f"✅ {x}" for x in strs[:5])
    iss = rep.get("issues") or []
    sev_ar = {"critical": "🔴 خطيرة", "high": "🟠 عالية", "medium": "🟡 متوسطة", "info": "⚪ معلومة"}
    shown = [i for i in iss if i.get("severity") in ("critical", "high")]
    med = [i for i in iss if i.get("severity") == "medium"][:5]
    if shown or med:
        lines.append("العيوب والمشاكل:")
        for it in shown + med:
            lines.append(f"{sev_ar.get(it.get('severity'), '')} {it.get('title_ar', '')}")
    lines.append("التفاصيل الكاملة في مقرّ المالك ← قسم «فحص شامل زي كلود».")
    return {"command": "deep-audit", "channel": channel, "reply": chr(10).join(lines)[:3400]}


def handle_unified_command(
    text: str,
    *,
    db_path: Path,
    channel: str = "web",
    user_id: str = "owner",
    is_owner: bool = False,
    voice_verified: bool | None = None,
    session_key: str = "",
    surface: str = "",
) -> dict[str, Any] | None:
    s = str(text or "").strip()

    try:
        from zimil.ops.usage_watch import record_event as _record_usage

        from zimil.ops.secret_intake import scrub_text as _scrub53

        _record_usage(str(user_id or "owner"), "", kind="chat", detail_ar=_scrub53(s)[:160])
    except Exception:
        pass

    _diet = _rules_diet_intent(s, db_path=db_path, channel=channel,
                               is_owner=is_owner, surface=surface)
    if _diet is not None:
        return _diet

    _rc = _rules_chat_intent(s, db_path=db_path, channel=channel,
                             is_owner=is_owner, voice_verified=voice_verified,
                             session_key=session_key, user_id=user_id, surface=surface)
    if _rc is not None:
        return _rc

    _cg = _company_gather_intent(s, channel=channel, is_owner=is_owner,
                                 voice_verified=voice_verified, db_path=db_path)
    if _cg is not None:
        return _cg

    _seat = _company_seat_intent(s, channel=channel, is_owner=is_owner,
                                 voice_verified=voice_verified, db_path=db_path)
    if _seat is not None:
        return _seat
    _place = _company_place_intent(s, channel=channel, is_owner=is_owner,
                                   voice_verified=voice_verified, db_path=db_path)
    if _place is not None:
        return _place
    _dl51 = _daily_learning_intent(s, db_path=db_path, channel=channel)
    if _dl51 is not None:
        return _dl51
    _b52 = _batch52_intent(s, db_path=db_path, channel=channel,
                           is_owner=is_owner, voice_verified=voice_verified)
    if _b52 is not None:
        return _b52
    _b53 = _batch53_intent(s, db_path=db_path, channel=channel,
                           is_owner=is_owner, voice_verified=voice_verified)
    if _b53 is not None:
        return _b53
    _kb = _knowledge_only_intent(s, db_path=db_path, channel=channel)
    if _kb is not None:
        return _kb
    _lr63 = _local_reminder_intent(s, db_path=db_path, channel=channel, is_owner=is_owner)
    if _lr63 is not None:
        return _lr63
    _da64 = _deep_audit_intent(s, db_path=db_path, channel=channel, is_owner=is_owner)
    if _da64 is not None:
        return _da64

    guest_dict = detect_guest_dictation(s)
    guest_phrase = detect_guest_mode_phrase(s)
    if guest_dict or guest_phrase:
        if not is_owner:
            return {
                "command": "guest_mode",
                "channel": channel,
                "reply": "وضع الضيف يتحكم فيه المالك فقط — أنت دلوقتي مستخدم عادي.",
            }
        if voice_verified is False:
            return {
                "command": "guest_mode",
                "channel": channel,
                "reply": "⛔ الصوت مش صوت المالك — ما نفّذتش وضع الضيف. فعّل بصمة صوتك في ZiMiL أو نفّذ من حساب المالك.",
            }
        _gate53 = _voice_selfedit_refusal(channel, voice_verified, db_path, str(user_id or ""))
        if _gate53:
            return {"command": "guest_mode", "channel": channel, "reply": _gate53}
        if guest_phrase == "off":
            guest_dict = None
        from zimil.ops.auth import AuthStore

        _gstore = AuthStore(db_path)
        _grow = _gstore.get_owner()
        _goid = str(_grow["id"]) if _grow else "owner"
        _cur = _gstore.get_guest_mode()
        if guest_dict or guest_phrase == "on":
            _target_fp = _gstore.owner_device_fp() or ""
            _scopes = (
                list(guest_dict["scopes"])
                if guest_dict
                else (parse_guest_scopes(s) or _cur.get("allowed") or ["chat"])
            )
            _new = _gstore.set_guest_mode(True, _scopes, _target_fp)
            _scope_names = {"chat": "المحادثة", "voice": "الصوت المباشر", "memory": "الذاكرة والدروس", "tools": "الأدوات", "pages": "الصفحات"}
            _allowed_txt = "، ".join(_scope_names.get(x, x) for x in (_new.get("allowed") or [])) or "ولا حاجة"
            _src_note = " (من إملاءك)" if guest_dict else ""
            return {
                "command": "guest_mode",
                "channel": channel,
                "action": "guest_on",
                "allowed": list(_new.get("allowed") or []),
                "reply": (
                    "🔒 تم تفعيل وضع الضيف على تليفونك المسجل كجهاز مالك — شغال على طول.\n"
                    f"اللي معاه التليفون هيقدر يوصل ويستخدم بس لـ: {_allowed_txt}{_src_note}.\n"
                    "أي حاجة تانية ممنوع الوصول ليها.\n"
                    "عدّل المسموح من إعدادات ZiMiL ← «بصمة الوجه + الصوت» ← وضع الضيف. "
                    "للإلغاء قول «الغاء وضع الضيف» هنا أو فك القفل ببصمتك على نفس الجهاز."
                ),
            }
        _gstore.set_guest_mode(False)
        return {
            "command": "guest_mode",
            "channel": channel,
            "action": "guest_off",
            "reply": "🔓 تم إلغاء وضع الضيف — كل حاجة رجعت زي ما كانت على كل الأجهزة.",
        }

    mode_phrase = detect_owner_mode_phrase(s)
    if mode_phrase == "reset":
        if channel == "telegram" and not is_owner:
            return {
                "command": "owner_reset",
                "channel": channel,
                "reply": "إعادة تعيين وضع المالك من تيليجرام متاحة لرقم شات المالك فقط.",
            }
        if channel == "telegram" and is_owner:
            from zimil.ops.auth import AuthStore

            _store = AuthStore(db_path)
            _orow = _store.get_owner()
            _oid = str(_orow["id"]) if _orow else "owner"
            try:
                from zimil.voice.owner_biometrics import FaceProfileStore

                _faces = FaceProfileStore(db_path)
                _enrolled = _faces.has_face(_oid)
            except Exception:
                _faces, _enrolled = None, False
            if _enrolled and _faces is not None:
                _chal = _faces.create_challenge(_oid, "owner_reset", channel="telegram", chat_id=str(user_id))
                return {
                    "command": "owner_reset",
                    "channel": channel,
                    "action": "camera_required",
                    "reply": (
                        "♻️ إعادة تعيين وضع المالك: الكاميرا والصوت الأول (بيفتحوا لوحدهم في الويب)، وبعدين كود الإيميل، وبعدين تنفيذ الريست.\n"
                        f"كود التأكيد (3 دقائق): {_chal['token']}\n"
                        "افتح ZiMiL ← «وضع المالك» ← الصق الكود في «نسيت كل حاجة؟ إعادة تعيين حساب المالك» ← أكّد بالكاميرا والصوت ثم بكود الإيميل.\n"
                        "(الكود سري — امسح الرسالة بعد الاستخدام.)"
                    ),
                }
            return {
                "command": "owner_reset",
                "channel": channel,
                "reply": "♻️ لإعادة تعيين حساب المالك اكتب: /ownerreset confirm",
            }
        return {
            "command": "owner_reset",
            "channel": channel,
            "action": "open_owner_reset",
            "reply": (
                "♻️ تمام يا المالك — إعادة تعيين وضع المالك ورا بعض: الكاميرا والصوت الأول (بيفتحوا لوحدهم)، "
                "وبعدين كود الإيميل (لو محفوظ)، وبعدين التنفيذ. افتح خانة إعادة التعيين تحت."
            ),
        }
    if mode_phrase == "off":
        return {
            "command": "owner_off",
            "channel": channel,
            "action": "user_mode",
            "reply": (
                "تم الرجوع إلى وضع المستخدم 👤\n"
                "صلاحيات المالك مقفولة دلوقتي. كل بيانات المالك محفوظة على السيرفر (زميل ذات نفسه) "
                "ومش متخزنة على أي جهاز — وفي الويب/التطبيق الخروج بيتمسح أثر الجلسة من الجهاز فوراً."
            ),
        }
    if mode_phrase == "on":
        if channel == "telegram" and not is_owner:
            return {
                "command": "owner_on",
                "channel": channel,
                "reply": "وضع المالك من تيليجرام متاح لرقم شات المالك فقط — أنت دلوقتي مستخدم عادي.",
            }
        if channel == "telegram" and is_owner:
            return {
                "command": "owner_on",
                "channel": channel,
                "action": "owner_mode_on",
                "reply_markup": _owner_webapp_markup(),
                "reply": (
                    "👑 وضع المالك مفعّل هنا برقم شاتك يا المالك.\n"
                    "وللعمليات الحساسة (تغيير كلمة المرور/التعرف أو إعادة تعيين الحساب) "
                    "هيتطلب تأكيد الكاميرا+الصوت مع بعض — اضغط زر «افتح كاميرا ZiMiL هنا» تحت "
                    "وستفتح من أي جهاز تفتح منه (بصماتك متخزنة على السيرفر، مش على جهازك). "
                    "لو الكاميرا ما فتحتش جوه تيليجرام على جهازك، افتح رابط ZiMiL في المتصفح."
                ),
            }
        return {
            "command": "owner_on",
            "channel": channel,
            "action": "open_owner_phrase",
            "reply": (
                "🔑 تمام يا المالك — وضع المالك على بُعد كلمة التعرف.\n"
                "اكتب كلمة التعرف هنا (كتابةً فقط — الصوت لتأكيد بصمتك مش لقول الكلمة)، والكاميرا والصوت هيتأكدوا تلقائياً بعدها. "
                "ولا حاجة بتتخزن على جهازك — كل البيانات على السيرفر."
            ),
        }

    if not s.startswith("/"):
        return None
    parts = s.split(None, 1)
    cmd = parts[0].split("@")[0].lower()
    arg = parts[1].strip() if len(parts) > 1 else ""

    if cmd == "/start":
        from zimil.voice.greeting_engine import pick_opener
        return {"command": "start", "channel": channel, "reply": pick_opener(user_id, language="ar", is_first_ever=True)}

    if cmd == "/help":
        return {
            "command": "help",
            "channel": channel,
            "reply": (
                "أوامر ZiMiL الموحّدة (تشتغل على الويب وتيليجرام والتطبيق):\n"
                "• /plan <كلامك> — خطة عمل مرقمة بالأولوية.\n"
                "• /voice — تشغيل أو إيقاف الرد الصوتي الاختياري.\n"
                "• /reset — فتح صفحة جديدة بترحيب مختلف.\n"
                "• /logo — رابط تنزيل شعار ZiMiL الرسمي.\n"
                "• /arena — رتب الوكلاء والمكافأة والعقاب (للمالك فقط).\n"
                "• /clean — معاينة وتنظيف الملفات القديمة بموافقتك (للمالك فقط).\n"
                "• /trends [EG|SA|US|tech] — الترندات وما يبحث عنه الناس (بإشراف فتّاش).\n"
                "• /wake <جملة> — اختبار ذكاء النداء الصارم («بقولك يا زميل» فقط).\n"
                "• /ads <المنتج | المنصة | الهدف> — استوديو حملة إعلانية كاملة.\n"
                "• /build <website|game|app|tool> | <الاسم> — بناء موقع/لعبة/تطبيق جاهز.\n"
                "• /apk — رابط تنزيل وتحديث تطبيق ZiMiL للأندرويد دائماً.\n"
                "• /know <سؤال> — استرجاع من الذاكرة الموثّقة أوفلاين (0 API).\n"
                "• /errors — صندوق أخطاء Termux وحلولها القابلة للنسخ (للمالك فقط).\n"
                "• /tools — رادار الأدوات الموثوقة والموافقة (للمالك فقط).\n"
                "• /security — سجل صدّ الاحتيال والهندسة الاجتماعية (للمالك فقط).\n"
                "• /digest — أحدث تقرير مشروع دوري (للمالك فقط، من أي مكان).\n"
                "• /notify — تنبيهات المالك المعلّقة (للمالك فقط، من أي مكان).\n"
                "• /books — تغطية معرفة الكتب الموثّقة عبر كل المجالات (للمالك فقط).\n"
                "• /weekly — ملخص التعلم الأسبوعي.\n"
                "• /remind العنوان | 2027-01-15 — تذكير متزامن على كل القنوات (للمالك فقط).\n"
                "• «وضع المالك» — كلمتين (صوت أو كتابة): تفتح كلمة التعرف/تأكيد الكاميرا لتشغيل وضع المالك.\n"
                "• «وضع مستخدم» — كلمتين: ترجعك لوضع المستخدم فوراً."
            ),
        }

    if cmd == "/logo":
        return {
            "command": "logo",
            "channel": channel,
            "reply": (
                "شعار ZiMiL الرسمي جاهز للتنزيل:\n"
                "• من المتصفح المحلي: /api/logo/download\n"
                "• من Termux: zimil logo\n"
                "• من GitHub مباشرة: https://raw.githubusercontent.com/fahdoozsource/Dooz-mind-smart/main/ui/icon-512.png"
            ),
        }

    if cmd == "/voice":
        from zimil.web.telegram_bot import get_chat_prefs, set_chat_pref
        cur = get_chat_prefs(db_path, user_id)
        nxt = not cur["voice_reply"]
        set_chat_pref(db_path, user_id, voice_reply=nxt)
        return {"command": "voice", "channel": channel, "reply": "تم تفعيل الرد الصوتي الاختياري." if nxt else "تم الرجوع للرد النصي فقط."}

    if cmd == "/reset":
        from zimil.web.telegram_bot import set_chat_pref
        from zimil.voice.greeting_engine import pick_opener
        from zimil.memory.conversation_memory import clear_chat_memory
        set_chat_pref(db_path, user_id, reset=True)
        clear_chat_memory(db_path, user_id)
        return {"command": "reset", "channel": channel, "reply": pick_opener(user_id, language="ar", is_first_ever=False)}

    if cmd == "/plan":
        if not arg:
            return {"command": "plan", "channel": channel, "reply": "مثال: /plan لازم أراجع العميل بكرة وأبعت العرض"}
        from zimil.memory.knowledge_tools import voice_to_action_plan
        try:
            plan = voice_to_action_plan(arg)
            lines = ["خطة العمل السريعة:"]
            lines.extend(f"• [{t['priority']}] {t['task']}" for t in plan["tasks"])
            if plan["dates"]:
                lines.append("المواعيد: " + "، ".join(plan["dates"]))
            if plan["missing_questions"]:
                lines.append("نواقص: " + " ".join(plan["missing_questions"]))
            return {"command": "plan", "channel": channel, "reply": "\n".join(lines)[:3500]}
        except ValueError as exc:
            return {"command": "plan", "channel": channel, "reply": str(exc)}

    if cmd == "/remind":
        if not is_owner:
            return {"command": "remind", "channel": channel, "reply": "أمر التذكيرات الخاصة متاح للمالك فقط."}
        if "|" not in arg:
            return {"command": "remind", "channel": channel, "reply": "الصيغة: /remind تجديد النت | 2027-01-15"}
        title, date_str = [x.strip() for x in arg.split("|", 1)]
        from zimil.memory.sync_reminders import create_reminder
        try:
            it = create_reminder(db_path, "owner", title=title, due_date=date_str, source_channel=channel)
            return {"command": "remind", "channel": channel, "reply": f"اتحفظ وتزامن على كل القنوات: {it['title']} — {it['due_date']} (v{it['version']})"}
        except ValueError as exc:
            return {"command": "remind", "channel": channel, "reply": str(exc)}

    if cmd == "/books":
        if not is_owner:
            return {"command": "books", "channel": channel, "reply": "تقرير تغطية الكتب متاح للمالك فقط."}
        try:
            from zimil.knowledge import book_brain as _bb
            from zimil.memory.router_memory import MemoryStore as _MS

            _cov = _bb.field_coverage(_MS(db_path))
            _lines = "\n".join(f"• {k}: {v} معلومة موثقة" for k, v in (_cov.get("covered_counts") or {}).items())
            _missing = "، ".join(_cov.get("missing_fields") or []) or "لا شيء — كل المجالات مغطاة"
            return {
                "command": "books",
                "channel": channel,
                "reply": (
                    f"📚 الأرشيفنجي — تغطية عقل الكتب: {_cov.get('total_verified', 0)} معلومة موثقة من الكتب في {_cov.get('fields_total')} مجالاً.\n"
                    f"{_lines or 'لسه مفيش معرفة كتب موثقة — اطلب من زميل: ابحث في كتب الفيزياء عن... (أي مجال)'}\n"
                    f"مجالات محتاجة بحث: {_missing}"
                ),
            }
        except Exception as _exc:
            return {"command": "books", "channel": channel, "reply": f"تعذر قراءة تغطية الكتب: {_exc}"}

    if cmd == "/digest":
        if not is_owner:
            return {"command": "digest", "channel": channel, "reply": "تقرير المشروع الدوري متاح للمالك فقط."}
        try:
            from zimil.web.digest_reports import DigestStore

            _reps = DigestStore(db_path).list_reports(limit=1)
        except Exception:
            _reps = []
        if not _reps:
            return {"command": "digest", "channel": channel, "reply": "لسه مفيش تقرير مشروع دوري — أول تقرير بييجي تلقائياً كل 3 أيام الساعة 2 الفجر (قابل للتعديل من مركز التحكم)."}
        _r = _reps[0]
        return {
            "command": "digest",
            "channel": channel,
            "reply": (
                f"🗞️ أحدث تقرير مشروع: {_r.get('title') or ''}\n\n"
                f"{str(_r.get('body') or '')[:1200]}\n\n"
                "التقرير الكامل وإخفاؤه بعد المراجعة من تطبيق زميل: مركز التحكم ← «تقرير المشروع»."
            ),
        }

    if cmd == "/notify":
        if not is_owner:
            return {"command": "notify", "channel": channel, "reply": "تنبيهات المالك الخاصة متاحة للمالك فقط."}
        try:
            from zimil.web.rules_guard import OwnerNotifyStore

            _items = OwnerNotifyStore(db_path).list_items(pending_only=True, limit=10)
        except Exception:
            _items = []
        if not _items:
            return {"command": "notify", "channel": channel, "reply": "🔔 مفيش تنبيهات معلّقة دلوقتي."}
        _lines = "\n".join(f"• {str(i.get('title') or '')[:80]}" for i in _items)
        return {
            "command": "notify",
            "channel": channel,
            "reply": f"🔔 تنبيهاتك المعلّقة ({len(_items)}):\n{_lines}\n\nافتح زميل للرد عليها أو إغلاقها.",
        }

    if cmd == "/ownerreset":
        if not is_owner:
            return {"command": "ownerreset", "channel": channel, "reply": "الأمر متاح للمالك فقط."}
        if "confirm" not in arg.lower() and "تأكيد" not in arg:
            return {
                "command": "ownerreset",
                "channel": channel,
                "reply": "⚠️ ده هيمسح حساب المالك بالكامل وجلساته وكلمة التعرف (حسابات المستخدمين تفضل). للتأكيد اكتب:\n/ownerreset confirm\nثم أنشئ حساباً جديداً بـ:\n/ownercreate USERNAME PASSWORD",
            }
        from zimil.ops.auth import AuthStore

        store = AuthStore(db_path)
        owner_row = store.get_owner()
        owner_id = str(owner_row["id"]) if owner_row else "owner"
        try:
            from zimil.voice.owner_biometrics import FaceProfileStore

            face_store = FaceProfileStore(db_path)
            face_enrolled = face_store.has_face(owner_id)
        except Exception:
            face_store, face_enrolled = None, False
        if face_enrolled and face_store is not None:
            chal = face_store.create_challenge(
                owner_id, "owner_reset", channel=channel, chat_id=str(user_id) if channel == "telegram" else ""
            )
            return {
                "command": "ownerreset",
                "channel": channel,
                "action": "camera_required",
                "reply_markup": _owner_webapp_markup() if channel == "telegram" else None,
                "reply": (
                    "📷 الريست هنا محتاج تأكيد الكاميرا+الصوت أولاً (حماية من الاحتيال).\n"
                    f"كود التأكيد (3 دقائق): {chal['token']}\n"
                    "اضغط زر «افتح كاميرا ZiMiL هنا» تحت أو افتح ZiMiL في الويب/التطبيق ← قول/اكتب «وضع المالك» ← أكّد بالكاميرا والصوت ← "
                    "الصق الكود في «إعادة تعيين حساب المالك» وهيتنفّذ فوراً.\n"
                    "(الكود ده سري — امسح الرسالة دي بعد الاستخدام.)"
                ),
            }
        res = store.reset_owner_account()
        if not res.get("ok"):
            return {"command": "ownerreset", "channel": channel, "reply": str(res.get("error") or "تعذر المسح.")}
        return {
            "command": "ownerreset",
            "channel": channel,
            "reply": "✅ تم مسح حساب المالك وجلساته وكلمة التعرف.\nأنشئ حساباً جديداً الآن:\n/ownercreate USERNAME PASSWORD\n(امسح رسالة البيانات من الشات بعد النجاح.)",
        }

    if cmd == "/ownercreate":
        if not is_owner:
            return {"command": "ownercreate", "channel": channel, "reply": "الأمر متاح للمالك فقط."}
        parts = arg.split()
        if len(parts) < 2:
            return {"command": "ownercreate", "channel": channel, "reply": "الصيغة: /ownercreate USERNAME PASSWORD"}
        from zimil.ops.auth import AuthStore
        store = AuthStore(db_path)
        if store.has_owner():
            return {"command": "ownercreate", "channel": channel, "reply": "يوجد حساب مالك بالفعل — امسحه أولاً بـ /ownerreset confirm"}
        try:
            owner = store.setup_owner(parts[0], " ".join(parts[1:]))
        except (ValueError, PermissionError) as exc:
            return {"command": "ownercreate", "channel": channel, "reply": str(exc)}
        return {
            "command": "ownercreate",
            "channel": channel,
            "reply": f"✅ تم إنشاء حساب المالك: {owner['username']}\nسجّل الدخول من الويب/التطبيق ثم عيّن كلمة التعرف من الإعدادات. (امسح رسالة البيانات.)",
        }

    if cmd == "/arena":
        if not is_owner:
            return {"command": "arena", "channel": channel, "reply": "لوحة الميدان والرتب متاحة للمالك فقط."}
        from zimil.brain.agent_arena import get_arena_board
        data = get_arena_board(db_path)
        lines = ["ميدان ZiMiL — رتب الوكلاء:"]
        for b in data["board"][:14]:
            flag = " [مراقبة]" if b["probation"] else ""
            lines.append(f"{b['rank_icon']} {b['name']}: {b['points']} نقطة ({b['rank']}){flag}")
        pend = [q for q in data["tool_requests"] if q["status"] == "pending"]
        if pend:
            lines.append(f"\nطلبات أدوات منتظرة موافقتك: {len(pend)}")
        return {"command": "arena", "channel": channel, "reply": "\n".join(lines)[:3500]}

    if cmd == "/clean":
        if not is_owner:
            return {"command": "clean", "channel": channel, "reply": "أمر التنظيف متاح للمالك فقط."}
        from zimil.ops.quota_guard import preview_multi_cleanup, execute_multi_cleanup
        targets = ["cache", "temp_media", "logs"]
        if any(w in arg.lower() for w in ("confirm", "نعم", "موافق")):
            res = execute_multi_cleanup(db_path, targets, summary_notes="تنظيف يدوي بموافقة المالك عبر " + channel)
            return {"command": "clean", "channel": channel, "reply": f"تم التنظيف بأمان: اتمسح {res['deleted']} ملف ({res['freed_kb']} KB) بعد حفظ ملخصهم في الذاكرة الأوفلاين."}
        pre = preview_multi_cleanup(db_path, targets)
        return {"command": "clean", "channel": channel, "reply": pre["message"] + "\nللتأكيد ابعت: /clean موافق"}

    if cmd == "/trends":
        from zimil.studio.trend_radar import fetch_trends
        toks = arg.upper().split()
        mode = "tech" if any(t in ("TECH", "HN", "AI", "DEV") for t in toks) else "daily"
        geo = next((t for t in toks if t in ("EG", "SA", "AE", "MA", "KW", "US", "GB")), "EG")
        res = fetch_trends(geo=geo, mode=mode, limit=8)
        lines = [f"📡 رادار الترندات (فتّاش) — {res['geo']} ({res['mode']} | {res['source_status']}):"]
        if res["trends"]:
            for i, it in enumerate(res["trends"], 1):
                lines.append(f"{i}. {it['title']} — {it['traffic']} [{it['intent_label']}]")
            lines.append(f"\nالنية السائدة: {res['analysis']['dominant_intent']}")
        else:
            lines.append(res["note"])
        return {"command": "trends", "channel": channel, "reply": "\n".join(lines)[:3500]}

    if cmd == "/wake":
        if not arg:
            return {"command": "wake", "channel": channel, "reply": "مثال: /wake بقولك يا زميل افتح الكاميرا\nأو جرّب: /wake بقولك يا زميل"}
        from zimil.voice.wake_intent import check_wake_intent
        w = check_wake_intent(arg, db_path=db_path, user_id=user_id)
        status = f"هيرد ({w['mode']}): {w['ack_reply']}" if w["should_reply"] else "هيفضل ساكت (مش موجه لـ ZiMiL)"
        reason_line = " | ".join(w["reasons"][:3])
        return {"command": "wake", "channel": channel, "reply": f"🎙️ النتيجة: {status}\nالثقة: {int(w['confidence'] * 100)}% | النقاط: {w['score']}\nالسبب: {reason_line}"}

    if cmd == "/tools":
        if not is_owner:
            return {"command": "tools", "channel": channel, "reply": "رادار الأدوات والملفات متاح للمالك فقط."}
        from zimil.studio.tools_radar import scan_tools_radar
        r = scan_tools_radar()
        lines = [f"🧰 رادار الأدوات الموثوقة (مثبّت: {r['installed_count']} | ناقص: {r['missing_count']} | APK مستقبلي: {r['apk_planned_count']}):"]
        for t in r["tools"]:
            icon = "✅" if t["status"] == "installed" else ("📦" if t["status"] == "apk_planned" else "⬜")
            lines.append(f"{icon} {t['name']} [{t['source']}] — {t['why']}")
        lines.append("\nأمر التثبيت المدمج (بعد موافقتك فقط):\n" + r["combined_install_cmd"])
        return {"command": "tools", "channel": channel, "reply": "\n".join(lines)[:3800]}

    if cmd == "/ads":
        if not arg:
            return {"command": "ads", "channel": channel, "reply": "مثال: /ads قهوة مختصة | instagram | مبيعات"}
        parts_a = [x.strip() for x in arg.split("|")]
        prod = parts_a[0]
        plat = parts_a[1] if len(parts_a) > 1 else "facebook"
        goal = parts_a[2] if len(parts_a) > 2 else "رسائل واتساب ومبيعات"
        from zimil.studio.ad_studio import build_ad_campaign
        p = build_ad_campaign(prod, platform=plat, goal=goal, db_path=db_path, user_id=user_id)
        lines = [
            f"📣 حملة إعلانية جاهزة لـ {p['product']} ({p['platform']} | {p['ratio']}):",
            f"\n1) هوك مقترح:\n{p['hooks'][0]}",
            f"\n2) نص قصير:\n{p['short_copy']}",
            f"\n3) فحص السياسات: {p['compliance']['note']}",
            f"\n4) برومت الصورة لـ رسّام:\n{p['image_prompt_for_rassam']}",
        ]
        return {"command": "ads", "channel": channel, "reply": "\n".join(lines)[:3800]}

    if cmd == "/know":
        if not arg:
            return {"command": "know", "channel": channel, "reply": "مثال: /know قاعدة الترقيم"}
        from zimil.memory.knowledge_autopilot import lookup_local_knowledge
        res = lookup_local_knowledge(db_path, arg)
        if not res["hits"]:
            return {"command": "know", "channel": channel, "reply": "لا توجد معلومة موثّقة مطابقة في الذاكرة المحلية حالياً."}
        lines = ["🧠 نتائج من الذاكرة الموثّقة أوفلاين (0 API):"]
        for h in res["hits"]:
            lines.append(f"• [{h['topic']}] {h['claim']} (ثقة {int(h['confidence']*100)}% | {h['source'] or 'محلي'} | {h['date']})")
        return {"command": "know", "channel": channel, "reply": "\n".join(lines)[:3500]}

    if cmd == "/security":
        if not is_owner:
            return {"command": "security", "channel": channel, "reply": "سجل الأمان وصدّ الاحتيال متاح للمالك فقط."}
        from zimil.ops.security_sentinel import get_security_events
        evs = get_security_events(db_path, limit=10)
        if not evs:
            return {"command": "security", "channel": channel, "reply": "🛡️ حارس: مفيش أي محاولات احتيال أو اختراق مسجّلة حالياً."}
        lines = [f"🛡️ آخر {len(evs)} تنبيهات أمنية (حارس + مرصاد):"]
        for e in evs:
            lines.append(f"• [{e['action']}] {e['category']} (خطر {e['risk_score']}%) عبر {e['channel']} — {e['snippet'][:60]}")
        return {"command": "security", "channel": channel, "reply": "\n".join(lines)[:3500]}

    if cmd == "/build":
        if "|" not in arg:
            return {"command": "build", "channel": channel, "reply": "مثال: /build game | سباق النجوم\nأو: website | موقع شركتي  أو: app | مهامي  أو: tool | حاسبة الأرباح"}
        b_kind, b_title = [x.strip() for x in arg.split("|", 1)]
        from zimil.studio.builder_studio import create_project
        try:
            proj = create_project(db_path, kind=b_kind, title=b_title, user_id=user_id)
            return {
                "command": "build",
                "channel": channel,
                "reply": (
                    f"🚀 تم بناء {proj['kind_label']}: {proj['title']} ({proj['bytes']} بايت)!\n"
                    f"الفريق: {proj['team']}\n"
                    f"رابط التحميل والتشغيل الفوري: {proj['download_url']}\n"
                    f"{proj['next_steps']}"
                ),
            }
        except ValueError as exc:
            return {"command": "build", "channel": channel, "reply": str(exc)}

    if cmd == "/architect":
        from zimil.studio.builder_architect import build_agent_prompt, request_missing_builder_tools
        if "|" in arg:
            a_tgt, a_goal = [x.strip() for x in arg.split("|", 1)]
        else:
            a_tgt, a_goal = (arg or "website"), arg
        plan = build_agent_prompt(a_goal or "مشروع احترافي حديث", target=a_tgt)
        req_note = ""
        if is_owner and plan["missing_bins"]:
            qr = request_missing_builder_tools(db_path, target=plan["target"])
            if qr["queued_count"]:
                req_note = f"\n\n🧰 بنّاء طلب {qr['queued_count']} أداة ناقصة في صندوق موافقتك (/arena)!"
        return {
            "command": "architect",
            "channel": channel,
            "reply": (
                f"🏗️ خطة بنّاء ({plan['label']}):\n"
                f"• التقنيات الحديثة: {' + '.join(plan['recommended_stack'])}\n"
                f"• الاستضافة المجانية: {plan['free_hosting']}\n"
                f"• أدوات ناقصة الآن: {', '.join(plan['missing_bins']) or 'كل الأساسيات متوفرة!'}\n"
                f"• ملاحظة الجهاز: {plan['device_note']}{req_note}"
            )[:3800],
        }

    if cmd == "/apk":
        from zimil.ops.apk_updater import get_apk_update_info
        inf = get_apk_update_info(allow_network=False)
        wn = "\n".join(f"• {x}" for x in inf["whats_new"][:4])
        return {
            "command": "apk",
            "channel": channel,
            "reply": (
                f"📱 تطبيق {inf['app_name']} للأندرويد — آخر إصدار: v{inf['latest_version']}\n"
                f"تنزيل وتثبيت مباشر (متحدّث دائماً): {inf['download_url']}\n"
                f"رابط البناء الاحتياطي: {inf['actions_build_url']}\n\n"
                f"الجديد في التحديث:\n{wn}\n\n{inf['install_note']}"
            ),
        }

    if cmd == "/errors":
        if not is_owner:
            return {"command": "errors", "channel": channel, "reply": "صندوق أخطاء Termux متاح للمالك فقط."}
        from zimil.ops.termux_helper import list_active_termux_errors
        errs = list_active_termux_errors(db_path, limit=10)
        if not errs:
            return {"command": "errors", "channel": channel, "reply": "✅ ممتاز! مفيش أي أخطاء مفتوحة من Termux حالياً."}
        lines = [f"🩺 أخطاء Termux المفتوحة ({len(errs)}):"]
        for e in errs:
            lines.append(f"\n#{e['id']} {e['importance_label']} ({e['importance_score']}%)\n• السبب: {e['where']}\n• كود الإصلاح: {e['fix_cmd']}")
        return {"command": "errors", "channel": channel, "reply": "\n".join(lines)[:3800]}

    if cmd == "/think":
        if not arg:
            return {"command": "think", "channel": channel, "reply": "مثال: /think إزاي أبدأ متجر إلكتروني بميزانية صغيرة وأقل مخاطرة؟"}
        from zimil.brain.deep_thinker import deep_analyze
        res = deep_analyze(arg, db_path=db_path)
        lines = [
            f"🧠 تحليل عميق ({res['thinker']}) — ثقة: {int(res['confidence']*100)}%",
            "أسئلة فرعية:",
            *(f"• {s}" for s in res["sub_questions"]),
            "\nمخاطر وفحوصات:",
            *(f"• {r}" for r in res["risks_and_checks"]),
            "\nمساران للحل:",
            *(f"• {p['name']}: {p['desc']}" for p in res["paths"]),
        ]
        if res["local_facts"]:
            lines.append(f"\n✅ اعتمدت على {len(res['local_facts'])} حقائق موثّقة محلياً (0 API)!")
        return {"command": "think", "channel": channel, "reply": "\n".join(lines)[:3800]}

    if cmd == "/testpublic":
        if not is_owner:
            return {"command": "testpublic", "channel": channel, "reply": "أمر المعاينة متاح للمالك فقط."}
        from zimil.core.privacy_shield import guard_identity_reply
        probe = arg or "تقدر تقولي انت شغال ازاي"
        rep = guard_identity_reply(probe, "preview_stranger", db_path, is_owner=False)
        return {
            "command": "testpublic",
            "channel": channel,
            "reply": "👀 ده بالظبط اللي بيشوفه أي مستخدم عادي (غير المالك):\n\n" + (rep or "(يمر كسؤال عادي بدون أي ملفات داخلية أو أسرار!)"),
        }

    if cmd == "/weekly":
        from zimil.memory.memory_fts import weekly_digest
        d = weekly_digest(db_path, vault_path=db_path.parent / "learning_vault.jsonl")
        return {"command": "weekly", "channel": channel, "reply": d["summary_ar"]}

    if cmd == "/study":
        from zimil.knowledge.study_coach import generate_cards_from_knowledge, list_due_study_cards
        gen = generate_cards_from_knowledge(db_path, limit=5)
        cards = list_due_study_cards(db_path, limit=5)
        if not cards:
            return {"command": "study", "channel": channel, "reply": gen.get("note") or "لا توجد بطاقات مراجعة بعد."}
        lines = [f"🃏 بطاقات المراجعة ({len(cards)} — جديد: {gen['created']}):"]
        for c in cards:
            lines.append(f"\n• {c['question']}\n  ← {c['answer'][:140]} (موعد المراجعة: {c['due_at']})")
        return {"command": "study", "channel": channel, "reply": "\n".join(lines)[:3800]}

    if cmd == "/music":
        if not arg:
            return {"command": "music", "channel": channel, "reply": "مثال: /music رومانسي | أغنية عن السفر بالليل\nالأنواع: رومانسي، مهرجانات، شعبي، أجنبي، راب، بوب، روك، طرب، حزين، أفراح، أطفال، إنشاد."}
        from zimil.studio.music_studio import draft_song
        parts = [p.strip() for p in arg.split("|", 1)]
        genre_in = parts[0] if len(parts) == 2 else "romantic"
        idea_in = parts[1] if len(parts) == 2 else parts[0]
        d = draft_song(db_path, idea_in, genre=genre_in)
        return {
            "command": "music",
            "channel": channel,
            "reply": (
                f"🎵 مسودة موزّع ({d['genre_label']} • {d['bpm']} BPM • {d['scale']}):\n\n"
                f"{d['lyrics']}\n\n{d['plan_text']}\n\n{d['approval_question']}\n(ID: {d['id']})"
            )[:3800],
        }

    if cmd == "/goals":
        from zimil.brain.goal_radar import build_daily_priorities
        g = build_daily_priorities(db_path)
        lines = [f"🎯 أولويات يومك ({g['date']}):"] + [f"• [{p['kind']}] {p['title']} — {p['detail']}" for p in g["priorities"]]
        return {"command": "goals", "channel": channel, "reply": "\n".join(lines)}

    if cmd == "/theme":
        from zimil.core import config as _cfg
        t = _cfg.BRAND_THEME
        return {
            "command": "theme",
            "channel": channel,
            "reply": (
                f"🎨 هوية ZiMiL v{_cfg.APP_VERSION} الرسمية:\n"
                f"• اللون الأساسي: لبني/سماوي متوازن ({t['sky_primary']})\n"
                f"• الخلفية المريحة للعين: ({t['bg_deep']})\n"
                f"• اللمسة المعمارية الخفيّة (علم مصر): أحمر ({t['eg_red']}) · أبيض ({t['eg_white']}) · أسود ({t['eg_black']})"
            ),
        }

    if cmd == "/rules":
        from zimil.brain.accuracy_guard import list_correction_rules
        rules = list_correction_rules(db_path, limit=10)
        if not rules:
            return {"command": "rules", "channel": channel, "reply": "مفيش قواعد تصحيح محفوظة بعد — لما تصحّح لـ ZiMiL أي معلومة بتتحفظ تلقائياً عشان ما يكررش الغلط!"}
        lines = [f"✅ قواعد التصحيح المحفوظة ({len(rules)}):"] + [f"• [{r['topic']}] {r['right_rule']}" for r in rules]
        return {"command": "rules", "channel": channel, "reply": "\n".join(lines)[:3800]}

    return None
