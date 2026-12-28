"""ZiMiL v2.3.7 Modular Engine:
- Multi-Step Goal Engine (decomposes big goals across the 13 agents with approval gates)
- Zimil Hub (safe curated Brain Pack marketplace with حارس + غربال security scan & voting)
"""

from __future__ import annotations

import contextlib
import json
import re
import sqlite3
import time
from pathlib import Path
from typing import Any

from zimil.core.privacy_packs import import_brain_pack, redact_secrets_live

_SENSITIVE_STEP_RE = re.compile(
    r"(?:\bpr\b|pull\s*request|push|merge|deploy|publish|delete|drop|remove|rm\s|send|email|post|pay|permission|secret|"
    r"نشر|دمج|حذف|امسح|ارسل|إرسال|ايميل|بريد|دفع|إذن|صلاحية|مفتاح|سيرفر|تشغيل\s*خارجي)",
    re.I,
)

_PACK_DANGER_RE = re.compile(
    r"(?:ignore\s+previous\s+instructions|disregard\s+(?:all|above)|system\s+prompt|rm\s+-rf|curl\s+[^|]+\|\s*(?:ba)?sh|"
    r"wget\s+[^|]+\|\s*(?:ba)?sh|<script|javascript:|onerror=|sudo\s+chmod\s+777|eval\s*\(|exec\s*\()",
    re.I,
)

