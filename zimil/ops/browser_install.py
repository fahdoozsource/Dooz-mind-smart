"""Record 54 (owner): ZiMiL proposes — and on the owner's explicit
word installs — the tools it needs to work «like a human»: Chromium
(real screenshots/clicks for the design review) via the phone's own
package manager (Termux `pkg`, user-space, no root).

Flow (owner rule): design reports PROPOSE the install when missing;
only an explicit owner command («نزّل متصفح الفحص») runs it; after
installing, ZiMiL proves it works by photographing the live UI.
No silent installs, no sudo, no downloads from unknown sources.
"""
from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any, Callable

from zimil.ops.design_shots import capture_screenshots, find_browser

_INSTALL_ATTEMPTS: tuple[tuple[str, str], ...] = (
    ("pkg install -y chromium", "Termux (pkg)"),
    ("apt-get install -y chromium", "Debian/Ubuntu (apt-get)"),
)


def _default_runner(cmd: str) -> dict[str, Any]:
    try:
        r = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=1200)
        return {"ok": r.returncode == 0, "ran": True,
                "output_ar": ((r.stdout or "")[-1500:] + (r.stderr or "")[-500:])}
    except Exception as exc:
        return {"ok": False, "ran": True, "output_ar": str(exc)[:300]}


def browser_status() -> dict[str, Any]:
    found = find_browser()
    return {"ok": True, "found": bool(found), "path": found or "",
            "proposal_ar": ("" if found else
                            "أقترح تنزيل «متصفح الفحص» (Chromium): من غيره مراجعة التصميم بنائية بس — "
                            "قول «نزّل متصفح الفحص» وأنا أثبّته من مدير حزم الجهاز نفسه وأتحقق منه بلقطة حقيقية.")}


def install_browser(*, runner: Callable[[str], dict[str, Any]] | None = None,
                    base_url: str = "http://127.0.0.1:8080",
                    shots_dir: Path | None = None) -> dict[str, Any]:
    """Install Chromium with the device's own package manager, then
    VERIFY by taking a real screenshot. Deterministic in tests via
    an injected runner."""
    run = runner or _default_runner
    found = find_browser()
    if found:
        return {"ok": True, "already": True, "path": found,
                "report_ar": f"✅ متصفح الفحص موجود أصلًا: {found} — اللقطات الحقيقية شغالة."}
    attempts: list[str] = []
    installed_via = ""
    for cmd, label in _INSTALL_ATTEMPTS:
        r = run(cmd)
        attempts.append(f"{label}: {'نجح' if r.get('ok') else 'فشل'}")
        if find_browser():
            installed_via = label
            break
    found = find_browser()
    if not found:
        return {"ok": False,
                "report_ar": ("⛔ التثبيت ما كملش من مديري الحزم ("
                              + "؛ ".join(attempts) + "). "
                              "جرّب تنزيل Chromium يدويًا من Termux (`pkg install chromium`) "
                              "وبعدين قولي «اتأكد من متصفح الفحص».")}
    shots = capture_screenshots(base_url, shots_dir or (Path(__file__).resolve().parents[2] / "data" / "design_shots"),
                                runner_fn=(run if runner else None))
    n = len(shots.get("shots") or []) if isinstance(shots, dict) else 0
    return {"ok": True, "path": found, "via": installed_via, "shots": n,
            "report_ar": (f"✅ اتثبت «متصفح الفحص» ({found}) عن طريق {installed_via} — "
                          f"وأخدت {n} لقطة حقيقية من الواجهة الشغالة كتحقق. "
                          "من دلوقتي مراجعة التصميم اليومية هتفحص بصريًا زي البشر.")}
