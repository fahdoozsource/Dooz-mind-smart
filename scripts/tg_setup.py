#!/usr/bin/env python3
"""dooz tg-hook — Diagnostic-rich Telegram Bot linker for ZiMiL v2.4.2.

Key v2.4.2 fixes:
- Prints clear https://t.me/<bot_username> banner (and saves data/telegram_link.txt)
  EVEN if setWebhook fails, so you always have your bot link immediately!
- Catches urllib.error.HTTPError and displays Telegram's real JSON error `description`
  (fixes the blind HTTP 400 traceback on stale trycloudflare.com URLs).
- Supports BOTH tunnel modes cleanly with ZERO conflict:
  * Mode 1 (default FREE): auto-detected https://*.trycloudflare.com from data/tunnel.log
  * Mode 2 (permanent): PUBLIC_BASE_URL in .env (Named Tunnel overrides quick tunnel!)
- Registers slash-command menu (`setMyCommands`) automatically.
- Subcommand `--link-only` powers `dooz tg-link` (prints bot link + QR code).
"""

from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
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
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="ignore")
        try:
            err = json.loads(body)
            desc = str(err.get("description") or body)
        except Exception:
            desc = body or str(exc)
        return {"ok": False, "error_code": exc.code, "description": desc}
    except Exception as exc:
        return {"ok": False, "description": str(exc)}


def _host_resolves(url: str, retries: int = 4, delay: float = 3.0) -> bool:
    import time
    host = urllib.parse.urlparse(url).hostname or ""
    if not host:
        return False
    for attempt in range(retries):
        try:
            socket.getaddrinfo(host, 443)
            return True
        except Exception:
            if attempt + 1 < retries:
                time.sleep(delay)
    # Fallback check via Cloudflare DoH (in case local mobile ISP DNS lags on fresh trycloudflare URLs)
    try:
        doh_url = f"https://1.1.1.1/dns-query?name={urllib.parse.quote(host)}&type=A"
        req = urllib.request.Request(doh_url, headers={"Accept": "application/dns-json"})
        with urllib.request.urlopen(req, timeout=6) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        if data.get("Answer"):
            return True
    except Exception:
        pass
    return False


def _print_bot_banner(bot_user: str, link_file: Path, show_qr: bool = False) -> None:
    link = f"https://t.me/{bot_user}"
    link_file.parent.mkdir(parents=True, exist_ok=True)
    link_file.write_text(link + "\n", encoding="utf-8")
    print("=" * 48)
    print(f"  TELEGRAM BOT LINK : {link}")
    print(f"  BOT USERNAME      : @{bot_user}")
    print("=" * 48)
    if show_qr and shutil.which("qrencode"):
        subprocess.run(["qrencode", "-t", "ANSIUTF8", link], check=False)


def main() -> int:
    link_only = "--link-only" in sys.argv[1:]
    quiet = "--quiet" in sys.argv[1:]
    args = [a for a in sys.argv[1:] if not a.startswith("--")]

    env_path = ROOT / ".env"
    env = _load_env(env_path)
    token = (os.environ.get("TELEGRAM_BOT_TOKEN") or env.get("TELEGRAM_BOT_TOKEN") or "").strip()
    if not token:
        print("[ERR] TELEGRAM_BOT_TOKEN not found in .env — run: dooz key")
        return 1

    # Always resolve & show bot link FIRST (even if webhook fails later!)
    me = _tg_call(token, "getMe")
    if not me.get("ok"):
        print(f"[ERR] Telegram getMe failed: {me.get('description', 'unknown')}")
        print("[TIP] Verify TELEGRAM_BOT_TOKEN via: dooz key")
        return 1
    bot_user = str((me.get("result") or {}).get("username") or "")
    link_file = ROOT / "data" / "telegram_link.txt"
    if not quiet:
        _print_bot_banner(bot_user, link_file, show_qr=link_only)
    else:
        link_file.parent.mkdir(parents=True, exist_ok=True)
        link_file.write_text(f"https://t.me/{bot_user}\n", encoding="utf-8")
    if link_only:
        return 0

    secret = (os.environ.get("TELEGRAM_WEBHOOK_SECRET") or env.get("TELEGRAM_WEBHOOK_SECRET") or "").strip()
    if not secret:
        import dooz_key
        secret = secrets.token_urlsafe(32)
        dooz_key.set_env_key(env_path, "TELEGRAM_WEBHOOK_SECRET", secret)
        if not quiet:
            print("[OK] Generated & saved TELEGRAM_WEBHOOK_SECRET (chmod 600).")

    named_url = (os.environ.get("PUBLIC_BASE_URL") or env.get("PUBLIC_BASE_URL") or "").strip()
    mode = "named_tunnel" if named_url.startswith("https://") else "quick_tunnel"
    base_url = (args[0].strip() if args else "") or (named_url if mode == "named_tunnel" else _detect_tunnel_url(ROOT / "data" / "tunnel.log"))
    if not base_url.startswith("https://"):
        print("[ERR] No live HTTPS tunnel URL found.")
        print("[TIP] Run 'dooz turbo' first (free trycloudflare.com) or set PUBLIC_BASE_URL in .env.")
        return 1

    if not _host_resolves(base_url):
        if not quiet:
            print(f"[WARN] Local DNS did not resolve {base_url} yet — trying Telegram servers directly anyway...")

    hook_url = base_url.rstrip("/") + "/api/telegram/webhook"
    res = _tg_call(token, "setWebhook", {
        "url": hook_url,
        "secret_token": secret,
        "drop_pending_updates": False,
        "allowed_updates": ["message", "edited_message"],
    })
    if not res.get("ok"):
        desc = str(res.get("description") or "unknown")
        print(f"[ERR] Telegram setWebhook rejected URL ({res.get('error_code', '?')}): {desc}")
        if "resolve host" in desc.lower():
            print("[FIX] Option A: wait 15s and retry 'dooz tg-hook'.")
            print("[FIX] Option B (ZERO tunnel / works on ANY network!): run 'dooz tg-poll'")
        return 1

    # Save last linked URL so watchdog avoids redundant calls
    (ROOT / "data" / ".last_tunnel_url").write_text(base_url.rstrip("/") + "\n", encoding="utf-8")

    # Register slash commands menu automatically
    from zimil.web.telegram_bot import BOT_COMMANDS
    _tg_call(token, "setMyCommands", {"commands": BOT_COMMANDS})

    if not quiet:
        print(f"[OK] Webhook active ({mode}) — text, voice notes & commands ready!")
        print(f"[HOOK] Registered  : {hook_url}")
        print("[NEXT] Restart once if a new secret was just generated: dooz restart")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
