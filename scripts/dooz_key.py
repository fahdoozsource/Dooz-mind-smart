#!/usr/bin/env python3
"""dooz key — Fast, safe .env secret manager for ZiMiL (Termux & Ubuntu).

Never echoes raw secrets to stdout and uses hidden input (`getpass`) so keys
never enter shell history or terminal screenshots.

Usage:
  dooz key                  Interactive quick menu
  dooz key set KEY_NAME     Add/update a key safely (hidden input)
  dooz key gen KEY_NAME     Generate a strong random secret and save it
  dooz key list             List saved key names (masked status only)
  dooz key check            Audit .env permissions (600) and .gitignore
  dooz key delete KEY_NAME  Remove a key after confirmation
"""

from __future__ import annotations

import getpass
import os
import re
import secrets
import stat
import sys
from pathlib import Path

COMMON_KEYS: list[tuple[str, str]] = [
    ("TELEGRAM_BOT_TOKEN", "Telegram Bot token from @BotFather"),
    ("TELEGRAM_WEBHOOK_SECRET", "Random secret header for Telegram webhook (use gen)"),
    ("TELEGRAM_OWNER_CHAT_ID", "Optional owner Telegram chat_id (enables /remind)"),
    ("PUBLIC_BASE_URL", "Optional fixed Named Tunnel URL (overrides free trycloudflare)"),
    ("GEMINI_API_KEY", "Google Gemini API key"),
    ("GROQ_API_KEY", "Groq API key"),
    ("OPENROUTER_API_KEY", "OpenRouter API key"),
    ("MISTRAL_API_KEY", "Mistral API key"),
    ("COHERE_API_KEY", "Cohere API key (Command free trial)"),
    ("CLOUDFLARE_API_TOKEN", "Cloudflare API token (Workers AI Read+Write)"),
    ("CLOUDFLARE_ACCOUNT_ID", "Cloudflare Account ID"),
    ("GITHUB_TOKEN", "GitHub personal token (optional, private repos/PRs)"),
    ("OPENAI_API_KEY", "OpenAI API key (optional)"),
    ("NVIDIA_API_KEY", "Nvidia NIM key 1 (Nemotron/Llama/Qwen/DeepSeek)"),
    ("NVIDIA_API_KEY_2", "Nvidia NIM key 2 — pool auto-rotates on quota"),
    ("NVIDIA_API_KEY_3", "Nvidia NIM key 3 — pool auto-rotates on quota"),
    ("ANTHROPIC_API_KEY", "Anthropic Claude API key (optional)"),
    ("DOOZ_ACCESS_TOKEN", "Optional extra API access token (use gen)"),
    ("DOOZ_SMTP_USER", "Gmail address ZiMiL SENDS codes from (usually your recovery Gmail itself — the same address you save in ZiMiL owner settings; it is NOT your owner username/password)"),
    ("DOOZ_SMTP_PASS", "Gmail App Password (16 chars from Google Account > Security > App passwords) for DOOZ_SMTP_USER — NOT your Gmail login password and NOT the owner-mode password"),
]

_KEY_RE = re.compile(r"^[A-Z][A-Z0-9_]{1,63}$")


def _repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


def _env_path() -> Path:
    custom = os.environ.get("DOOZ_ENV_FILE")
    return Path(custom).expanduser().resolve() if custom else (_repo_root() / ".env")


def _read_lines(env_file: Path) -> list[str]:
    if not env_file.exists():
        return []
    return env_file.read_text(encoding="utf-8", errors="ignore").splitlines()


def _lock_permissions(env_file: Path) -> None:
    try:
        os.chmod(env_file, stat.S_IRUSR | stat.S_IWUSR)
    except OSError:
        pass


def set_env_key(env_file: Path, key: str, value: str) -> None:
    name = key.strip().upper()
    if not _KEY_RE.match(name):
        raise ValueError(f"Invalid key name: {key!r} (use UPPER_SNAKE_CASE)")
    clean_val = value.strip().replace("\r", "").replace("\n", "")
    if not clean_val:
        raise ValueError("Empty value rejected.")
    lines = _read_lines(env_file)
    updated = False
    out: list[str] = []
    for ln in lines:
        stripped = ln.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            k = stripped.split("=", 1)[0].strip()
            if k == name:
                out.append(f"{name}={clean_val}")
                updated = True
                continue
        out.append(ln)
    if not updated:
        out.append(f"{name}={clean_val}")
    env_file.parent.mkdir(parents=True, exist_ok=True)
    env_file.write_text("\n".join(out) + "\n", encoding="utf-8")
    _lock_permissions(env_file)


def delete_env_key(env_file: Path, key: str) -> bool:
    name = key.strip().upper()
    lines = _read_lines(env_file)
    out: list[str] = []
    removed = False
    for ln in lines:
        stripped = ln.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped and stripped.split("=", 1)[0].strip() == name:
            removed = True
            continue
        out.append(ln)
    if removed:
        env_file.write_text(("\n".join(out) + "\n") if out else "", encoding="utf-8")
        _lock_permissions(env_file)
    return removed


def list_env_keys(env_file: Path) -> list[tuple[str, int]]:
    items: list[tuple[str, int]] = []
    for ln in _read_lines(env_file):
        stripped = ln.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        k, v = stripped.split("=", 1)
        items.append((k.strip(), len(v.strip().strip('"').strip("'"))))
    return items


