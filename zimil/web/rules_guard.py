"""Record 32: owner's standing rules store + user reports store.

Rules: the owner dictates rules in his own words (teach-back in the private
owner chat), confirms, and they are saved here grouped by category so
every rule sits with its kind. The الظابط (rules officer agent) reviews
all agents against them; the active block is injected into ZiMiL's
system prompt (internal — never quoted to users).

Reports: any logged-in user can flag a problem on any ZiMiL reply
(text / photo / video <= 5 min / voice note); the owner reviews them in
the control panel.
"""

from __future__ import annotations

import contextlib
import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

_LOCK = threading.Lock()

RULE_CATEGORIES: list[str] = [
    "القواعد والانضباط",
    "الردود والأخطاء",
    "الأمان والخصوصية",
    "الذاكرة والتعلم",
    "الأدوات والتثبيت",
    "الصوت والبصمة",
    "الواجهة والتصميم",
    "عام",
]

_CATEGORY_HINTS: list[tuple[str, tuple[str, ...]]] = [
    ("الردود والأخطاء", ("رد", "غلط", "خطأ", "أخطاء", "نص مشوه", "إملاء", "ترجمة", "أسلوب الرد")),
    ("الأمان والخصوصية", ("أمان", "امان", "خصوصية", "مفتاح", "توكن", "باسورد", "كلمة مرور", "سرّي", "سري")),
    ("الذاكرة والتعلم", ("ذاكرة", "درس", "تعلم", "اتعلم", "افتكر", "تذكر", "حفظ", "بوابة")),
    ("الأدوات والتثبيت", ("أداة", "ادوات", "تثبيت", "install", "github", "termux", "ترمكس", "بايثون", "حزمة")),
    ("الصوت والبصمة", ("صوت", "بصمة", "فويس", "مايك", "نبرة", "تكلم", "اتكلم", "اسمع")),
    ("الواجهة والتصميم", ("واجهة", "تصميم", "زر", "زرار", "شكل", "مكان", "صفحة", "لون", "أفاتار", "مجسم")),
    ("القواعد والانضباط", ("قاعدة", "قواعد", "وكيل", "وكلاء", "مراجعة", "انضباط", "ظابط", "التزام", "ممنوع")),
]


def suggest_category(text: str) -> str:
    low = str(text or "")
    for cat, words in _CATEGORY_HINTS:
        if any(w in low for w in words):
            return cat
    return "عام"


def evaluate_rule_quality(rule: dict[str, Any]) -> dict[str, Any]:
    """Record 35 (owner rule audit): deterministic per-rule evaluation —
    importance/usefulness/clarity/confidence percentages + problems +
    recommendation. Never auto-acts; the owner decides."""
    body = str(rule.get("body") or "")
    title = str(rule.get("title") or "")
    category = str(rule.get("category") or "")
    audience = str(rule.get("audience") or "")
    applies = str(rule.get("applies_to") or "")
    strict_hits = sum(body.count(w) for w in ("ممنوع", "صارمة", "أبداً", "لازم", "دايماً", "إلا"))
    clarity = 30
    if len(body) >= 160:
        clarity += 30
    elif len(body) >= 80:
        clarity += 20
    elif len(body) >= 40:
        clarity += 10
    if title:
        clarity += 15
    if category:
        clarity += 10
    if applies and applies != "all":
        clarity += 5
    clarity = int(max(0, min(100, clarity)))
    importance = int(max(0, min(100, 35 + min(35, strict_hits * 6) + (15 if audience == "owner" else 8) + (10 if "صارمة" in title else 0))))
    usefulness = int(max(0, min(100, round(clarity * 0.6 + importance * 0.4))))
    confidence = 55
    if title and category and audience:
        confidence += 25
    if len(body) >= 120:
        confidence += 15
    confidence = int(max(0, min(100, confidence)))
    problems: list[str] = []
    if not title:
        problems.append("من غير عنوان واضح — الفحص والتعديل أصعب.")
    if len(body) < 60:
        problems.append("النص قصير أوي — تفاصيله ناقصة وممكن تُفهم غلط.")
    if not category:
        problems.append("من غير تصنيف — مش هتظهر في مكانها المنظم.")
    if not audience:
        problems.append("الجمهور مش محدد (للمالك بس ولا للجميع؟) — لازم يتحسم من المالك.")
    if strict_hits == 0:
        problems.append("مفيش صياغة حازمة (ممنوع/لازم/أبداً) — قوتها الإلزامية أقل.")
    if problems:
        recommendation = "راجع المشكلات دي وعدّل القاعدة من مكتب القواعد، وبعدين دوس «🔁 خلّي زميل يحفظها تاني»."
    else:
        recommendation = "قاعدة سليمة ومتوازنة — يُحتفظ بها كما هي."
    # Record 38: the owner's five-round strict audit rides along with every
    # rule evaluation (clarity / conflicts / evidence / benefit / safety).
    try:
        from zimil.core.audit5 import five_round_audit

        audit5 = five_round_audit(
            "rule", title, body, audience=audience or "owner",
            created_at=float(rule.get("created_at") or 0) or None,
        )
    except Exception:
        audit5 = None
    return {
        "role": f"قاعدة — {category or 'بدون تصنيف'}",
        "importance_pct": importance,
        "usefulness_pct": usefulness,
        "clarity_pct": clarity,
        "confidence_pct": confidence,
        "problems": problems,
        "recommendation": recommendation,
        "five_rounds": audit5,
    }


def _connect(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path), timeout=10.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


