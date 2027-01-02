"""Record 39: local-first knowledge base with sources.

ZiMiL stores precise, sourced knowledge inside the project (plants,
animals, nature, seas/mountains, gemstones, metals/materials, human
anatomy, cosmos, religions, languages, histories, sciences...) and
retrieves it **locally and instantly** — no model key is called for
information that is already stored. Live model keys (or web search) are
only needed for topics not yet in the base; new findings should then be
saved here, audited (five rounds), audience-tagged by the owner, and
attested 7 times before they settle.

Every entry carries a source label, an explicit audience (owner-only vs
everyone — the owner is asked whenever a new item is added), and the
seven-fold attestation counter (reset on any edit).
"""

from __future__ import annotations

import contextlib
import json
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from zimil.core import config

_LOCK = threading.Lock()
_DIR = config.DATA_DIR / "knowledge"
_STORE = _DIR / "entries.jsonl"
ATTEST_TARGET = 7

TOPICS = (
    "كون وأرض",
    "طبيعة ونبات وحيوان",
    "جسم الإنسان",
    "أحجار ومعادن ومواد",
    "تاريخ إسلامي",
    "تاريخ عام وجغرافيا",
    "علوم وكيمياء",
    "لغات",
    "الأثير والفيزياء",
    "أديان وثقافات",
    "عام",
)


def _tokens(text: str) -> set[str]:
    return {t for t in re.split(r"[^\w\u0600-\u06FF]+", (text or "").lower()) if len(t) >= 3}


