"""Record 31: tool lifecycle catalog for the bridge (owner panel).

available -> not installed yet, with the COMPLETE command (download+install+link)
installed -> present on this device (auto-detected), listed with its uses
problems  -> probe failures / known install pitfalls with the fix

Facts encoded (verified on Fahd's Termux):
- ``pkg install`` is device-side (Termux packages).
- ``git clone`` alone does NOT mean installed/linked.
- Vendored library files under ui/ travel with ``dooz update``.
- Heavyweight browser automation (playwright/chromium) runs in GitHub
  Actions (ui-shots workflow) instead of on the phone.
"""

from __future__ import annotations

import importlib.util
import shutil
from typing import Any

_EXTERNALS: list[dict[str, Any]] = [
    {
        "id": "poppler", "kind": "binary", "probe": "pdftotext", "pkg": "poppler",
        "uses_ar": "قراءة ملفات PDF واستخراج نصها (أداة الملفات والمستندات)",
        "install_cmd": "pkg install -y poppler",
    },
    {
        "id": "imagemagick", "kind": "binary", "probe": "convert", "pkg": "imagemagick",
        "uses_ar": "معالجة الصور والتحويل بين الصيغ (أداة الصور)",
        "install_cmd": "pkg install -y imagemagick",
    },
    {
        "id": "ffmpeg", "kind": "binary", "probe": "ffmpeg", "pkg": "ffmpeg",
        "uses_ar": "معالجة الصوت والفيديو (أداة الوسائط)",
        "install_cmd": "pkg install -y ffmpeg",
    },
    {
        "id": "tesseract", "kind": "binary", "probe": "tesseract", "pkg": "tesseract",
        "uses_ar": "قراءة النص من الصور OCR",
        "install_cmd": "pkg install -y tesseract",
    },
    {
        "id": "numpy", "kind": "module", "probe": "numpy", "pkg": "numpy",
        "uses_ar": "تحليل أرقام الصوت (البصمة) والصور",
        "install_cmd": "pip install numpy",
    },
    {
        "id": "git", "kind": "binary", "probe": "git", "pkg": "git",
        "uses_ar": "التعامل مع مستودعات GitHub والتحديثات",
        "install_cmd": "pkg install -y git",
    },
]

_KNOWN_PROBLEMS: list[dict[str, str]] = [
    {
        "id": "playwright-browser",
        "problem_ar": "متصفح الاختبار الآلي (playwright/chromium) تقيل على Termux وبيفشل تنزيله في بيئات مقيدة.",
        "solution_ar": "الاختبار البصري بيشتغل في GitHub Actions (وورك فلو ui-shots): زميل بيجرّب واجهتك خبطة بخبطة ويرجعلك باللقطات والتقرير من غير ما تحمّل متصفح على التليفون.",
    },
    {
        "id": "git-clone-not-installed",
        "problem_ar": "استنساخ مستودع بـ git clone لوحده مش معناه إن الأداة اتثبتت أو اتربطت.",
        "solution_ar": "بعد الاستنساخ شغّل تثبيت المكتبة واربطها بالمشروع (pip install -e . أو إضافتها لمسار الاستيراد)، وبعدين حدّث كتالوج الأدوات من هنا عشان يتأكد تلقائياً.",
    },
]


def _probe(item: dict[str, Any]) -> tuple[bool, str]:
    try:
        if item.get("kind") == "binary":
            found = shutil.which(str(item.get("probe") or ""))
            return bool(found), found or ""
        spec = importlib.util.find_spec(str(item.get("probe") or ""))
        return spec is not None, ""
    except Exception as exc:  # pragma: no cover - defensive
        return False, f"probe_error: {exc}"


def build_catalog(builtin_tools: list[dict[str, Any]] | None) -> dict[str, Any]:
    """Group every known tool by lifecycle state (owner bridge view)."""
    installed: list[dict[str, Any]] = []
    available: list[dict[str, Any]] = []
    problems: list[dict[str, str]] = [dict(p) for p in _KNOWN_PROBLEMS]
    for t in builtin_tools or []:
        if not isinstance(t, dict):
            continue
        name = str(t.get("name") or t.get("id") or "").strip()
        if not name:
            continue
        installed.append(
            {
                "id": name,
                "title_ar": str(t.get("title_ar") or t.get("title") or t.get("summary") or name),
                "uses_ar": str(t.get("description") or t.get("summary") or ""),
                "kind": "builtin",
            }
        )
    for item in _EXTERNALS:
        ok, detail = _probe(item)
        entry = dict(item)
        if ok:
            installed.append(entry)
        else:
            available.append(entry)
            if detail.startswith("probe_error"):
                problems.append(
                    {
                        "id": str(item["id"]),
                        "problem_ar": f"تعذر فحص أداة {item['id']} على الجهاز: {detail}",
                        "solution_ar": (
                            "شغّل الأمر التالي في Termux ثم حدّث الصفحة: "
                            f"{item['install_cmd']}"
                        ),
                    }
                )
    return {
        "installed": installed,
        "available": available,
        "problems": problems,
        "installed_count": len(installed),
        "available_count": len(available),
        "problems_count": len(problems),
    }
