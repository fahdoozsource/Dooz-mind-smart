"""ZiMiL (زميل) — guarded CLI agent wired to the shared router, memory, and tools."""

from __future__ import annotations

import re
import shlex
import subprocess
import sys

from zimil.core import config
from zimil.memory.router_memory import ChatStore, MemoryStore, ModelRouter, RuntimeConfigStore
from tools import ToolContext, build_default_registry

_DANGEROUS_PATTERNS = (
    re.compile(r"\brm\s+-rf\s+/(\s|$)"),
    re.compile(r"\bmkfs\b"),
    re.compile(r"\bdd\s+if="),
    re.compile(r":\(\)\s*\{\s*:\|\s*:&\s*\};:"),
    re.compile(r"\bchmod\s+-R\s+777\s+/"),
    re.compile(r"\bcurl\b[^|]+\|\s*(?:sh|bash)\b"),
    re.compile(r"\bwget\b[^|]+\|\s*(?:sh|bash)\b"),
)


def is_dangerous_command(cmd: str) -> bool:
    """Return True if a shell command matches a catastrophic pattern."""
    text = (cmd or "").strip()
    return any(pattern.search(text) for pattern in _DANGEROUS_PATTERNS)


# Shell metacharacters that enable injection / compound commands (rejected without shell=True).
_INJECTION_CHARS: tuple[str, ...] = (";", "`", "$(", "\n", "|", ">", "<", "&")


def has_injection_chars(cmd: str) -> bool:
    """True when the command contains shell metacharacters (compound/injection risk)."""
    text = cmd or ""
    return any(ch in text for ch in _INJECTION_CHARS)


def run_guarded_cmd(cmd: str, timeout: int = 30, ask_confirm: bool = True) -> str:
    """Execute a local shell command with denylist, timeout, and explicit confirmation."""
    clean = (cmd or "").strip()
    if not clean:
        return "الأمر فارغ."
    if is_dangerous_command(clean):
        return "تم رفض الأمر لأنه يطابق نمطاً خطراً على النظام."
    if has_injection_chars(clean):
        return (
            "⛔ أمر مركّب أو يحتوي محارف حقن (; | > < & ` $() — لن يُنفَّذ آلياً. "
            "إن كنت متأكداً منه، نفّذه يدوياً في Terminal."
        )
    try:
        parts = shlex.split(clean)
    except ValueError:
        return "⛔ تحليل الأمر فشل (علامات اقتباس غير متوازنة) — نفّذه يدوياً في Terminal."
    if not parts:
        return "الأمر فارغ."
    if ask_confirm:
        answer = input(f"تأكيد تنفيذ الأمر [{clean}]؟ (y/N): ").strip().lower()
        if answer not in ("y", "yes", "نعم"):
            return "تم إلغاء التنفيذ."
    try:
        proc = subprocess.run(
            parts,
            shell=False,
            cwd=str(config.BASE_DIR),
            text=True,
            capture_output=True,
            timeout=max(1, min(180, int(timeout))),
        )
        out = ((proc.stdout or "") + (proc.stderr or "")).strip()
        if len(out) > 8000:
            out = out[:8000] + "\n... (تم اختصار المخرج)"
        status = f"[رمز الخروج: {proc.returncode}]"
        return f"{status}\n{out}" if out else status
    except subprocess.TimeoutExpired:
        return f"انتهت مهلة تنفيذ الأمر بعد {timeout} ثانية."
    except OSError as exc:
        return f"تعذر تنفيذ الأمر: {exc}"


def main() -> int:
    config.load_env()
    config.ensure_data_dir()
    memory = MemoryStore()
    chats = ChatStore()
    runtime_cfg = RuntimeConfigStore()
    registry = build_default_registry(disabled_names=runtime_cfg.get().get("disabled_tools"))
    router = ModelRouter(memory, runtime_cfg, registry)
    ctx = ToolContext(source="cli", allow_write=True, memory_api=memory)

    mode = "الذكاء الحي" if config.has_live_provider() else "وضع المعاينة المحلي"
    print(f"{config.APP_NAME} v{config.APP_VERSION} (CLI) — {mode}")
    print("اكتب رسالتك أو '/help' للأوامر السريعة أو '!أمر' لتنفيذ أمر شيل بتأكيد يدوي أو 'exit' للخروج.")

    while True:
        try:
            msg = input("\nأنت> ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nتم الإنهاء بأمان.")
            return 0
        if not msg:
            continue
        if msg.lower() in ("exit", "quit", "خروج"):
            print("مع السلامة يا مالك.")
            return 0
        if msg.startswith("!"):
            print(run_guarded_cmd(msg[1:].strip()))
            continue

        chats.append_message("user", msg)
        window = chats.get_context_window(int(runtime_cfg.get().get("max_history") or 20))
        try:
            result = router.generate(window, msg, ctx)
            chats.append_message(
                "model",
                result["reply"],
                meta={"model": result.get("model"), "source": result.get("source")},
            )
            tag = f"[{result.get('model')} | {result.get('latency_ms', 0)}ms]"
            print(f"\nالوكيل {tag}>\n{result['reply']}")
        except Exception as exc:
            print(f"\nخطأ> {exc}", file=sys.stderr)


if __name__ == "__main__":
    raise SystemExit(main())