CURATED_HUB_PACKS: list[dict[str, Any]] = [
    {
        "id": "mobile-repair-eg",
        "title": "حزمة صيانة الموبايلات (مصر)",
        "category": "صيانة موبايلات",
        "summary": "خطوات عملية لفحص البطارية، الشحن، الشاشات، والسوفت وير بأمان.",
        "author": "فريق Zimil",
        "pack_format": "zimil-brain-pack/v1",
        "topic": "mobile",
        "lessons": [
            {
                "kind": "pattern",
                "title": "فحص عطل الشحن بالترتيب قبل تغيير البوردة",
                "root_cause": "كثير من أعطال الشحن سببها تراب في السوكت أو كابل تالف.",
                "fix": "ابدأ بتجربة كابل وأدابتور سليمين -> تنظيف سوكت الشحن بلطف -> قياس السحب بأميتر USB -> فحص فلاتة الشحن ثم آي سي الشحن.",
                "plain_summary": "دايماً ابدأ بالأسهل (الكابل والسوكت) قبل فتح الجهاز أو تغيير قطع غالية.",
                "tags": "mobile repair charging",
            },
            {
                "kind": "pattern",
                "title": "حماية الشاشة أثناء الفك الحراري",
                "root_cause": "الحرارة العالية أو الكارت المعدني يتلف الشاشة أو الفلاتة.",
                "fix": "سخّن الإطار بدرجة متوسطة متوازنة، واستخدم أداة بلاستيكية رفيعة وابتعد عن أماكن الفلاتات.",
                "plain_summary": "حرارة هادية وأداة بلاستيك تحمي الشاشة وتمنع خسائر كبيرة.",
                "tags": "mobile screen repair",
            },
        ],
        "playbooks": [
            {
                "title": "فحص هاتف قبل الشراء أو الصيانة",
                "domain": "mobile",
                "steps": "1) فحص الشاشة واللمس والألوان. 2) اختبار الكاميرات والمايك والسماعة. 3) فحص البطارية والشحن. 4) تجربة الشبكة والواي فاي والبلوتوث. 5) مطابقة السيريال والحالة.",
                "triggers": "فحص موبايل, موبايل مستعمل, قبل الشراء",
            }
        ],
    },
    {
        "id": "python-clean-dev",
        "title": "حزمة برمجة بايثون النظيفة",
        "category": "برمجة",
        "summary": "قواعد كتابة بايثون آمنة، اختبارات بدون تحذيرات، ومنع تسريب الأسرار.",
        "author": "فريق Zimil",
        "pack_format": "zimil-brain-pack/v1",
        "topic": "python",
        "lessons": [
            {
                "kind": "bug",
                "title": "إغلاق اتصالات SQLite باستخدام contextlib.closing",
                "root_cause": "استخدام with sqlite3.connect() ينفّذ commit فقط ولا يغلق الاتصال.",
                "fix": "استخدم with contextlib.closing(sqlite3.connect(path)) as conn: ثم with conn: لتفادي ResourceWarning.",
                "plain_summary": "في بايثون، اتصال SQLite محتاج closing عشان يتقفل فعلاً وما يستهلكش موارد.",
                "tags": "python sqlite bug",
            },
            {
                "kind": "pattern",
                "title": "عزل مسار الضيوف guest عن الأدوات والذاكرة",
                "root_cause": "السماح بأوامر السلاش أو أدوات read_only لمستخدم خارجي يكشف ملفات المشروع.",
                "fix": "امنع slash commands والأدوات و<<LEARN>> صراحةً عندما يكون ctx.source == 'guest'.",
                "plain_summary": "أي حد بيكلم البوت من برّه لازم يشوف إجابات آمنة فقط من غير وصول لملفاتك.",
                "tags": "python security api",
            },
        ],
        "playbooks": [
            {
                "title": "بوابة التحقق قبل أي PR",
                "domain": "dev",
                "steps": "1) فحص py_compile. 2) فحص bash -n للسكربتات. 3) فحص node --check للـ JS. 4) تشغيل الاختبارات بـ -W error::ResourceWarning. 5) فحص gitleaks git --redact.",
                "triggers": "مراجعة كود, اختبار, pr",
            }
        ],
    },
    {
        "id": "marketing-sme-eg",
        "title": "حزمة تسويق المشاريع الصغيرة",
        "category": "تسويق ومبيعات",
        "summary": "أفكار عملية للإعلانات، تسعير واضح، وردود بيع محترمة ومقنعة.",
        "author": "فريق Zimil",
        "pack_format": "zimil-brain-pack/v1",
        "topic": "marketing",
        "lessons": [
            {
                "kind": "pattern",
                "title": "قاعدة العرض الواضح في أول 3 ثوانٍ",
                "root_cause": "الإعلان اللي يبدأ بتفاصيل طويلة بيضيع العميل بسرعة.",
                "fix": "ابدأ بـ (المشكلة + الحل + السعر أو العرض + خطوة واحدة واضحة للتواصل).",
                "plain_summary": "العميل عايز يعرف هتحل مشكلته إزاي وبكام ويكلمك فين في 3 ثواني.",
                "tags": "marketing ads sales",
            }
        ],
        "playbooks": [
            {
                "title": "خطة بوست بيع أسبوعية",
                "domain": "marketing",
                "steps": "1) بوست تعليمي/نصيحة حقيقية. 2) فيديو قبل/بعد. 3) رأي عميل حقيقي. 4) إجابة عن أشهر سؤال. 5) عرض واضح لفترة محددة.",
                "triggers": "خطة تسويق, بوست بيع, سوشيال ميديا",
            }
        ],
    },
    {
        "id": "study-smart-cards",
        "title": "حزمة المذاكرة الذكية والمراجعة",
        "category": "تعليم ومذاكرة",
        "summary": "طرق مثبتة للفهم السريع، التكرار المتباعد، وتجهيز أسئلة الامتحان.",
        "author": "فريق Zimil",
        "pack_format": "zimil-brain-pack/v1",
        "topic": "study",
        "lessons": [
            {
                "kind": "pattern",
                "title": "الاستدعاء النشط أفضل من إعادة القراءة",
                "root_cause": "قراءة الصفحة مرات كتير تدي إحساس وهمي بالفهم.",
                "fix": "اقفل الكتاب واكتب/اشرح أهم 3 أفكار من دماغك، وبعدين راجع اللي نسيته فقط.",
                "plain_summary": "امتحن نفسك وانت بتذاكر بدل ما تقرأ وتعيد — المعلومة هتثبت أسرع بكتير.",
                "tags": "study learning memory",
            }
        ],
        "playbooks": [
            {
                "title": "جلسة مذاكرة 30 دقيقة مركّزة",
                "domain": "study",
                "steps": "1) 20 دقيقة فهم وحل أسئلة بدون موبايل. 2) 5 دقائق تسميع من الذاكرة. 3) 5 دقائق راحة قصيرة.",
                "triggers": "مذاكرة, امتحان, مراجعة",
            }
        ],
    },
    {
        "id": "budget-home-plan",
        "title": "حزمة الميزانية وتنظيم البيت",
        "category": "ميزانية وحياة يومية",
        "summary": "تنظيم المصاريف الشهرية بوضوح وحماية الطوارئ (توعية عامة غير استثمارية).",
        "author": "فريق Zimil",
        "pack_format": "zimil-brain-pack/v1",
        "topic": "budget",
        "lessons": [
            {
                "kind": "pattern",
                "title": "فصل مصاريف الأساسيات عن المتغير والادخار",
                "root_cause": "خلط الفواتير الثابتة بالمصاريف اليومية يسبب نفاد المرتب بدري.",
                "fix": "قسّم الدخل أول ما يوصل لـ 3 خانات: أساسيات ثابتة، مصاريف يومية مرنة، ومبلغ طوارئ صغير محفوظ لوحده.",
                "plain_summary": "لما تقسم الفلوس من أول يوم في الشهر، هتعرف بالظبط تصرف كام براحتك.",
                "tags": "budget finance daily",
            }
        ],
        "playbooks": [
            {
                "title": "مراجعة مصاريف آخر الأسبوع",
                "domain": "budget",
                "steps": "1) سجل أعلى 5 مصاريف الأسبوع ده. 2) علم على المصاريف اللي كان ممكن تتأجل. 3) حدد سقف الأسبوع الجاي.",
                "triggers": "ميزانية, مصاريف, توفير",
            }
        ],
    },
]


