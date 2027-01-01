#!/usr/bin/env python3
"""Local Termux-only recovery for owner credentials and owner mode.

Usage (never put a password on the command line):
  dooz owner password   Reset only the owner login password
  dooz owner mode       Reset recognition phrase + face/voice + device binding
  dooz owner phrase     Set/change owner recognition phrase locally (hidden input)
  dooz owner reset      Reset password AND owner mode, keeping the owner account

Run "dooz stop" first. Local access to the Termux account is the recovery factor.
The server-side web and Telegram reset paths are intentionally disabled.
"""

from __future__ import annotations

import getpass
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from zimil.core import config as config  # noqa: E402
from zimil.ops.auth import AuthStore  # noqa: E402


def _server_running(*, proc_root: Path = Path("/proc")) -> bool:
    """Fail closed unless we can establish that the web server is stopped."""
    pgrep = shutil.which("pgrep")
    if pgrep:
        try:
            result = subprocess.run(
                [pgrep, "-f", "[w]eb_app.py"],
                check=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=3,
            )
            if result.returncode == 0:
                return True
            if result.returncode == 1:
                return False
            return True
        except (OSError, subprocess.TimeoutExpired):
            return True

    # Termux may not have procps/pgrep installed. Fall back to the Linux
    # process table; if it cannot be inspected, refuse the destructive action.
    if not proc_root.is_dir():
        return True
    try:
        for entry in proc_root.iterdir():
            if not entry.name.isdigit():
                continue
            try:
                cmdline = (entry / "cmdline").read_bytes().replace(b"\x00", b" ")
            except FileNotFoundError:
                continue  # process exited while the list was being inspected
            except OSError:
                return True
            if b"web_app.py" in cmdline and b"owner_reset_cli.py" not in cmdline:
                return True
        return False
    except OSError:
        return True


def _confirm(action: str, *, input_fn=input) -> bool:
    print(f"\n⚠️ {action}")
    print("لازم تكون أوقفت السيرفر أولاً بالأمر: dooz stop")
    return input_fn("للتأكيد اكتب OWNER: ").strip() == "OWNER"


def _read_new_password(*, getpass_fn=getpass.getpass) -> str | None:
    first = getpass_fn("اكتب كلمة مرور المالك الجديدة (مخفية): ")
    second = getpass_fn("أعد كتابة كلمة المرور الجديدة (مخفية): ")
    if first != second:
        print("[ERR] كلمتا المرور غير متطابقتين.")
        return None
    if len(first) < 6:
        print("[ERR] كلمة المرور يجب أن تكون 6 أحرف على الأقل.")
        return None
    return first


def _read_new_phrase(*, getpass_fn=getpass.getpass) -> str | None:
    first = getpass_fn("اكتب كلمة التعرف الجديدة (مخفية): ")
    second = getpass_fn("أعد كتابة كلمة التعرف الجديدة (مخفية): ")
    if first != second:
        print("[ERR] كلمتا التعرف غير متطابقتين.")
        return None
    if len(first.strip()) < 6:
        print("[ERR] كلمة التعرف يجب أن تكون 6 أحرف على الأقل.")
        return None
    return first


def reset_owner_password(db_path: Path, password: str) -> dict:
    return AuthStore(db_path).reset_owner_password_local(password)


def reset_owner_mode(db_path: Path) -> dict:
    return AuthStore(db_path).reset_owner_mode_local()


def set_owner_phrase(db_path: Path, phrase: str) -> dict:
    return AuthStore(db_path).set_owner_passphrase_local(phrase)


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    usage = (
        "استخدام استرداد المالك من Termux فقط:\n"
        "  dooz owner password   تغيير كلمة مرور دخول المالك (من غير القديمة)\n"
        "  dooz owner mode       إعادة ضبط كلمة التعرف وبصمة الوجه والصوت وربط الجهاز\n"
        "  dooz owner phrase     تعيين أو تغيير كلمة التعرف من Termux (إدخال مخفي)\n"
        "  dooz owner reset      تنفيذ الاثنين معاً مع الاحتفاظ بحساب المالك\n"
        "مهم: dooz stop أولاً. كلمة المرور وكلمة التعرف تُكتبان بشكل مخفي ولا تظهران في سجل الأوامر."
    )
    if not args or args[0].lower() in ("-h", "--help", "help"):
        print(usage)
        return 0 if args else 2
    action = args[0].strip().lower()
    if action not in ("password", "mode", "phrase", "reset"):
        print(usage)
        return 2
    if not sys.stdin.isatty():
        print("[ERR] افتح جلسة Termux تفاعلية؛ لن تُقرأ بيانات المالك من pipe أو سجل.")
        return 2
    db_path = Path(config.DB_PATH)
    if not db_path.is_file():
        print(f"[ERR] Database not found: {db_path}")
        return 2
    if _server_running():
        print("[ERR] ZiMiL server is still running. Stop it first with: dooz stop")
        return 2
    if not _confirm(
        "سيتم تغيير كلمة المرور أو مسح وسائل التعرف الخاصة بالمالك. حساب المالك ودردشاتك وبياناتك ستظل موجودة."
        if action == "reset"
        else (
            "سيتم تغيير كلمة مرور دخول المالك وإبطال كل الجلسات الحالية."
            if action == "password"
            else ("سيتم تعيين كلمة التعرف الجديدة من Termux، وإبطال الجلسات القديمة." if action == "phrase" else "سيتم مسح كلمة التعرف وبصمة الوجه والصوت وربط الجهاز فقط. كلمة مرور الحساب ستظل كما هي.")
        )
    ):
        print("Cancelled.")
        return 1
    password = None
    phrase = None
    if action in ("password", "reset"):
        password = _read_new_password()
        if password is None:
            return 1
    if action == "phrase":
        phrase = _read_new_phrase()
        if phrase is None:
            return 1
    store = AuthStore(db_path)
    try:
        if action == "password":
            result = store.reset_owner_password_local(str(password))
            print(f"[OK] اتغيّرت كلمة مرور المالك: {result['username']} — كل الجلسات القديمة اتلغت.")
        if action == "reset":
            result = store.reset_owner_credentials_local(str(password))
            print(f"[OK] اتعملت إعادة ضبط كلمة المرور ووضع المالك معاً بشكل ذري: {result['username']} — كل الجلسات ووسائل التعرف القديمة اتلغت.")
        if action == "phrase":
            result = set_owner_phrase(db_path, str(phrase))
            print(f"[OK] اتعيّنت كلمة التعرف للمالك: {result['username']} — الجلسات القديمة اتلغت.")
        if action == "mode":
            result = store.reset_owner_mode_local()
            print(f"[OK] اتعملت إعادة ضبط وضع المالك: {result['username']} — عيّن كلمة التعرف بالأمر dooz owner phrase، ثم سجّل الوجه والصوت من جديد.")
    except LookupError as exc:
        print(f"[ERR] {exc}")
        return 2
    except ValueError as exc:
        print(f"[ERR] {exc}")
        return 2
    except Exception as exc:
        print(f"[ERR] Recovery stopped before completion: {type(exc).__name__}: {exc}")
        return 1
    print("[NEXT] شغّل ZiMiL بالأمر: dooz")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
