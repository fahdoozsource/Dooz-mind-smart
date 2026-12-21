import os
import sys
import subprocess
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
ENV_FILE = BASE_DIR / ".env"

def load_env():
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())

def get_client():
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY غير موجود في .env")
    try:
        from google import genai
        return ("new", genai.Client(api_key=api_key))
    except ImportError:
        import google.generativeai as genai
        genai.configure(api_key=api_key)
        return ("legacy", genai.GenerativeModel("gemini-2.5-flash"))

def ask_gemini(client_bundle, prompt: str) -> str:
    mode, client = client_bundle
    if mode == "new":
        resp = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=prompt,
        )
        return resp.text or ""
    else:
        resp = client.generate_content(prompt)
        return resp.text or ""

def run_cmd(cmd: str) -> str:
    proc = subprocess.run(cmd, shell=True, text=True, capture_output=True)
    out = (proc.stdout or "") + (proc.stderr or "")
    return out.strip() or "(لا يوجد مخرج)"

def main():
    load_env()
    client_bundle = get_client()
    print("Dooz Mind Smart جاهز. اكتب 'exit' للخروج أو '!أمر' لتنفيذ أمر شيل.")
    while True:
        try:
            msg = input("\nأنت> ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nتم الإنهاء.")
            break
        if not msg:
            continue
        if msg.lower() in ("exit", "quit"):
            break
        if msg.startswith("!"):
            print(run_cmd(msg[1:].strip()))
            continue
        try:
            reply = ask_gemini(client_bundle, msg)
            print(f"\nالوكيل> {reply}")
        except Exception as e:
            print(f"\nخطأ> {e}")

if __name__ == "__main__":
    main()
