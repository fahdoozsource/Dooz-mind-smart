"""Central configuration and environment loader for Dooz Mind Smart."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("DOOZ_DATA_DIR") or (BASE_DIR / "data")).resolve()
UI_DIR = BASE_DIR / "ui"
PLUGINS_DIR = BASE_DIR / "tools" / "plugins"
DIRECTIVE_PATH = BASE_DIR / "system_directive.txt"
ENV_FILE = BASE_DIR / ".env"

DB_PATH = DATA_DIR / "mind_memory.sqlite3"
MD_LOG_PATH = DATA_DIR / "decisions_log.md"
CHATS_PATH = DATA_DIR / "chats_history.json"
RUNTIME_CONFIG_PATH = DATA_DIR / "runtime_config.json"
SERVER_LOG_PATH = DATA_DIR / "server.log"

APP_NAME = "Dooz Mind Smart"
APP_VERSION = "1.5.1"

DEFAULT_STALE_DAYS = 60

# Verified Dec 2026 Gemini Standard tier pricing (USD per 1M tokens).
# Note: Gemini 3.6 Flash / 3.8 Flash promotional pricing applies through Dec 31, 2026.
# Any model not listed here returns None ("غير متاح") — never fabricated.
MODEL_PRICING_PER_1M_USD: dict[str, dict[str, float]] = {
    "gemini-3.5-flash-lite": {"input": 0.30, "output": 2.50, "cached": 0.03},
    "gemini-3.6-flash": {"input": 0.75, "output": 3.75, "cached": 0.075},
    "gemini-3.8-flash": {"input": 0.75, "output": 3.75, "cached": 0.075},
    "demo-local": {"input": 0.0, "output": 0.0, "cached": 0.0},
}


def estimate_model_cost(
    model_id: str,
    input_tokens: int,
    output_tokens: int,
    cached_tokens: int = 0,
    thinking_tokens: int = 0,
) -> float | None:
    """Return estimated USD cost for known models, or None when official pricing is unavailable."""
    rates = MODEL_PRICING_PER_1M_USD.get((model_id or "").strip().lower())
    if rates is None:
        return None
    billable_in = max(0, int(input_tokens) - max(0, int(cached_tokens)))
    billable_cached = max(0, int(cached_tokens))
    # Gemini bills thinking tokens at the output token rate.
    billable_out = max(0, int(output_tokens)) + max(0, int(thinking_tokens))
    total = (
        (billable_in * rates["input"])
        + (billable_cached * rates["cached"])
        + (billable_out * rates["output"])
    ) / 1_000_000.0
    return round(total, 8)

MEMORY_CATEGORIES: list[dict[str, str]] = [
    {"id": "lesson", "label": "درس"},
    {"id": "bug", "label": "خطأ وإصلاح"},
    {"id": "github", "label": "GitHub"},
    {"id": "architecture", "label": "معمارية"},
    {"id": "prompt", "label": "برومبت"},
    {"id": "security", "label": "أمان"},
    {"id": "tool", "label": "أداة"},
]

# Current Gemini API model IDs verified for Dec 2026:
# - auto: smart deterministic router selecting fast/balanced/deep model & thinking level per prompt
# - gemini-3.5-flash-lite: active GA fast/cost-effective model (replacement for deprecated gemini-2.5-flash)
# - gemini-3.6-flash: active GA balanced model (replacement for retired gemini-2.0-flash)
# - gemini-3.8-flash: active GA deep reasoning model (replacement for deprecated gemini-2.5-pro)
DEFAULT_MODEL_CATALOG: list[dict[str, str]] = [
    {
        "id": "auto",
        "provider": "auto",
        "label": "ذكي تلقائي (Auto)",
        "tier": "auto",
        "description": "يختار النموذج ومستوى التفكير تلقائياً حسب صعوبة السؤال (سريع للدردشة، عميق للكود وGitHub)",
    },
    {
        "id": "gemini-3.5-flash-lite",
        "provider": "gemini",
        "label": "Gemini 3.5 Flash-Lite",
        "tier": "fast",
        "description": "سريع وخفيف ومثالي للشات اليومي والتصنيف والمهام السريعة",
    },
    {
        "id": "gemini-3.6-flash",
        "provider": "gemini",
        "label": "Gemini 3.6 Flash",
        "tier": "balanced",
        "description": "توازن ممتاز بين السرعة والقدرة البرمجية والتحليل",
    },
    {
        "id": "gemini-3.8-flash",
        "provider": "gemini",
        "label": "Gemini 3.8 Flash",
        "tier": "deep",
        "description": "استدلال عميق ومراجعة الكود المعقد والتخطيط المعماري",
    },
    {
        "id": "demo-local",
        "provider": "demo",
        "label": "وضع المعاينة المحلي",
        "tier": "local",
        "description": "يعمل بدون مفتاح API لاختبار الواجهة والأدوات المحلية والذاكرة",
    },
]

# Active Gemini TTS models verified for Dec 2026:
DEFAULT_TTS_MODELS: list[dict[str, str]] = [
    {"id": "gemini-3.8-flash-lite-tts", "label": "Gemini 3.8 Flash-Lite TTS (سريع)"},
    {"id": "gemini-3.8-flash-tts", "label": "Gemini 3.8 Flash TTS (جودة استوديو)"},
]
DEFAULT_TTS_VOICES: list[dict[str, str]] = [
    {"id": "Kore", "label": "Kore — صوت متوازن وواضح"},
    {"id": "Aoede", "label": "Aoede — صوت هادئ ومريح"},
    {"id": "Zephyr", "label": "Zephyr — صوت حديث ومشرق"},
    {"id": "Charon", "label": "Charon — صوت عميق ورصين"},
    {"id": "Puck", "label": "Puck — صوت حيوي وسريع"},
]
DEFAULT_TTS_STYLES: dict[str, str] = {
    "msa_modern": "Speak in clear, natural, modern Modern Standard Arabic like a polished helpful AI assistant. Steady pace, crisp pronunciation, warm tone.",
    "msa_calm": "Speak in calm, professional, articulate Modern Standard Arabic with clear pauses between sentences.",
    "egyptian_soft": "Speak in natural, clear, gentle Egyptian Arabic with crisp pronunciation and friendly modern assistant tone.",
}

VALID_THINKING_LEVELS = ("minimal", "low", "medium", "high")
MAX_REQUEST_BYTES = 1 * 1024 * 1024  # 1 MB JSON request body limit
DEFAULT_CACHE_TTL_SECONDS = 3600
MAX_LESSONS_LIMIT = 500
MAX_TOOL_STEPS = 4


def load_env(env_path: Path | None = None) -> None:
    """Load key=value pairs from .env without overriding already-exported vars."""
    target = env_path or ENV_FILE
    if not target.exists():
        return
    try:
        lines = target.read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    for raw_line in lines:
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        if key:
            os.environ.setdefault(key, value)


def ensure_data_dir() -> None:
    """Ensure local runtime directory exists."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)


