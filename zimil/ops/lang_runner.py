"""Record 57 (owner): ZiMiL speaks ALL programming languages — any
skill written in any language runs here without stalling. Honest
registry: interpreters via PATH lookup, compilers build in a temp
sandbox then run. Missing runtimes are reported plainly (never
faked as ran). Every run: 30s cap, output capped, temp dir wiped.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

_TIMEOUT = 30
_CAP = 8000

# key -> (display_ar, extensions, kind, [candidates...])
_LANGS: dict[str, tuple[str, list[str], str, list[str]]] = {
    "python": ("بايثون", [".py"], "interp", [sys.executable]),
    "javascript": ("جافاسكريبت (Node)", [".js"], "interp", ["node"]),
    "bash": ("باش", [".sh"], "interp", ["bash"]),
    "sh": ("شل", [".sh"], "interp", ["sh"]),
    "ruby": ("روبي", [".rb"], "interp", ["ruby"]),
    "php": ("PHP", [".php"], "interp", ["php"]),
    "perl": ("بيرل", [".pl"], "interp", ["perl"]),
    "lua": ("Lua", [".lua"], "interp", ["lua"]),
    "c": ("سي C", [".c"], "gcc", ["gcc"]),
    "cpp": ("سي بلس بلس C++", [".cpp", ".cc"], "gpp", ["g++"]),
    "java": ("جافا", [".java"], "java", ["javac", "java"]),
    "go": ("جو Go", [".go"], "go", ["go"]),
    "rust": ("راست Rust", [".rs"], "rustc", ["rustc"]),
    "kotlin": ("كوتلن", [".kt"], "kotlin", ["kotlinc", "kotlin"]),
    "swift": ("سويفت", [".swift"], "interp", ["swift"]),
    "sql": ("SQL (sqlite3)", [".sql"], "sqlite", ["sqlite3"]),
}

ALIASES = {"py": "python", "python3": "python", "js": "javascript", "node": "javascript",
           "c++": "cpp", "golang": "go", "rs": "rust", "shell": "bash"}


def _which(cmd: str) -> str:
    if Path(cmd).name == Path(sys.executable).name and cmd == sys.executable:
        return cmd
    return shutil.which(cmd) or ""


def available_languages() -> dict[str, Any]:
    items = []
    for key, (name_ar, _exts, _kind, cmds) in _LANGS.items():
        ok = all(bool(_which(c)) for c in cmds)
        items.append({"key": key, "name_ar": name_ar, "available": ok,
                      "needs_ar": "، ".join(cmds)})
    ready = sum(1 for i in items if i["available"])
    return {"ok": True, "items": items, "ready_count": ready, "total": len(items),
            "report_ar": (f"🌍 لغات شغّالة على الجهاز ده: {ready} من {len(items)} — "
                           + "، ".join(i["name_ar"] for i in items if i["available"])
                           + ". الناقص يُبلّغ صراحة ومش بيقف أي تشغيل تاني.")}


def _run(cmd: list[str], cwd: Path, timeout: float = _TIMEOUT) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True,
                              timeout=timeout)
        return proc.returncode, (proc.stdout or "")[:_CAP], (proc.stderr or "")[:_CAP]
    except subprocess.TimeoutExpired as exc:
        out = (exc.stdout or b"").decode("utf-8", "ignore")[:_CAP] if isinstance(exc.stdout, bytes) else ""
        return -9, out, f"انتهت المهلة ({int(timeout)}ث)."
    except Exception as exc:
        return -1, "", str(exc)[:300]


def run_source(lang: str, source: str, *, args: list[str] | None = None,
               timeout: float = _TIMEOUT) -> dict[str, Any]:
    key = ALIASES.get(str(lang or "").strip().lower(), str(lang or "").strip().lower())
    spec = _LANGS.get(key)
    if not spec:
        return {"ok": False, "error_ar": f"لغة «{lang}» مش معروفة عندي. المعروف: {', '.join(sorted(_LANGS))}."}
    name_ar, exts, kind, cmds = spec
    missing = [c for c in cmds if not _which(c)]
    if missing:
        return {"ok": False, "language": key, "name_ar": name_ar, "available": False,
                "error_ar": (f"«{name_ar}» مش مثبت على الجهاز ده (ناقص: {', '.join(missing)}) — "
                             "ثبّته وبعدين شغّل. ما شغّلتش حاجة ومخترعَتش نتيجة.")}
    src = str(source or "")
    if not src.strip():
        return {"ok": False, "error_ar": "الكود فاضي — ابعت كود الأول."}
    t0 = time.time()
    with tempfile.TemporaryDirectory(prefix="zimil_lang57_") as td:
        work = Path(td)
        ext = exts[0]
        main = work / f"main{ext}"
        main.write_text(src, encoding="utf-8")
        cli_args = [str(a) for a in (args or [])][:20]
        if kind == "interp":
            rc, out, err = _run([_which(cmds[0]), str(main), *cli_args], work, timeout)
        elif kind in ("gcc", "gpp"):
            exe = work / "prog"
            rc, out, err = _run([_which(cmds[0]), str(main), "-O2", "-o", str(exe)], work, timeout)
            if rc == 0:
                rc, out, err = _run([str(exe), *cli_args], work, timeout)
        elif kind == "java":
            rc, out, err = _run([_which("javac"), str(main)], work, timeout)
            if rc == 0:
                cls = main.stem
                rc, out, err = _run([_which("java"), "-cp", str(work), cls, *cli_args], work, timeout)
        elif kind == "go":
            (work / "go.mod").write_text("module zimilskill57\n\ngo 1.21\n", encoding="utf-8")
            rc, out, err = _run([_which("go"), "run", str(main), *cli_args], work, timeout)
        elif kind == "rustc":
            exe = work / "prog"
            rc, out, err = _run([_which("rustc"), str(main), "-O", "-o", str(exe)], work, timeout)
            if rc == 0:
                rc, out, err = _run([str(exe), *cli_args], work, timeout)
        elif kind == "kotlin":
            jar = work / "prog.jar"
            rc, out, err = _run([_which("kotlinc"), str(main), "-include-runtime", "-d", str(jar)], work, timeout)
            if rc == 0:
                rc, out, err = _run([_which("kotlin"), str(jar), *cli_args], work, timeout)
        elif kind == "sqlite":
            db = work / "s.db"
            rc, out, err = _run([_which("sqlite3"), str(db), src], work, timeout)
        else:
            rc, out, err = -1, "", "نوع تشغيل غير معروف."
    dur = round(time.time() - t0, 2)
    status_ar = "نجح" if rc == 0 else f"خرج بكود {rc}"
    report = (f"▶️ {name_ar} — {status_ar} في {dur}ث.\n"
              + (f"المخرجات:\n{out}" if out else "")
              + (f"\nالأخطاء:\n{err}" if err else ""))
    return {"ok": rc == 0, "language": key, "name_ar": name_ar, "exit_code": rc,
            "stdout": out, "stderr": err, "seconds": dur, "report_ar": report[:_CAP + 400]}
