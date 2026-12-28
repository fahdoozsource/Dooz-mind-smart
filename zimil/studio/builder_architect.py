"""ZiMiL v2.4.2 Dedicated Builder Agent Brain & Tool-Request Engine (`builder_architect.py`).

Owned by: **بنّاء (`builder`)** — Office of Full Apps, Games, Websites & Desktop Programs (15th agent).
NOTE: Intentionally separate from `builder_studio.py` (kept untouched per owner's request until reviewed!).

Gives ZiMiL a dedicated **Builder Mode (`بناء`)** that:
1) Selects the best modern, free, open-source stack for any target:
   - `website`     (landing / store / dashboard / SaaS — HTML5 / Vite / Tailwind / Cloudflare Pages)
   - `mobile_app`  (Android / iOS / PWA — Capacitor / Kotlin Compose / Flutter via GitHub Actions)
   - `desktop_app` (Windows / macOS / Linux — Tauri / Python Tk / PySide6)
   - `game`        (2D / 3D Games — Phaser 3 / Three.js / Godot 4 — 100% MIT, zero royalty)
2) Detects which builder tools are installed vs missing right now on this machine.
3) **Proactively queues missing or future-needed trusted tools** into `agent_arena.py`'s
   OWNER-only approval queue (asks with benefit, free alternative & exact install cmd — NEVER silent!).
4) Produces a strict, modern production prompt so connected LLMs output REAL, complete,
   high-quality code (no placeholders or `// TODO` shortcuts!).
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

BUILDER_STACKS: dict[str, dict[str, Any]] = {
    "website": {
        "label": "موقع ويب حديث ومتجاوب",
        "recommended_stack": ["HTML5 + Modern CSS Grid/Flex", "Vite + Tailwind CSS", "Vanilla JS / React", "Cloudflare Pages (مجاني)"],
        "free_hosting": "Cloudflare Pages أو GitHub Pages ($0)",
        "required_bins": ("node", "npm", "git"),
        "optional_tools": (
            {
                "tool_name": "Node.js LTS + npm",
                "why": "تشغيل وبناء مواقع Vite وTailwind وReact الحديثة بسرعة عالية.",
                "free_alt": "HTML5/CSS/JS نقي بدون build step (يعمل فوراً).",
                "install_cmd": "pkg install -y nodejs-lts",
            },
            {
                "tool_name": "esbuild",
                "why": "تجميع وضغط ملفات المواقع بسرعة فائقة وبأقل استهلاك RAM.",
                "free_alt": "ملفات JS/CSS منظمة مباشرة بدون bundler.",
                "install_cmd": "npm install -g esbuild",
            },
        ),
        "device_note": "خفيف جداً ويعمل بسلاسة على أي هاتف أو متصفح.",
    },
    "mobile_app": {
        "label": "تطبيق موبايل (Android / PWA)",
        "recommended_stack": ["PWA (يعمل فوراً أوفلاين)", "Capacitor 6 (Android APK عبر GitHub Actions)", "Kotlin + Jetpack Compose (للأداء الأعلى)"],
        "free_hosting": "بناء APK مجاني عبر GitHub Actions + Releases",
        "required_bins": ("node", "git", "gh"),
        "optional_tools": (
            {
                "tool_name": "gh (GitHub CLI)",
                "why": "إطلاق بناء تطبيق Android APK تلقائياً عبر GitHub Actions بدون تحميل على الهاتف.",
                "free_alt": "تشغيل Build من متصفح GitHub Actions مباشرة.",
                "install_cmd": "pkg install -y gh",
            },
            {
                "tool_name": "Capacitor CLI",
                "why": "تحويل أي واجهة ويب حديثة لتطبيق Android/iOS حقيقي مع إشعارات وصوت وكاميرا.",
                "free_alt": "PWA مثبتة مباشرة من المتصفح.",
                "install_cmd": "npm install --save-dev @capacitor/core @capacitor/cli",
            },
        ),
        "device_note": "التجميع الثقيل يتم على GitHub Actions السحابي المجاني لحماية بطارية ورام هاتفك.",
    },
    "desktop_app": {
        "label": "برنامج كمبيوتر (Windows / Linux / macOS)",
        "recommended_stack": ["Python + Tkinter (مدمج مجاني)", "Tauri 2 (Rust + Web, حجم خفيف جداً)", "PySide6 (واجهات احترافية)"],
        "free_hosting": "إصدار ملفات exe/AppImage مجاناً عبر GitHub Releases",
        "required_bins": ("python3", "git"),
        "optional_tools": (
            {
                "tool_name": "Tauri 2 (GitHub Actions)",
                "why": "بناء برامج كمبيوتر عصرية أصغر 10× من Electron وأسرع وأقل رام.",
                "free_alt": "تطبيق ويب PWA يعمل على الكمبيوتر والهاتف من نفس الكود.",
                "install_cmd": "# يُبنى عبر GitHub Actions workflow لتفادي تحميل Rust على Termux",
            },
        ),
        "device_note": "ملاحظة صادقة: تجميع exe/dmg يتم على GitHub Actions السحابي وليس داخل Termux.",
    },
    "game": {
        "label": "لعبة 2D / 3D احترافية",
        "recommended_stack": ["HTML5 Canvas / Phaser 3 (2D سريعة باللمس)", "Three.js (3D بالمتصفح)", "Godot 4 (ألعاب 2D/3D كاملة مجانية MIT بدون عمولة)"],
        "free_hosting": "itch.io أو GitHub Pages أو تصدير APK عبر GitHub Actions",
        "required_bins": ("node", "git"),
        "optional_tools": (
            {
                "tool_name": "Phaser 3 (MIT)",
                "why": "أفضل محرك ألعاب 2D للموبايل والمتصفح (فيزياء، صوت، أنيميشن) بدون أي رسوم.",
                "free_alt": "HTML5 Canvas 2D نقي (صفر حجم إضافي).",
                "install_cmd": "npm install phaser",
            },
            {
                "tool_name": "Godot 4 (Desktop / CI)",
                "why": "محرك ألعاب 2D/3D عالمي مجاني بالكامل لتصدير Android وPC بدون أي نسبة مبيعات.",
                "free_alt": "Phaser 3 / Three.js في المتصفح.",
                "install_cmd": "# تحميل من godotengine.org أو GitHub godotengine/godot (على PC أو CI)",
            },
        ),
        "device_note": "ألعاب الويب 2D/3D تعمل فوراً على الهاتف؛ ألعاب Godot 4 الثقيلة تُطوَّر على PC/CI.",
    },
}


def _norm_target(target: str) -> str:
    low = str(target or "").strip().lower()
    if any(w in low for w in ("game", "لعب", "2d", "3d", "phaser", "godot")):
        return "game"
    if any(w in low for w in ("desktop", "pc", "كمبيوتر", "ويندوز", "exe", "tauri", "برنامج")):
        return "desktop_app"
    if any(w in low for w in ("mobile", "android", "apk", "ios", "هاتف", "موبايل", "تطبيق")):
        return "mobile_app"
    return "website"


def inspect_builder_tools(target: str = "website") -> dict[str, Any]:
    """Check installed vs missing builder tools for a given target."""
    t_key = _norm_target(target)
    meta = BUILDER_STACKS[t_key]
    bins = {b: bool(shutil.which(b)) for b in meta["required_bins"]}
    missing = [b for b, ok in bins.items() if not ok]
    return {
        "ok": True,
        "target": t_key,
        "label": meta["label"],
        "recommended_stack": meta["recommended_stack"],
        "free_hosting": meta["free_hosting"],
        "device_note": meta["device_note"],
        "binary_status": bins,
        "missing_bins": missing,
        "suggested_tools": list(meta["optional_tools"]),
    }


def request_missing_builder_tools(db_path: Path, target: str = "website", extra_tool: dict[str, str] | None = None) -> dict[str, Any]:
    """Queue missing or future-needed tools inside OWNER's `agent_arena.py` approval inbox (never auto-install!)."""
    from zimil.brain.agent_arena import submit_tool_request

    info = inspect_builder_tools(target)
    queued: list[dict[str, Any]] = []
    candidates = list(info["suggested_tools"])
    if extra_tool and extra_tool.get("tool_name") and extra_tool.get("why"):
        candidates.append(extra_tool)

    for c in candidates:
        # Only queue tools not already clearly present as a matching binary name
        t_low = c["tool_name"].lower()
        if "node.js" in t_low and info["binary_status"].get("node"):
            continue
        if "gh " in t_low and info["binary_status"].get("gh"):
            continue
        try:
            res = submit_tool_request(
                db_path,
                "builder",
                c["tool_name"],
                f"[{info['label']}] {c['why']}",
                free_alt=c.get("free_alt", ""),
                install_cmd=c.get("install_cmd", ""),
            )
            queued.append(res)
        except Exception:
            continue

    return {
        "ok": True,
        "agent": "بنّاء (builder)",
        "target": info["target"],
        "queued_count": len(queued),
        "queued": queued,
        "note": "تم إرسال طلبات الأدوات لصندوق موافقة المالك فقط — لن يتم تثبيت أي أداة تلقائياً بدون موافقتك.",
    }


