"""Central configuration and environment loader for ZiMiL (زميل)."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parents[2]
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

APP_NAME = "ZiMiL"
APP_NAME_AR = "زميل دوز"
APP_VERSION = "2.8.4"
# Record 44 (owner strict rule): the owner's name is «دووز / DooZ» —
# ZiMiL knows him by this name everywhere (greetings, wake flow, reports).
OWNER_NAME = "DooZ"
OWNER_NAME_AR = "دووز"

# Official ZiMiL Brand Theme (Balanced Medium Sky-Blue + Subtle Egyptian Tricolor Whisper)
BRAND_THEME = {
    "name": "sky-egypt-subtle",
    "sky_primary": "#339ec9",   # balanced cerulean sky-blue (neither washed-out nor dark)
    "sky_soft": "#4db6de",      # highlight / active hover
    "sky_deep": "#247fa5",      # chrome / theme-color / focus ring
    "bg_deep": "#08131d",       # calm slate-cerulean night background
    "panel": "#0d1d2b",
    "eg_red": "#ce1126",        # Egyptian flag subtle whisper accent
    "eg_white": "#f1f5f9",
    "eg_black": "#0b0e14",
}

SKILLS_DIR = DATA_DIR / "skills"
MAX_FALLBACK_MODELS = 20
GEMINI_36_RETIRE_DATE = "2027-01-28"

# Verified Dec 2026 open-source SKILL.md packs (Markdown instructions only — never auto-executed!).
CURATED_GITHUB_SKILLS: list[dict[str, str]] = [
    {
        "id": "addyosmani-agent-skills",
        "repo": "addyosmani/agent-skills",
        "label": "مهارات الهندسة والتخطيط (Addy Osmani)",
        "category": "engineering",
        "summary": "خطوات /spec و/plan و/build و/test و/review و/ship لرفع جودة الكود والمراجعة الذاتية.",
    },
    {
        "id": "ever-just-agentskills",
        "repo": "ever-just/agentskills",
        "label": "مكتبة البحث العميق والتدقيق (130+ Skill)",
        "category": "research",
        "summary": "إجراءات Markdown جاهزة للبحث العميق وتدقيق الوكلاء وتحليل المخاطر والتصميم.",
    },
    {
        "id": "anthropics-skills",
        "repo": "anthropics/skills",
        "label": "مهارات المستندات والعمل المنظّم (Anthropic)",
        "category": "workflow",
        "summary": "مواصفة SKILL.md الرسمية وأنماط جاهزة للتقارير والأدوات وتنظيم المهام.",
    },
]

DEFAULT_STALE_DAYS = 60
UNDO_WINDOW_SECONDS = 300         # 5-minute undo window after approve/reject/vote
DECISION_LOG_TTL_SECONDS = 86400  # 24-hour display retention (approved lessons stay permanently!)
LEARNING_TURN_INTERVAL = 3        # ذكرياتو checks every 3 user turns
LEARNING_DIGEST_SECONDS = 43200   # 12-hour optional review window
RADAR_SCAN_INTERVAL_SECONDS = 86400  # Daily free model radar

# Verified Dec 2026 Standard-tier pricing (USD per 1M tokens).
# Models without verified official pricing return None ("غير متاح") — never fabricated.
MODEL_PRICING_PER_1M_USD: dict[str, dict[str, float]] = {
    "gemini-4-hydrogen": {"input": 1.50, "output": 7.50, "cached": 0.15},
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

# Verified Dec 2026 free-tier friendly model catalog.
# Sources: aistudio.google.com/docs/models, startupcredits.fyi, klymentiev.com (Dec 2026).
DEFAULT_MODEL_CATALOG: list[dict[str, str]] = [
    {
        "id": "auto",
        "provider": "auto",
        "label": "ذكي تلقائي (Auto)",
        "tier": "auto",
        "description": "باشمدير يختار أسرع وأدق نموذج متاح ومجاني تلقائياً حسب المهمة",
    },
    # Google Gemini free tier (AI Studio)
    {
        "id": "gemini-3.1-flash-lite",
        "provider": "gemini",
        "label": "Gemini 3.1 Flash-Lite",
        "tier": "fast",
        "description": "أحدث نموذج فائق السرعة والخفة (باقة AI Studio المجانية)",
    },
    {
        "id": "gemini-3.5-flash-lite",
        "provider": "gemini",
        "label": "Gemini 3.5 Flash-Lite",
        "tier": "fast",
        "description": "سريع وخفيف ومثالي للشات اليومي والتصنيف",
    },
    {
        "id": "gemini-4-hydrogen",
        "provider": "gemini",
        "label": "Gemini 4 Hydrogen",
        "tier": "balanced",
        "description": "الترقية الرسمية لـ 3.6/3.7 Flash — ذكاء وسرعة وتوازن ممتاز (باقة مجانية)",
    },
    {
        "id": "gemini-3.6-flash",
        "provider": "gemini",
        "label": "Gemini 3.6 Flash",
        "tier": "balanced",
        "description": "احتياطي متوازن (مجدول للتقاعد 28 يناير 2027 — البديل: Gemini 4 Hydrogen)",
    },
    {
        "id": "gemini-3.8-flash",
        "provider": "gemini",
        "label": "Gemini 3.8 Flash",
        "tier": "deep",
        "description": "استدلال عميق ومراجعة الكود المعقد والتخطيط المعماري",
    },
    # Groq free tier (no card: 30 RPM, 1,000 RPD, 200K TPD)
    {
        "id": "groq/openai/gpt-oss-120b",
        "provider": "groq",
        "label": "Groq GPT-OSS 120B",
        "tier": "deep",
        "description": "مجاني وسريع جداً عبر Groq (1,000 طلب/يوم بدون بطاقة)",
    },
    {
        "id": "groq/qwen/qwen3.8-27b",
        "provider": "groq",
        "label": "Groq Qwen 3.8 27B",
        "tier": "balanced",
        "description": "مجاني وسريع وممتاز للعربي والكود عبر Groq",
    },
    # OpenRouter :free tier (no card: 20 RPM, 50 RPD free)
    {
        "id": "google/gemma-4-31b-it:free",
        "provider": "openrouter",
        "label": "Gemma 4 31B (:free)",
        "tier": "balanced",
        "description": "مجاني عبر OpenRouter (:free)",
    },
    {
        "id": "nvidia/nemotron-3-ultra-550b-a55b:free",
        "provider": "openrouter",
        "label": "Nemotron 3 Ultra (:free)",
        "tier": "deep",
        "description": "نموذج عميق مجاني عبر OpenRouter (:free)",
    },
    # Record 53 (owner): Nvidia NIM direct — his own NVIDIA_API_KEY pool
    # (base + _2 + _3…). OpenAI-compatible at integrate.api.nvidia.com.
    {
        "id": "nvidia/nemotron-3-ultra-550b-a55b",
        "provider": "nvidia",
        "label": "Nemotron 3 Ultra (Nvidia NIM)",
        "tier": "deep",
        "description": "عقل Nvidia الأقوى مباشرة بمفاتيحك (NIM) — استدلال عميق ومراجعة",
    },
    {
        "id": "meta/llama-3.3-70b-instruct",
        "provider": "nvidia",
        "label": "Llama 3.3 70B (Nvidia NIM)",
        "tier": "balanced",
        "description": "متزن وسريع عبر Nvidia NIM بمفاتيحك",
    },
    {
        "id": "qwen/qwen2.5-coder-32b-instruct",
        "provider": "nvidia",
        "label": "Qwen2.5 Coder 32B (Nvidia NIM)",
        "tier": "balanced",
        "description": "متخصص كود عبر Nvidia NIM بمفاتيحك",
    },
    {
        "id": "deepseek-ai/deepseek-v3.1",
        "provider": "nvidia",
        "label": "DeepSeek V3.1 (Nvidia NIM)",
        "tier": "deep",
        "description": "DeepSeek القوي عبر Nvidia NIM بمفاتيحك — كود واستدلال",
    },
    # Record 38 (owner asked for the newest free coding minds): the strongest
    # legitimate free coding models reachable with the existing OpenRouter
    # key — Qwen3-Coder free + DeepSeek Reasoner free. (Claude models have no
    # legitimate unlimited free tier; these are the free ceiling.)
    {
        "id": "qwen/qwen3-coder:free",
        "provider": "openrouter",
        "label": "Qwen3 Coder (:free)",
        "tier": "deep",
        "description": "أقوى موديل كود مجاني عبر OpenRouter (:free) — بديل قوي لأي نموذج كود مدفوع",
    },
    # Record 50 (owner): Alibaba Qwen running LOCALLY via Ollama — free
    # forever on your own machine, no key, no internet once downloaded.
    # Needs Ollama running and reachable (OLLAMA_BASE_URL); on a phone
    # Termux it is typically too heavy — on a computer it shines.
    {
        "id": "ollama/qwen2.5:3b",
        "provider": "ollama",
        "label": "Qwen 2.5 3B محلي (Ollama)",
        "tier": "balanced",
        "description": "Qwen علي بابا المحلي الخفيف عبر Ollama — مجاني للأبد على جهازك ومن غير نت (لو Ollama شغال محليًا)",
    },
    {
        "id": "ollama/qwen2.5:7b",
        "provider": "ollama",
        "label": "Qwen 2.5 7B محلي (Ollama)",
        "tier": "deep",
        "description": "Qwen علي بابا المحلي الأقوى عبر Ollama — خصوصية كاملة وعمل أوفلاين على كمبيوترك",
    },
    {
        "id": "deepseek/deepseek-reasoner:free",
        "provider": "openrouter",
        "label": "DeepSeek Reasoner (:free)",
        "tier": "deep",
        "description": "استدلال عميق مجاني عبر OpenRouter (:free)",
    },
    # Record 36: direct DeepSeek + Mistral/Cohere strongholds + OpenRouter flagships
    {
        "id": "deepseek-chat",
        "provider": "deepseek",
        "label": "DeepSeek Chat (مباشر)",
        "tier": "balanced",
        "description": "أقوى كود ورخيص بمفتاح DeepSeek المباشر — المفضل لوكيل المهندس والمختبر والبنّاء",
    },
    {
        "id": "deepseek-reasoner",
        "provider": "deepseek",
        "label": "DeepSeek Reasoner (مباشر)",
        "tier": "deep",
        "description": "استدلال عميق ومراجعة وتحقق دقيق — المفضل للقاضي والمدقق والحارس",
    },
    {
        "id": "mistral/mistral-large-latest",
        "provider": "mistral",
        "label": "Mistral Large",
        "tier": "deep",
        "description": "قوي ومتوازن وسريع — المفضل للحارس والضابط",
    },
    {
        "id": "mistral/codestral-latest",
        "provider": "mistral",
        "label": "Codestral",
        "tier": "balanced",
        "description": "متخصص كود من Mistral — احتياطي قوي لوكيل المهندس",
    },
    {
        "id": "cohere/command-a-03-2025",
        "provider": "cohere",
        "label": "Cohere Command A",
        "tier": "balanced",
        "description": "سياق طويل واسترجاع وثائقي — المفضل للباحث والأرشيفنجي",
    },
    {
        "id": "deepseek/deepseek-chat",
        "provider": "openrouter",
        "label": "DeepSeek Chat عبر OpenRouter",
        "tier": "balanced",
        "description": "نفس قوة DeepSeek من مفتاح OpenRouter الواحد",
    },
    {
        "id": "google/gemini-2.5-pro",
        "provider": "openrouter",
        "label": "Gemini Pro عبر OpenRouter",
        "tier": "deep",
        "description": "متعدد الوسائط وسياق ضخم وتفكير عميق عبر OpenRouter",
    },
    {
        "id": "openai/gpt-5",
        "provider": "openrouter",
        "label": "GPT-5 عبر OpenRouter",
        "tier": "deep",
        "description": "أقوى نموذج عام متاح عبر OpenRouter للمهام المعقدة",
    },
    # Cloudflare Workers AI free tier (10,000 Neurons/day shared with FLUX.1 images)
    {
        "id": "cf/@cf/meta/llama-3.3-70b-instruct-fp8-fast",
        "provider": "cloudflare",
        "label": "Cloudflare Llama 3.3 70B",
        "tier": "balanced",
        "description": "مجاني ضمن 10,000 Neurons/يوم في Cloudflare Workers AI",
    },
    # Mistral / Cohere free/trial APIs
    {
        "id": "mistral/mistral-small-latest",
        "provider": "mistral",
        "label": "Mistral Small",
        "tier": "balanced",
        "description": "احتياطي عبر Mistral API المجاني/المحدود",
    },
    {
        "id": "cohere/command-a-03-2025",
        "provider": "cohere",
        "label": "Cohere Command A",
        "tier": "balanced",
        "description": "احتياطي عبر Cohere Trial (1,000 طلب/شهر)",
    },
    {
        "id": "demo-local",
        "provider": "demo",
        "label": "وضع المعاينة المحلي",
        "tier": "local",
        "description": "يعمل بدون مفتاح API لاختبار الواجهة والأدوات المحلية والذاكرة",
    },
]

# Active free image generation model (Cloudflare Workers AI, 10,000 Neurons/day free without card)
CLOUDFLARE_IMAGE_MODEL = "@cf/black-forest-labs/flux-1-schnell"

# Active Gemini TTS models verified for Dec 2026:
DEFAULT_TTS_MODELS: list[dict[str, str]] = [
    {"id": "gemini-3.8-flash-tts", "label": "Gemini 3.8 Flash TTS (جودة استوديو)"},
    {"id": "gemini-3.8-flash-lite-tts", "label": "Gemini 3.8 Flash-Lite TTS (سريع)"},
]
DEFAULT_TTS_VOICES: list[dict[str, str]] = [
    # Record 48 (owner): the MAIN voice is male (ZiMiL) + a palette of
    # freshly labeled tones — masculine and feminine — he can pick from.
    # محرك الأصوات السحابي يقدّم أصوات جاهزة؛ الإنشاء الجديد الحقيقي
    # (نموذج صوت مخصص) مرحلة لاحقة بموافقة المالك — دي نبرات مختارة ومسماة.
    {"id": "Charon", "label": "Charon — صوت الرجل الأساسي: عميق ورصين وثابت (صوت زميل الرئيسي)"},
    {"id": "Puck", "label": "Puck — رجل حيوي وسريع النبرة"},
    {"id": "Fenrir", "label": "Fenrir — رجل قوي وحماسي"},
    {"id": "Orus", "label": "Orus — رجل هادئ وواثق"},
    {"id": "Kore", "label": "Kore — صوت متوازن وواضح"},
    {"id": "Aoede", "label": "Aoede — صوت هادئ ومريح"},
    {"id": "Zephyr", "label": "Zephyr — صوت حديث ومشرق"},
    {"id": "Leda", "label": "Leda — صوت أنثوي دافئ"},
    {"id": "Autonoe", "label": "Autonoe — صوت أنثوي واضح"},
]
DEFAULT_TTS_STYLES: dict[str, str] = {
    "msa_modern": "Speak in clear, natural, modern Modern Standard Arabic like a polished helpful AI assistant. Steady pace, crisp pronunciation, warm tone.",
    "msa_calm": "Speak in calm, professional, articulate Modern Standard Arabic with clear pauses between sentences.",
    "egyptian_soft": "Speak in natural, clear, gentle Egyptian Arabic with crisp pronunciation and friendly modern assistant tone.",
    # Record 37 (Egyptian voice program, phase 1): authentic Cairo Egyptian
    # dialect — native vocabulary and intonation like Egyptian film dialogue,
    # words such as ازيك / كده / أوي / دلوقتي / عشان / برضه, the Egyptian ج
    # (as in جمال) and ء for ق where natives soften it, natural rhythm.
    "egyptian_authentic": "Speak in authentic Egyptian Arabic dialect (مصري أصيل) exactly like a native Cairene: use everyday Egyptian words (ازيك، كده، أوي، دلوقتي، عشان، برضه، يلا، معلش), pronounce the letter ج the Egyptian way and soften ق to ء naturally, warm film-dialogue intonation and rhythm, never bookish Fusha.",
    # Record 37: ZiMiL's own signature voice identity — warm Egyptian
    # assistant persona voice (engine stays cloud TTS until the dedicated
    # own-voice model of phase 2; identity, style and lexicon are ZiMiL's).
    "zimil_voice": "You are ZiMiL, a warm Egyptian AI assistant with his OWN signature MASCULINE voice (the main voice): speak Egyptian dialect (مصري) naturally and confidently like a smart Cairene man, friendly and calm, clear crisp pronunciation, gentle humane tone, Egyptian intonation throughout — never imitate any real person, this is your own original voice.",
    # Record 48 (owner): a feminine ZiMiL-team tone — also an original
    # persona voice, never an imitation of any real woman/person.
    "zimil_voice_f": "You are a feminine member of the ZiMiL assistant team with her OWN original voice: speak Egyptian dialect (مصري) warmly and clearly like a smart Cairene woman, friendly and confident, crisp pronunciation, gentle humane tone, Egyptian intonation throughout — never imitate any real person.",
    "zimil_voice_youth": "You are ZiMiL with a younger, livelier masculine tone: Egyptian dialect (مصري), quick friendly Cairene energy, clear crisp pronunciation, warm and smiling — an original voice, never imitating any real person.",
}

VALID_THINKING_LEVELS = ("minimal", "low", "medium", "high")
MAX_REQUEST_BYTES = 1 * 1024 * 1024   # 1 MB JSON request body limit
MAX_MEDIA_BYTES = 20 * 1024 * 1024    # 20 MB image/short video upload limit (for Termux safety)
DEFAULT_CACHE_TTL_SECONDS = 3600
MAX_LESSONS_LIMIT = 500
MAX_TOOL_STEPS = 4


def load_env(env_path: Path | None = None) -> None:
    """Load key=value pairs from .env without overriding already-exported vars."""
    target = env_path or ENV_FILE
    lines: list[str] = []
    if target.exists():
        try:
            lines = target.read_text(encoding="utf-8").splitlines()
        except OSError:
            lines = []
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
        if key and not os.environ.get(key):
            # Fill unset/EMPTY vars from .env (an old empty export must not block
            # a freshly saved GROQ_API_KEY/GEMINI_API_KEY). Real env values win.
            os.environ[key] = value
    if env_path is None:
        # Record 18 (the owner): external secrets vault — extra .env-style secret
        # files under allowed_external/ (gitignored, never committed) load
        # AFTER the repo .env. Priority stays: real environment > repo .env
        # > vault, and nothing already set is ever overridden.
        _vault = Path(os.environ.get("DOOZ_SECRETS_DIR") or (BASE_DIR / "allowed_external")).resolve()
        if _vault.is_dir():
            for _extra in sorted(_vault.glob("*.env")):
                load_env(_extra)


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


def get_public_base_url() -> str:
    """Public ZiMiL URL (e.g. https://…trycloudflare.com) for Telegram WebApp buttons.

    Empty when unset — callers must degrade gracefully (no button)."""
    return (os.environ.get("PUBLIC_BASE_URL") or "").strip().rstrip("/")


def get_allowed_origins() -> list[str]:
    raw = (os.environ.get("DOOZ_ALLOWED_ORIGINS") or "").strip()
    if not raw:
        return []
    return [item.strip() for item in raw.split(",") if item.strip()]


def get_request_timeout() -> int:
    raw = (os.environ.get("DOOZ_REQUEST_TIMEOUT") or "30").strip()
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


def _first_env_key(base: str) -> str:
    """Record 38: first live key from a provider pool (base, _2, _3…)."""
    for suffix in ("", "_2", "_3", "_4", "_5"):
        raw = (os.environ.get(base + suffix) or "").strip()
        for part in raw.split(","):
            k = part.strip()
            if k:
                return k
    return ""


def get_cloudflare_config() -> dict[str, str]:
    return {
        "account_id": _first_env_key("CLOUDFLARE_ACCOUNT_ID") or (os.environ.get("CLOUDFLARE_ACCOUNT_ID") or "").strip(),
        # Record 38: Cloudflare token pool (CLOUDFLARE_API_TOKEN + _2…).
        "api_token": _first_env_key("CLOUDFLARE_API_TOKEN"),
    }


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


def get_generated_dir(base_data_dir: Path | None = None) -> Path:
    root = Path(base_data_dir).resolve() if base_data_dir is not None else DATA_DIR
    return root / "generated"


def get_generated_videos_dir(base_data_dir: Path | None = None) -> Path:
    root = Path(base_data_dir).resolve() if base_data_dir is not None else DATA_DIR
    return root / "generated_videos"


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
        "أنت ZiMiL (زميل)، مساعد تقني ذكي ودقيق. اكتب بلغة عربية أو إنجليزية سليمة "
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
    deepseek_key = bool((os.environ.get("DEEPSEEK_API_KEY") or "").strip())
    cf_cfg = get_cloudflare_config()
    cf_ok = bool(cf_cfg["account_id"] and cf_cfg["api_token"])
    mistral_key = bool((os.environ.get("MISTRAL_API_KEY") or "").strip())
    cohere_key = bool((os.environ.get("COHERE_API_KEY") or "").strip())
    ollama_url = (os.environ.get("OLLAMA_BASE_URL") or "").strip()

    return {
        "gemini": {
            "configured": gemini_key,
            "label": "Google Gemini (مجاني + صور/فيديو/صوت)",
            "env_var": "GEMINI_API_KEY",
        },
        "groq": {
            "configured": groq_key,
            "label": "Groq (مجاني فائق السرعة)",
            "env_var": "GROQ_API_KEY",
            "base_url": (os.environ.get("GROQ_BASE_URL") or "https://api.groq.com/openai/v1").strip(),
        },
        "openrouter": {
            "configured": openrouter_key,
            "label": "OpenRouter (:free)",
            "env_var": "OPENROUTER_API_KEY",
            "base_url": (os.environ.get("OPENROUTER_BASE_URL") or "https://openrouter.ai/api/v1").strip(),
        },
        "cloudflare": {
            "configured": cf_ok,
            "label": "Cloudflare Workers AI (نص + صور FLUX)",
            "env_var": "CLOUDFLARE_ACCOUNT_ID + CLOUDFLARE_API_TOKEN",
            "image_gen": cf_ok,
        },
        "mistral": {
            "configured": mistral_key,
            "label": "Mistral AI",
            "env_var": "MISTRAL_API_KEY",
        },
        "cohere": {
            "configured": cohere_key,
            "label": "Cohere (تجربة 1,000/شهر)",
            "env_var": "COHERE_API_KEY",
        },
        "openai": {
            "configured": openai_key,
            "label": "OpenAI / Compatible",
            "env_var": "OPENAI_API_KEY",
            "base_url": (os.environ.get("OPENAI_BASE_URL") or "https://api.openai.com/v1").strip(),
        },
        "anthropic": {
            "configured": anthropic_key,
            "label": "Anthropic Claude (مدفوع)",
            "env_var": "ANTHROPIC_API_KEY",
        },
        "ollama": {
            "configured": bool(ollama_url),
            "label": "Ollama (محلي بدون نت)",
            "env_var": "OLLAMA_BASE_URL",
            "base_url": ollama_url,
        },
        "deepseek": {
            "configured": deepseek_key,
            "label": "DeepSeek (مباشر — أقوى كود رخيص)",
            "env_var": "DEEPSEEK_API_KEY",
            "base_url": (os.environ.get("DEEPSEEK_BASE_URL") or "https://api.deepseek.com/v1").strip(),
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


# Record 36: each office (agent) prefers the strong model for ITS specialty
# when that provider is configured; the tier chain in the router stays as
# the safety net. Distinct agents on distinct models/keys can run in
# parallel, spreading load instead of piling onto one model. Override any
# agent at runtime with ZIMIL_AGENT_MODELS='{"engineer":"deepseek-chat"}'.
AGENT_MODEL_PREFERENCES: dict[str, str] = {
    "captain": "gemini-4-hydrogen",
    "officer": "mistral/mistral-large-latest",
    "watcher": "gemini-3.1-flash-lite",
    "engineer": "deepseek-chat",
    "seeker": "cohere/command-a-03-2025",
    "selfmind": "groq/qwen/qwen3.8-27b",
    "painter": "gemini-3.8-flash",
    "guardian": "deepseek-reasoner",
    "bridge": "groq/openai/gpt-oss-120b",
    "verifier": "deepseek-reasoner",
    "mirror": "gemini-3.5-flash-lite",
    "trainer": "groq/qwen/qwen3.8-27b",
    "maintainer": "gemini-3.1-flash-lite",
    "tester": "deepseek-chat",
    "judge": "deepseek-reasoner",
    "builder": "mistral/codestral-latest",
    "arranger": "gemini-3.5-flash-lite",
    "archivist": "cohere/command-a-03-2025",
    "gamedesigner": "mistral/codestral-latest",
    "hrevaluator": "deepseek-reasoner",
    "maestro": "gemini-4-hydrogen",  # Record 48: second captain — same tier as captain
    "krombo": "deepseek-reasoner",  # Record 49: weekly inspector — deep verification
    "designauditor": "gemini-3.8-flash",  # Record 49: design reviewer — same eye as painter
    "humaneditor": "gemini-3.8-flash",  # Record 53: human editor — same text eye as painter
    "animalinguist": "groq/qwen/qwen3.8-27b",  # Record 53: creature linguist — fast pattern ear like seeker
}


def agent_model_preference(agent_id: str) -> str:
    """Record 36/40: the preferred model for one agent office.

    Plain meaning for the owner: each office (agent) has a favorite AI
    model. The environment variable ZIMIL_AGENT_MODELS is a JSON override,
    e.g. ZIMIL_AGENT_MODELS='{"engineer":"deepseek-chat"}' means "let the
    Engineer office always use deepseek-chat instead of its default".
    Record 40: partner offices («...2» / «X المساعد») inherit their base
    office's model when they have no entry of their own, so a partner
    always works with a sensible model too."""
    aid = str(agent_id or "").strip().lower()
    if not aid:
        return ""
    raw = (os.environ.get("ZIMIL_AGENT_MODELS") or "").strip()
    if raw:
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                hit = str(parsed.get(aid) or "").strip()
                if hit:
                    return hit
        except Exception:
            pass
    hit = str(AGENT_MODEL_PREFERENCES.get(aid) or "").strip()
    if hit:
        return hit
    # Record 40: partner offices inherit the base office's model.
    if aid.endswith("2"):
        base_hit = str(AGENT_MODEL_PREFERENCES.get(aid[:-1]) or "").strip()
        if base_hit:
            return base_hit
    return ""


def build_available_models(custom_models: list[dict[str, str]] | None = None) -> list[dict[str, str]]:
    """Build catalog of known + env-configured + radar-approved/user-added models."""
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
                    str(entry.get("description") or "نموذج مضاف من المستخدم أو الرادار"),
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
    if low.startswith("cf/"):
        return "cloudflare"
    if low.startswith("mistral/"):
        return "mistral"
    if low.startswith("cohere/"):
        return "cohere"
    if low.startswith("deepseek-direct/") or low in ("deepseek-chat", "deepseek-reasoner"):
        return "deepseek"
    if low.startswith("ollama/"):
        return "ollama"
    if "/" in low:
        return "openrouter"
    return "openai"
