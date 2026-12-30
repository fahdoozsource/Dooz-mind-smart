#!/usr/bin/env python3
"""Natural-language (English or Arabic) command translator for Termux — zero external deps."""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

try:
    from zimil.core import config as config
    config.load_env()
except Exception:
    pass

# Built-in offline fallback dictionary so `dooz ask` still works with zero API keys / no internet.
OFFLINE_INTENTS: list[tuple[tuple[str, ...], str, str]] = [
    (("update", "pull", "تحديث", "حدث"), "dooz update", "Pull latest updates from GitHub, run tests, and restart Zimil."),
    (("start", "run", "شغل", "تشغيل"), "dooz", "Start ZiMiL server locally."),
    (("stop", "kill", "اقفل", "وقف", "ايقاف"), "dooz stop", "Stop the running Zimil server."),
    (("status", "health", "حالة", "شغال"), "dooz status", "Show server status and recent logs."),
    (("log", "logs", "سجل"), "dooz logs", "Follow the live Zimil server log."),
    (("pdf", "poppler"), "pkg install -y poppler", "Install fast prebuilt PDF reader (poppler)."),
    (("ocr", "tesseract", "text from image"), "pkg install -y tesseract", "Install OCR reader to extract text from images."),
    (("image", "imagemagick", "resize"), "pkg install -y imagemagick", "Install ImageMagick to edit/convert images."),
    (("youtube", "yt-dlp", "video transcript"), "pkg install -y yt-dlp", "Install yt-dlp for YouTube metadata/transcripts."),
    (("pandoc", "convert", "word"), "pkg install -y pandoc", "Install pandoc to convert Word/PDF/HTML/Markdown."),
    (("drive", "rclone", "backup"), "pkg install -y rclone && rclone config", "Install rclone and start Google Drive setup."),
    (("numpy",), "pkg install -y python-numpy", "Install prebuilt Termux numpy (never use pip for numpy!)."),
    (("disk", "space", "storage", "مساحة"), "df -h ~", "Check available storage space."),
    (("memory", "ram", "رام"), "free -h", "Check free/used RAM."),
    (("port", "8080"), "curl -sf http://127.0.0.1:8080/health/mind", "Check Zimil health endpoint on port 8080."),
    (("test", "tests", "اختبار"), "python3 -W error::ResourceWarning -m unittest discover -s tests -q", "Run Zimil's full unit test suite."),
]

_DANGEROUS_RE = re.compile(r"\b(rm\s+-rf\s+/|mkfs|dd\s+if=|chmod\s+-R\s+777\s+/|:(){|shutdown|reboot)\b", re.I)


def _offline_match(query: str) -> dict[str, str] | None:
    low = query.lower()
    for keys, cmd, explain in OFFLINE_INTENTS:
        if any(k in low for k in keys):
            return {"command": cmd, "explain": explain, "risk": "low", "source": "offline"}
    return None


def _ask_llm(query: str) -> dict[str, str] | None:
    sys_msg = (
        "You translate a plain English or Arabic user request into ONE safe Termux/Linux bash command. "
        "Prefer `pkg install -y ...` over `pip` for native tools (never `pip install numpy/rank-bm25/scipy`). "
        "Respond with ONLY valid JSON: "
        '{"command":"...","explain":"short explanation matching user language","risk":"low or high"}'
    )
    gem = (os.environ.get("GEMINI_API_KEY") or "").strip()
    groq = (os.environ.get("GROQ_API_KEY") or "").strip()
    orr = (os.environ.get("OPENROUTER_API_KEY") or "").strip()

    try:
        if groq:
            body = {
                "model": "llama-3.3-70b-versatile",
                "messages": [{"role": "system", "content": sys_msg}, {"role": "user", "content": query}],
                "temperature": 0.0,
                "max_tokens": 180,
            }
            req = urllib.request.Request(
                "https://api.groq.com/openai/v1/chat/completions",
                data=json.dumps(body).encode("utf-8"),
                headers={"Content-Type": "application/json", "Authorization": f"Bearer {groq}"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=15) as resp:
                raw = json.loads(resp.read().decode("utf-8"))["choices"][0]["message"]["content"]
        elif gem:
            body = {
                "contents": [{"role": "user", "parts": [{"text": f"{sys_msg}\n\nRequest: {query}"}]}],
                "generationConfig": {"temperature": 0.0, "maxOutputTokens": 180},
            }
            url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={gem}"
            req = urllib.request.Request(
                url,
                data=json.dumps(body).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                raw = data["candidates"][0]["content"]["parts"][0]["text"]
        elif orr:
            body = {
                "model": "openrouter/auto",
                "messages": [{"role": "system", "content": sys_msg}, {"role": "user", "content": query}],
                "temperature": 0.0,
                "max_tokens": 180,
            }
            req = urllib.request.Request(
                "https://openrouter.ai/api/v1/chat/completions",
                data=json.dumps(body).encode("utf-8"),
                headers={"Content-Type": "application/json", "Authorization": f"Bearer {orr}"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=15) as resp:
                raw = json.loads(resp.read().decode("utf-8"))["choices"][0]["message"]["content"]
        else:
            return None
        cleaned = re.sub(r"^```[a-z]*\s*|\s*```$", "", raw.strip(), flags=re.I)
        obj = json.loads(cleaned)
        cmd = str(obj.get("command") or "").strip()
        if not cmd:
            return None
        return {
            "command": cmd,
            "explain": str(obj.get("explain") or "").strip(),
            "risk": "high" if (_DANGEROUS_RE.search(cmd) or str(obj.get("risk")).lower() == "high") else "low",
            "source": "llm",
        }
    except Exception:
        return None


def translate_request(query: str, allow_network: bool = True) -> dict[str, str] | None:
    if allow_network:
        res = _ask_llm(query)
        if res:
            return res
    return _offline_match(query)


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    query = " ".join(args).strip()
    if not query:
        print('Usage: dooz ask "install pdf reader"   (or plain Arabic/English request)')
        return 1
    res = translate_request(query)
    if not res:
        print("Could not translate that request automatically (try adding GEMINI_API_KEY/GROQ_API_KEY in .env or rephrasing).")
        return 2
    cmd = res["command"]
    print(f"💡 {res.get('explain', '')}")
    print(f"⚡ Command ({res.get('risk', 'low')} risk, {res.get('source', 'offline')}): {cmd}")
    if _DANGEROUS_RE.search(cmd):
        print("⛔ Blocked potentially destructive command for safety.")
        return 3
    if any(ch in cmd for ch in (";", "`", "$(", "\n", "|", ">", "<", "&")):
        print("⛔ Compound/injection command — NOT auto-run for safety. Copy the command above and run it manually if trusted.")
        return 3
    if not sys.stdin.isatty():
        return 0
    ans = input("Run this command now? [y/N]: ").strip().lower()
    if ans in ("y", "yes", "نعم", "ايوة", "أيوة"):
        try:
            parts = shlex.split(cmd)
        except ValueError:
            print("⛔ Unbalanced quotes — copy the command above and run it manually.")
            return 3
        return subprocess.call(parts, shell=False)
    print("Cancelled.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