SEED_ENTRIES: list[dict[str, str]] = [
    {"topic": "الأثير والفيزياء", "title": "مادة الأثير تاريخياً (الأثير المضيء)", "body": "في فيزياء القرنين الثامن عشر والتاسع عشر اعتُقد أن الضوء ينتقل في وسط خفي يملأ الكون سمّي «الأثير المضيء» (luminiferous ether). تجربة ميكلسون–مورلي سنة 1887 بحثت عن انزياح متوقّع لحركة الأرض عبر هذا الوسط فلم ترصد شيئاً يُذكر، ثم جاءت النسبية الخاصة لأينشتاين سنة 1905 لتفسّر سرعة الضوء الثابتة من غير حاجة لأثير، فسقطت الفكرة من الفيزياء الحديثة.", "source": "Wikipedia — Luminiferous aether / Michelson–Morley experiment"},
    {"topic": "الأثير والفيزياء", "title": "الفرق بين «الأثير» الفيزيائي و«الإيثر» الكيميائي", "body": "كلمة «إيثر» (ether) في الكيمياء تعني فئة مركبات عضوية صيغتها R-O-R، أشهرها ثنائي إيثيل الإيثر المذيب سريع التبخر، وهي لا علاقة لها بالأثير الفيزيائي القديم الناقل للضوء؛ تشابه اللفظ فقط منقول تاريخياً.", "source": "Wikipedia — Ether (chemistry)"},
    {"topic": "كون وأرض", "title": "الجاذبية عند نيوتن", "body": "صاغ نيوتن قانون الجاذبية العام ونشره في كتابه «الأصول الرياضية للفلسفة الطبيعية» سنة 1687: كل كتلتين تتجاذبان بقوة تتناسب طردياً مع حاصل ضرب الكتلتين وعكسياً مع مربّع المسافة بينهما. فُسّرت لاحقاً بدقّة أعمق في النسبية العامة لأينشتاين (الأجسام تُحدّث انحناء الزمكان حولها).", "source": "Encyclopaedia Britannica — Newton's law of gravitation"},
    {"topic": "كون وأرض", "title": "مراحل القمر والدورة القمرية", "body": "يمر القمر بأطوار (هلال، تربيع، أحدب، بدر...) نتيجة زاوية الشمس والأرض بالنسبة له، وتكتمل الدورة القمرية الواحدة في نحو 29.5 يوماً. لا يدور القمر حول نفسه دورة كاملة أمامنا؛ نصفه المواجه للأرض ثابت تقريباً بسبب التزامن المدّي.", "source": "NASA — Moon phases"},
    {"topic": "كون وأرض", "title": "الشمس وحجمها في المجموعة", "body": "الشمس نجم من النوع القزم الأصفر، وتشكّل نحو 99.86% من كتلة المجموعة الشمسية كلها، أي أن كتلتها تفوق كتلة الكواكب مجتمعة بمئات المرات. عمرها التقديري نحو 4.6 مليار سنة.", "source": "NASA — Sun facts"},
    {"topic": "كون وأرض", "title": "أبعاد الأرض وحركتها", "body": "قطر الأرض الاستوائي نحو 12,756 كم (متوسط القطر نحو 12,742 كم). تدور حول محورها مرة كل 24 ساعة تقريباً (اليوم الشمسي)، وحول الشمس مرة كل 365.25 يوماً تقريباً، وهو أساس سنة الكبس كل أربع سنوات.", "source": "NASA/USGS — Earth facts"},
    {"topic": "تاريخ عام وجغرافيا", "title": "نهر النيل وطوله التقديري", "body": "النيل أطول أنهار أفريقيا، ويُقدَّر طوله بحوالي 6,650 كم من منابعه في وسط أفريقيا حتى مصبّه في البحر المتوسط، مع اختلاف القياسات الحديثة في مئات الكيلومترات بحسب نقطة البداية المعتمدة؛ لذا يُذكر الرقم دائماً كتقدير لا رقم قطعي.", "source": "Encyclopaedia Britannica — Nile River"},
    {"topic": "تاريخ عام وجغرافيا", "title": "قمة إفرست والبحر الميت", "body": "قمة جبل إفرست (ساغارماثا) ارتفاعها عن سطح البحر نحو 8,849 متراً وفق القياس الرسمي المشترك سنة 2020 (8,848.86 م). في المقابل شاطئ البحر الميت أخفض يابسة مأهولة على سطح الأرض، على ارتفاع يقارب 430 متراً تحت سطح البحر، ويهبط مستواؤه باستمرار.", "source": "USGS / Britannica — Mount Everest; Dead Sea"},
    {"topic": "طبيعة ونبات وحيوان", "title": "دورة الماء في الطبيعة", "body": "تدور مياه الأرض في دورة مغلقة تقريباً: تتبخر المياه من البحار والأنهار والتربة، ثم تتكثف بخاراً في السحب فتهطل مطراً أو ثلجاً، فتتجمع في الأنهار والبحيرات والمياه الجوفية وتبدأ الرحلة من جديد. كمية ماء الأرض الكلية ثابتة تقريباً منذ ملايين السنين.", "source": "USGS — The Water Cycle"},
    {"topic": "طبيعة ونبات وحيوان", "title": "البناء الضوئي والكلوروفيل", "body": "النباتات الخضراء تصنع غذاءها بعملية البناء الضوئي: ثاني أكسيد الكربون + ماء + ضوء الشمس ← جلوكوز + أكسجين. المحفّز صبغة الكلوروفيل الخضراء في البلاستيدات الخضراء، وهي المسؤولة عن اللون الأخضر وامتصاص الضوء الأحمر والأزرق أساساً.", "source": "Wikipedia — Photosynthesis / Chlorophyll"},
    {"topic": "طبيعة ونبات وحيوان", "title": "الحيتان ثدييات لا أسماك", "body": "الحيتان من الثدييات البحرية: تتنفس الهواء برئة وتخرج للنفَس إلى السطح، وتلد صغاراً أحياء ترضعهم، ولها شعر خفيف في بداية حياتها، رغم أنها تعيش في الماء وتشبه الأسماك شكلاً من الخارج.", "source": "NOAA Fisheries — Whales are mammals"},
    {"topic": "طبيعة ونبات وحيوان", "title": "رقصة النحل وتوصيل المواقع", "body": "النحل يبلّغ زملاءه عن أماكن الزهور الغنية بالرحيق بـ«رقصة الاهتزاز» (waggle dance): زاوية الرقصة بالنسبة للشمس تدل على اتجاه الزهرة، ومدتها تدل على بعدها. وصفها كارل فون فريش وحصل بها على جائزة نوبل سنة 1973.", "source": "Wikipedia — Waggle dance"},
    {"topic": "جسم الإنسان", "title": "عمل القلب وضخ الدم يومياً", "body": "قلب الإنسان عضلة بحجم قبضة اليد تقريباً، ينبض في الراحة نحو 60–100 مرة في الدقيقة، ويضخ ما يقارب 7,000 لتر من الدم يومياً (حاصل ضرب ~70 مل/نبضة × ~100,000 نبضة). يعمل صمّامه رباعي الحجرات على منع الرجوع العكسي للدم.", "source": "Cleveland Clinic — Heart facts"},
    {"topic": "جسم الإنسان", "title": "الكبد أكبر عضو داخلي ووظائفه", "body": "الكبد أكبر عضو داخلي في الجسم (نحو 1.5 كجم عند البالغ)، ينقّي الدم من السموم، يخزّن الطاقة على هيئة جليكوجين، ينتج العصارة الصفراوية لهضم الدهون، ويصنع بروتينات البلازما. وهو العضو الوحيد تقريباً الذي يستطيع تجديد نفسه بعد أذى جزئي.", "source": "Mayo Clinic — Liver"},
    {"topic": "جسم الإنسان", "title": "عدد خلايا الدماغ العصبية", "body": "يُقدَّر عدد الخلايا العصبية في الدماغ البشري بنحو 86 مليار خلية (تقدير الدراسة الشهيرة لأزهفيدو وفريقها 2009 بطريقة العدّ الكسري)، تتصل ببعضها بتريليونات من الوصلات المشبكية. الرقم تقريبي بحكم طبيعة القياس.", "source": "Azevedo et al. 2009 — Frontiers in Human Neuroscience"},
    {"topic": "أحجار ومعادن ومواد", "title": "الماس وصلابته", "body": "الماس كربون نقي متبلور في تركيب مكعب كثيف، وهو أصلب المواد الطبيعية المعروفة على مقياس موه للصلابة (10/10)، ولا يخدشه إلا ماس آخر. صلابته العالية تأتي من روابطه التساهمية القوية في كل الاتجاهات.", "source": "Wikipedia — Diamond / Mohs scale"},
    {"topic": "أحجار ومعادن ومواد", "title": "الزمرد ولونه الأخضر", "body": "الزمرد نوع من معدن البريل (سيليكات البريليوم والألومنيوم)، ويأخذ لونه الأخضر المميز أساساً من آثار الكروم والفاناديوم داخل بلّورته. غالباً ما يحمل شوائب داخلية طبيعية تُسمى «حديقة» الحجر.", "source": "GIA — Emerald"},
    {"topic": "أحجار ومعادن ومواد", "title": "الذهب رمزه وخواصه", "body": "الذهب عنصر فلزي رمزه الكيميائي Au وعدده الذري 79. لا يصدأ ولا يتآكل في الهواء، وهو موصل ممتاز للكهرباء وقابل للطرق والسحب بدرجة عالية، ولذلك يُستخدم في الإلكترونيات والحلي والاحتياطيات النقدية.", "source": "Royal Society of Chemistry — Gold"},
    {"topic": "أحجار ومعادن ومواد", "title": "النحاس وخواصه", "body": "النحاس فلز رمزه Cu وعدده الذري 29، موصليته الحرارية والكهربائية من الأعلى بين المعادن الشائعة، فيُستخدم في الأسلاك والمواتير والمبادلات الحرارية. سطحه يتأكسد مع الزمن مكوّناً طبقة خضراء (الزنجار) تحميه من التآكل العميق.", "source": "Royal Society of Chemistry — Copper"},
    {"topic": "علوم وكيمياء", "title": "تركيب الماء وخواصه الشاذة", "body": "الماء مركب من ذرتي هيدروجين وذرة أكسجين (H2O)، يغطي نحو 71% من سطح الأرض، وأغلب مائه مالح في المحيطات. جليده أقل كثافة من سائله (على خلاف أغلب المواد)، ولذلك يطفو الجليد — خاصية حاسمة لحياة البحار المتجمدة.", "source": "USGS — Water properties"},
    {"topic": "علوم وكيمياء", "title": "الزلازل وحدوثها عند حدود الصفائح", "body": "تحدث معظم الزلازل عند حدود الصفائح التكتونية حيث تتحرك الصخور بانزلاق فجائي بعد تراكم ضغط طويل، فتنطلق موجات زلزالية. تُقاس شدة اهتزازها التاريخي بمقياس ميركالي المعدّل، أما قوتها الكلية فبمقياس العزم الزلزالي (بديل ريختر الحديث).", "source": "USGS — Earthquake facts"},
    {"topic": "تاريخ إسلامي", "title": "بداية الوحي والتقويم الهجري", "body": "وفق الرواية الإسلامية المشهورة نزل أول الوحي على النبي محمد ﷺ في غار حراء قرب مكة سنة 610م تقريباً، وهاجر إلى المدينة سنة 622م، ومنذ هجرته يُحسب التقويم الهجري (1هـ). تُروى الأحداث بالسند في كتب السيرة والحديث.", "source": "الموسوعة الإسلامية / كتب السيرة المشهورة"},
    {"topic": "تاريخ عام وجغرافيا", "title": "الخوارزمي وأصل كلمة خوارزمية", "body": "محمد بن موسى الخوارزمي (نحو 780–850م) عالم رياضيات وفلك وفلكي مسلم في بيت الحكمة ببغداد؛ كتبه في الجبر والخوارزميات نُقلت إلى اللاتينية، ومن تحريف اسمه اللاتيني (Algoritmi) جاءت كلمة algorithm الحديثة لأي إجراء خطوة-بخطوة لحل مسألة.", "source": "Encyclopaedia Britannica — Muhammad ibn Musa al-Khwarizmi"},
    {"topic": "تاريخ إسلامي", "title": "ابن سينا وكتاب القانون في الطب", "body": "ابن سينا (980–1037م) فيلسوف وطبيب موسوعي، أشهر مؤلفاته «القانون في الطب» الذي دُرّس في جامعات أوروبا قروناً، و«الشفاء» في الفلسفة والمنطق. دمج في القانون بين الطب اليوناني الهندي والفارسي التجريبي في عصره.", "source": "Encyclopaedia Britannica — Avicenna"},
    {"topic": "لغات", "title": "بنية اللغة العربية وانتشارها", "body": "العربية لغة سامية تُبنى مفرداتها غالباً على جذور (أغلبها ثلاثية) تتشكل منها أوزان صرفية متعددة الدلالات. يتحدث بها كلغة أم أكثر من 300 مليون شخص، وهي لغة القرآن الرسمية واللغة الأدبية المشتركة في العالم العربي.", "source": "Encyclopaedia Britannica — Arabic language"},
    {"topic": "أديان وثقافات", "title": "أديان العالم الكبرى من حيث الانتشار", "body": "أكثر أديان العالم عدداً: المسيحية (~31%) ثم الإسلام (~24%) ثم الهندوسية (~15%) ثم البوذية (~7%) وفق تقديرات مركز بيو البحثية الأخيرة؛ وتتنوع بقيتها بين عقائد إقليمية وفلسفية كثيرة. الأرقام تقديرات سكانية سنوية يتحدثها.", "source": "Pew Research Center — Global religious composition"},
]


