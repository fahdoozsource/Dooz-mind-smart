#!/usr/bin/env python3
"""Record 34 (owner strict rule): after ANY self-modification, ZiMiL reviews
the whole project until zero errors — compile, unified version, file-tree
map ([OTHER] must stay 0), and lint when ruff is available. Optional --full
also runs the whole unittest suite. Usage on the phone (Termux):
    python3 scripts/zimil_self_check.py          # fast checks
    python3 scripts/zimil_self_check.py --full   # + full test suite
Exit code 0 only when every check is green — delivery waits for green.
"""

from __future__ import annotations

import compileall
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _run(cmd: list[str], label: str) -> bool:
    print(f"\n== {label}: {' '.join(cmd)}")
    try:
        proc = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, timeout=1800)
    except Exception as exc:  # pragma: no cover - environment dependent
        print(f"  !! تعذر التشغيل: {exc}")
        return False
    out = (proc.stdout or "") + (proc.stderr or "")
    tail = "\n".join(out.strip().splitlines()[-6:])
    if tail:
        print("  " + tail.replace("\n", "\n  "))
    ok = proc.returncode == 0
    print(f"  {'✅ OK' if ok else '❌ FAILED'}")
    return ok


def main(argv: list[str] | None = None) -> int:
    args = list(argv if argv is not None else sys.argv[1:])
    checks: list[tuple[str, bool]] = []

    print("🔍 فحص تجميع بايثون (zimil + tools + web_app + scripts + tests)...")
    compiled = compileall.compile_dir(str(ROOT / "zimil"), quiet=1) and \
        compileall.compile_dir(str(ROOT / "tools"), quiet=1) and \
        compileall.compile_file(str(ROOT / "web_app.py"), quiet=1) and \
        compileall.compile_dir(str(ROOT / "scripts"), quiet=1) and \
        compileall.compile_dir(str(ROOT / "tests"), quiet=1)
    checks.append(("py_compile", bool(compiled)))
    print(f"  {'✅ OK' if compiled else '❌ FAILED'}")

    checks.append(("version-unified", _run(
        [sys.executable, str(ROOT / "scripts" / "bump_version.py"), "--check"],
        "رقم الإصدار موحّد في كل مكان",
    )))

    # Tree map must stay [OTHER] = 0 (every file classified).
    tree_ok = False
    try:
        proc = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "zimil_tree.py")],
            cwd=str(ROOT), capture_output=True, text=True, timeout=300,
        )
        others = [ln for ln in (proc.stdout or "").splitlines() if "[OTHER]" in ln]
        # renderers print one [OTHER] header line only when extras exist
        tree_ok = proc.returncode == 0 and not any(ln.strip().endswith("[OTHER]") for ln in others)
        print("\n== خريطة المشروع: [OTHER] لازم يبقى صفر")
        print(f"  {'✅ OK (OTHER=0)' if tree_ok else '❌ FAILED — فيه ملفات غير مصنّفة: ' + ', '.join(others[:6])}")
    except Exception as exc:  # pragma: no cover
        print(f"\n== خريطة المشروع: !! {exc}")
    checks.append(("tree-other-zero", tree_ok))

    ruff = shutil.which("ruff") or ("/tmp/ruffvenv/bin/ruff" if Path("/tmp/ruffvenv/bin/ruff").exists() else "")
    if ruff:
        checks.append(("ruff-F-E9", _run(
            [ruff, "check", "--select", "F,E9", "zimil", "tools", "web_app.py"],
            "فحص لينت صارم (F/E9)",
        )))
    else:
        print("\n== فحص لينت: ruff مش متثبت هنا — اتخطى (CI هيشغّله)")

    if "--full" in args:
        checks.append(("unittest-full", _run(
            [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-t", "."],
            "كل الاختبارات",
        )))

    failed = [name for name, ok in checks if not ok]
    print("\n" + "=" * 52)
    if failed:
        print(f"❌ الفحص الذاتي: لسه فيه أخطاء: {', '.join(failed)} — صلّح وعيد الفحص (صفر أخطاء قبل التسليم).")
        return 1
    print("✅ الفحص الذاتي: صفر أخطاء — جاهز للتسليم.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