def check_env_safety(env_file: Path) -> tuple[bool, list[str]]:
    notes: list[str] = []
    ok = True
    if not env_file.exists():
        return True, [f".env not created yet at {env_file} (will be created safely on first 'dooz key set')."]
    mode = stat.S_IMODE(env_file.stat().st_mode)
    if mode & 0o077:
        _lock_permissions(env_file)
        notes.append(f"Fixed .env permissions from {oct(mode)} to 0o600.")
    else:
        notes.append(".env permissions OK (0o600).")
    gi = env_file.parent / ".gitignore"
    if gi.exists() and ".env" in gi.read_text(encoding="utf-8", errors="ignore"):
        notes.append(".gitignore protects .env.")
    else:
        ok = False
        notes.append("WARNING: .env is not listed in .gitignore!")
    entries = list_env_keys(env_file)
    empties = [k for k, n in entries if n == 0]
    if empties:
        notes.append(f"Empty keys: {', '.join(empties)}")
    notes.append(f"Total keys tracked: {len(entries)} (values hidden).")
    return ok, notes


def _interactive_menu(env_file: Path) -> int:
    print("ZiMiL Quick Key Manager (.env - hidden input, never echoed)")
    print("-" * 58)
    for i, (name, desc) in enumerate(COMMON_KEYS, 1):
        print(f"  {i}) {name:<25} - {desc}")
    print(f"  {len(COMMON_KEYS) + 1}) Custom key name")
    print("  g) Generate random TELEGRAM_WEBHOOK_SECRET")
    print("  l) List saved keys (masked)")
    print("  c) Check .env security")
    print("  q) Quit")
    choice = input("\nSelect option: ").strip().lower()
    if choice in ("q", ""):
        return 0
    if choice == "l":
        for k, ln in list_env_keys(env_file):
            print(f"  {k:<26} {'SET (len=' + str(ln) + ')' if ln else 'EMPTY'}")
        return 0
    if choice == "c":
        _, notes = check_env_safety(env_file)
        for n in notes:
            print(f"  - {n}")
        return 0
    if choice == "g":
        set_env_key(env_file, "TELEGRAM_WEBHOOK_SECRET", secrets.token_urlsafe(32))
        print("[OK] Generated & saved strong TELEGRAM_WEBHOOK_SECRET in .env (chmod 600).")
        print("[NEXT] Restart Zimil with: dooz restart")
        return 0
    if choice.isdigit():
        idx = int(choice)
        if 1 <= idx <= len(COMMON_KEYS):
            key = COMMON_KEYS[idx - 1][0]
        elif idx == len(COMMON_KEYS) + 1:
            key = input("Enter key name (UPPER_SNAKE_CASE): ").strip().upper()
        else:
            print("[ERR] Invalid number.")
            return 1
    else:
        print("[ERR] Invalid selection.")
        return 1
    val = getpass.getpass(f"Paste value for {key} (input hidden): ")
    try:
        set_env_key(env_file, key, val)
    except ValueError as exc:
        print(f"[ERR] {exc}")
        return 1
    print(f"[OK] Saved {key} in .env (len={len(val.strip())}, chmod 600).")
    print("[NEXT] Restart Zimil with: dooz restart")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    env_file = _env_path()
    if not args:
        return _interactive_menu(env_file)
    cmd = args[0].lower()
    if cmd == "list":
        rows = list_env_keys(env_file)
        if not rows:
            print("(No keys stored in .env yet.)")
            return 0
        for k, ln in rows:
            print(f"{k:<26} {'SET (len=' + str(ln) + ')' if ln else 'EMPTY'}")
        return 0
    if cmd == "check":
        ok, notes = check_env_safety(env_file)
        for n in notes:
            print(f"- {n}")
        return 0 if ok else 1
    if cmd == "set":
        if len(args) < 2:
            print("Usage: dooz key set KEY_NAME")
            return 1
        key = args[1].strip().upper()
        val = getpass.getpass(f"Paste value for {key} (input hidden): ")
        try:
            set_env_key(env_file, key, val)
        except ValueError as exc:
            print(f"[ERR] {exc}")
            return 1
        print(f"[OK] Saved {key} in .env (len={len(val.strip())}, chmod 600).")
        print("[NEXT] Restart Zimil with: dooz restart")
        return 0
    if cmd == "gen":
        key = (args[1] if len(args) >= 2 else "TELEGRAM_WEBHOOK_SECRET").strip().upper()
        try:
            set_env_key(env_file, key, secrets.token_urlsafe(32))
        except ValueError as exc:
            print(f"[ERR] {exc}")
            return 1
        print(f"[OK] Generated strong secret for {key} in .env (chmod 600).")
        print("[NEXT] Restart Zimil with: dooz restart")
        return 0
    if cmd in ("del", "delete", "rm"):
        if len(args) < 2:
            print("Usage: dooz key delete KEY_NAME")
            return 1
        key = args[1].strip().upper()
        ans = input(f"Remove {key} from .env? [y/N]: ").strip().lower()
        if ans != "y":
            print("Cancelled.")
            return 0
        if delete_env_key(env_file, key):
            print(f"[OK] Removed {key} from .env.")
        else:
            print(f"[INFO] {key} not found.")
        return 0
    print(__doc__)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
