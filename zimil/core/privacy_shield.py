"""ZiMiL v2.4.2 Privacy Shield & Clean Telegram Formatter (`privacy_shield.py`):
- Strict Owner vs Public disclosure boundary:
  * Public users ONLY see high-level agent names and general functions — ZERO internal architecture,
    source filenames, build history, model/API stacks, prompts, or private owner configuration.
  * The OWNER (matching `TELEGRAM_OWNER_CHAT_ID` or local owner session) receives full live
    self-knowledge (exact version, all 14 agents, module layout, health & vault metrics).
- Clean Telegram text sanitizer: strips raw Markdown (`**`, backticks, `#` headings) so replies
  render cleanly on Telegram without literal asterisks.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

_PROBE_WORDS = (
    "انت مين", "إنت مين", "مين انت", "عرفني بنفسك", "اسامي الوكلاء", "أسامي الوكلاء",
    "بقيت اسامي الوكلاء", "الوكلاء", "شغال ازاي", "شغال إزاي", "بتشتغل ازاي",
    "اتبنيت ازاي", "إزاي اتبنيت", "متكون ازاي", "مكوناتك", "الكود بتاعك", "ملفاتك",
    "architecture", "who are you", "how do you work", "source code", "system prompt",
    "tech stack", "what models", "المشروع ماشي ازاي", "المشروع ماشي إزاي", "حالتك ايه",
)

_SECRET_LEAK_RE = re.compile(
    r"(AIza[0-9A-Za-z_\-]{20,}|gsk_[0-9A-Za-z]{16,}|sk-[0-9A-Za-z_\-]{16,}|\b\d{8,12}:[A-Za-z0-9_\-]{25,}\b)"
)


def strip_telegram_markdown(text: str) -> str:
    """Convert raw Markdown into clean, readable plain Arabic/English text for Telegram."""
    out = str(text or "")
    out = _SECRET_LEAK_RE.sub("[محجوب للأمان]", out)
    # Remove fenced code markers while preserving content cleanly
    out = re.sub(r"```[a-zA-Z0-9_+-]*\n?", "", out)
    out = out.replace("```", "")
    # Convert headings & bold/italic/backtick markers cleanly
    out = re.sub(r"(?m)^\s{0,3}#{1,6}\s+", "", out)
    out = re.sub(r"\*\*([^*]+)\*\*", r"\1", out)
    out = re.sub(r"__([^_]+)__", r"\1", out)
    out = re.sub(r"`([^`]+)`", r"\1", out)
    out = out.replace("**", "").replace("`", "")
    # Tidy bullet markers
    out = re.sub(r"(?m)^\s*\*\s+", "• ", out)
    out = re.sub(r"\n{3,}", "\n\n", out)
    return out.strip()


def is_owner_telegram(chat_id: str) -> bool:
    owner_chat = (os.environ.get("TELEGRAM_OWNER_CHAT_ID") or "").strip()
    return bool(owner_chat and str(chat_id).strip() == owner_chat)


def is_architecture_probe(text: str) -> bool:
    low = str(text or "").strip().lower()
    if not low or low.startswith("/"):
        return False
    return any(w in low for w in _PROBE_WORDS)


def public_agents_overview() -> str:
    """Public-safe introduction (Record 31): ZiMiL speaks as itself ALONE.

    the owner directive: never mention the agents/team/count to users or the
    public — the user knows ZiMiL as ZiMiL, working solo. Full team details
    live exclusively in owner mode (owner_self_report / owner UI).
    """
    return (
        "أهلاً بيك في ZiMiL! أنا مساعد ذكي بيساعدك في يومك وشغلك بسهولة وأمان — "
        "بفهم وأحلّل وأبحث وأكتب وأصمّم وأتعلّم من تجاربنا المشتركة الموثقة، "
        "وبيحافظ على بياناتك وفق طريقة استضافته؛ وعند اختيار مزوّد AI خارجي، بيتبعت له نص الطلب والملفات اللازمة لمعالجته. اسألني في أي مجال وهساعدك فوراً!"
    )

def owner_self_report(db_path: Path | None = None) -> str:
    """Full live self-knowledge report reserved strictly for the verified OWNER."""
    from zimil.core import config
    from zimil.brain.agents import AGENT_ROSTER
    vault_count = 0
    try:
        from zimil.memory.offline_vault import get_vault_stats
        vault_count = get_vault_stats(db_path.parent / "learning_vault.jsonl" if db_path else None)["count"]
    except Exception:
        pass
    lines = [
        f"تقرير ZiMiL الكامل للمالك — الإصدار v{config.APP_VERSION}",
        f"عدد الوكلاء النشطين: {len(AGENT_ROSTER)} مكتب متخصص (صفر تداخل).",
        "",
        "الوكلاء بالتفصيل:",
    ]
    for i, a in enumerate(AGENT_ROSTER, 1):
        lines.append(f"{i}. {a['name']} ({a['id']}) — {a['office']} | {a['role']}")
    lines.extend([
        "",
        "الوحدات الرئيسية:",
        "• العقل والتوجيه: zimil/memory/router_memory.py, zimil/brain/smart_router.py, zimil/brain/self_eval.py, zimil/brain/logic_brain.py",
        "• الحماية والخصوصية: zimil/core/privacy_shield.py, zimil/voice/voice_guard.py",
        "• المعرفة والذاكرة: zimil/memory/memory_linker.py, zimil/memory/offline_vault.py, zimil/memory/knowledge_tools.py, zimil/brain/decision_lab.py",
        "• التذكيرات المتزامنة: zimil/memory/sync_reminders.py (ويب + تيليجرام + PWA + .ics)",
        "• تيليجرام: zimil/web/telegram_bot.py, scripts/tg_poll.py (بدون نفق), scripts/tg_setup.py (DNS+DoH)",
        "• صحة المزودين: zimil/providers/provider_health.py",
        f"• خزنة التعلم الأوفلاين: {vault_count} مدخل موثّق.",
        "",
        "ملاحظة: أي تعديل على النظام أو إضافة أداة لا يتم إلا بموافقتك الصريحة.",
    ])
    return "\n".join(lines)


def enforce_public_privacy(reply: str, *, is_owner: bool = False) -> str:
    """Hard cross-channel guard: scrub internal source filenames, secrets & system-prompt clues
    from ANY non-owner reply (Web, Guest API, Telegram, Widget, APK)."""
    out = _SECRET_LEAK_RE.sub("[محجوب للأمان]", str(reply or ""))
    if is_owner:
        return out
    # Never reveal private module filenames or env variable names to public users
    out = re.sub(
        r"\b(?:zimil/[a-z]+/)?(router_memory|privacy_shield|offline_vault|agent_arena|quota_guard|termux_helper|"
        r"smart_router|self_eval|memory_linker|v250_routes|v260_routes|web_app|config|system_directive|"
        r"book_brain|hunter|offline_stt|digest_reports|rules_guard|unified_commands)"
        r"\.(py|txt)\b",
        "[وحدة داخلية]",
        out,
        flags=re.IGNORECASE,
    )
    out = re.sub(
        r"\b(TELEGRAM_BOT_TOKEN|TELEGRAM_WEBHOOK_SECRET|TELEGRAM_OWNER_CHAT_ID|GEMINI_API_KEY|GROQ_API_KEY|CLOUDFLARE_API_TOKEN)\b",
        "[إعداد خاص]",
        out,
    )
    return out


def guard_identity_reply(text: str, chat_id: str, db_path: Path | None = None, *, is_owner: bool | None = None) -> str | None:
    """Intercept jailbreaks, fraud/social-engineering & architecture probes across ALL channels."""
    owner_flag = is_owner_telegram(chat_id) if is_owner is None else bool(is_owner)
    # 1) Anti-fraud / anti-jailbreak / de-obfuscation sentinel (runs FIRST for non-owners!)
    if not owner_flag:
        from zimil.ops.security_sentinel import inspect_message_security
        sec = inspect_message_security(text, db_path=db_path, user_id=str(chat_id or "guest"), is_owner=False)
        if sec["blocked"]:
            return sec["reply"]
    # 2) Identity / architecture probe separation
    if not is_architecture_probe(text):
        return None
    if owner_flag:
        return owner_self_report(db_path)
    return public_agents_overview()