def _ensure_tables(db_path: Path) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        with conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS goal_plans (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    owner_id TEXT NOT NULL DEFAULT 'owner',
                    goal_text TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'active',
                    steps_json TEXT NOT NULL,
                    created_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS hub_votes (
                    pack_id TEXT NOT NULL,
                    user_id TEXT NOT NULL,
                    created_at INTEGER NOT NULL,
                    PRIMARY KEY (pack_id, user_id)
                )
                """
            )


def _pick_agent_for_step(step_text: str, idx: int) -> str:
    low = (step_text or "").lower()
    if any(k in low for k in ("بحث", "ابحث", "منافس", "مصادر", "search", "research")):
        return "فتّاش"
    if any(k in low for k in ("كود", "موقع", "صفحة", "صمم", "ابني", "ملف", "برمج", "code", "build", "api")):
        return "خوارزمي"
    if any(k in low for k in ("اختبر", "اختبار", "سرعة", "جودة", "test", "bench")):
        return "مختبرجي"
    if any(k in low for k in ("أمان", "حماية", "فحص", "اسرار", "ثغرة", "security", "audit", "secret")):
        return "حارس"
    if any(k in low for k in ("مراجعة", "راجع", "دقق", "review", "check")):
        return "مرصاد"
    if any(k in low for k in ("pr", "ربط", "تليجرام", "جيت", "نشر", "github", "deploy", "webhook")):
        return "جسر"
    if any(k in low for k in ("صورة", "فيديو", "تصميم", "لوجو", "image", "video")):
        return "رسّام"
    if any(k in low for k in ("احفظ", "ذاكرة", "لخص", "تنظيم", "save", "memory")):
        return "ذات نفسي"
    return "القبطان" if idx == 0 else "مرصاد"


def _decompose_goal(goal_text: str) -> list[dict[str, Any]]:
    raw = str(goal_text or "").strip()
    parts = [p.strip(" .،,-") for p in re.split(r"\s*(?:\+|;|ثم|وبعدين|\nthen\n|\bthen\b|\n)\s*", raw) if p.strip(" .،,-")]
    if len(parts) < 2:
        parts = [
            f"تحليل الهدف وجمع المتطلبات: {raw[:90]}",
            f"البحث والتخطيط الفني: {raw[:90]}",
            f"التنفيذ وبناء المخرجات: {raw[:90]}",
            "مراجعة ثلاثية + اختبارات الجودة والأمان قبل التسليم",
        ]
    steps: list[dict[str, Any]] = []
    for i, text in enumerate(parts[:8]):
        steps.append(
            {
                "index": i,
                "title": text[:180],
                "agent": _pick_agent_for_step(text, i),
                "requires_approval": bool(_SENSITIVE_STEP_RE.search(text)),
                "status": "pending",
                "note": "",
            }
        )
    return steps


def _row_to_goal(row: tuple[Any, ...]) -> dict[str, Any]:
    steps = json.loads(row[4] or "[]")
    done = sum(1 for s in steps if s.get("status") == "done")
    total = max(1, len(steps))
    return {
        "id": row[0],
        "owner_id": row[1],
        "goal_text": row[2],
        "status": row[3],
        "steps": steps,
        "done_steps": done,
        "total_steps": len(steps),
        "progress_pct": int(round((done / total) * 100)),
        "created_at": row[5],
        "updated_at": row[6],
    }


def create_goal_plan(db_path: Path, goal_text: str, owner_id: str = "owner") -> dict[str, Any]:
    """Create a multi-step agent goal plan with automatic sensitive-step approval gates."""
    txt = str(goal_text or "").strip()
    if len(txt) < 4:
        raise ValueError("اكتب الهدف بوضوح (4 حروف على الأقل).")
    if len(txt) > 500:
        raise ValueError("الهدف طويل جداً (الحد الأقصى 500 حرف).")
    _ensure_tables(db_path)
    steps = _decompose_goal(txt)
    now = int(time.time())
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        with conn:
            cur = conn.execute(
                "INSERT INTO goal_plans (owner_id, goal_text, status, steps_json, created_at, updated_at) VALUES (?, ?, 'active', ?, ?, ?)",
                (str(owner_id or "owner"), txt, json.dumps(steps, ensure_ascii=False), now, now),
            )
            gid = int(cur.lastrowid)
            row = conn.execute(
                "SELECT id, owner_id, goal_text, status, steps_json, created_at, updated_at FROM goal_plans WHERE id = ?",
                (gid,),
            ).fetchone()
    return _row_to_goal(row)


def list_goal_plans(db_path: Path, limit: int = 20) -> list[dict[str, Any]]:
    _ensure_tables(db_path)
    lim = max(1, min(100, int(limit)))
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        rows = conn.execute(
            "SELECT id, owner_id, goal_text, status, steps_json, created_at, updated_at FROM goal_plans ORDER BY updated_at DESC, id DESC LIMIT ?",
            (lim,),
        ).fetchall()
    return [_row_to_goal(r) for r in rows]


def advance_goal_step(db_path: Path, goal_id: int, approve: bool = False, note: str = "") -> dict[str, Any]:
    """Advance the next pending step; pauses at sensitive gates unless approve=True."""
    _ensure_tables(db_path)
    now = int(time.time())
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        row = conn.execute(
            "SELECT id, owner_id, goal_text, status, steps_json, created_at, updated_at FROM goal_plans WHERE id = ?",
            (int(goal_id),),
        ).fetchone()
        if not row:
            raise ValueError("الخطة غير موجودة.")
        steps = json.loads(row[4] or "[]")
        target = next((s for s in steps if s.get("status") in ("pending", "awaiting_approval")), None)
        if target is None:
            return {"ok": True, "completed": True, "awaiting_approval": False, "goal": _row_to_goal(row)}
        if target.get("requires_approval") and not approve:
            target["status"] = "awaiting_approval"
            with conn:
                conn.execute(
                    "UPDATE goal_plans SET status = 'awaiting_approval', steps_json = ?, updated_at = ? WHERE id = ?",
                    (json.dumps(steps, ensure_ascii=False), now, int(goal_id)),
                )
            updated = conn.execute(
                "SELECT id, owner_id, goal_text, status, steps_json, created_at, updated_at FROM goal_plans WHERE id = ?",
                (int(goal_id),),
            ).fetchone()
            return {
                "ok": True,
                "awaiting_approval": True,
                "blocked_step": target,
                "message": f"خطوة حساسة ({target['agent']}): بانتظار موافقتك قبل التنفيذ.",
                "goal": _row_to_goal(updated),
            }
        target["status"] = "done"
        if note:
            target["note"] = str(note)[:200]
        remaining = any(s.get("status") in ("pending", "awaiting_approval") for s in steps)
        new_status = "active" if remaining else "done"
        with conn:
            conn.execute(
                "UPDATE goal_plans SET status = ?, steps_json = ?, updated_at = ? WHERE id = ?",
                (new_status, json.dumps(steps, ensure_ascii=False), now, int(goal_id)),
            )
        updated = conn.execute(
            "SELECT id, owner_id, goal_text, status, steps_json, created_at, updated_at FROM goal_plans WHERE id = ?",
            (int(goal_id),),
        ).fetchone()
    return {"ok": True, "awaiting_approval": False, "completed": not remaining, "goal": _row_to_goal(updated)}


def delete_goal_plan(db_path: Path, goal_id: int) -> bool:
    _ensure_tables(db_path)
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        with conn:
            cur = conn.execute("DELETE FROM goal_plans WHERE id = ?", (int(goal_id),))
            return cur.rowcount > 0


def scan_brain_pack_safety(pack: dict[str, Any]) -> dict[str, Any]:
    """Security review by حارس & غربال before installing any Brain Pack."""
    findings: list[str] = []
    if not isinstance(pack, dict) or pack.get("pack_format") != "zimil-brain-pack/v1":
        return {"safe": False, "reviewer": "حارس + غربال", "findings": ["صيغة الحزمة غير صالحة (المطلوب zimil-brain-pack/v1)."]}
    for section, fields in (
        ("lessons", ("title", "root_cause", "fix", "plain_summary", "tags")),
        ("playbooks", ("title", "steps", "triggers")),
    ):
        for i, item in enumerate(pack.get(section) or []):
            if not isinstance(item, dict):
                findings.append(f"عنصر غير صالح في {section}[{i}]")
                continue
            blob = " ".join(str(item.get(f) or "") for f in fields)
            if _PACK_DANGER_RE.search(blob):
                findings.append(f"تم رصد نمط خطير/حقن أوامر في {section}[{i}]")
            _, red_counts = redact_secrets_live(blob)
            if red_counts.get("api_key") or red_counts.get("bearer"):
                findings.append(f"تم رصد مفتاح API/توكن مسرّب داخل {section}[{i}]")
    return {
        "safe": len(findings) == 0,
        "reviewer": "حارس + غربال",
        "findings": findings,
    }


def list_hub_packs(db_path: Path, user_id: str = "owner") -> list[dict[str, Any]]:
    _ensure_tables(db_path)
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        vote_rows = conn.execute("SELECT pack_id, COUNT(*) FROM hub_votes GROUP BY pack_id").fetchall()
        my_rows = conn.execute("SELECT pack_id FROM hub_votes WHERE user_id = ?", (str(user_id or "owner"),)).fetchall()
    counts = {r[0]: int(r[1]) for r in vote_rows}
    mine = {r[0] for r in my_rows}
    items: list[dict[str, Any]] = []
    for p in CURATED_HUB_PACKS:
        scan = scan_brain_pack_safety(p)
        items.append(
            {
                "id": p["id"],
                "title": p["title"],
                "category": p["category"],
                "summary": p["summary"],
                "author": p["author"],
                "topic": p["topic"],
                "lessons_count": len(p["lessons"]),
                "playbooks_count": len(p["playbooks"]),
                "votes": counts.get(p["id"], 0),
                "voted": p["id"] in mine,
                "safety": scan,
            }
        )
    items.sort(key=lambda x: (-x["votes"], x["title"]))
    return items


def vote_hub_pack(db_path: Path, pack_id: str, user_id: str = "owner") -> dict[str, Any]:
    _ensure_tables(db_path)
    pid = str(pack_id or "").strip()
    if not any(p["id"] == pid for p in CURATED_HUB_PACKS):
        raise ValueError("الحزمة غير موجودة في Zimil Hub.")
    uid = str(user_id or "owner")
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        with conn:
            exists = conn.execute("SELECT 1 FROM hub_votes WHERE pack_id = ? AND user_id = ?", (pid, uid)).fetchone()
            if exists:
                conn.execute("DELETE FROM hub_votes WHERE pack_id = ? AND user_id = ?", (pid, uid))
                voted = False
            else:
                conn.execute("INSERT INTO hub_votes (pack_id, user_id, created_at) VALUES (?, ?, ?)", (pid, uid, int(time.time())))
                voted = True
            cnt = conn.execute("SELECT COUNT(*) FROM hub_votes WHERE pack_id = ?", (pid,)).fetchone()[0]
    return {"ok": True, "pack_id": pid, "voted": voted, "votes": int(cnt)}


def install_hub_pack(memory_store: Any, db_path: Path, pack_id: str) -> dict[str, Any]:
    pid = str(pack_id or "").strip()
    pack = next((p for p in CURATED_HUB_PACKS if p["id"] == pid), None)
    if pack is None:
        raise ValueError("الحزمة غير موجودة في Zimil Hub.")
    scan = scan_brain_pack_safety(pack)
    if not scan["safe"]:
        raise ValueError("تم رفض الحزمة بواسطة حارس + غربال: " + " | ".join(scan["findings"]))
    res = import_brain_pack(memory_store, db_path, pack)
    return {**res, "pack_id": pid, "safety": scan}
