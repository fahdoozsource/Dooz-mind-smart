"""Record 54 (owner strict rule): the VERIFIED OWNER hands ZiMiL a key
or password in chat («خد المفتاح ده بتاع كذا») and ZiMiL puts it in its
proper place (.env, mode 600) by itself — without asking again, and
without EVER echoing, logging, memorizing or repeating the value.

Safety rails (both directions):
- Only the verified owner account (text channels). Voice channels are
  refused outright: speech-to-text cannot prove whose voice it was,
  and a spoken secret would be recorded everywhere.
- The value never appears in the reply, usage events, memory or any
  report. Callers must scrub the raw text before recording it
  (`scrub_text` exists exactly for the usage-watch recorder).
- Service names map to the SAME env keys the provider pools read
  (NVIDIA_API_KEY, GROQ_API_KEY, ...), so a handed-over key works
  immediately after the usual restart.
"""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

from zimil.core.config import ENV_FILE

# spoken/Arabic service word -> canonical env key the pools already read
_SERVICE_KEYS: dict[str, str] = {
    "nvidia": "NVIDIA_API_KEY",
    "انفيديا": "NVIDIA_API_KEY",
    "إنفيديا": "NVIDIA_API_KEY",
    "groq": "GROQ_API_KEY",
    "جروك": "GROQ_API_KEY",
    "gemini": "GEMINI_API_KEY",
    "جيميناي": "GEMINI_API_KEY",
    "openai": "OPENAI_API_KEY",
    "deepseek": "DEEPSEEK_API_KEY",
    "ديب سيك": "DEEPSEEK_API_KEY",
    "mistral": "MISTRAL_API_KEY",
    "cohere": "COHERE_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
    "claude": "ANTHROPIC_API_KEY",
    "github": "GITHUB_TOKEN",
    "جيت هب": "GITHUB_TOKEN",
    "firecrawl": "FIRECRAWL_API_KEY",
    "cloudflare": "CLOUDFLARE_API_TOKEN",
    "openrouter": "OPENROUTER_API_KEY",
}

_PATTERNS = (
    # خد المفتاح ده بتاع X: VAL  /  خد المفتاح ده بتاع X VAL
    re.compile(r"خد\s+المفتاح\s+ده\s+بتاع\s+(.+?)\s*[:：]?\s*(\S{8,})\s*$"),
    re.compile(r"احفظ\s+(?:لي\s+)?المفتاح\s+بتاع\s+(.+?)\s*[:：]?\s*(\S{8,})\s*$"),
    re.compile(r"المفتاح\s+ده\s+بتاع\s+(.+?)\s*[:：]?\s*(\S{8,})\s*$"),
    # خد الباسورد ده بتاع X: VAL
    re.compile(r"خد\s+الباسورد\s+ده\s+بتاع\s+(.+?)\s*[:：]?\s*(\S{4,})\s*$"),
    re.compile(r"احفظ\s+(?:لي\s+)?الباسورد\s+بتاع\s+(.+?)\s*[:：]?\s*(\S{4,})\s*$"),
)


def _env_key_for(service_ar: str, *, is_password: bool) -> str:
    name = str(service_ar or "").strip().strip(" :：")
    low = name.lower()
    if not is_password and low in _SERVICE_KEYS:
        return _SERVICE_KEYS[low]
    for word, key in _SERVICE_KEYS.items():
        if word in low and not is_password:
            return key
    slug = re.sub(r"[^0-9a-zA-Z_]+", "_", name).strip("_").upper()
    if not slug or all("؀" <= ch <= "ۿ" for ch in slug):
        # Arabic-only free name: transliterate-lite by hashing to a stable slot
        import hashlib

        slug = "CUSTOM_" + hashlib.sha256(name.encode("utf-8")).hexdigest()[:8].upper()
    if is_password:
        return slug if slug.startswith(("CUSTOM_",)) or "_" in slug or slug.isupper() else slug
    return f"{slug}_API_KEY"