def get_host() -> str:
    return (os.environ.get("DOOZ_HOST") or "127.0.0.1").strip()


def get_port() -> int:
    raw = (os.environ.get("DOOZ_PORT") or "8080").strip()
    try:
        port = int(raw)
        return port if 1 <= port <= 65535 else 8080
    except ValueError:
        return 8080


def get_access_token() -> str:
    return (os.environ.get("DOOZ_ACCESS_TOKEN") or "").strip()


def get_allowed_origins() -> list[str]:
    raw = (os.environ.get("DOOZ_ALLOWED_ORIGINS") or "").strip()
    if not raw:
        return []
    return [item.strip() for item in raw.split(",") if item.strip()]


def get_request_timeout() -> int:
    raw = (os.environ.get("DOOZ_REQUEST_TIMEOUT") or "45").strip()
    try:
        return max(5, min(180, int(raw)))
    except ValueError:
        return 45


def get_default_max_history() -> int:
    raw = (os.environ.get("DOOZ_MAX_HISTORY") or "20").strip()
    try:
        return max(4, min(60, int(raw)))
    except ValueError:
        return 20


def get_default_thinking_level() -> str:
    lvl = (os.environ.get("DOOZ_THINKING_LEVEL") or "medium").strip().lower()
    return lvl if lvl in VALID_THINKING_LEVELS else "medium"