def _store_path() -> Path:
    _DIR.mkdir(parents=True, exist_ok=True)
    return _STORE


def _load() -> list[dict[str, Any]]:
    path = _store_path()
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        with contextlib.suppress(Exception):
            rows.append(json.loads(line))
    return rows


def _save(rows: list[dict[str, Any]]) -> None:
    path = _store_path()
    tmp = path.with_suffix(".tmp")
    body = "\n".join(json.dumps(r, ensure_ascii=False) for r in rows)
    tmp.write_text(body + ("\n" if body else ""), encoding="utf-8")
    tmp.replace(path)


def _new_id() -> str:
    return "kb-" + uuid.uuid4().hex[:10]


def seed_if_empty() -> int:
    """Populate the base with curated sourced entries (idempotent)."""
    with _LOCK:
        rows = _load()
        if rows:
            return 0
        now = time.time()
        for e in SEED_ENTRIES:
            rows.append(
                {
                    "id": _new_id(),
                    "topic": e["topic"],
                    "title": e["title"],
                    "body": e["body"],
                    "source": e["source"],
                    "audience": "owner",
                    "knowledge_status": "legacy_review_required",
                    "evidence": [],
                    "pending_verification": True,
                    "pending_audience": True,
                    "attest_count": 0,
                    "attest_done": 0,
                    "created_at": now,
                    "updated_at": now,
                }
            )
        _save(rows)
        return len(rows)


