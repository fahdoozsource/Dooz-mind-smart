#!/usr/bin/env python3
"""dooz tg-poll — ZERO-TUNNEL Telegram Long-Polling runner for ZiMiL v2.4.2.

Solves mobile ISP / trycloudflare DNS blocks permanently:
- Calls `deleteWebhook` first (clean switch from webhook mode, zero duplicate replies!).
- Uses Telegram `getUpdates` long-polling over standard outbound HTTPS.
- Works on Termux behind ANY carrier NAT/firewall with NO cloudflared tunnel needed.
- Prints clear https://t.me/<bot_username> banner + forwards each update into local
  http://127.0.0.1:8080/api/telegram/webhook so ALL commands, voice notes, guest
  isolation & synced reminders work identically!
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from tg_setup import _load_env, _print_bot_banner, _tg_call  # noqa: E402
from zimil.web.telegram_bot import BOT_COMMANDS  # noqa: E402


def _forward_local(update: dict, secret: str, port: int = 8080) -> None:
    headers = {"Content-Type": "application/json"}
    if secret:
        headers["X-Telegram-Bot-Api-Secret-Token"] = secret
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}/api/telegram/webhook",
        data=json.dumps(update).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=45) as resp:
        resp.read()


def main() -> int:
    env = _load_env(ROOT / ".env")
    token = (os.environ.get("TELEGRAM_BOT_TOKEN") or env.get("TELEGRAM_BOT_TOKEN") or "").strip()
    secret = (os.environ.get("TELEGRAM_WEBHOOK_SECRET") or env.get("TELEGRAM_WEBHOOK_SECRET") or "").strip()
    port = int(os.environ.get("DOOZ_PORT") or "8080")
    if not token:
        print("[ERR] TELEGRAM_BOT_TOKEN not found — run: dooz key")
        return 1

    me = _tg_call(token, "getMe")
    if not me.get("ok"):
        print(f"[ERR] getMe failed: {me.get('description', 'unknown')}")
        return 1
    bot_user = str((me.get("result") or {}).get("username") or "")
    _print_bot_banner(bot_user, ROOT / "data" / "telegram_link.txt", show_qr=False)

    _tg_call(token, "deleteWebhook", {"drop_pending_updates": False})
    _tg_call(token, "setMyCommands", {"commands": BOT_COMMANDS})
    print("[POLL] Zero-tunnel long-polling ACTIVE! Send text/voice to @" + bot_user + " (Ctrl+C to stop).")

    offset = 0
    retry_backoff_s = 10
    while True:
        try:
            res = _tg_call(token, "getUpdates", {"offset": offset, "timeout": 25, "allowed_updates": ["message", "edited_message"]})
            if not res.get("ok"):
                time.sleep(retry_backoff_s)
                continue
            for upd in res.get("result") or []:
                uid = int(upd.get("update_id") or 0)
                try:
                    _forward_local(upd, secret, port=port)
                except Exception as exc:
                    print(f"[WARN] Local forward failed (offset held, will retry): {exc}")
                    time.sleep(retry_backoff_s)
                    break
                if uid >= offset:
                    offset = uid + 1
        except KeyboardInterrupt:
            print("\n[POLL] Stopped cleanly.")
            return 0
        except Exception:
            time.sleep(retry_backoff_s)


if __name__ == "__main__":
    raise SystemExit(main())