def get_github_token() -> str:
    return (os.environ.get("GITHUB_TOKEN") or "").strip()


def get_github_username() -> str:
    return (os.environ.get("GITHUB_USERNAME") or "").strip()


def get_default_github_repo() -> str:
    return (os.environ.get("DOOZ_DEFAULT_GITHUB_REPO") or "").strip()


def get_google_drive_config() -> dict[str, str]:
    """Read optional Google Drive backup credentials from env without exposing values to clients."""
    return {
        "access_token": (os.environ.get("GOOGLE_DRIVE_ACCESS_TOKEN") or "").strip(),
        "client_id": (os.environ.get("GOOGLE_DRIVE_CLIENT_ID") or "").strip(),
        "client_secret": (os.environ.get("GOOGLE_DRIVE_CLIENT_SECRET") or "").strip(),
        "refresh_token": (os.environ.get("GOOGLE_DRIVE_REFRESH_TOKEN") or "").strip(),
        "folder_id": (os.environ.get("GOOGLE_DRIVE_FOLDER_ID") or "").strip(),
    }


def get_backups_dir(base_data_dir: Path | None = None) -> Path:
    root = Path(base_data_dir).resolve() if base_data_dir is not None else DATA_DIR
    return root / "backups"


_ALLOWED_ENV_KEYS = {"GITHUB_TOKEN", "GITHUB_USERNAME"}


def save_env_key(key: str, value: str, env_path: Path | None = None) -> None:
    """Safely update an allowlisted key inside local .env without echoing secrets."""
    k = (key or "").strip()
    if k not in _ALLOWED_ENV_KEYS:
        raise ValueError("المتغير غير مسموح بتعديله من الواجهة.")
    v = (value or "").strip().replace("\r", "").replace("\n", "")
    target = env_path or ENV_FILE
    lines: list[str] = []
    if target.exists():
        lines = target.read_text(encoding="utf-8", errors="replace").splitlines()

    updated = False
    out: list[str] = []
    for line in lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            lhs = stripped.split("=", 1)[0].strip()
            if lhs == k:
                if v:
                    out.append(f"{k}={v}")
                updated = True
                continue
        out.append(line)
    if not updated and v:
        out.append(f"{k}={v}")

    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".env.tmp")
    tmp.write_text("\n".join(out).rstrip() + "\n", encoding="utf-8")
    os.chmod(tmp, 0o600)
    os.replace(tmp, target)
    if v:
        os.environ[k] = v
    else:
        os.environ.pop(k, None)


def load_system_directive() -> str:
    """Read system_directive.txt as the single source of truth."""
    if DIRECTIVE_PATH.exists():
        try:
            text = DIRECTIVE_PATH.read_text(encoding="utf-8").strip()
            if text:
                return text
        except OSError:
            pass
    return (
        "أنت Dooz Mind Smart، مساعد تقني دقيق. اكتب بلغة عربية أو إنجليزية سليمة "
        "بلا أخطاء، ولا تخترع معلومات غير مؤكدة، وافصل كل كود في كتلة مستقلة بعنوان واضح."
    )


def save_system_directive(text: str) -> None:
    """Persist updated system directive atomically."""
    import tempfile

    cleaned = text.strip()
    if not cleaned:
        raise ValueError("نص التوجيه الأساسي لا يمكن أن يكون فارغاً.")
    if len(cleaned) > 12000:
        raise ValueError("نص التوجيه الأساسي أطول من الحد المسموح (12000 حرف).")
    fd, tmp_name = tempfile.mkstemp(dir=str(BASE_DIR), prefix=".directive_")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(cleaned + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, DIRECTIVE_PATH)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