def list_entries(*, topic: str | None = None, audience: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
    seed_if_empty()
    rows = _load()
    if topic:
        rows = [r for r in rows if str(r.get("topic") or "") == topic]
    if audience == "all":
        from zimil.core.change_policy import memory_admission

        rows = [
            r for r in rows
            if str(r.get("audience") or "owner") == "all"
            and memory_admission({
                "source": str(r.get("source") or "").strip(),
                "captured_at": r.get("created_at"),
                "category": str(r.get("topic") or "عام"),
                "access": "all",
                "review_status": str(r.get("verification_status") or "candidate"),
                "reviewer": str(r.get("verified_by") or "").strip(),
                "owner_approved": True,
                "evidence": r.get("evidence") or [],
            })["reusable_without_fresh_search"]
        ]
    rows.sort(key=lambda r: float(r.get("created_at") or 0))
    return rows[: max(1, min(500, int(limit)))]


def lookup(query: str, *, audience: str | None = None, limit: int = 5) -> list[dict[str, Any]]:
    """Instant local retrieval: token-overlap scoring over stored entries."""
    seed_if_empty()
    rows = _load()
    if audience == "all":
        from zimil.core.change_policy import memory_admission

        reusable = []
        for row in rows:
            if str(row.get("audience") or "owner") != "all":
                continue
            admission = memory_admission({
                "source": str(row.get("source") or "").strip(),
                "captured_at": row.get("created_at"),
                "category": str(row.get("topic") or "عام"),
                "access": "all",
                "review_status": str(row.get("verification_status") or "candidate"),
                "reviewer": str(row.get("verified_by") or "").strip(),
                "owner_approved": bool(row.get("owner_approved")),
                "evidence": row.get("evidence") or [],
            })
            if admission["reusable_without_fresh_search"]:
                reusable.append(row)
        rows = reusable
    q_tokens = _tokens(query)
    if not q_tokens:
        return []
    scored: list[tuple[float, dict[str, Any]]] = []
    for r in rows:
        hay = f"{r.get('title') or ''} {r.get('body') or ''} {r.get('topic') or ''}".lower()
        toks = _tokens(hay)
        hits = len(q_tokens & toks)
        # A single shared word is not enough to establish relevance for a
        # multi-word query. Requiring independent token overlap prevents
        # unrelated legacy entries from leaking into candidate lookups.
        min_hits = 1 if len(q_tokens) <= 1 else max(2, (len(q_tokens) + 1) // 2)
        if hits < min_hits:
            continue
        title_hits = len(q_tokens & _tokens(str(r.get("title") or "")))
        score = hits + title_hits * 2
        scored.append((score, r))
    scored.sort(key=lambda p: p[0], reverse=True)
    return [r for _, r in scored[: max(1, min(20, int(limit)))]]


def add_entry(
    *,
    title: str,
    body: str,
    topic: str = "عام",
    source: str = "",
    audience: str | None = None,
    evidence: list[dict[str, Any]] | None = None,
    verification_status: str = "unverified",
    reviewer: str = "",
    owner_approved: bool = False,
) -> dict[str, Any]:
    """Add a new stored fact. Runs the five-round audit with the current base.

    When the owner has not decided the audience yet, the entry is stored
    owner-only with ``pending_audience=True`` and the caller must ask the
    owner (ZiMiL asks by itself) before it opens to everyone.
    """
    from zimil.core.audit5 import five_round_audit

    clean_topic = topic if topic in TOPICS else "عام"
    evidence_rows = [e for e in (evidence or []) if isinstance(e, dict)]
    audit = five_round_audit(
        title=str(title or ""),
        body=str(body or ""),
        kind="knowledge",
        existing=[{"title": r.get("title"), "body": r.get("body")} for r in _load()],
        sources=str(source or ""),
        evidence=evidence_rows,
        verification_status=(
            "verified" if str(verification_status).lower() == "verified" and str(reviewer or "").strip()
            else "unverified"
        ),
        reviewer=reviewer,
        audience=audience or "owner",
    )
    verified = audit.get("factual_reliability_status") == "verified"
    from zimil.core.change_policy import memory_admission

    evidence_source = next(
        (str(row.get("source") or row.get("url") or "").strip()
         for row in evidence_rows if row.get("source") or row.get("url")),
        "",
    )
    admission = memory_admission({
        "source": str(source or evidence_source).strip(),
        "captured_at": time.time(),
        "category": clean_topic,
        "access": "owner",
        "review_status": "verified" if verified else "candidate",
        "reviewer": reviewer,
        "evidence": evidence_rows,
    })
    verified = verified and admission["tier"] == "verified_reusable"
    requested_audience = str(audience or "").strip()
    aud = requested_audience if requested_audience in ("owner", "all") else "owner"
    pending_audience = requested_audience not in ("owner",) and not owner_approved
    pending_verification = not verified
    # Verification and sharing are separate owner decisions.
    if not verified or (aud == "all" and not owner_approved):
        aud = "owner"
        pending_audience = requested_audience == "all" or requested_audience == "" or pending_audience
    now = time.time()
    entry = {
        "id": _new_id(),
        "topic": clean_topic,
        "title": str(title or "").strip()[:160],
        "body": str(body or "").strip()[:4000],
        "source": str(source or "").strip()[:300],
        "audience": aud,
        "owner_approved": bool(owner_approved and aud == "all"),
        "knowledge_status": "verified" if verified else "candidate_unverified",
        "evidence": evidence_rows,
        "verification_status": "verified" if verified else "unverified",
        "pending_verification": pending_verification,
        "pending_audience": pending_audience,
        "attest_count": 0,
        "attest_done": 0,
        "created_at": now,
        "updated_at": now,
        "audit": {
            "audit_completeness_pct": audit.get("audit_completeness_pct"),
            "heuristic_quality_pct": audit.get("heuristic_quality_pct"),
            "factual_reliability_status": audit.get("factual_reliability_status"),
            "verdict": audit.get("verdict"),
            "merge_advice": audit.get("merge_advice"),
        },
    }
    with _LOCK:
        rows = _load()
        rows.append(entry)
        _save(rows)
    try:
        from zimil.ops.change_log import record_change

        record_change(
            entity_type="knowledge", entity_id=entry["id"], action="add_candidate",
            requested_by=reviewer or "system", reason=str(source or "إضافة معلومة جديدة"),
            summary=str(title or "")[:160], scope=aud or "owner",
            owner_approved=bool(owner_approved), interface="knowledge_base.add_entry",
            dependencies=["local knowledge JSONL store", "five-round audit", "structured evidence"],
            preserve=["existing knowledge entries are retained"],
            tests=["duplicate/conflict scan", "evidence and freshness gate"],
            rollback=["mark the entry owner-only and pending review; do not delete source data"],
            duplicate_check=["compared with current knowledge entries"],
            replaced_item="none — new knowledge entry",
            tested=False, test_details=f"five-round completeness {audit.get('audit_completeness_pct')}%; factual status {audit.get('factual_reliability_status')}",
        )
        entry["change_log_status"] = "recorded"
    except Exception:
        entry["change_log_status"] = "unavailable"
    entry["needs_owner_audience_decision"] = pending_audience
    return entry


def set_audience(entry_id: str, audience: str) -> dict[str, Any] | None:
    aud = str(audience or "").strip()
    if aud not in ("owner", "all"):
        raise ValueError("الجمهور لازم يكون 'owner' أو 'all'.")
    with _LOCK:
        rows = _load()
        for r in rows:
            if str(r.get("id") or "") == str(entry_id):
                status = str(r.get("knowledge_status") or "candidate_unverified")
                if aud == "all" and status not in ("verified", "verified_legacy"):
                    raise ValueError("لا يمكن مشاركة معلومة قبل توثيقها والتحقق من أدلتها.")
                if aud == "all" and status == "verified":
                    from zimil.core.change_policy import memory_admission

                    admission = memory_admission({
                        "source": str(r.get("source") or "").strip(),
                        "captured_at": r.get("created_at"),
                        "category": str(r.get("topic") or "عام"),
                        "access": "all",
                        "review_status": str(r.get("verification_status") or "candidate"),
                        "reviewer": str(r.get("verified_by") or "").strip(),
                        "owner_approved": True,
                        "evidence": r.get("evidence") or [],
                    })
                    if admission["tier"] != "verified_reusable":
                        raise ValueError("لا يمكن مشاركة المعلومة: سجل الأدلة غير مكتمل أو غير قابل للمراجعة.")
                r["audience"] = aud
                r["owner_approved"] = aud == "all"
                r["audience_approved_by"] = "owner" if aud == "all" else ""
                r["audience_approved_at"] = time.time() if aud == "all" else None
                r["pending_audience"] = False
                r["attest_count"] = 0
                r["attest_done"] = 0
                r["updated_at"] = time.time()
                _save(rows)
                result = dict(r)
                try:
                    from zimil.ops.change_log import record_change

                    record_change(
                        entity_type="knowledge", entity_id=entry_id, action="set_audience",
                        requested_by="owner", reason="قرار المالك بشأن جمهور المعرفة",
                        summary=str(r.get("title") or "")[:160], scope=aud,
                        owner_approved=True, interface="knowledge_base.set_audience",
                        dependencies=["knowledge evidence record", "owner audience decision"],
                        preserve=["knowledge body and source are unchanged"],
                        tests=["verified status", "fresh structured evidence", "owner approval gate"],
                        rollback=["set audience back to owner; preserve audit history"],
                        duplicate_check=["entry ID checked against stored knowledge"],
                        replaced_item="audience: " + str("owner" if aud == "all" else "all"),
                        tested=True, test_details="admission gate passed before audience change",
                    )
                    result["change_log_status"] = "recorded"
                except Exception:
                    result["change_log_status"] = "unavailable"
                return result
    return None


def verify_entry(
    entry_id: str, *, evidence: list[dict[str, Any]], reviewer: str,
) -> dict[str, Any] | None:
    """Promote a candidate only after structured evidence and explicit review."""
    from zimil.core.audit5 import five_round_audit

    rows_evidence = [e for e in evidence if isinstance(e, dict)]
    with _LOCK:
        rows = _load()
        for row in rows:
            if str(row.get("id") or "") != str(entry_id):
                continue
            audit = five_round_audit(
                "knowledge", str(row.get("title") or ""), str(row.get("body") or ""),
                evidence=rows_evidence, verification_status="verified",
                reviewer=reviewer,
                audience="owner",
            )
            if audit.get("factual_reliability_status") != "verified":
                raise ValueError("الأدلة غير مكتملة: يلزم مصدر وتاريخ وصول ونص داعم.")
            from zimil.core.change_policy import memory_admission

            admission = memory_admission({
                "source": str(row.get("source") or "").strip(),
                "captured_at": row.get("created_at"),
                "category": str(row.get("topic") or "عام"),
                "access": "owner",
                "review_status": "verified",
                "reviewer": reviewer,
                "evidence": rows_evidence,
            })
            if admission["tier"] != "verified_reusable":
                raise ValueError("الأدلة لا تستوفي سياسة قبول المعرفة المشتركة.")
            row["evidence"] = rows_evidence
            row["verification_status"] = "verified"
            row["verified_by"] = str(reviewer or "owner")[:80]
            row["reviewed_at"] = time.time()
            row["knowledge_status"] = "verified"
            row["pending_verification"] = False
            row["audit"] = {
                "audit_completeness_pct": audit.get("audit_completeness_pct"),
                "heuristic_quality_pct": audit.get("heuristic_quality_pct"),
                "factual_reliability_status": audit.get("factual_reliability_status"),
                "verdict": audit.get("verdict"),
            }
            row["updated_at"] = time.time()
            _save(rows)
            result = dict(row)
            try:
                from zimil.ops.change_log import record_change

                record_change(
                    entity_type="knowledge", entity_id=entry_id, action="verify",
                    requested_by=reviewer or "owner", reason="مراجعة الأدلة وتوثيق المعلومة",
                    summary=str(row.get("title") or "")[:160], scope=str(row.get("audience") or "owner"),
                    owner_approved=bool(str(reviewer or "").strip()), interface="knowledge_base.verify_entry",
                    dependencies=["structured evidence", "five-round audit"],
                    preserve=["original knowledge text retained"],
                    tests=["source, timestamp and supporting passage validated", "freshness gate passed"],
                    rollback=["return status to candidate and keep the evidence history"],
                    duplicate_check=["existing knowledge entries checked during initial admission"],
                    replaced_item="candidate verification state",
                    tested=True, test_details="evidence review passed",
                )
                result["change_log_status"] = "recorded"
            except Exception:
                result["change_log_status"] = "unavailable"
            return result
    return None


def attest(entry_id: str) -> dict[str, Any] | None:
    """One owner attestation toward the 7x settle gate (no edit in between)."""
    with _LOCK:
        rows = _load()
        for r in rows:
            if str(r.get("id") or "") == str(entry_id):
                r["attest_count"] = min(ATTEST_TARGET, int(r.get("attest_count") or 0) + 1)
                if r["attest_count"] >= ATTEST_TARGET:
                    r["attest_done"] = 1
                r["updated_at"] = time.time()
                _save(rows)
                return dict(r)
    return None


def pending_audience_entries() -> list[dict[str, Any]]:
    return [r for r in _load() if r.get("pending_audience")]


__all__ = [
    "TOPICS",
    "ATTEST_TARGET",
    "seed_if_empty",
    "list_entries",
    "lookup",
    "add_entry",
    "set_audience",
    "verify_entry",
    "attest",
    "pending_audience_entries",
]