def parse_secret_command(text: str) -> dict[str, Any] | None:
    """Extract (env key, value) from an owner handover sentence.
    Returns None when the text is not a handover. The value is only
    ever returned to the caller that will write it to .env — never
    put it in a reply, a log line or memory."""
    s = str(text or "").strip()
    if not s:
        return None
    for i, pat in enumerate(_PATTERNS):
        m = pat.search(s)
        if m:
            service = m.group(1).strip()
            value = m.group(2).strip().strip("\"'")
            if not service or not value:
                continue
            is_password = i >= 3
            return {"env_key": _env_key_for(service, is_password=is_password),
                    "value": value, "is_password": is_password,
                    "service_ar": service[:60]}
    return None


def scrub_text(text: str) -> str:
    """Replace any handed-over secret value in `text` with a mask —
    for usage logs / transcripts that must never carry the value."""
    parsed = parse_secret_command(text)
    if not parsed:
        return str(text or "")
    return str(text).replace(parsed["value"], "••••••••")


def save_secret(env_key: str, value: str, *, env_path: Path | None = None) -> dict[str, Any]:
    """Write KEY=value into the .env file (replace-or-append, mode 600).
    The returned dict NEVER contains the value."""
    target = Path(env_path or ENV_FILE)
    key = str(env_key or "").strip().upper()
    val = str(value or "").strip()
    if not re.fullmatch(r"[A-Z0-9_]+", key) or not val:
        return {"ok": False, "error_ar": "اسم السر غير صالح."}
    if "\n" in val or "\r" in val:
        return {"ok": False, "error_ar": "قيمة السر فيها سطر جديد — ابعتها في رسالة واحدة."}
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        lines: list[str] = []
        if target.exists():
            lines = target.read_text(encoding="utf-8", errors="ignore").splitlines()
        prefix = key + "="
        replaced = False
        for idx, ln in enumerate(lines):
            if ln.strip().startswith(prefix):
                lines[idx] = prefix + val
                replaced = True
                break
        if not replaced:
            lines.append(prefix + val)
        target.write_text("\n".join(lines) + "\n", encoding="utf-8")
        try:
            os.chmod(target, 0o600)
        except Exception:
            pass
        return {"ok": True, "env_key": key, "replaced": replaced}
    except Exception as exc:
        return {"ok": False, "error_ar": f"ما قدرتش أكتب في ملف الأسرار ({str(exc)[:120]})"}


def handle_owner_handover(text: str, *, is_owner: bool, channel: str,
                          env_path: Path | None = None) -> dict[str, Any] | None:
    """Full gate + write for unified_commands. Returns None when the
    text is not a handover at all (normal flow continues)."""
    parsed = parse_secret_command(text)
    if not parsed:
        return None
    if not is_owner:
        return {"command": "secret_intake",
                "reply": "⛔ تسليم المفاتيح والأسرار للمالك الموثّق فقط — ومش بتتقال في الشات أصلًا لغيره."}
    if str(channel or "") in ("afar-wake", "voice", "live", "browser-voice", "wake"):
        return {"command": "secret_intake",
                "reply": "⛔ الأسرار ما بتتقالش بالصوت أبدًا — اكتبها هنا في الشات كتابةً وأنا أحطها في مكانها الصحيح فورًا."}
    saved = save_secret(parsed["env_key"], parsed["value"], env_path=env_path)
    if saved.get("ok"):
        return {"command": "secret_intake",
                "reply": (f"🔐 اتحفظ {parsed['env_key']} في مكانه الصحيح (ملف الأسرار الآمن) — "
                          "القيمة مش مكتوبة هنا ولا في أي سجل. أعد تشغيل زميل بالطريقة المعتادة عشان يشتغل فورًا.")}
    return {"command": "secret_intake",
            "reply": "⛔ ما قدرتش أحفظ السر: " + str(saved.get("error_ar") or "")}