def detect_configured_providers() -> dict[str, dict[str, Any]]:
    """Return provider readiness without exposing secret values."""
    gemini_key = bool((os.environ.get("GEMINI_API_KEY") or "").strip())
    openai_key = bool((os.environ.get("OPENAI_API_KEY") or "").strip())
    groq_key = bool((os.environ.get("GROQ_API_KEY") or "").strip())
    openrouter_key = bool((os.environ.get("OPENROUTER_API_KEY") or "").strip())
    anthropic_key = bool((os.environ.get("ANTHROPIC_API_KEY") or "").strip())
    ollama_url = (os.environ.get("OLLAMA_BASE_URL") or "").strip()

    return {
        "gemini": {
            "configured": gemini_key,
            "label": "Google Gemini",
            "env_var": "GEMINI_API_KEY",
        },
        "openai": {
            "configured": openai_key,
            "label": "OpenAI / Compatible",
            "env_var": "OPENAI_API_KEY",
            "base_url": (os.environ.get("OPENAI_BASE_URL") or "https://api.openai.com/v1").strip(),
        },
        "groq": {
            "configured": groq_key,
            "label": "Groq",
            "env_var": "GROQ_API_KEY",
            "base_url": (os.environ.get("GROQ_BASE_URL") or "https://api.groq.com/openai/v1").strip(),
        },
        "openrouter": {
            "configured": openrouter_key,
            "label": "OpenRouter",
            "env_var": "OPENROUTER_API_KEY",
            "base_url": (os.environ.get("OPENROUTER_BASE_URL") or "https://openrouter.ai/api/v1").strip(),
        },
        "anthropic": {
            "configured": anthropic_key,
            "label": "Anthropic Claude",
            "env_var": "ANTHROPIC_API_KEY",
        },
        "ollama": {
            "configured": bool(ollama_url),
            "label": "Ollama (Local)",
            "env_var": "OLLAMA_BASE_URL",
            "base_url": ollama_url,
        },
        "demo": {
            "configured": True,
            "label": "وضع المعاينة المحلي",
            "env_var": "",
        },
    }


def has_live_provider() -> bool:
    providers = detect_configured_providers()
    return any(info["configured"] for name, info in providers.items() if name != "demo")


def build_available_models(custom_models: list[dict[str, str]] | None = None) -> list[dict[str, str]]:
    """Build catalog of known + env-configured + user-added models."""
    models: list[dict[str, str]] = [dict(item) for item in DEFAULT_MODEL_CATALOG]
    seen = {item["id"] for item in models}

    def _add(mid: str, provider: str, label: str, tier: str, desc: str) -> None:
        mid = mid.strip()
        if not mid or mid in seen:
            return
        seen.add(mid)
        models.append(
            {"id": mid, "provider": provider, "label": label, "tier": tier, "description": desc}
        )

    env_openai = (os.environ.get("OPENAI_MODEL") or "").strip()
    if env_openai:
        _add(env_openai, "openai", env_openai, "custom", "نموذج OpenAI مخصص من ملف البيئة")

    env_anthropic = (os.environ.get("ANTHROPIC_MODEL") or "").strip()
    if env_anthropic:
        _add(env_anthropic, "anthropic", env_anthropic, "deep", "نموذج Anthropic مخصص من ملف البيئة")

    if custom_models:
        for entry in custom_models:
            if isinstance(entry, dict) and entry.get("id"):
                _add(
                    str(entry["id"]),
                    str(entry.get("provider") or infer_provider(str(entry["id"]))),
                    str(entry.get("label") or entry["id"]),
                    str(entry.get("tier") or "custom"),
                    str(entry.get("description") or "نموذج مضاف من المستخدم"),
                )
    return models


def infer_provider(model_id: str) -> str:
    """Infer provider identifier from a model name."""
    low = (model_id or "").strip().lower()
    if low == "auto":
        return "auto"
    if low == "demo-local" or low.startswith("demo"):
        return "demo"
    if low.startswith("gemini"):
        return "gemini"
    if low.startswith("claude") or low.startswith("anthropic/"):
        return "anthropic"
    if low.startswith("groq/"):
        return "groq"
    if low.startswith("ollama/"):
        return "ollama"
    if "/" in low:
        return "openrouter"
    return "openai"
