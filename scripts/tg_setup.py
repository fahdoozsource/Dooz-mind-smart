#!/usr/bin/env python3
"""dooz tg-hook — One-command Telegram Bot webhook linker & tester for Zimil Ai.

Reads TELEGRAM_BOT_TOKEN from .env (never prints raw token!), auto-generates
TELEGRAM_WEBHOOK_SECRET if missing, finds the latest live trycloudflare.com URL
from data/tunnel.log (or accepts an explicit HTTPS URL argument), registers the
Telegram webhook, and prints your clickable https://t.me/<bot_username> link.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))


def _load_env(env_path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    if not env_path.is_file():
        return out
    for line in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        s = line.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        k, v = s.split("=", 1)
        out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def _detect_tunnel_url(log_path: Path) -> str:
    if not log_path.is_file():
        return ""
    txt = log_path.read_text(encoding="utf-8", errors="ignore")
    hits = re.findall(r"https://[a-z0-9-]+\.trycloudflare\.com", txt)
    return hits[-1] if hits else ""


def _tg_call(token: str, method: str, payload: dict | None = None) -> dict:
    url = f"https://api.telegram.org/bot{token}/{method}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"} if data is not None else {},
        method="POST" if data is not None else "GET",
    )
    with urllib.request.urlopen(req, timeout=12) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main() -> int:
    env_path = ROOT / ".env"
    env = _load_env(env_path)
    token = (os.environ.get("TELEGRAM_BOT_TOKEN") or env.get("TELEGRAM_BOT_TOKEN") or "").strip()
    if not token:
        print("[ERR] TELEGRAM_BOT_TOKEN not found in .env — run: dooz key")
        return 1

    secret = (os.environ.get("TELEGRAM_WEBHOOK_SECRET") or env.get("TELEGRAM_WEBHOOK_SECRET") or "").strip()
    if not secret:
        import dooz_key
        secret = secrets.token_urlsafe(32)
        dooz_key.set_env_key(env_path, "TELEGRAM_WEBHOOK_SECRET", secret)
        print("[OK] Generated & saved TELEGRAM_WEBHOOK_SECRET (chmod 600).")

    base_url = (sys.argv[1].strip() if len(sys.argv) > 1 else "") or _detect_tunnel_url(ROOT / "data" / "tunnel.log")
    if not base_url.startswith("https://"):
        print("[ERR] No HTTPS tunnel URL found. Run 'dooz turbo' first or pass: dooz tg-hook https://your-url")
        return 1
    hook_url = base_url.rstrip("/") + "/api/telegram/webhook"

    me = _tg_call(token, "getMe")
    if not me.get("ok"):
        print("[ERR] Telegram getMe failed — verify TELEGRAM_BOT_TOKEN via 'dooz key'.")
        return 1
    bot_user = str((me.get("result") or {}).get("username") or "")

    res = _tg_call(token, "setWebhook", {
        "url": hook_url,
        "secret_token": secret,
        "drop_pending_updates": False,
        "allowed_updates": ["message", "edited_message"],
    })
    if not res.get("ok"):
        print(f"[ERR] setWebhook failed: {res.get('description', 'unknown')}")
        return 1

    print("[OK] Telegram Bot connected (text + voice notes ready)!")
    print(f"[LINK] Open & share: https://t.me/{bot_user}")
    print(f"[HOOK] Registered  : {hook_url}")
    print("[TIP] Restart Zimil so it picks up any new secret: dooz restart")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