class RulesStore:
    """Owner standing rules, grouped by category (Record 32)."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self._ensure()

    def _ensure(self) -> None:
        with _LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS owner_rules (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        title TEXT NOT NULL DEFAULT '',
                        body TEXT NOT NULL,
                        category TEXT NOT NULL DEFAULT 'عام',
                        applies_to TEXT NOT NULL DEFAULT 'all',
                        status TEXT NOT NULL DEFAULT 'active',
                        source TEXT NOT NULL DEFAULT 'owner',
                        audience TEXT NOT NULL DEFAULT 'owner',
                        attest_count INTEGER NOT NULL DEFAULT 0,
                        attest_done INTEGER NOT NULL DEFAULT 0,
                        created_at REAL NOT NULL,
                        updated_at REAL NOT NULL
                    )
                    """
                )
                _cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(owner_rules)").fetchall()}
                if "audience" not in _cols:
                    conn.execute("ALTER TABLE owner_rules ADD COLUMN audience TEXT NOT NULL DEFAULT 'owner'")
                # Record 39 seven-fold attestation columns.
                if "attest_count" not in _cols:
                    conn.execute("ALTER TABLE owner_rules ADD COLUMN attest_count INTEGER NOT NULL DEFAULT 0")
                if "attest_done" not in _cols:
                    conn.execute("ALTER TABLE owner_rules ADD COLUMN attest_done INTEGER NOT NULL DEFAULT 0")
                conn.commit()

    def create(
        self,
        body: str,
        *,
        title: str = "",
        category: str = "",
        applies_to: str = "all",
        source: str = "owner",
        audience: str = "owner",
    ) -> dict[str, Any]:
        text = (body or "").strip()
        if len(text) < 3:
            raise ValueError("نص القاعدة قصير جداً.")
        cat = category if category in RULE_CATEGORIES else suggest_category(text)
        ttl = (title or "").strip() or text.split("\n")[0][:60]
        aud = str(audience or "owner").strip()
        if aud not in ("owner", "all"):
            aud = "owner"
        now = time.time()
        with _LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                cur = conn.execute(
                    "INSERT INTO owner_rules (title, body, category, applies_to, status, source, audience, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, 'active', ?, ?, ?, ?)",
                    (ttl, text, cat, applies_to or "all", source, aud, now, now),
                )
                conn.commit()
                rid = int(cur.lastrowid or 0)
        return self.get(rid) or {}

    def get(self, rule_id: int) -> dict[str, Any] | None:
        with _LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                row = conn.execute("SELECT * FROM owner_rules WHERE id = ?", (rule_id,)).fetchone()
        return dict(row) if row else None

    def list_rules(self, *, include_deleted: bool = False) -> list[dict[str, Any]]:
        sql = "SELECT * FROM owner_rules"
        if not include_deleted:
            sql += " WHERE status != 'deleted'"
        sql += " ORDER BY category, id"
        with _LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                rows = conn.execute(sql).fetchall()
        return [dict(r) for r in rows]

    def list_grouped(self) -> dict[str, list[dict[str, Any]]]:
        grouped: dict[str, list[dict[str, Any]]] = {c: [] for c in RULE_CATEGORIES}
        for r in self.list_rules():
            grouped.setdefault(str(r.get("category") or "عام"), []).append(r)
        return {k: v for k, v in grouped.items() if v}

    def update(self, rule_id: int, **fields: Any) -> dict[str, Any] | None:
        allowed = {"title", "body", "category", "applies_to", "status", "audience"}
        patch = {k: v for k, v in fields.items() if k in allowed and v is not None}
        if not patch:
            return self.get(rule_id)
        if "audience" in patch and str(patch["audience"]) not in ("owner", "all"):
            patch["audience"] = "owner"
        if "category" in patch and patch["category"] not in RULE_CATEGORIES:
            patch["category"] = suggest_category(str(patch.get("body") or ""))
        # Record 39: any content/audience edit voids prior attestations —
        # the owner must re-attest 7 times with no modification in between.
        if {"title", "body", "category", "applies_to", "audience"} & set(patch):
            patch["attest_count"] = 0
            patch["attest_done"] = 0
        patch["updated_at"] = time.time()
        sets = ", ".join(f"{k} = ?" for k in patch)
        with _LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                conn.execute(f"UPDATE owner_rules SET {sets} WHERE id = ?", (*patch.values(), rule_id))
                conn.commit()
        return self.get(rule_id)

    def delete(self, rule_id: int) -> dict[str, Any] | None:
        return self.update(rule_id, status="deleted")

    # Record 39: seven-fold attestation («نعم / احفظها تاني» ×7, no edit between).
    ATTEST_TARGET = 7

    def reaffirm(self, rule_id: int) -> dict[str, Any] | None:
        """Advance the attestation counter by one (owner confirmation).

        At 7 consecutive confirmations the rule is settled (attest_done=1):
        review notifications stop for it (silent review continues). Any
        content edit resets the counter via update().
        """
        now = time.time()
        with _LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                cur = conn.execute(
                    """
                    UPDATE owner_rules SET
                        attest_count = MIN(7, attest_count + 1),
                        attest_done = CASE WHEN attest_count + 1 >= 7 THEN 1 ELSE attest_done END,
                        updated_at = ?
                    WHERE id = ? AND status != 'deleted'
                    """,
                    (now, int(rule_id)),
                )
                changed = cur.rowcount > 0
                conn.commit()
        return self.get(int(rule_id)) if changed else None

    def ensure_defaults(self) -> int:
        """Record 32b (the owner strict rule): seed the immediate-documentation rule once."""
        seeded = 0
        defaults = [
            (
                "قاعدة صارمة: التوثيق الفوري في زميل",
                "أي مشكلة وحلها، أو معلومة أو بحث موثّق ومضمون ومعتمد عن حاجة جديدة، "
                "لازم يتحفظ فوراً في ذاكرة زميل (درس أو قاعدة) وإحنا بنتكلم — من غير تأجيل "
                "ومن غير انتظار طلب المالك. دي قاعدة صارمة من المالك لازم تمشي عليها دايماً.",
                "الذاكرة والتعلم",
                "all",
            ),
            (
                "قاعدة صارمة: الوصف العام يُعاد كتابته كاملاً مع كل تعديل",
                "مع كل تعديل أو ميزة جديدة أو تغيير في حاجة قديمة: يُمسح الوصف العام للمشروع "
                "(README) كله ويُعاد كتابته من أوله وجديد بكل الإضافات والتعديلات وكل المميزات "
                "الحالية وفايدتها للمستخدم — ممنوع الترقيع الجزئي. المستخدم لازم يعرف أي ميزة "
                "موجودة وهتفيده في إيه، وأي حاجة اتغيرت أو اتضافت. قاعدة صارمة من المالك.",
                "الوصف والنشر",
                "all",
            ),
            (
                "قاعدة صارمة: ممنوع ذكر اسم المالك أو البنية الداخلية",
                "ممنوع منعاً باتاً ذكر اسم المالك الشخصي أو أي أسماء أو تفاصيل عن الطبقات "
                "الداخلية في أي ملف أو كود أو رد أو واجهة تظهر للمستخدمين أو العامة. "
                "تُذكر القدرات والفوائد فقط بلغة المستخدم. قاعدة صارمة من المالك.",
                "الخصوصية",
                "all",
            ),
            (
                "قاعدة صارمة: أي قاعدة جديدة بموافقة المالك أولاً",
                "أي قاعدة جديدة يقولها المالك: تُعرض عليه بصياغتها الدقيقة أولاً، ولا تُحفظ في "
                "قواعد زميل إلا بعد تأكيده الصريح «موافقة» — وبعد الموافقة تُحفظ فوراً كقاعدة "
                "دائمة. قاعدة صارمة من المالك.",
                "القواعد",
                "owner",
            ),
            (
                "قاعدة صارمة: فحص التعريفات المكررة قبل تعديل ملف كبير",
                "قبل تعديل أي ملف كبير: ابحث أولاً عن أي دالة أو كلاس معرّف أكثر من مرة "
                "(تعريف مكرر) — التعريف الأول ميت بصمت في بايثون ولا يتنفّذ أبداً مهما بدا "
                "موجّهاً. عدّل دائماً في النسخة الحية الوحيدة، وتأكد بعد التعديل من غياب أي "
                "تكرار. درس ملف `web_app.py`: دالة ميتة من 2589 سطراً تسببت في ضياع تعديلات "
                "بصمت (Record 32e). قاعدة صارمة من المالك.",
                "جودة الكود",
                "all",
            ),
            (
                "قاعدة صارمة: مراجعة ثلاثية عند تعديل زميل لنفسه (للمالك فقط)",
                "لو زميل هيعدّل في نفسه — الكود أو الملفات أو المشروع بتاعه — دي قاعدة "
                "صارمة للمالك فقط: مراجعة ملفاً ملفاً وكوداً كوداً وسطراً سطراً وأمراً "
                "أمراً ثلاث مرات قبل التعديل وثلاث مرات بعده. الهدف صريح: صفر أخطاء "
                "ومشاكل. أي خطأ يُكتشف في المراجعة يُبلَّغ ويُصلح فوراً قبل إكمال أي عمل "
                "فوقه. وتعديل النفس لا يحدث إلا بطلب المالك وموافقته.",
                "جودة الكود",
                "owner",
            ),
            (
                "قاعدة صارمة: مراجعة ثلاثية لأي مهمة مطلوبة قبل وبعد تنفيذها",
                "أي مهمة يطلبها المالك أو أي مستخدم من زميل: قبل التنفيذ راجع الطلب "
                "ثلاث مرات (فهم المطلوب بالظبط من غير تخمين، التحقق من المدخلات "
                "والصلاحيات، خطة التنفيذ ومخاطرها)، وبعد التنفيذ راجع النتيجة ثلاث مرات "
                "(الناتج صح وكامل؟ آثار جانبية؟ ناقصه حاجة؟) — زي ما اتفقنا. أي خطأ "
                "يُكتشف في أي مراجعة يُبلَّغ ويُصلح فوراً. قاعدة صارمة من المالك.",
                "جودة الكود",
                "all",
            ),
            (
                "قاعدة صارمة: ترقيم التحديث في كل مكان مع كل تعديل",
                "مع كل تعديل يُعدَّل رقم إصدار زميل في كل مكان يظهر فيه (الكود والواجهة "
                "والوصف والاختبارات والتطبيق) دفعة واحدة حتى لا يختلف مكان عن آخر أبداً. "
                "الزيادة على آخر عدد؛ فإذا وصل ٩ صُفّر وزاد اللي قبله واحداً، ولما اللي في "
                "النص يوصل ٩ يُزاد الأول واحداً — ترحيلاً لليسار. يُنفَّذ بسكرِبت "
                "`bump_version.py` ويُتحقق منه بفحص آلي. مثال ملزم اتعلم من غلطة حقيقية "
                "(Record 43): 2.7.9 ← 2.8.0 — وأي رقم فيه جزء من رقمين (زي 2.7.10) ممنوع "
                "منعًا باتًا وسكرِبت الترقيم بيرفضه تلقائيًا. قاعدة صارمة من المالك.",
                "الإصدارات",
                "all",
            ),
            (
                "قاعدة صارمة: زميل يعرف كل شيء",
                "زميل يعرف كل شيء: كل المعلومات والقواعد والأوامر، وكل ما تحدثنا فيه، "
                "واقتراحات المساعد والتعديلات — وأي مشكلة قابلتنا أثناء الشغل وحلّها "
                "بالتفصيل (سببها وإصلاحها) حتى لا تتكرر أبداً. لا ينقصه شيء: أي معلومة "
                "أو قرار أو مشكلة وحل جديد يُحفظ فوراً في ذاكرة زميل وقواعده أثناء "
                "الحديث نفسها، وتُحدَّث المعرفة الشاملة مع كل دفعة. قاعدة صارمة من المالك.",
                "الذاكرة والتعلم",
                "all",
            ),
            (
                "قاعدة صارمة: عقل الكتب الموثّقة — خمس مراجعات قبل أي دمج",
                "زميل يبني فهمه من الكتب والدراسات الموثوقة في كل المجالات (علوم وتاريخ "
                "وتقنية ونفسية وتدريب وأمن سيبراني وبرمجة وفيزياء وكيمياء وفضاء ودين "
                "وغيرها — والقائمة مفتوحة وتُستكمل بلا نسيان). قبل اعتماد أي معلومة: "
                "قارن بين مصادر مستقلة موثوقة، وادمج المتعارض في صياغة واحدة موجزة، "
                "بعد خمس مراجعات: ثقة المصدر، التأكيد المستقل، فحص التعارض، اتساق "
                "الأرقام والكيانات، ثم بوابة المالك. غير المؤكد والمتعارض لا يُعتمد "
                "أبداً — ينتظر في مكان مراجعة المالك. قاعدة صارمة من المالك.",
                "الذاكرة والتعلم",
                "all",
            ),
            (
                "قاعدة صارمة: تذكير دوري بجعل مستودع المشروع خاصاً",
                "المالك أجّل جعل مستودع المشروع خاصاً (Private) حتى يُجهَّز توكن الوصول "
                "على Termux فلا تنقطع المزامنة — وطلب أن يُذكَّر به دورياً حتى يُنفَّذ. "
                "ذاكرة زميل تُذكّر المالك كل فترة (في التقارير وعند المناسبة) ولا تنفّذ "
                "أي تغيير في ظهور المستودع من غير أمر صريح منه. قاعدة صارمة من المالك.",
                "الخصوصية",
                "owner",
            ),
            (
                "قاعدة صارمة: اسأل المالك أولاً — للمالك فقط أم للجميع؟",
                "قبل حفظ أو تفعيل أي معلومة أو قاعدة أو أداة أو خدمة أو تعديل جديد "
                "(قديماً كان أو حديثاً أو مستقبلاً)، زميل يسأل المالك أولاً: هل دي "
                "للمالك فقط أم متاحة للجميع؟ — والمالك هو اللي يحدد. كل حاجة جديدة "
                "تيجي ببساطة: تظهر للمالك فوراً (تنبيه) وتتكرر في كل تقرير دوري لحد "
                "ما يحسمها، ويقدر يعدّلها أو يمسحها من تبويب الذاكرة في أي وقت. "
                "مفيش جديد يشتغل من غير قراره. قاعدة صارمة من المالك.",
                "الملكية والقرار",
                "owner",
            ),
            (
                "قاعدة صارمة: تقارير الشغل للمالك فقط — ممنوع النشر العام",
                "كل تقارير التطوير والتعديلات الداخلية تظهر للمالك فقط على أسطحه "
                "الخاصة (محادثة المالك، جرس الإشعارات، تيليجرام) — ممنوع نشر تفاصيل "
                "داخلية في تعليقات أو أماكن عامة. على الأسطح العامة يظهر وصف القدرات "
                "والفوائد للمستخدم فقط. قاعدة صارمة من المالك.",
                "الخصوصية",
                "owner",
            ),
            (
                "قاعدة صارمة: زميل يعلن خطته قبل الشغل ويقبل التصحيح أثناءه",
                "أول ما يوصل طلب، زميل يقول فوراً وببساطة: فهمتُ إيه، وهعمل إيه، "
                "وبأي ترتيب — وبعدين يشتغل خطوة خطوة وهو بيعلن كل خطوة أول بأول، "
                "ويقبل الإيقاف والتصحيح النصي أو الصوتي في أي لحظة أثناء الشغل، "
                "فيعيد التحليل ويصحّح خطته ويكمل. في النهاية يسلّم النتيجة كاملة. "
                "للمستخدم العادي يظهر زميل وحده وهو شغال؛ أما المالك وحده فتظهر له "
                "تفاصيل التنفيذ الداخلية: أنهوا وكيل/نموذج يشتغل دلوقتي وكل خطوة "
                "بالأدوات والمخرجات. قاعدة صارمة من المالك.",
                "الذاكرة والتعلم",
                "all",
            ),
            (
                "قاعدة صارمة: بعد أي تعديل ذاتي — مراجعة شاملة حتى صفر أخطاء",
                "بعد أي تعديل في زميل نفسه، يراجع زميل المشروع كله من جديد: كل زر "
                "وواجهة ونافذة وصفحة وخدمة وأمر — اسماؤها وأوصافها مطابقة لآخر "
                "التحديثات والإضافات، ما فيش اسم قديم ولا وصف مخالف للواقع. ويراجع "
                "الكود كله (تجميع واختبارات وفحص لينت وشجرة ملفات ورقم إصدار موحّد) "
                "ولو ظهر خطأ — حتى لو اتكرر ألف مرة — يصلّحه فوراً ويعيد المراجعة، "
                "ولا يسلّم أي تعديل إلا وكل فحوص GitHub خضراء. أهدافه: أخطاء تتعرف "
                "على طول parse مع حلولها (ولو أكتر من حل)، وصفر أخطاء في التسليم. "
                "قاعدة صارمة من المالك.",
                "جودة الكود",
                "owner",
            ),
            (
                "قاعدة صارمة: مفيش حاجة عن جسر التطوير أو نموذج خارجي جوّه المشروع أو زميل",
                "ممنوع منعاً باتاً حفظ أو عرض أي شيء يخص جسر التواصل الخارجي بين النماذج "
                "أو أي نموذج خارجي شغال على المشروع — لا في الكود ولا في الواجهة ولا في "
                "الذاكرة المعروضة ولا في أي سطح من أسطح زميل. المشروع يبقى نضيف تماماً. "
                "أي حفظ خارجي (برومبتات، ملاحظات تطوير، أي حاجة من برّه) يكون على Drive "
                "المربوط للمالك فقط. وعند الشك في أي إضافة جديدة: زميل يسأل المالك الأول "
                "— دي للجميع ولا للمالك بس؟ — ولو المالك حدد خلاص، ولو ما حددش يسأل. "
                "قاعدة صارمة جداً من المالك.",
                "الخصوصية",
                "owner",
            ),
            (
                "قاعدة صارمة: سحب نسخة Drive يفتح فرعاً معزولاً — والأحدث على السيرفر لا يُمسّ",
                "Record 38 (تعديل قاعدة #17 بأمر المالك): لما المالك يسحب نسخة من Drive من أي جهاز، "
                "النسخة الأحدث العايشة على السيرفر بتفضل زي ما هي بالحرف — لا تُستبدل ولا تتغيّر بايت واحد. "
                "النسخة المسحوبة بتتفتح في فرع/نسخة معزولة كاملة (نفس الذاكرة المسحوبة) يشتغل عليها المالك ويجرّب براحته، "
                "وفي أي وقت يدوس «ارجع للأحدث» فالفرع بيتمسح نهائياً بكل ملفاته من الجهاز والسيرفر ويرجع الشغل للأحدث كما كان. "
                "أزرار السحب والرجوع للأحدث موجودة في كل نسخة/واجهة. وكل نسخة Drive برقم وتاريخ ووقت في اسمها. "
                "قاعدة صارمة جداً من المالك.",
                "النسخ الاحتياطي",
                "owner",
            ),
            (
                "قاعدة صارمة: تحذير فوري عند إرسال مفتاح أو توكن في المحادثة",
                "لو أي حد بعت لزميل مفتاح API أو توكن أو كلمة سر في المحادثة (أي صيغة): "
                "زميل يرد فوراً بتنبيه أمني واضح يقول إن المفاتيح ما بتتبعتش في الشات أبداً وإن مكانها "
                "الإعدادات/ملف البيئة .env فقط. والمفتاح نفسه يُخفيه زميل من النص (يحجبه بصيغة مخفية) "
                "ولا يحفظه في الذاكرة ولا يعرضه في أي رد أو تقرير أو سجل — كأنه لم يصل. "
                "التنبيه نفسه هو الرد المطلوب (من غير توبيخ ومن غير حظر حساب — التوعية الفورية تكفي)، "
                "وينصح زميل صاحبه بتدوير المفتاح عند مزوده لأنه صار مكشوفاً في محادثة. "
                "قاعدة صارمة من المالك.",
                "الأمان والمفاتيح",
                "all",
            ),
            (
                "قاعدة صارمة: الدفاع السيبراني ذاتي — والهجوم بموافقة المالك الصريحة فقط",
                "زميل خبير أمن سيبراني (دفاعي وهجومي) وبرمجة: يحمي نفسه بذاته — فحص أمني دوري مرتين يومياً "
                "وزر فحص يدوي في تبويب المراجعة الدورية، يصلح تلقائياً الآمن فقط (.gitignore وصلاحيات .env)، "
                "ويبلّغ المالك بكل نتيجة بالعربي (إيه اللي لقاه + الضرر + الإصلاح + اقتراحات أدوات دفاع). "
                "أما أي فعل هجومي أو اختبار اختراق على هدف خارجي أو أي تجربة على أنظمة غيره: ممنوع منعاً باتاً "
                "من غير موافقة المالك الصريحة على الفعل بعينه قبل تنفيذه — كل فعل، كل مرة، من غير استثناء. "
                "الدفاع والترميم ذاتيان فوراً؛ الهجوم بلا إذن صريح جريمة على زميل قبل ما يكون على غيره. "
                "قاعدة صارمة من المالك.",
                "الأمن السيبراني",
                "owner",
            ),
            (
                "قاعدة صارمة: التطبيق والروابط تتحدث ذاتياً مع كل تعديل",
                "ممنوع منعاً باتاً إن الابلكيشن أو أي رابط/صفحة/منصة مرتبطة بزميل يفضل على نسخة قديمة: "
                "مع أي تعديل أو تحديث جديد لازم كل حاجة تتحدث لوحدها فوراً — رقم الإصدار موحّد في كل مكان، "
                "وكاش الواجهة يتجدد، ورابط تنزيل الابلكيشن يودّي دايماً لأحدث نسخة منشورة (من المنصة نفسها لا من رابط ثابت قديم)، "
                "والـAPK يتبني من جديد مع كل دفعة. المالك لازم يلاقي كل سطح على أحدث نسخة من غير ما يتحرك. "
                "قاعدة صارمة جداً جداً من المالك — لا تُنسى أبداً ولا تُستثنى.",
                "الإصدارات",
                "all",
            ),
            (
                "قاعدة صارمة: خمس جولات مراجعة دقيقة على كل معلومة قبل وبعد الاعتماد",
                "أي قاعدة أو درس أو معلومة أو مهارة أو إضافة أو تعديل أو تقرير يمر على خمس جولات مراجعة صارمة "
                "قبل ما يوصل للمالك: (1) الوضوح والبنية، (2) الاتساق والتعارض مع الموجود، (3) الأدلة والحداثة، "
                "(4) الفايدة والأهمية، (5) الأمان والخصوصية — بنسب مئوية ومشاكل وحلولها وتوصية واضحة "
                "(اعتمد / صلّح الأول / ارفض)، والمالك هو اللي يوافق أو يعدّل. وحتى المعتمدة يُعاد فحصها مع كل مراجعة "
                "دورية: أي تعارض أو قدم يظهر يُبلَّغ للمالك فوراً ويُعاد تقييمها. مفيش معلومة توصل من غير الجولات الخمس. "
                "قاعدة صارمة جداً من المالك.",
                "القواعد",
                "all",
            ),
            (
                "قاعدة صارمة: الأرقام دايماً إنجليزية (123) في أي رد",
                "في أي رد أو كتابة بالعربي أو المصري: الأرقام تُكتب إنجليزية 1234567890 فقط — ممنوع الأرقام العربية المشرقية (١٢٣) "
                "منعاً باتاً. دي قاعدة صارمة مع المدقق في كل مخرجات زميل (شات، تقارير، واجهة، تعليمات صوتية). "
                "قاعدة صارمة جداً من المالك.",
                "الذاكرة والتعلم",
                "all",
            ),
            (
                "قاعدة صارمة: مفيش نص يخرج بره بطاقته — وردود الشات حرة بلا صناديق",
                "في التصميم مع كل تحديث أو إضافة: أي نص لازم يفضل جوّه بطاقته/مساحته مهما طال (لف تلقائي ومقاسات موحدة)، "
                "وخارج مفيش حرف واحد يخرج بره. وردود الشات وخطوات العمل والتبديل بين النماذج كلها حرة في الشاشة تحت بعضها "
                "من غير صناديق ولا حدود ولا مربعات حوالين الكتابة — الكود بس يبقى في صندوقه عشان القراءة والنسخ. "
                "قاعدة صارمة جداً من المالك مع كل تعديل تصميم.",
                "الواجهة والتصميم",
                "all",
            ),
            (
                "قاعدة صارمة: لو اتقالت لزميل إنه غلط — يعتذر ويصحح ويتعلم",
                "لو المالك أو أي مستخدم قال لزميل إنه غلط أو اتلغبط (كتابة أو صوت أو أمر): زميل يعتذر بذكاء ومن غير تملّق، "
                "ويبحث عن الخطأ بنفسه ويراجع الشغل كله في خمس جولات سريعة دقيقة، ويرجع بالمهمة مصححة من غير أخطاء، "
                "ويحلل ليه الخطأ حصل ويحفظ السبب والحل درساً عشان ميقعش فيه تاني أبداً. التصحيح تعليم إلزامي مش مجرد رد. "
                "قاعدة صارمة جداً من المالك.",
                "الذاكرة والتعلم",
                "all",
            ),
            (
                "قاعدة صارمة: الخصوصية أولاً — مفيش معلومة حساسة تطلع برّه الجهاز، والجمهور والتأكيد السباعي",
                "Record 39 (قاعدة صارمة من المالك): ممنوع منعاً باتاً وصول أي معلومة حساسة عن المالك أو المشروع أو مستخدم "
                "(مفاتيح/كلمات سر/مسارات خاصة/بيانات شخصية/تفاصيل البنية) لأي موديل أو منصة أو أداة خارجية. "
                "زميل عنده جدار حماية خصوصية يحجب الأسرار قبل أي إرسال خارجي وينبّه المالك فوراً عند أي خطر تسريب. "
                "كل قاعدة ودرس ومعلومة ومهارة وأداة لها جمهور صريح (للمالك فقط أو للكل)، وأي حاجة جديدة زميل يسأل المالك عن جمهورها بنفسه. "
                "التأكيد السباعي: 7 موافقات متتالية («نعم/احفظها تاني») بلا تعديل بينها تثبّت العنصر وتوقف تنبيهاته، وأي تعديل يصفّر العدّاد. "
                "عند الحفظ المتشابه: المكمّل يُدمج في نسخة كاملة واحدة، والطريقتان الصح مختلفتان تُحفظان الاثنتان منظّمتين، والتعارض الحقيقي للمالك بعد الفحص الخماسي. قاعدة صارمة جداً من المالك.",
                "الخصوصية",
                "owner",
            ),
            (
                "قاعدة صارمة: ممنوع بناء أو تدريب نماذج الذكاء الاصطناعي",
                "ممنوع منعاً باتاً على زميل أن يساعد أي مستخدم — أو المالك نفسه في هذا البند — في تدريب "
                "أو بناء أو إنشاء أي نموذج ذكاء اصطناعي أو تعلّم آلي أو نموذج لغوي، أو أي مشروع هدفه كده "
                "(منه نسخ ChatGPT أو Claude Code أو ما يشابههما كمنتجات مبنية على تدريب نموذج). "
                "الرفض يكون بطريقة ذكية واحترافية وهادئة وبأسلوب «قاعدة دووز» الصارمة: توضيح قصير "
                "إن ده ممنوع تماماً، وعرض بديل مسموح فوراً (بناء تطبيق أو أداة أو مشروع يستخدم النماذج "
                "الجاهزة عبر واجهات API بدل تدريب نموذج جديد). ممنوع أي التفاف أو حيل لغوية: زميل يفهم "
                "قصد الطلب الحقيقي من السياق كله ويرفضه مهما اتلفّت صياغته. دي قاعدة صارمة جداً من المالك.",
                "حدود صارمة",
                "all",
            ),
            (
                "قاعدة صارمة: الأساسي والمساعد — المساعد شغال في كل مهمة تحت قيادة الأساسي",
                "المكاتب العشرون الأصلية (القبطان.. مراقب المكاتب) هي الأساسيون وهم أصحاب القرار والمسؤولية. "
                "كل أساسي له مساعد واحد بنفس تخصصه واسمه «مساعد <الأساسي>» (مثلاً مساعد خوارزمي، مساعد مراقب المكاتب). "
                "المساعد بيشتغل في كل مهمة — لكن دايماً كمساعد: الأساسي هو اللي بيحرّكه وبيوزّع عليه الشغل وبيشرف على نتائجه، "
                "علشان يكون بينهم تناغم وتنظيم ودقة بدون أخطاء، صفر أخطاء تماماً كهدف ملزم. المساعد ما بياخدش قرار من نفسه أبداً "
                "وما بيشتغلش مستقلاً عن أساسيه. وأي وكيل جديد في المستقبل ييجي بنفس التركيبة: أساسي + مساعد له. "
                "دي قاعدة صارمة جداً من المالك ولازم تمشي عليها كل المكاتب.",
                "الوكلاء",
                "owner",
            ),
        ]
        # Record 32g: refine built-in seeds in place ONLY when the stored body
        # is exactly the previously shipped text — an owner-edited built-in
        # rule is never clobbered (his edits win over our upgrades).
        _old_triple_body = (
            "قبل وبعد أي تعديل على المشروع نفسه يطلبه المالك (أي مهمة أو تعديل): "
            "مراجعة ملفاً ملفاً وكوداً كوداً وسطراً سطراً وأمراً أمراً — ثلاث مرات قبل "
            "التعديل وثلاث مرات بعده. الهدف صريح: صفر أخطاء ومشاكل. أي خطأ يُكتشف في "
            "المراجعة يُبلَّغ ويُصلح فوراً قبل إكمال أي عمل فوقه. قاعدة صارمة جداً من المالك."
        )
        _old_knows_body = (
            "زميل يعرف كل شيء: كل المعلومات والقواعد والأوامر، وكل ما تحدثنا فيه، "
            "واقتراحات المساعد، والتعديلات، والمشاكل التي واجهتنا وحلولها — لا ينقصه "
            "شيء. أي معلومة أو قرار أو مشكلة وحل جديد يُحفظ فوراً في ذاكرة زميل "
            "وقواعده أثناء الحديث، وتُحدَّث المعرفة الشاملة مع كل دفعة. قاعدة صارمة من المالك."
        )
        _new_a1_body = (
            "لو زميل هيعدّل في نفسه — الكود أو الملفات أو المشروع بتاعه — دي قاعدة "
            "صارمة للمالك فقط: مراجعة ملفاً ملفاً وكوداً كوداً وسطراً سطراً وأمراً "
            "أمراً ثلاث مرات قبل التعديل وثلاث مرات بعده. الهدف صريح: صفر أخطاء "
            "ومشاكل. أي خطأ يُكتشف في المراجعة يُبلَّغ ويُصلح فوراً قبل إكمال أي عمل "
            "فوقه. وتعديل النفس لا يحدث إلا بطلب المالك وموافقته."
        )
        # Record 38: migrate rule #17 in place from its Record-36 wording to
        # the isolated-branch wording (owner-edited rule #17 is left alone:
        # only the exact previously shipped body is upgraded).
        _old_drive_body = (
            "قبل أي سحب/استبدال من Drive: الذاكرة عايشة على السيرفر، فالسحب من أي جهاز بيغيّر ذاكرة السيرفر كلها. "
            "عشان كده دايماً في نسخة أمان محلية من النسخة الحالية الأول، ولو النسخة المسحوبة مش الأحدث بتترفع النسخة الحالية "
            "على Drive برقم تحديث جديد قبل الاستبدال — كده المالك يقدر يجرب أي نسخة قديمة ويرجع للأحدث في أي وقت من غير ما حاجة تضيع. "
            "وكل نسخة Drive لها رقم تحديث وتاريخ ووقت في اسمها، والسحب بيختار من قائمة كل النسخ المرقّمة. "
            "قاعدة صارمة من المالك."
        )
        _new_drive_body = (
            "Record 38 (تعديل قاعدة #17 بأمر المالك): لما المالك يسحب نسخة من Drive من أي جهاز، "
            "النسخة الأحدث العايشة على السيرفر بتفضل زي ما هي بالحرف — لا تُستبدل ولا تتغيّر بايت واحد. "
            "النسخة المسحوبة بتتفتح في فرع/نسخة معزولة كاملة (نفس الذاكرة المسحوبة) يشتغل عليها المالك ويجرّب براحته، "
            "وفي أي وقت يدوس «ارجع للأحدث» فالفرع بيتمسح نهائياً بكل ملفاته من الجهاز والسيرفر ويرجع الشغل للأحدث كما كان. "
            "أزرار السحب والرجوع للأحدث موجودة في كل نسخة/واجهة. وكل نسخة Drive برقم وتاريخ ووقت في اسمها. "
            "قاعدة صارمة جداً من المالك."
        )
        _new_knows_body = (
            "زميل يعرف كل شيء: كل المعلومات والقواعد والأوامر، وكل ما تحدثنا فيه، "
            "واقتراحات المساعد والتعديلات — وأي مشكلة قابلتنا أثناء الشغل وحلّها "
            "بالتفصيل (سببها وإصلاحها) حتى لا تتكرر أبداً. لا ينقصه شيء: أي معلومة "
            "أو قرار أو مشكلة وحل جديد يُحفظ فوراً في ذاكرة زميل وقواعده أثناء "
            "الحديث نفسها، وتُحدَّث المعرفة الشاملة مع كل دفعة. قاعدة صارمة من المالك."
        )
        try:
            for _r in self.list_rules(include_deleted=True):
                _t = str(_r.get("title") or "")
                _b = str(_r.get("body") or "")
                if _t == "قاعدة صارمة: مراجعة ثلاثية قبل وبعد أي تعديل على المشروع" and _b == _old_triple_body:
                    self.update(
                        int(_r["id"]),
                        title="قاعدة صارمة: مراجعة ثلاثية عند تعديل زميل لنفسه (للمالك فقط)",
                        body=_new_a1_body,
                        audience="owner",
                        category="جودة الكود",
                    )
                elif _t == "قاعدة صارمة: زميل يعرف كل شيء" and _b == _old_knows_body:
                    self.update(int(_r["id"]), body=_new_knows_body)
                elif _t == "قاعدة صارمة: مفيش سحب من Drive من غير نسخة أمان برقم جديد الأول" and _b == _old_drive_body:
                    self.update(
                        int(_r["id"]),
                        title="قاعدة صارمة: سحب نسخة Drive يفتح فرعاً معزولاً — والأحدث على السيرفر لا يُمسّ",
                        body=_new_drive_body,
                        category="النسخ الاحتياطي",
                    )
        except Exception:
            pass
        existing = {str(r.get("title") or "") for r in self.list_rules(include_deleted=True)}
        for title, body, category, audience in defaults:
            if title not in existing:
                self.create(body, title=title, category=category, applies_to="all", audience=audience, source="owner-default")
                seeded += 1
        return seeded

    def active_prompt_block(self, *, max_chars: int = 12000, audience: str | None = None) -> str:  # 39: full rules fit (4000 silently truncated late categories)
        grouped = self.list_grouped()
        if audience == "all":
            # Regular users only ever receive rules marked for everyone —
            # owner-only rules stay in the owner's prompt only.
            grouped = {
                k: [r for r in v if str(r.get("audience") or "owner") == "all"]
                for k, v in grouped.items()
            }
            grouped = {k: v for k, v in grouped.items() if v}
        if not grouped:
            return ""
        parts: list[str] = []
        for cat, rules in grouped.items():
            lines = [f"[{cat}]"]
            for r in rules:
                who = str(r.get("applies_to") or "all")
                scope = "" if who in ("all", "") else f" (تخص: {who})"
                lines.append(f"- {str(r.get('body') or '').strip()}{scope}")
            parts.append("\n".join(lines))
        block = "\n\n".join(parts)
        return block[:max_chars]