def build_agent_prompt(goal: str, target: str = "website") -> dict[str, Any]:
    """Build the specialized AI prompt + architecture plan for `بنّاء` mode."""
    info = inspect_builder_tools(target)
    g = str(goal or "").strip() or info["label"]
    stack_txt = " + ".join(info["recommended_stack"])
    prompt = (
        f"أنت الوكيل المتخصص `بنّاء` داخل ZiMiL — مهندس بناء {info['label']} احترافي ومحدّث.\n"
        f"المطلوب: {g}\n"
        f"التقنيات المفضّلة (مجانية وموثوقة): {stack_txt}\n"
        "قواعد صارمة:\n"
        "1) سلّم كوداً كاملاً، حديثاً، متجاوباً مع الموبايل والكمبيوتر، بدون أي اختصارات أو TODO.\n"
        "2) راعِ تجربة مستخدم راقية، أداء سريع للأجهزة الضعيفة والقوية، وحماية أساسية ضد XSS.\n"
        "3) لو المشروع محتاج أداة خارجية ناقصة: اذكر اسمها ومصدرها الرسمي وسبب الاحتياج والبديل المجاني، واطلب موافقة المالك أولاً.\n"
        "4) اختتم بخطوات التشغيل والاختبار والتحقق من الجودة."
    )
    return {
        "ok": True,
        "agent": "بنّاء (builder)",
        "reviewer": "مرصاد (watcher) + مختبرجي (tester)",
        **info,
        "specialized_prompt": prompt,
    }


def generate_smart_build(
    router: Any,
    goal: str,
    target: str = "website",
    ctx: Any = None,
) -> dict[str, Any]:
    """Run `بنّاء` through ZiMiL's real connected LLM + automatic code syntax self-test!"""
    from zimil.brain.agents import auto_selftest_code_blocks

    plan = build_agent_prompt(goal, target=target)
    if router is None:
        return {**plan, "generated": False, "source": "offline-plan", "reply": "", "selftest": {"checked": 0, "ok": True}}

    res = router.generate(
        [{"role": "user", "content": plan["specialized_prompt"]}],
        plan["specialized_prompt"],
        ctx,
        allow_cache=False,
    )
    reply = str(res.get("reply") or "").strip()
    src = str(res.get("source") or res.get("model") or "local")
    st = auto_selftest_code_blocks(reply)
    return {
        **plan,
        "generated": bool(reply and src != "demo-local"),
        "source": src,
        "reply": reply,
        "selftest": st,
    }
