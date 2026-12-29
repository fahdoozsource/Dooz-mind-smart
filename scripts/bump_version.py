"""ZiMiL version bumper — Record 32f owner strict rule.

Owner rule: مع كل تعديل يُعدَّل رقم إصدار زميل في كل مكان يظهر فيه
(الكود والواجهة والوصف والاختبارات والتطبيق) دفعة واحدة. الزيادة على
آخر عدد؛ إذا وصل ٩ صُفّر وزاد اللي قبله واحداً، ولما اللي في النص
يوصل ٩ يُزاد الأول واحداً — ترحيلاً لليسار (مثل الأسطوانة/العداد).

Usage:
    python3 scripts/bump_version.py            # next version per carry rule
    python3 scripts/bump_version.py --set 2.7.0
    python3 scripts/bump_version.py --check    # verify every spot == config
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_VER = r"\d+\.\d+\.\d+"


def next_version(current: str) -> str:
    """Owner carry rule: bump last component; >9 carries left (…9 → …0 +1)."""
    parts = [int(p) for p in str(current).strip().split(".")]
    while len(parts) < 3:
        parts.append(0)
    parts = parts[:3]
    parts[2] += 1
    if parts[2] > 9:
        parts[2] = 0
        parts[1] += 1
        if parts[1] > 9:
            parts[1] = 0
            parts[0] += 1
    return ".".join(str(p) for p in parts)


def valid_version(v: str) -> bool:
    """Owner strict numbering, RE-corrected in Record 44 per his exact
    clarification (with circled screenshot): the FIRST number on the LEFT
    is the ONLY part allowed to grow to two or three digits (10.0.0,
    100.0.0...). The MIDDLE and LAST parts (the ones in the middle and on
    the right) are single digits only — their maximum is 9, then they
    carry left. So 2.7.10 and 2.10.3 are still INVALID and refused here,
    but 10.2.3 is valid. (Record 43's guard was stricter than the rule on
    the first part; this is the owner's exact rule.)"""
    parts = str(v).strip().split(".")
    if len(parts) != 3 or not parts[0].isdigit() or not parts[0]:
        return False
    return all(p.isdigit() and len(p) == 1 for p in parts[1:])


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def current_version(root: Path = ROOT) -> str:
    m = re.search(r'APP_VERSION\s*=\s*"([^"]+)"', _read(root / "zimil" / "core" / "config.py"))
    if not m:
        raise SystemExit("APP_VERSION not found in zimil/core/config.py")
    return m.group(1)


def collect_versions(root: Path = ROOT) -> dict[str, str]:
    """First version found at each known spot (for --check / tests)."""
    out: dict[str, str] = {"config": current_version(root)}
    spots = [
        ("sw_cache", root / "ui" / "sw.js", r"CACHE_NAME\s*=\s*'zimil-v(" + _VER + r")'"),
        ("package_json", root / "android" / "package.json", r'"version"\s*:\s*"(' + _VER + r')"'),
        ("index_query", root / "ui" / "index.html", r"\?v=(" + _VER + r")"),
        ("hub_client", root / "ui" / "v250-hub.js", r"client_version=(" + _VER + r")"),
    ]
    for name, path, pat in spots:
        m = re.search(pat, _read(path)) if path.exists() else None
        out[name] = m.group(1) if m else ""
    return out


def _sub_file(path: Path, replacements: list[tuple[str, str]]) -> bool:
    if not path.exists():
        return False
    text = _read(path)
    new = text
    for pat, repl in replacements:
        new = re.sub(pat, repl, new)
    if new != text:
        path.write_text(new, encoding="utf-8")
        return True
    return False


def bump(root: Path, new_version: str) -> list[str]:
    """Rewrite the version at every known spot. Returns changed files."""
    v = new_version
    changed: list[str] = []
    jobs: list[tuple[Path, list[tuple[str, str]]]] = [
        (root / "zimil" / "core" / "config.py", [(r'(APP_VERSION\s*=\s*")[^"]+"', r"\g<1>" + v + '"')]),
        (
            root / "ui" / "sw.js",
            [
                (r"zimil-v" + _VER, "zimil-v" + v),
                (r"(Service Worker \(v)" + _VER, r"\g<1>" + v),
            ],
        ),
        (root / "android" / "package.json", [(r'("version"\s*:\s*")[^"]+"', r"\g<1>" + v + '"')]),
        (
            root / "ui" / "index.html",
            [
                (r"\?v=" + _VER, "?v=" + v),
                (r"(ZiMiL \(زميل\) v)" + _VER, r"\g<1>" + v),
                (r"(?<=>)v" + _VER + r"(?=<)", "v" + v),
            ],
        ),
        (
            root / "ui" / "v250-hub.js",
            [
                (r"client_version=" + _VER, "client_version=" + v),
                (r"(ZiMiL v)" + _VER + r"( Hub)", r"\g<1>" + v + r"\g<2>"),
            ],
        ),
    ]
    for path, repls in jobs:
        if _sub_file(path, repls):
            changed.append(str(path.relative_to(root)))
    tests_dir = root / "tests"
    if tests_dir.is_dir():
        for tf in sorted(tests_dir.glob("*.py")):
            if _sub_file(tf, [(r"zimil-v" + _VER, "zimil-v" + v)]):
                changed.append(str(tf.relative_to(root)))
    return changed


def main(argv: list[str]) -> int:
    if "--check" in argv:
        spots = collect_versions()
        truth = spots["config"]
        bad = {k: val for k, val in spots.items() if val != truth}
        for k, val in spots.items():
            print(f"  {k}: {val or '(missing)'}")
        if not valid_version(truth):
            print(f"[FAIL] current version '{truth}' breaks the owner numbering rule (only the FIRST (left) part may exceed one digit; middle+last are 0-9, 9 carries left).")
            return 1
        if bad:
            print(f"[FAIL] version drift vs config ({truth}): {bad}")
            return 1
        print(f"[OK] all version spots == {truth}")
        return 0
    target = None
    if "--set" in argv:
        i = argv.index("--set")
        if i + 1 < len(argv):
            target = argv[i + 1]
    cur = current_version()
    if target is not None and not valid_version(target):
        print(f"[FAIL] invalid version '{target}' — owner rule: only the FIRST (left) part may be multi-digit; middle+last single digit 0-9; 2.7.9 -> 2.8.0, never 2.7.10.")
        return 2
    new = target or next_version(cur)
    changed = bump(ROOT, new)
    print(f"[OK] ZiMiL version {cur} -> {new}")
    for rel in changed:
        print(f"  updated: {rel}")
    if not changed:
        print("  (nothing changed — already at target)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