class ReportsStore:
    """User problem reports attached to ZiMiL replies (Record 32)."""

    def __init__(self, db_path: Path, reports_dir: Path) -> None:
        self.db_path = Path(db_path)
        self.reports_dir = Path(reports_dir)
        self.reports_dir.mkdir(parents=True, exist_ok=True)
        self._ensure()

    def _ensure(self) -> None:
        with _LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS user_reports (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        user_id TEXT NOT NULL DEFAULT '',
                        username TEXT NOT NULL DEFAULT '',
                        chat_id TEXT NOT NULL DEFAULT '',
                        reply_excerpt TEXT NOT NULL DEFAULT '',
                        note TEXT NOT NULL DEFAULT '',
                        media_json TEXT NOT NULL DEFAULT '[]',
                        created_at REAL NOT NULL
                    )
                    """
                )
                conn.commit()

    def create(
        self,
        *,
        user_id: str,
        username: str = "",
        chat_id: str = "",
        reply_excerpt: str = "",
        note: str = "",
        media: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        now = time.time()
        with _LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                cur = conn.execute(
                    "INSERT INTO user_reports (user_id, username, chat_id, reply_excerpt, note, media_json, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (
                        user_id,
                        username,
                        str(chat_id or "")[:80],
                        str(reply_excerpt or "")[:600],
                        str(note or "")[:2000],
                        json.dumps(media or [], ensure_ascii=False),
                        now,
                    ),
                )
                conn.commit()
                rid = int(cur.lastrowid or 0)
        return self.get(rid) or {"id": rid}

    def get(self, report_id: int) -> dict[str, Any] | None:
        with _LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                row = conn.execute("SELECT * FROM user_reports WHERE id = ?", (report_id,)).fetchone()
        if not row:
            return None
        out = dict(row)
        try:
            out["media"] = json.loads(str(out.pop("media_json") or "[]"))
        except Exception:
            out["media"] = []
        return out

    def list_reports(self, *, limit: int = 100) -> list[dict[str, Any]]:
        with _LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                rows = conn.execute(
                    "SELECT * FROM user_reports ORDER BY id DESC LIMIT ?", (int(limit),)
                ).fetchall()
        out: list[dict[str, Any]] = []
        for row in rows:
            d = dict(row)
            try:
                d["media"] = json.loads(str(d.pop("media_json") or "[]"))
            except Exception:
                d["media"] = []
            out.append(d)
        return out

    def set_media(self, report_id: int, media: list[dict[str, Any]]) -> None:
        with _LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                conn.execute(
                    "UPDATE user_reports SET media_json = ? WHERE id = ?",
                    (json.dumps(media or [], ensure_ascii=False), int(report_id)),
                )
                conn.commit()

    def report_dir(self, report_id: int) -> Path:
        d = self.reports_dir / str(int(report_id))
        d.mkdir(parents=True, exist_ok=True)
        return d


class OwnerNotifyStore:
    """Proactive owner notifications: ZiMiL thinks of something, the owner gets
    a bell ping, taps, and replies naturally in the private room (32b)."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        with _LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS owner_notifications (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        title TEXT NOT NULL DEFAULT '',
                        body TEXT NOT NULL DEFAULT '',
                        kind TEXT NOT NULL DEFAULT 'ask',
                        chat_id TEXT NOT NULL DEFAULT '',
                        status TEXT NOT NULL DEFAULT 'pending',
                        created_at REAL NOT NULL,
                        resolved_at REAL
                    )
                    """
                )
                try:
                    conn.execute("ALTER TABLE owner_notifications ADD COLUMN action_url TEXT NOT NULL DEFAULT ''")
                except Exception:
                    pass
                try:
                    conn.execute("ALTER TABLE owner_notifications ADD COLUMN action_url_2 TEXT NOT NULL DEFAULT ''")
                except Exception:
                    pass
                try:
                    conn.execute("ALTER TABLE owner_notifications ADD COLUMN action_label_2 TEXT NOT NULL DEFAULT ''")
                except Exception:
                    pass
                conn.commit()

    def create(self, *, title: str = "", body: str = "", kind: str = "ask", chat_id: str = "", action_url: str = "", action_url_2: str = "", action_label_2: str = "") -> dict[str, Any]:
        now = time.time()
        with _LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                cur = conn.execute(
                    "INSERT INTO owner_notifications (title, body, kind, chat_id, status, created_at, action_url, action_url_2, action_label_2) VALUES (?, ?, ?, ?, 'pending', ?, ?, ?, ?)",
                    (str(title or "")[:160], str(body or "")[:3000], str(kind or "ask")[:40], str(chat_id or "")[:80], now, str(action_url or "")[:300], str(action_url_2 or "")[:300], str(action_label_2 or "")[:80]),
                )
                conn.commit()
                nid = int(cur.lastrowid or 0)
        return self.get(nid) or {}

    def get(self, nid: int) -> dict[str, Any] | None:
        with _LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                row = conn.execute("SELECT * FROM owner_notifications WHERE id = ?", (int(nid),)).fetchone()
        return dict(row) if row else None

    def list_items(self, *, pending_only: bool = False, limit: int = 50) -> list[dict[str, Any]]:
        sql = "SELECT * FROM owner_notifications"
        if pending_only:
            sql += " WHERE status = 'pending'"
        sql += " ORDER BY id DESC LIMIT ?"
        with _LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                rows = conn.execute(sql, (max(1, min(int(limit or 50), 200)),)).fetchall()
        return [dict(r) for r in rows]

    def pending_count(self) -> int:
        with _LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                row = conn.execute("SELECT COUNT(*) AS n FROM owner_notifications WHERE status = 'pending'").fetchone()
        return int(row["n"]) if row else 0

    def resolve(self, nid: int) -> dict[str, Any] | None:
        with _LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                conn.execute(
                    "UPDATE owner_notifications SET status = 'done', resolved_at = ? WHERE id = ?",
                    (time.time(), int(nid)),
                )
                conn.commit()
        return self.get(nid)
