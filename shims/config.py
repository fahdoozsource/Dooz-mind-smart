"""Compat shim — canonical location: zimil.core.config (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import config` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.core.config`.
"""
import sys as _sys

from zimil.core.config import *  # noqa: F401,F403
from zimil.core.config import annotations, os, Path, Any, BASE_DIR, DATA_DIR, UI_DIR, PLUGINS_DIR, DIRECTIVE_PATH, ENV_FILE, DB_PATH, MD_LOG_PATH, CHATS_PATH, RUNTIME_CONFIG_PATH, SERVER_LOG_PATH, APP_NAME, APP_NAME_AR, APP_VERSION, BRAND_THEME, SKILLS_DIR, MAX_FALLBACK_MODELS, GEMINI_36_RETIRE_DATE, CURATED_GITHUB_SKILLS, DEFAULT_STALE_DAYS, UNDO_WINDOW_SECONDS, DECISION_LOG_TTL_SECONDS, LEARNING_TURN_INTERVAL, LEARNING_DIGEST_SECONDS, RADAR_SCAN_INTERVAL_SECONDS, MODEL_PRICING_PER_1M_USD, estimate_model_cost, MEMORY_CATEGORIES, DEFAULT_MODEL_CATALOG, CLOUDFLARE_IMAGE_MODEL, DEFAULT_TTS_MODELS, DEFAULT_TTS_VOICES, DEFAULT_TTS_STYLES, VALID_THINKING_LEVELS, MAX_REQUEST_BYTES, MAX_MEDIA_BYTES, DEFAULT_CACHE_TTL_SECONDS, MAX_LESSONS_LIMIT, MAX_TOOL_STEPS, load_env, ensure_data_dir, get_host, get_port, get_access_token, get_public_base_url, get_allowed_origins, get_request_timeout, get_default_max_history, get_default_thinking_level, get_github_token, get_github_username, get_default_github_repo, get_cloudflare_config, get_google_drive_config, get_backups_dir, get_generated_dir, get_generated_videos_dir, _ALLOWED_ENV_KEYS, save_env_key, load_system_directive, save_system_directive, detect_configured_providers, has_live_provider, build_available_models, infer_provider  # noqa: F401
from zimil.core import config as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
