"""ZiMiL (زميل) v2.0.0 — multi-agent, cloud-ready HTTP/SSE server."""

from __future__ import annotations

import hashlib
import ipaddress
import hmac
import base64
import json
import os
import re
import ssl
import sys
import time
import threading
import urllib.parse
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from zimil.ops import backup
from zimil.core import config
from zimil.ops.auth import OWNER_SESSION_TTL_SECONDS, SESSION_COOKIE_NAME, AuthStore
from zimil.web.web_routes_hub import handle_hub_delete, handle_hub_get, handle_hub_post
from zimil.memory.router_memory import (
    ChatStore,
    GenerationStopped,
    MemoryStore,
    ModelRouter,
    RuntimeConfigStore,
    get_search_engine_label,
    sanitize_output,
    synthesize_tts_gemini,
)
from tools import ToolContext, build_default_registry
from zimil.brain.zimil_suite import (
    HR_COACHING_TOOLS,
    PRACTICE_PLATFORMS,
    VOICE_PRESET_CATALOG,
    ZIMIL_TEMPLATES,
    AgentMemoryHub,
    ask_personal_docs,
    benchmark_model_quality,
    build_daily_digest_text,
    check_memory_drift,
    compute_quota_savings,
    delete_personal_doc,
    delete_playbook,
    delete_routine,
    export_brain_jsonl,
    generate_video_storyboard,
    get_agent_leaderboard,
    get_connector_guide,
    get_github_diff_summary,
    get_missing_tool_helper,
    get_providers_setup_guide,
    increment_playbook_use,
    index_personal_doc,
    list_knowledge_graph,
    list_personal_docs,
    list_playbooks,
    list_regression_checks,
    list_routines,
    record_agent_attempt,
    run_arena_compare,
    run_deep_maintenance,
    run_regression_checks,
    run_routine,
    save_playbook,
    save_regression_check,
    save_routine,
    scan_knowledge_graph,
    send_telegram_digest,
    set_relation_context,
)
from zimil.core.privacy_packs import (
    build_workspace_snapshot_zip,
    compute_cost_tracker,
    get_live_file_activity,
)
from zimil.knowledge.analyze_me import (
    format_style_directive,
)
from zimil.brain.shared_brain import (
    format_shared_brain_hint,
)
from zimil.ops.phone_actions import (
    add_note,
    add_task,
    delete_note,
    delete_task,
    list_notes,
    list_tasks,
    toggle_task,
)
from zimil.voice.owner_biometrics import VALID_ACTIONS as _BIO_VALID_ACTIONS
from zimil.voice.owner_biometrics import MAX_FAILURES as _BIO_MAX_FAILURES
from zimil.voice.owner_biometrics import FaceProfileStore
from zimil.voice.voice_guard import MOOD_LABELS_AR, VoiceProfileStore, extract_wav_features
from zimil.web.rules_guard import RULE_CATEGORIES, OwnerNotifyStore, ReportsStore, RulesStore, evaluate_rule_quality, suggest_category
from zimil.ops.task_state import CheckpointStore
from zimil.web.digest_reports import DigestStore, ProjectDigestScheduler, digest_lesson_payload
from zimil.studio.tool_catalog import TRUSTED_SOURCES_NOTE, ToolProposalsStore, catalog_install_fields, install_proposal

_GUEST_RATE_LOCK = __import__("threading").Lock()
_GUEST_RATE_BUCKETS: dict[str, list[float]] = {}


def _is_trusted_proxy_peer(peer_ip: str, trusted_proxy_cidrs: str) -> bool:
    """Return whether the TCP peer belongs to an explicitly trusted proxy CIDR."""
    peer = str(peer_ip or "").strip()
    if not peer:
        return False
    try:
        peer_addr = ipaddress.ip_address(peer)
    except ValueError:
        return False
    if getattr(peer_addr, "ipv4_mapped", None):
        peer_addr = peer_addr.ipv4_mapped
    for raw_cidr in str(trusted_proxy_cidrs or "").split(","):
        cidr = raw_cidr.strip()
        if not cidr:
            continue
        try:
            network = ipaddress.ip_network(cidr, strict=False)
        except ValueError:
            continue
        candidate = peer_addr
        if candidate.version != network.version and getattr(candidate, "ipv4_mapped", None):
            candidate = candidate.ipv4_mapped
        if candidate.version == network.version and candidate in network:
            return True
    return False


def _resolve_trusted_client_ip(
    peer_ip: str,
    cf_ray: str,
    cf_connecting_ip: str,
    trusted_proxy_cidrs: str,
) -> str:
    """Use Cloudflare's client IP only when the socket peer is an allowlisted proxy.

    Forwarded headers are attacker-controlled on a directly exposed origin.
    Configure ZIMIL_TRUSTED_PROXY_CIDRS with the exact reverse-proxy CIDRs;
    an empty setting deliberately trusts no forwarded client-IP headers.
    """
    peer = str(peer_ip or "").strip()
    if not peer or not str(cf_ray or "").strip() or not str(cf_connecting_ip or "").strip():
        return peer
    if not _is_trusted_proxy_peer(peer, trusted_proxy_cidrs):
        return peer
    try:
        forwarded = ipaddress.ip_address(str(cf_connecting_ip).strip())
    except ValueError:
        return peer
    return str(forwarded)


def _smtp_configured() -> bool:
    """True when ZiMiL can actually send mail (DOOZ_SMTP_USER + password set
    via `dooz key` on the owner's Termux — for Gmail that password is an App
    Password, NOT the account password)."""
    import os as _os

    return bool((_os.environ.get("DOOZ_SMTP_USER") or "").strip() and (_os.environ.get("DOOZ_SMTP_PASS") or "").strip())


def _owner_reset_email() -> str:
    """Record 31: owner-account password reset codes go ONLY to the owner's
    approved Gmail (the owner directive), configurable via ZIMIL_OWNER_EMAIL."""
    import os as _os

    return ((_os.environ.get("ZIMIL_OWNER_EMAIL") or "").strip().lower())


def _zimil_auto_voice_mood(mood_raw: object, feats: object) -> str:
    """Record 31: no manual degree picker — classify each sample automatically."""
    m = str(mood_raw or "auto").strip().lower()
    if m in ("normal", "tired", "happy", "calm", "loud"):
        return m
    try:
        rms = float((feats or {}).get("rms") or 0.0)  # type: ignore[attr-defined]
        f0 = float((feats or {}).get("f0_hz") or 0.0)  # type: ignore[attr-defined]
    except Exception:
        return "normal"
    if rms <= 0.0 and f0 <= 0.0:
        return "normal"
    if rms >= 0.16:
        return "loud"
    if f0 >= 215 and rms >= 0.07:
        return "happy"
    if 100 <= f0 <= 145 and rms < 0.07:
        return "tired"
    if rms <= 0.035:
        return "calm"
    return "normal"


def _zimil_send_smtp_email(to_addr: str, subject: str, body_text: str) -> bool:
    """Send one plain email through the configured SMTP relay. Returns False
    (never raises) when SMTP is unset or delivery fails — callers degrade to
    a clear Arabic error instead of crashing the request."""
    import os as _os
    import smtplib
    from email.message import EmailMessage

    user = (_os.environ.get("DOOZ_SMTP_USER") or "").strip()
    pw = (_os.environ.get("DOOZ_SMTP_PASS") or "").strip()
    if not user or not pw or not to_addr:
        return False
    host = (_os.environ.get("DOOZ_SMTP_HOST") or "smtp.gmail.com").strip()
    try:
        port = int((_os.environ.get("DOOZ_SMTP_PORT") or "587").strip())
    except ValueError:
        port = 587
    try:
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = user
        msg["To"] = to_addr
        msg.set_content(body_text)
        with smtplib.SMTP(host, port, timeout=10) as srv:
            srv.starttls()
            srv.login(user, pw)
            srv.send_message(msg)
        return True
    except Exception:
        return False


from zimil.web.voice_verify import (  # noqa: F401  (moved: split step 3, Record 54)
    _enrolled_voice_user_ids,
    _guest_scope_for_path,
    _verify_any_voice_b64,
    _verify_owner_voice_b64,
    _voice_feats_from_b64,
)


def seed_owner_lessons(memory) -> int:
    """Record 32c: persist the owner's strict standing lessons into ZiMiL's memory
    (idempotent — save_lesson dedups, so restarts never duplicate)."""
    seeds = [
        ("process", "التوثيق الفوري قاعدة صارمة", "طلب المالك الصريح المتكرر (Record 32b)",
         "أي معلومة موثقة أو حل مشكلة يُحفظ فوراً كدرس/قاعدة في ذاكرة زميل أثناء المحادثة من غير تأجيل ومن غير انتظار طلب.", "owner-strict,documentation"),
        ("process", "الإيقاف والاستئناف من نقطة التفتيش", "طلب المالك (Record 32c)",
         "ZiMiL يقدر يُوقَف في نص أي رد أو مهمة (زر الإيقاف) فيحفظ نقطة تفتيش (checkpoint) بالخطوات المنجزة، ويُستأنف بالظبط من مكانها مع تطبيق أي تعديل جديد يبعته المستخدم؛ وانقطاع الاتصال يحفظ المهمة تلقائياً بنفس الطريقة.", "owner-strict,checkpoint"),
        ("process", "تفكير زميل المستقل والتنبيه", "طلب المالك (Record 32c)",
         "زميل يفكر من نفسه دورياً أثناء تشغيله على جهاز المالك من غير طلب محدد، ولو فكّر في حاجة تستاهل يبلّغ المالك بأداة owner_notify (جرس) فيدخل يرد عليه في الغرفة الخاصة طبيعي.", "owner-strict,proactive"),
        ("knowledge", "قاموس اللهجة المصرية ونطقها — برنامج صوت زميلي المصري",
         "طلب المالك (Record 37): زميل يتعلّم المصرية الأصيلة من الأفلام والمسلسلات والأغاني (قديمها وجديدها) وبصمات أصوات مستخدميه، ويتكلم بصوته الخاص الجديد — لا يقلّد أي شخص حقيقي أبداً",
         "كلمات مصرية بنطقها ومعناها: إزيك=كيف حالك (تُنطق إزّيّك)، كده=هكذا، أوي/قوي=جداً، دلوقتي=الآن، عشان=لأن/من أجل، برضه=أيضاً، كمان=أيضاً، يلا=هيا بنا، معلش=لا بأس، ماشي=حسناً/تمام، طيب=حسناً، خلاص=انتهى/يكفي، أصلاً=في الأصل، شوية=قليلاً، حبة=قليل من الوقت/القدر، عايز/عاوز=أريد، هات=أعطِ، بص=انظر، استنى=انتظر، بسرعة=فوراً، حلو=جميل/جيد، وحش=سيئ، جدع=شهم وكفء، شاطر=ذكي ومهاري، لسه=ما زال. النطق المصري: الجيم تُنطق [g] كما في جمال وراجل وأجمل، والقاف تُنطق همزة في الكلام العامي (قال←أل، بقى، ليه) وتُحفظ قافاً في الفصحى الرسمية، والتاء المربوطة تُنطق تاء واضحة. هوية صوت زميل: مصري أصيل دافئ وواثق كصديق قاهري ذكي — يُحفظ الاختيار الدائم في بطاقة الصوت (أنماط zimil_voice وegyptian_authentic) ولا يتغير وحده أبداً، ولا يُغيَّر إلا بزر الحفظ الصريح أو بتغيير متعمَّد من المالك. المرحلة التالية بموافقة المالك وتوجيهه: بناء نموذج صوت مخصص بالكامل لزميل من بيانات مرخّصة — صوت أصلي جديد كلياً، لا تقليد لأي شخص حقيقي مهما كان قريباً أو مشهوراً.",
         "owner-strict,egyptian-voice,dialect"),
        ("security", "الأمن السيبراني: دفاع زميل عن نفسه وضوابط الهجوم",
         "طلب المالك (Record 37): زميل يتقن الأمن السيبراني (دفاعي وهجومي) والبرمجة، ويدافع عن نفسه ذاتياً، وأي فعل هجومي يحتاج موافقته الصريحة كل مرة",
         "منهج زميل الأمني: فحص تلقائي مرتين يومياً (كل 12 ساعة افتراضياً عبر ZIMIL_SECURITY_SCAN_HOURS، وإيقافه بـ ZIMIL_SECURITY_SCAN=0) + زر فحص يدوي في تبويب «مراجعة دورية» + أداتَا security_scan وself_inspect من المحادثة للمالك. الفحص يمسح: أسراراً مكشوفة مكتوبة في الكود، ملف .env إن تتبّعه Git أو غابت حمايته من .gitignore أو كان مقروءاً للغير، ثغرات المكتبات المعروفة عبر pip-audit (إن ثُبّت)، ونقاط تنفيذ حساسة (eval/exec/shell). الإصلاح التلقائي للآمن فقط: إضافة سطور حماية .env للتجاهل وضبط صلاحيات .env على 600 — والباقي تقرير عربي كامل للمالك: إيه اللي لقاه + الضرر المتوقع + الإصلاح المقترح + أدوات دفاع (pip-audit، bandit، gitleaks، Secret scanning في GitHub، تدوير مفاتيح كل 90 يوماً، مستودع خاص، تحقق ثنائي). قاعدة حديدية منفصلة في القواعد الصارمة: الدفاع والترميم ذاتيان فوراً، وأي فعل هجومي أو اختبار اختراق على هدف خارجي ممنوع تماماً من غير موافقة المالك الصريحة على الفعل بعينه قبل تنفيذه — كل فعل، كل مرة، من غير استثناء.",
         "owner-strict,cybersecurity,self-defense"),
    ]
    saved = 0
    for kind, title, root, fix, tags in seeds:
        try:
            if memory.save_lesson(kind=kind, title=title, root_cause=root, fix=fix, status="verified", source_model="system", tags=tags):
                saved += 1
        except Exception:
            pass
    return saved


def _seed_master_knowledge(memory) -> int:
    """Record 32f owner strict rule: ZiMiL knows EVERYTHING — the full project
    map, the problems we faced + their fixes, and the pending plan/suggestions
    (idempotent via save_lesson dedup, like seed_owner_lessons)."""
    seeds = [
        ("knowledge", "زميل يعرف كل شيء — خريطة المشروع الكاملة",
         "قاعدة المالك الصارمة (Record 32f): زميل يعرف كل حاجة — معلومات وقواعد وأوامر وتاريخنا كله، لا ينقصه شيء",
         "المشروع ZiMiL (زميل): مساعد ذكاء عربي محلي أولاً. القنوات: ويب http://127.0.0.1:8080، تيليجرام، تطبيق APK، وTermux بأمرَي zimil وdooz. القدرات: ذاكرة محلية FTS5+BM25، 31 أداة داخلية، قواعد مالك دائمة تُراجَع قبل الحفظ وتُحقن في كل رد، تفكير استباقي ذاتي مع إشعار جرس، إيقاف/استئناف من نقطة تفتيش (صفر خطأ)، مزامنة صوت وكتابة كلمة بكلمة، فيديو حي (كاميرا وشاشة)، حسابات إيميل ذاتية، تقرير مشروع دوري كل 3 أيام 02:00، وكرة عائمة للوصول السريع. رقم الإصدار موحّد في كل مكان عبر config.APP_VERSION وسكرِبت bump_version. القواعد الثابتة: توثيق فوري، وصف عام يُعاد كتابته كاملاً مع كل تعديل، ممنوع ذكر اسم المالك أو البنية الداخلية على الأسطح العامة، أي قاعدة جديدة بموافقة المالك أولاً، مراجعة ثلاثية قبل وبعد أي تعديل، ترقيم تحديث موحّد في كل مكان.",
         "master-knowledge,owner-strict"),
        ("knowledge", "أخطاء واجهتنا وحلولها — سجل المشاكل الصعبة",
         "Record 32f: توثيق المشاكل التي واجهتنا وحلولها حتى لا تتكرر أبداً",
         "1) دالة do_POST ميتة مكررة (2589 سطراً) في web_app.py — التعريف الأول لا يتنفّذ في بايثون فكانت التعديلات تضيع بصمت؛ الحل: حُذفت، وفحص F811 في CI، وقاعدة فحص التعريفات المكررة قبل تعديل أي ملف كبير. 2) انحراف رقم الإصدار (2.6.0 في الكود مقابل 2.6.11 في الواجهة)؛ الحل: توحيد 2.7.0 في كل مكان + سكرِبت bump_version بقاعدة الترحيل عند 9 + اختبار مانع للانحراف. 3) قفل دخول المالك: بريد الاسترداد من البيئة ZIMIL_OWNER_EMAIL فقط، وrestart عبر dooz restart تُفعّله. 4) لخبطة تعديلات متراكمة: علاجها قاعدة المراجعة الثلاثية ملفاً ملفاً وسطراً سطراً قبل وبعد كل تعديل.",
         "master-knowledge,owner-strict"),
        ("knowledge", "خطة تطوير زميل والاقتراحات المعلقة",
         "Record 32f: اقتراحات المالك والمساعد وحالتها حتى لا يضيع شيء منها",
         "تم في 32f: توحيد الإصدار 2.7.0، أربع قواعد صارمة جديدة (فحص التكرار، مراجعة ثلاثية، ترقيم موحّد، زميل يعرف كل شيء)، أسماء إنجليزية جديدة للوكلاء، إشعار تيليجرام وجرس للتقرير الدوري، حفظ التقرير كدرس بالتاريخ والساعة عند إخفائه، كرة عائمة v1 (محادثة حية/كاميرا وفيديو/شاشة مباشرة/إيقاف). قادم بالترتيب: مهارات منتقاة بأسلوب ECC (مستندات أوفيس حقيقية، محاضرة تتحول أسئلة وتلخيصاً صوتياً، مرآة الذاكرة، لقطة بداية المهمة)، تنظيم ملفات المشروع في مجلدات موضوعية على مراحل آمنة، تقوية الكرة العائمة بعد تجربتها على موبايل المالك. وكيل «الصيّاد» المقترح (مسودات فقط + موافقة المالك على كل إرسال + فحص قانوني) بانتظار قرار المالك. ملحوظة: فيديوهات 13-15 من ملخص الدردشة التانية لم تصل بعد.",
         "master-knowledge,owner-strict"),
        ("knowledge", "تحديث خريطة المشروع وحالة التطوير (Record 32g)",
         "Record 32g: تحديث خريطة المشروع بعد دفعة 32f — الإصدار 2.7.1 و33 أداة",
         "الإصدار الحالي 2.7.1 موحّد في كل مكان عبر bump_version مع فحص CI. الأدوات: 33 أداة داخلية (أضيفت create_office_document لمستندات docx/xlsx/pptx حقيقية تحتاج مكتبات python-docx/openpyxl/python-pptx أو أمر تثبيتها، وlecture_to_questions لتحويل المحاضرات لأسئلة استذكار وملخص صوتي أُوفلاين). قواعد زميل الصارمة: 10 (المراجعة الثلاثية انقسمت: تعديل النفس للمالك فقط، وأي مهمة مطلوبة من مالك أو مستخدم تُراجَع ثلاث مرات قبل وبعد؛ وتقارير الشغل للمالك فقط ممنوع نشرها عاماً). النداء الصوتي: خدمة أندرويد دائمة تسمع «بقولك يا زميل» و«بقول لك يا زميل» فقط عبر فحص الخادم wake/check، وكلما سمعته ردّت وفتحت المحادثة الحية. مرآة الذاكرة: تبويب «الذاكرة» في مركز التحكم لعرض ما حفظه زميل وتعديله وحذفه (تعديل وحذف للمالك). لقطة بداية المهمة: كل مهمة جديدة تحفظ لقطة git (الرئيس الحالي والملفات المعدلة) لمراجعة ما تغيّر فيها. إشعارات المالك تصل على كل الأسطح: جرس الواجهة + تيليجرام (أمرا /digest و/notify للمالك فقط). خطاف تحقق بعد أي تعديل كود: فحص صياغة وتكرار تعريفات تلقائياً.",
         "master-knowledge,owner-strict"),
        ("knowledge", "مشكلة وحل: مشروع Capacitor بلا Kotlin — القوالب الأصلية Java",
         "Record 32f/32g: بناء APK فشل أول مرة، وخدمتا أندرويد قديمتان كانتا لا تُبنيان أصلاً بصمت",
         "السبب: المشروع الأندرويد المولّد بـCapacitor لا يحمل إضافة Kotlin، فملفات القوالب .kt كانت تُنسخ وتُتجاهل ولا تُترجم أبداً (خدمة النداء وسياج وضع الضيف نامتا مبكراً بنفس الطريقة رغم وجودهما في الـmanifest). الإصلاح: كل القوالب الأصلية في المشروع Java تُبنى أكيداً بـjavac (الكرة العائمة، خدمة النداء الصوتي، سياج وضع الضيف). درس الاختصار الثابت: الاشتباه به في فشل ربط موارد aapt2 فاستُبدل بأيقونة درج تطبيقات عبر activity-alias. القاعدة الدائمة: أي قالب أصلي جديد يكون Java ما لم تُفعَّل Kotlin صراحة في المشروع المولّد، وبناء APK الناجح وحده هو الدليل.",
         "master-knowledge,owner-strict"),
        ("knowledge", "تحديث عقل الكتب والنداء الموثّق (Record 32h)",
         "Record 32h: عقل كتب موثّق في 21 مجالاً، وبصمة صوت على النداء، وتقرير دوري صوتي، وتذكير خصوصية دوري",
         "أداة research_books تبحث في كتب وموسوعات موثوقة (ويكيبيديا عربي/إنجليزي، Open Library، Google Books) في 21 مجالاً: فيزياء، كيمياء، أحياء وطب، فلك وفضاء، رياضيات، أرض وبيئة، تاريخ وحضارات، دين (قرآن وحديث وفقه وسيرة بمصادر أصيلة)، تقنية، برمجة، أمن سيبراني، ذكاء اصطناعي، علم نفس، تعليم وتدريب، اقتصاد، أدب ولغات، فنون، فلسفة ومنطق، قانون ومجتمع، صحة ولياقة، هندسة وطاقة وزراعة. المنهج: مقارنة بين مصادر مستقلة، دمج المتعارض في صياغة واحدة بعد خمس مراجعات (ثقة المصدر، تأكيد مستقل، فحص تعارض، اتساق أرقام، بوابة مالك)؛ المؤكد يُحفظ موثّقاً في الذاكرة، وغير المؤكد والمتعارض ينتظر في قائمة مراجعة المالك. النداء الصوتي محمي ببصمة صوت المالك: بعد سماع العبارة تُقارن عينة صوت قصيرة بالبصمة المسجلة ولا يتابع إلا صوت المالك. التقرير الدوري يصل أيضاً كرسالة صوتية على تيليجرام. المستودع ما زال عاماً باتفاق مؤجل: تذكير دوري للمالك حتى يُجعل خاصاً بعد تجهيز توكن Termux. عدد الأدوات 37، والإصدار 2.7.2.",
         "master-knowledge,owner-strict"),
        ("knowledge", "تحديث الأرشيفنجي والصيّاد ومفاتيح المزودين (Record 33)",
         "Record 33: الأرشيفنجي وكيل الكتب والأرشيف (24 مجالاً + دورة يومية)، والصيّاد اكتشاف عملاء حقيقيين، وبصمة صوت لكل الأكاونتات، ومفاتيح مزودين متعددة بتبديل تلقائي، وبوابة قرار المالك، وتذكير خصوصية يومي",
         "الأرشيفنجي (كان عقل الكتب): وكيل متخصص في جمع وتحليل وفهم ودمج المعلومات من الكتب والوثائق والخرائط واللغات والبرديات والملفات في 24 مجالاً (أضيف: مخطوطات وبرديات ووثائق قديمة، لغات العالم واللسانيات، خرائط وأطالس). مصادر جديدة: ويكي مصدر للنصوص الأولية، الأرشيف المفتوح للمخطوطات والكتب القديمة، ويكاموس للغات. خمس مراجعات قانون لا يتغير، والمؤكد 100% فقط يُحفظ موثقاً. دورة يومية كل 24 ساعة تعمّر أضعف المجالات أولاً (تبديل تلقائي بين حسابات المزودين: GEMINI_API_KEY_2..9 أو مفصولة بفاصلة — عند نفاد حصة مفتاح يبدّل زميل على اللي بعده). الصيّاد يصطاد عملاء محتاجين خدمة المالك من خرائط OpenStreetMap وبحث الويب، يجمّع بياناتهم المنشورة، يكتشف إشارات احتياجهم، يكتب لكل واحد رسالة فريدة، وينتظر موافقة المالك قبل أي إرسال (إيميل/تيليجرام فعلي عند التهيئة، واتساب وسوشيال روابط بضغطة). النداء الصوتي يتحقق من بصمة أي أكاونت مسجل (مالك أو مستخدم) — الدوشة والمزيكا والأصوات الغريبة بتتسكت. الردود عند غياب النت أو سقوط المزودين بتطلع فوراً من الذاكرة الموثقة. قاعدة صارمة جديدة: أي جديد يسأل المالك أولاً (للمالك فقط أم للجميع؟) ويظهر في كل تقرير لحد الحسم، ويقدر يعدّل أو يمسح من الذاكرة. تذكير المستودع الخاص بقى يومي برابط سريع وشرح، ويختفي لما يشوفه ويرجع تاني يوم، ويقف لو GitHub أكد إنه بقى خاص (وجعله خاص لا يوقف عمل زميل على المشروع من Termux بالتوكن). كل أزرار وأسماء الواجهة اتراجعت وبقت واضحة ومبسطة بالعربي. عدد الأدوات 40، والوكلاء 18، والإصدار 2.7.4.",
         "master-knowledge,owner-strict"),
        ("knowledge", "تحديث إعلان الخطة والذاكرة المقيّمة وبصمة 120 دقيقة والصيّاد المحلّل (Record 34)",
         "Record 34: زميل يعلن خطته قبل الشغل ويقبل التصحيح أثناءه، والذاكرة منظمة بأقسام مع فحص وتقييم بالنسبة المئوية لكل درس، وبصمة صوت 120 دقيقة بإشعار تفعيل وتحديث أسبوعي وتنظيف، والصيّاد يقيّم العميل المحتمل بروابط تواصل ودولة محددة، وزر مالك فقط لآخر نسخة Drive، وقاعدة مراجعة شاملة بعد أي تعديل ذاتي حتى صفر أخطاء",
         "نمط «فكّر واعلن ونفّذ»: زميل يبدأ كل طلب بإعلان بسيط (فهمت إيه/هعمل إيه بالترتيب) ثم يشتغل خطوة خطوة ويعلن كل خطوة، ويقبل الإيقاف والتصحيح النصي/الصوتي أثناء الشغل فيعيد التحليل ويصحّح خطته. للمستخدم يظهر زميل وحده؛ وللمالك وحده تظهر تفاصيل التنفيذ (الوكيل المسؤول والنموذج ومستوى التفكير) في خطوة الخطة والخطوات. الذاكرة مرآة منظمة بأقسام حسب النوع، وكل درس له زر «فحص وتقييم» من المِستر يرجع: دوره ونوعه، أهميته %، فايدته %، وضوحه %، ثقته %، مشكلاته وحلوله، وتوصية واضحة (يُحتفظ/يُراجَع/يُعدَّل). بصمة الصوت: التعلّم بيجمع دقائق حقيقية محلّلة (عينات >=1.2 ثانية، من غير حفظ صوت خام)، والجاهزية = 120 دقيقة + كل الدرجات الخمس. عند الاكتمال يوصل إشعار بزر «فعّل بصمة صوتك» يودّي لقسم البصمة في تبويب السرعة والاستهلاك، وهناك الأدوات ظاهرة لكن مقفلة لحد الاعتماد. كل أسبوع: تنظيف تلقائي (يمسح القصير والمكرر ويحتفظ بالأوضح، ومن غير ما ينزل تحت 120 دقيقة بعد الاكتمال) ثم إشعار «تم تحديث بصمة صوتك». أي أكاونت (مالك أو مستخدم) نفس التجربة على حسابه. الصيّاد: يقيّم كل مرشح (طبيعة شغله + عميل محتمل ولا لأ بنسبة + قابلية وصول + مخاطر + الخطوة الجاية)، وكل وسيلة تواصل رابط بضغطة (تليفون/واتساب/إيميل/سوشيال/موقع/خريطة)، والبحث يقدر يتحدد في دولة بعينها أو عالمياً، وكل مسودة لوحدها في بلوك كود بزرار نسخ مستقل. زر للمالك فقط «تنزيل آخر نسخة احتياطية من Drive» في مركز زميل وبطاقة النسخ الاحتياطي: يجيب أحدث نسخة من Drive المربوط ويستعيدها لقائمة الانتظار بأمان. قاعدة صارمة جديدة: بعد أي تعديل ذاتي مراجعة شاملة (أسماء وأوصاف كل زر وصفحة وخدمة مطابقة لآخر التحديثات + كود واختبارات ولينت وشجرة ورقم إصدار) وإصلاح أي خطأ فوراً وإعادة المراجعة لحد ما كل فحوص GitHub تبقى خضراء — صفر أخطاء في التسليم. كل دفعة انجازاتها تُحفظ هنا فوراً. الإصدار لسه 2.7.4 لحين موافقة المالك على النشر.",
         "master-knowledge,owner-strict"),
        ("knowledge", "تحديث الخطوات المرئية للكل وحماية النموذج للمالك وقواعد مقيّمة وزرّا Drive (Record 35)",
         "Record 35: تصحيحات المالك على الدفعة 34 — كل مستخدم يرى التفكير والخطوات زي المالك، والداخليات (وكيل/نموذج/مستوى تفكير) للمالك فقط، والذاكرة والقواعد قديم وجديد منفصلين مع فحص لكل قاعدة وإعادة حفظ، وDrive بزرّين (حفظ الحالي واستبدال بآخر نسخة)، والصيّاد خدمة لأي مستخدم، وممنوع أي حاجة عن جسر التطوير أو نموذج خارجي جوّه المشروع أو زميل",
         "نمط الشرح الموحّد: المالك والمستخدم الاتنين بيشوفوا إعلان الخطة والتفكير والخطوات خطوة خطوة أثناء الشغل — بما فيها المشكلة اللي بتقابل زميل وهو بيصلحها إزاي (سطر «بنصلّح المسار»). الفرق الوحيد: اسم الوكيل والنموذج ومستوى التفكير يظهروا للمالك بس؛ المستخدم بيشوف «زميل» شغال بهدوء. أي جديد من غير ما المالك يحدد جمهوره: زميل يسأله الأول (للمالك فقط أم للجميع؟) — ولو حدد خلاص. الذاكرة: قديم وجديد في مكانين منفصلين بأقسام وعدّادات، تعديل وحذف وإضافة من نفس المكان. القواعد: نفس الفصل قديم/جديد، وزر «فحص وتقييم» لكل قاعدة (أهمية/فايدة/وضوح/ثقة % + مشكلات + توصية) وزر «خلّي زميل يحفظها تاني» يعيد تثبيتها في الذاكرة الموثقة. بصمة الصوت للمالك بإشعار فيه زرّان: تفعيل في مكان المحادثة الصوتية المباشرة، وتفعيل بصمة وضع المالك من أي جهاز (الكاميرا). Drive بزرّين للمالك فقط من أي مكان: «احفظ نسخة السيرفر الحالي على Drive» و«استبدال بآخر نسخة من Drive» (استبدال كامل للذاكرة مع لقطة أمان تلقائية من النسخة الحالية قبل الاستبدال، ينفع قديم→جديد وجديد→قديم). الصيّاد خدمة جاهزة لأي مستخدم أو المالك: يقول بيبيع/بيعرض إيه + الدولة، والصيّاد يبحث ويقيّم ويجهّز المسودات — والإرسال بموافقة صريحة وروابط ضغطة واحدة. قاعدة صارمة جديدة رقم 16: ممنوع أي ذكر لجسر التطوير الخارجي أو النماذج العاملة على المشروع جوّه المشروع أو زميل؛ الحفظ الخارجي على Drive المربوط للمالك فقط. الإصدار لسه 2.7.4 لحين موافقة المالك على الدمج والنشر.",
         "master-knowledge,owner-strict"),
        ("knowledge", "تحديث نسخ Drive المرقّمة ومراقبة المزامنة وإصلاح كلمة التعرف وموديلات الوكلاء المتخصصة (Record 36)",
         "Record 36: كل نسخة Drive برقم تحديث وتاريخ ووقت في اسمها وزرار السحب يعرض كل النسخ، مراقبة مزامنة Drive كل يومين بإشعار فوري وزر نسخ فوري، إصلاح كلمة التعرف (توحيد قص المسافات والتطبيع القياسي بين التعيين والتحقق وحد أدنى ثابت)، كل وكيل بموديل متخصص في مهمته مع توزيع الحمل، حدود يومية لتوليد الصور والفيديو حماية للتوكن، ونسبة بصمة الصوت للمستخدم وحده من غير أي تفاصيل",
         "نسخ Drive المرقّمة: كل رفع جديد اسمه يحمل رقم تحديث متزايد (v001، v002...) وتاريخ ووقت الرفع، والرقم بيتحسب من قائمة Drive نفسها فبيفضل متسلسل من أي جهاز. زرار السحب للمالك يعرض كل النسخ برقمها وتاريخها ووقتها وزر «اسحب دي» لكل واحدة؛ والسحب استبدال كامل لذاكرة السيرفر (الذاكرة عايشة على السيرفر فالسحب من أي جهاز بينعكس عليها) — قبله دايماً لقطة أمان محلية، ولو النسخة المسحوبة مش الأحدث بتترفع النسخة الحالية رقمياً جديداً على Drive الأول فتقدر تجرب القديمة وترجع للأحدث في أي وقت. مراقبة الصحة: كل يومين بتتأكد إن آخر رفع على Drive حصل في آخر 48 ساعة؛ لو وقفت يروح للمالك إشعار فوري بزرار «اعمل نسخة Drive دلوقتي» بدل انتظار التقرير الأسبوعي. كلمة التعرف: كانت بتتخزن بعد قص المسافات وبتتتحقق من غير قص فمسافة زايدة من كيبورد الموبايل قفلت المالك نهائياً — دلوقتي التعيين والتحقق بيمرّوا بنفس التطبيع (قص أطراف + توحيد قياسي لحروف العربية) وحد أدنى ثابت 6 أحرف. موديلات الوكلاء: كل وكيل متخصص له موديل مفضل في مهمته (كود/مراجعة/بحث/سرعة/عربي...) من مزود مضبوط فعلياً، ويُولَّى أولوية عند التوجيه مع بقاء سلسلة الاحتياطي؛ وده يقدر يشتغل بالتوازي لأن كل وكيل على موديله ومفتاحه. توليد الصور والفيديو بحدود يومية افتراضية (صور 40، فيديو 3) قابلة للتعديل من البيئة حماية لتوكن المزود. للمستخدم العادي نسبة بصمة صوته بس من غير دقايق ولا درجات؛ وتقرير جودة بصمات الصوت تفصيلياً للمالك وحده. التقييم على الدروس أرقام حقيقية محسوبة من الاستخدام والمراجعات الفعلية، والمالك يوافق أو يرفض أو يعدّل كل درس على حدة. الإصدار لسه 2.7.4 لحين موافقة المالك على الدمج والنشر.",
         "master-knowledge,owner-strict"),
        ("knowledge", "تحديث إصلاح الواجهة والأدوات والأمن والمفاتيح والصوت المصري (Record 37)",
         "Record 37: شكاوى المالك من لقطات التطبيق — بطاقات أخطاء مزودين مخيفة (Gemini 504/503 وCohere انقطاع اتصال) أثناء التبديل التلقائي، تسريب نص استدعاء أداة خام (TOOL>>) في الرد المرئي، تبويبات مركز زميل وأزرار عليا غير مستجيبة على الموبايل، فيض بطاقات الذاكرة بروابط مشفرة، بطاقة صوت Gemini بلا زر حفظ فتضيع الاختيارات، وطلبات جديدة: وكيل فيديو يبحث ويشاهد ويقارن، زر فحص شامل للكود سطراً بسطر، زر فحص أمني + فحص تلقائي مرتين يومياً، منظم مفاتيح ولوحة حالتها، تحذير فوري عند إرسال مفتاح في الشات، وبرنامج الصوت المصري الخاص بزميل",
         "أخطاء المزودين العابرة (503/504/انقطاع): إعادة محاولة سريعة على نفس المفتاح ثم المفتاح التالي في البول، ثم إعادة محاولة على نفس النموذج حتى 3 مرات بخطوات هادئة «المحرك مشغول لحظياً — إعادة محاولة سريعة» — كارت خطأ أحمر لا يظهر إلا لو مات آخر نموذج في السلسلة. تسريب الأدوات: الاستخراج صار متسامحاً مع كل الصيغ (TOOL>> و<TOOL> وغياب الإغلاق والـJSON المتداخل والمزروع بفواصل زائدة)، ولو بقيت صيغة مكسورة يُخفي زميل النص الخام وينبّه النموذج مرة واحدة، وتنظيف الرد النهائي يزيل أي بقايا أداة مهما كان شكلها فلا يصل للمستخدم أي نص خام أبداً. الواجهة: تبويبات ومرافق مركز زميل مربوطة بتركيب آمن مع معالجة أخطاء ومهلة وإعادة محاولة فلا تجمّد أبداً (السبب المرجح على الموبايل: كاش خدمة عامل قديم يرجّع الصفحة الرئيسية بدل صفحات الروابط — أُصلح احتياطي التنقل)، أزرار الأرشيفنجي والصيّاد وآخر نسخة Drive مربوطة بـJS نظيف بدل onclick الداخلي، مقاسات موحدة ولف نصوص طويلة وفك ترميز روابط المصادر في بطاقات الذاكرة على الموبايل والكمبيوتر. الصوت: زر حفظ صريح داخل بطاقة الصوت + حفظ تلقائي عند التغيير، يُحفظ النموذج والصوت والنمط في خادم زميل ولا يتغير أبداً وحده؛ وأُضيف نمطان مصريان (مصرية أصيلة وصوت زميل المميز) مع قاموس لهجة ونطق محفوظ كدرس دائم — تدريب نموذج صوت مخصص كلياً مرحلة تالية بموافقة المالك وبيانات مرخصة، من غير تقليد لأي شخص. وكيل الفيديو (video_research): بحث في مصادر متعددة أو روابط معطاة، مشاهدة عبر الترجمة، قراءة أهم التعليقات، وزن المشاهدات واللايكات والتعليقات بدرجات شفافة وترتيب الأفضل ثم تلخيص ومقارنة للمستخدم. الفحص الشامل (self_inspect + زر في المراجعة الدورية): مسح ملف بملف وسطر بسطر لأخطاء الصياغة والتعريفات المكررة والكود الميت وTODO — قراءة فقط، والحذف بقرار المالك. الفحص الأمني (security_scan + زر + تلقائي كل 12 ساعة): أسرار مكشوفة وحماية .env وثغرات مكتبات ونقاط حساسة، إصلاح تلقائي للآمن فقط وتقرير عربي كامل بالضرر والإصلاح وأدوات دفاع مقترحة، وقاعدة صارمة: الدفاع ذاتي والهجوم بموافقة المالك الصريحة كل مرة. منظم المفاتيح (key_status + تبويب مفاتيح في مركز زميل): من الممكن مفاتيح متعددة لكل مزود (الأساسي ثم _2 ثم _3 لDeepSeek كما طلب المالك) وتدوير تلقائي عند نفاد حصة أي مفتاح مع لوحة حالة حية (مخفياً). تحذير المفاتيح: أي مفتاح يُرسل في الشات يُخفى فوراً ولا يُحفظ ولا يُعرض، مع تنبيه فوري للمرسل ونصيحة التدوير — قاعدة صارمة رقم 18. الإصدار 2.7.5 في الكود لحين موافقة المالك على الدمج والنشر الرسمي.",
         "master-knowledge,owner-strict"),
    ]
    saved = 0
    for kind, title, root, fix, tags in seeds:
        try:
            if memory.save_lesson(kind=kind, title=title, root_cause=root, fix=fix, status="verified", source_model="system", tags=tags):
                saved += 1
        except Exception:
            pass
    return saved


def _zimil_platform_key_status(headers) -> str:
    """Record 41: ZiMiL as its own platform. External platforms (chatbots,
    automations, other apps) connect with ZiMiL's OWN platform key
    (env ZIMIL_API_KEY) exactly like they connect to Gemini/OpenAI —
    Authorization: Bearer <key> or X-API-Key. Returns ok/not_configured/bad.
    The key value is never logged or echoed."""
    import hmac as _hmac

    configured = (os.environ.get("ZIMIL_API_KEY") or "").strip()
    auth = str(headers.get("Authorization") or "")
    given = auth[7:].strip() if auth.lower().startswith("bearer ") else str(headers.get("X-API-Key") or "").strip()
    # Record 42: owner-made NAMED keys (🔑 مفاتيح المنصات) work alongside the
    # legacy env key — either one unlocks /v1 as a normal/public user.
    try:
        from zimil.ops import platform_keys as _pkeys

        _named_any = _pkeys.has_any_key()
    except Exception:
        _pkeys = None  # type: ignore[assignment]
        _named_any = False
    if not configured and not _named_any:
        return "not_configured"
    if given and configured and _hmac.compare_digest(given, configured):
        return "ok"
    if given and _pkeys is not None and _pkeys.verify_key(given):
        return "ok"
    return "bad"


def _zimil_owner_digest_voice(text: str) -> None:
    """Record 32h/40: spoken digest voice note.

    Telegram: env-gated voice message to the owner chat (as before).
    Browser/app: a bell notification carrying the spoken text appears in
    the owner room and the UI reads it aloud with the device voice, so the
    periodic report is heard on every surface, not only Telegram."""
    _spoken = str(text or "").strip()
    if _spoken:
        try:
            _state = globals().get("app_state")
            if _state is not None:
                _state.notify.create(
                    title="🗞️ تقرير المشروع الدوري (صوتي)",
                    body=_spoken,
                    kind="digest-voice",
                    chat_id="owner-digest",
                )
        except Exception:
            pass
    _zimil_owner_telegram_voice(_spoken)


def _zimil_owner_telegram_voice(text: str) -> None:
    """Record 32h: spoken digest voice note to the owner chat (env-gated)."""
    try:
        import os as _os_local

        from zimil.web.telegram_bot import send_telegram_voice_bytes

        tok = (_os_local.environ.get("TELEGRAM_BOT_TOKEN") or "").strip()
        chat = (_os_local.environ.get("TELEGRAM_OWNER_CHAT_ID") or "").strip()
        if not (tok and chat):
            return
        audio, mime, _meta = synthesize_tts_gemini(str(text or "")[:900])
        if audio:
            send_telegram_voice_bytes(tok, chat, audio, "digest.wav", mime or "audio/wav")
    except Exception:
        pass


def _repo_is_private() -> bool | None:
    """Record 33: ask GitHub directly when a token is configured.
    Returns True/False, or None when it cannot be determined."""
    try:
        import json as _json
        import os as _os_local
        import urllib.request as _u

        token = (_os_local.environ.get("GITHUB_TOKEN") or "").strip()
        if not token:
            return None
        user = (_os_local.environ.get("GITHUB_USERNAME") or "").strip()
        repo = (_os_local.environ.get("DOOZ_DEFAULT_GITHUB_REPO") or "").strip()
        if not (user and repo):
            return None
        req = _u.Request(
            f"https://api.github.com/repos/{user}/{repo}",
            headers={"Authorization": f"Bearer {token}", "User-Agent": "ZiMiL-reminder"},
        )
        with _u.urlopen(req, timeout=6) as resp:
            data = _json.loads(resp.read().decode("utf-8", errors="replace"))
        return bool(data.get("private"))
    except Exception:
        return None


def _seed_private_repo_reminder(db_path) -> None:
    """Record 33: DAILY nudge until the repo is private (owner directive:
    «كل يوم يفكرني» — hideable any day, returns the next day, stops for good
    once GitHub confirms the repo is private)."""
    try:
        import os as _os_local
        from datetime import date

        from zimil.memory.sync_reminders import create_reminder, sync_reminders_since

        if _repo_is_private() is True:
            return
        today = date.today().isoformat()
        payload = sync_reminders_since(Path(db_path), "owner", 0, include_deleted=True) or {}
        items = payload.get("items") or payload.get("reminders") or []
        marker = "مستودع المشروع خاصاً"
        if any(marker in str(i.get("title") or "") and str(i.get("due_date") or "")[:10] == today for i in items):
            return  # today's reminder already shown (even if hidden/done)
        user = (_os_local.environ.get("GITHUB_USERNAME") or "").strip()
        repo = (_os_local.environ.get("DOOZ_DEFAULT_GITHUB_REPO") or "").strip()
        link = f"https://github.com/{user}/{repo}/settings" if (user and repo) else "https://github.com/settings/repositories"
        create_reminder(
            Path(db_path),
            "owner",
            "تذكير يومي: اجعل مستودع المشروع خاصاً (Private)",
            today,
            due_time="09:00",
            category="general",
            notes=(
                "ازاي تعمله خاص (دقيقتين): "
                "1) اعمل توكن وصول من GitHub وحطه في Termux (عشان المزامنة متقفش) "
                "2) افتح رابط الإعدادات وروح تحت لآخر الصفحة Danger Zone ← Change visibility ← Make private: "
                f"{link} "
                "بعد ما تعمله احذف التذكير ده من قائمة التذكيرات وهسكت عنه للأبد. "
                "تقدر تخفي التذكير النهاردة وهيرجع بكرة لحد ما يتنفذ."
            ),
            source_channel="system",
        )
    except Exception:
        pass


def _zimil_owner_canonical_id(app_state: Any, fallback: str = "owner") -> str:
    try:
        ow = app_state.auth.get_owner()
        if ow:
            return str(ow["id"])
    except Exception:
        pass
    return str(fallback or "owner")


def _zimil_voiceprint_maybe_notify(app_state: Any, uid: str, *, refreshed: bool = False) -> bool:
    """Record 34: when the 120-minute voiceprint learning completes, notify
    ONCE with a button into the activation spot. Activation happens in the
    voiceprint settings (bench tab) — the controls stay visible there but
    locked until ready+approved, exactly as the owner designed."""
    try:
        st = app_state.voice.learning_status(uid)
        if not st.get("ready"):
            return False
        if not refreshed and st.get("notified_at"):
            return False
        owner_id = _zimil_owner_canonical_id(app_state)
        is_owner_uid = str(uid) == owner_id or str(uid) == "owner"
        minutes = st.get("minutes") or 120
        if refreshed:
            title = "🎙️ تم تحديث بصمة صوتك"
            body = (
                f"راجعنا وحلّلنا تسجيلات صوتك ونضّفناها: احتفظنا بالعينات الواضحة "
                f"الأقوى ({minutes} دقيقة تعلّم) ومسحنا القصير والمكرر. بصمتك محدّثة "
                "ودقتها أعلى دلوقتي. من تبويب «سرعة زميل والاستهلاك» تقدر تراجع حالة البصمة في أي وقت."
            )
        else:
            title = "🎙️ بصمة صوتك خلصت — جاهزة للتفعيل"
            body = (
                f"زميل خلّص تعلّم بصمة صوتك ({minutes} دقيقة تحليل وحفظ لكل درجات صوتك "
                "ونبراته بالتفاصيل). دوس الزر تحت لتفعيلها من مكانها: بعد التفعيل هيسمع "
                "صوتك إنت بس في المحادثات الصوتية المباشرة والنداء من بعيد — لا أصوات "
                "غريبة ولا دوشة ولا مزيكا. التحديث الأسبوعي التلقائي شغال في الخلفية."
            )
        if is_owner_uid:
            app_state.notify.create(
                title=title, body=body, kind="voiceprint",
                chat_id="owner-digest", action_url="#voiceprint-settings",
                action_url_2="#owner-device-card",
                action_label_2="🎙️ بصمة وضع المالك (من أي جهاز)",
            )
        else:
            from datetime import date as _date

            from zimil.memory.sync_reminders import create_reminder

            create_reminder(
                Path(app_state.memory.db_path), str(uid), title,
                _date.today().isoformat(), due_time="09:00", category="general",
                notes=body + " لتفعيل البصمة: افتح «سرعة زميل والاستهلاك» في مركز زميل وفعّلها من قسم بصمة الصوت هناك. أول ما تفعّلها، التذكير ده بيختفي.",
                source_channel="system",
            )
        app_state.voice.mark_learning_notified(uid)
        return True
    except Exception:
        return False


def _zimil_drive_health_check(app_state: Any) -> None:
    """Record 36: every 2 days verify the last Drive upload is fresh; when
    the sync stalls, notify the owner IMMEDIATELY (never waiting for the
    weekly report) with a one-tap button that uploads a fresh numbered
    copy right now. Server-alive only, like the other daily jobs."""
    try:
        from zimil.ops import backup as _bk

        if not _bk.drive_status().get("configured"):
            return
        health = _bk.drive_health_status()
        if not health.get("due"):
            # Record 38: sync is healthy again — any pending drive_health
            # alerts resolve themselves immediately (and never re-fire).
            try:
                for _x in app_state.notify.list_items(pending_only=True, limit=20):
                    if str(_x.get("kind") or "") == "drive_health":
                        app_state.notify.resolve(int(_x["id"]))
            except Exception:
                pass
            return
        # Confirm against Drive itself before alarming (local meta can be
        # missing on a fresh server): a recent newest file means healthy.
        try:
            items = _bk.drive_list_backups(limit=1)
        except Exception:
            items = []
        if items:
            newest_ts = 0.0
            try:
                from datetime import datetime as _dt

                newest_ts = _dt.fromisoformat(
                    str(items[0].get("modified_time") or "").replace("Z", "+00:00")
                ).timestamp()
            except Exception:
                newest_ts = 0.0
            if newest_ts and (time.time() - newest_ts) < _bk.HEALTH_MAX_AGE_SECONDS:
                _bk.record_drive_upload(
                    {"uploaded_at": newest_ts, "name": items[0].get("name") or "", "version": items[0].get("version")}
                )
                # Record 38: Drive itself is fresh — clear stale alerts.
                try:
                    for _x in app_state.notify.list_items(pending_only=True, limit=20):
                        if str(_x.get("kind") or "") == "drive_health":
                            app_state.notify.resolve(int(_x["id"]))
                except Exception:
                    pass
                return
        pending = app_state.notify.list_items(pending_only=True, limit=20)
        if any(str(x.get("kind") or "") == "drive_health" for x in pending):
            return
        last_name = str(health.get("last_name") or "")
        age = health.get("age_hours")
        if last_name:
            detail = f"آخر نسخة مرفوعة: {last_name} (من {age} ساعة)."
        else:
            detail = "لسه مفيش أي نسخة مرفوعة على Drive من السيرفر ده."
        app_state.notify.create(
            title="📡 مزامنة Drive محتاجة نسخة جديدة",
            body=(
                "مراقبة Drive كل يومين لاحظت إن النسخ الاحتياطية وقفت. "
                + detail
                + " دوس الزر وهنرفع نسخة جديدة برقم تحديث جديد في ساعتها — من غير ما تستنى التقرير الأسبوعي."
            ),
            kind="drive_health",
            chat_id="owner-digest",
            action_url="#owner-device-card",
            action_url_2="#drive-health-upload",
            action_label_2="📤 اعمل نسخة Drive دلوقتي",
        )
    except Exception:
        pass


def _zimil_voiceprint_weekly(app_state: Any) -> None:
    """Record 34: weekly voiceprint refresh — prune weak/short samples, keep
    the clearest coverage (never below the 120-min target once ready), then
    notify «تم تحديث بصمة الصوت». Runs inside the daily jobs; the 7-day
    gate lives in learning_refreshed_at."""
    try:
        owner_id = _zimil_owner_canonical_id(app_state)
        for uid in _enrolled_voice_user_ids(app_state, owner_id):
            try:
                st = app_state.voice.learning_status(uid)
                last = float(st.get("refreshed_at") or 0.0)
                if last and (time.time() - last) < 7 * 24 * 3600:
                    _zimil_voiceprint_maybe_notify(app_state, uid)
                    continue
                if int(st.get("samples_count") or 0) <= 0:
                    continue
                app_state.voice.prune_samples(uid)
                app_state.voice.mark_learning_refreshed(uid)
                _zimil_voiceprint_maybe_notify(app_state, uid, refreshed=True)
            except Exception:
                continue
    except Exception:
        pass


# Record 37: pasted-secret guard (owner strict rule 18). Anything that looks
# like an API key / token / password sent in chat is REDACTED before it is
# stored or routed, and the reply carries an immediate friendly warning.
# The secret itself is never saved, shown, or echoed anywhere.
_PASTED_SECRET_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"sk-(?:proj-)?[A-Za-z0-9_-]{16,}"),
    re.compile(r"ghp_[A-Za-z0-9]{20,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"AIza[0-9A-Za-z_-]{20,}"),
    re.compile(r"xox[baprs]-[A-Za-z0-9-]{10,}"),
    re.compile(r"eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{5,}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
]
_PASTED_SECRET_BEARER_RE = re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._-]{12,}")
_PASTED_SECRET_ASSIGN_RE = re.compile(
    r"(?i)\b(api[_-]?key|access[_-]?token|auth[_-]?token|client[_-]?secret|password|passwd)\b(\s*[:=]\s*)['\"]?[^\s'\",;]{8,}"
)
_SECRET_PLACEHOLDER = "[مخفي أمنياً — لم يُحفظ]"
_KEY_WARNING_TEXT = (
    "\n\n⚠️ **تنبيه أمني مهم:** وصلي نص شبه مفتاح/توكن في رسالتك، فخفيته فوراً ولم أحفظه ولم أعرضه في أي مكان. "
    "المفاتيح وكلمات السر ما بتتبعتش في الشات أبداً — مكانها الوحيد إعدادات جهازك وملف البيئة `.env`. "
    "وبما إن المفتاح اتكتب هنا، الأأمن إنك تدوّره (تغيّره) عند مزوّده، وبعدين تحطه في الإعدادات عندي. "
    "لو كان ده مجرد مثال أو تجربة فتجاهل التنبيه."
)


def _record_user_correction(app_state: Any, uid: str, prompt: str) -> bool:
    """Record 38 (owner correction protocol, strict seed 24): when a user
    tells ZiMiL it made a mistake, save it as a learnable candidate lesson
    (root cause to be filled by the audit rounds, fix = the five-round
    recheck protocol). Never raises — a failed save must not break chat."""
    try:
        from zimil.core.router_text_utils import detect_user_correction

        if not detect_user_correction(prompt or ""):
            return False
        snippet = " ".join(str(prompt or "").split())[:120]
        return bool(
            app_state.memory.save_lesson(
                kind="bug",
                title=f"بلاغ خطأ من مستخدم: {snippet[:70]}",
                root_cause="المستخدم بلّغ أن زميل أخطأ في مهمة سابقة (Record 38 correction protocol). السبب الجذري يُحدد بالمراجعة الخماسية.",
                fix="اعتذار ذكي مختصر + مراجعة المهمة كلها في خمس جولات (فهم/مدخلات/خطوات/ناتج/آثار جانبية) + تصحيح كامل + حفظ السبب والحل عشان الخطأ ميحصلش تاني.",
                status="candidate",
                source_model="user-correction",
                evidence=f"chat-correction:{uid}"[:240],
                tags="correction,learning",
            )
        )
    except Exception:
        return False


def _lift_correction_marker(res: dict[str, Any]) -> dict[str, Any]:
    """Record 38: pull a hidden [[CORRECTION: …]] marker out of a reply into
    res['correction'] so the UI can show صح/غلط buttons under the message."""
    try:
        from zimil.core.router_text_utils import extract_correction_marker

        clean, corr = extract_correction_marker(str(res.get("reply") or ""))
        if corr:
            return {**res, "reply": clean, "correction": corr}
    except Exception:
        pass
    return res


def _redact_pasted_secrets(text: str) -> tuple[str, int]:
    """Return (redacted_text, replacement_count). Secrets are replaced by a
    fixed placeholder — the originals never reach storage, logs or routing."""
    s = str(text or "")
    found = 0
    for rx in _PASTED_SECRET_PATTERNS:
        s, n = rx.subn(_SECRET_PLACEHOLDER, s)
        found += n
    s, n = _PASTED_SECRET_BEARER_RE.subn(lambda m: m.group(1) + _SECRET_PLACEHOLDER, s)
    found += n
    s, n = _PASTED_SECRET_ASSIGN_RE.subn(lambda m: m.group(1) + m.group(2) + _SECRET_PLACEHOLDER, s)
    found += n
    return s, found


def _zimil_nightly_training_watch(app_state: Any) -> None:
    """Record 42: silent nightly self-training + weekly office scorecard.

    Every minute it checks data/training_schedule.json; when nightly is on
    and the hour has passed for today, ZiMiL trains himself (short rounds
    on the main skills), saves the report + certified skills, and leaves a
    NORMAL notification whose tap opens the training modal (the report is
    listenable there on demand — never an automatic voice alarm). Weekly
    (every 7 days) the «مراقب المكاتب» scorecard is built from real training
    grades and sent the same quiet way."""
    import datetime as _dt

    from zimil.ops.training_lab import (
        build_scorecard as _scorecard,
        load_schedule as _load_sched,
        run_nightly as _run_nightly,
        save_last_report as _save_last,
        save_schedule as _save_sched,
    )

    def _notify(title: str, body: str) -> None:
        try:
            app_state.notify.create(
                title=title, body=str(body)[:1500], kind="training",
                chat_id="owner-training", action_url="#modal-training",
            )
        except Exception:
            pass

    while True:
        try:
            time.sleep(60)
            _now = _dt.datetime.now()
            _sched = _load_sched()
            if _sched.get("enabled") and not _sched.get("last_run_date"):
                _save_sched(last_run_date=_sched.get("last_run_date", ""))
            if _sched.get("enabled") and _sched.get("last_run_date") != _now.strftime("%Y-%m-%d") \
                    and _now.hour >= int(_sched.get("hour") or 23):
                _reports = _run_nightly(_notify=_notify, save_last=_save_last)
                _save_sched(last_run_date=_now.strftime("%Y-%m-%d"))
                _last_score_at = str(_sched.get("last_scorecard_date") or "")
                try:
                    _last_dt = _dt.date.fromisoformat(_last_score_at) if _last_score_at else None
                except Exception:
                    _last_dt = None
                if _last_dt is None or (_now.date() - _last_dt).days >= 7:
                    _card = _scorecard()
                    _notify("🧑‍💼 كارت «مراقب المكاتب» الأسبوعي", str(_card.get("report_ar") or ""))
                    _save_sched(last_scorecard_date=_now.strftime("%Y-%m-%d"))
        except Exception:
            pass


def _zimil_backup_watch(app_state: Any) -> None:
    """Record 43 (owner strict rule): verify the project backup after
    updates/edits — diagnose the real reason when it is missing/stale,
    auto-fix (local snapshot + Drive upload), and tell the owner the
    reason + the fix (notification + agreed voice note). Runs on startup
    (delayed) and every 6 hours afterwards; silent when healthy so it
    never spams, and recurrence-proof because the watch itself is the
    prevention."""
    from zimil.ops.backup_watch import verify_and_report as _verify_backup

    time.sleep(180)
    while True:
        try:
            _verify_backup(app_state, voice_fn=_zimil_owner_digest_voice)
        except Exception:
            pass
        time.sleep(6 * 3600)


def _zimil_security_watch(app_state: Any) -> None:
    """Record 37: twice-daily automatic security self-scan (default every
    12h via ZIMIL_SECURITY_SCAN_HOURS; kill switch ZIMIL_SECURITY_SCAN=0).
    Safe auto-fixes only; the owner gets an Arabic notify with the verdict
    plus a one-tap link into the hub's periodic-review tab."""
    import os as _os_local

    while True:
        try:
            time.sleep(600)
            if _os_local.environ.get("ZIMIL_SECURITY_SCAN", "1") == "0":
                continue
            try:
                interval_h = float(_os_local.environ.get("ZIMIL_SECURITY_SCAN_HOURS") or 12)
            except ValueError:
                interval_h = 12.0
            if interval_h <= 0:
                continue
            if time.time() - float(getattr(app_state, "_security_last_run", 0.0) or 0) < interval_h * 3600:
                continue
            from zimil.ops.inspect_security import run_security_scan

            res = run_security_scan(auto_fix=True)
            counts = res.get("counts") or {}
            app_state._security_last_run = time.time()
            app_state._security_last_summary = {
                "scanned_at": res.get("scanned_at"),
                "counts": counts,
                "verdict": res.get("verdict"),
                "auto_fixed": res.get("auto_fixed") or [],
            }
            try:
                body = (
                    f"الفحص الأمني التلقائي (مرتين يومياً): {res.get('verdict')} "
                    f"حرج {counts.get('critical', 0)} • تحذيرات {counts.get('warning', 0)} • ملاحظات {counts.get('info', 0)}"
                )
                if res.get("auto_fixed"):
                    body += " • أُصلح تلقائياً: " + "، ".join(res["auto_fixed"])
                app_state.notify.create(
                    title="🛡️ فحص أمني تلقائي — زميل",
                    body=body,
                    kind="security",
                    chat_id="owner-digest",
                    action_url="#zimil-hub-tabs",
                    action_url_2="#zimil-hub-tabs",
                    action_label_2="افتح مركز زميل",
                )
            except Exception:
                pass
            try:
                app_state.memory.save_lesson(
                    kind="security",
                    title=f"فحص أمني تلقائي {res.get('scanned_at')}",
                    root_cause="فحص أمني دوري مرتين يومياً (Record 37)",
                    fix=str(res.get("verdict") or "")[:600],
                    status="verified",
                    source_model="system",
                    tags="security-scan",
                )
            except Exception:
                pass
        except Exception:
            continue


def _zimil_daily_jobs(app_state: Any) -> None:
    """Record 33: the once-a-day jobs — archivist research cycle (24h gate
    inside) + the daily private-repo reminder seed."""
    try:
        from zimil.knowledge.book_brain import daily_research_cycle

        res = daily_research_cycle(app_state.memory)
        if res.get("ran"):
            try:
                body = (
                    f"الأرشيفنجي خلّص جولة اليوم: بحث في {len(res.get('researched') or [])} مجالات، "
                    f"حفظ {res.get('saved_verified', 0)} معلومة موثقة جديدة "
                    f"(المجموع الموثق دلوقتي {res.get('total_verified_after', 0)})، "
                    f"و{res.get('saved_review', 0)} بند منتظر مراجعتك في الذاكرة."
                )
                app_state.notify.create(
                    title="📚 الأرشيفنجي: جولة البحث اليومية خلصت",
                    body=body,
                    kind="archivist",
                    chat_id="owner-digest",
                )
            except Exception:
                pass
    except Exception:
        pass
    _seed_private_repo_reminder(app_state.memory.db_path)
    _zimil_voiceprint_weekly(app_state)
    _zimil_drive_health_check(app_state)


def _zimil_owner_telegram_ping(text: str) -> None:
    """Record 32f: ping the owner on Telegram (digest ready). Env-gated, silent-fail."""
    try:
        import os as _os_local

        from zimil.web.telegram_bot import send_telegram_reply

        tok = (_os_local.environ.get("TELEGRAM_BOT_TOKEN") or "").strip()
        chat = (_os_local.environ.get("TELEGRAM_OWNER_CHAT_ID") or "").strip()
        if tok and chat:
            send_telegram_reply(tok, chat, str(text)[:900])
    except Exception:
        pass


def build_continuation_prompt(cp: dict, instruction: str) -> str:
    """Record 32c: turn a paused checkpoint into a continuation brief."""
    steps = cp.get("steps") if isinstance(cp.get("steps"), list) else []
    steps_txt = "؛ ".join(str(x.get("title") or "") for x in steps if isinstance(x, dict)) or "لسه في البداية"
    return (
        "⏸️ استئناف مهمة متوقفة — أكمل من مكان ما وقفت بالظبط ولا تعيد خطوة اتعملت:\n"
        f"المهمة الأصلية: {cp.get('prompt') or '—'}\n"
        f"اللي اتنجز لحد الوقفة: {steps_txt}\n"
        f"سبب الوقفة: {cp.get('note') or 'إيقاف يدوي'}\n"
        f"أمر/تعديل المستخدم الجديد (طبّقه مع الاستئناف): {instruction or 'كمّل من غير تعديل إضافي'}"
    )



_TTS_BOUNDARY_CHARS = set(".!؟?\n…")


def split_tts_segments(text: str) -> list[dict[str, Any]]:
    """Cut a finished reply into speakable segments with exact char offsets,
    so the client can voice each segment the moment its words are visible
    (voice+text word-for-word sync). The first segment is kept short so audio
    starts almost immediately; later segments end at sentence boundaries."""
    text = text or ""
    segs: list[dict[str, Any]] = []
    n = len(text)
    i = 0
    idx = 0
    first = True
    while i < n:
        while i < n and text[i] in " \t\r\n":
            i += 1
        if i >= n:
            break
        min_len = 18 if first else 110
        end = n
        j = i
        while j < n:
            if text[j] in _TTS_BOUNDARY_CHARS:
                k = j + 1
                while k < n and text[k] in _TTS_BOUNDARY_CHARS:
                    k += 1
                if k - i >= min_len or k >= n:
                    end = k
                    break
                j = k
                continue
            j += 1
        if end - i > 240:
            sp = text.rfind(" ", i + 90, i + 240)
            end = (sp + 1) if sp > i else min(n, i + 240)
        if end <= i:
            end = min(n, i + 1)
        seg = text[i:end]
        if seg.strip():
            segs.append({"index": idx, "start": i, "end": end, "text": seg})
            idx += 1
        i = end
        first = False
    return segs


class DoozAppState:
    """Holds shared thread-safe services for a server instance."""

    def __init__(self, data_dir: Path | None = None, load_env: bool = True) -> None:
        if load_env:
            config.load_env()
        if data_dir is not None:
            resolved = Path(data_dir).resolve()
            resolved.mkdir(parents=True, exist_ok=True)
            db_path = resolved / "mind_memory.sqlite3"
            self.memory = MemoryStore(
                db_path=db_path,
                md_log_path=resolved / "decisions_log.md",
            )
            self.auth = AuthStore(db_path=db_path)
            self.chats = ChatStore(path=resolved / "chats_history.json")
            self.runtime_cfg = RuntimeConfigStore(path=resolved / "runtime_config.json")
            self.backups_dir = config.get_backups_dir(resolved)
        else:
            config.ensure_data_dir()
            self.memory = MemoryStore()
            self.auth = AuthStore(db_path=self.memory.db_path)
            self.chats = ChatStore()
            self.runtime_cfg = RuntimeConfigStore()
            self.backups_dir = config.get_backups_dir()

        # Record 38: main (latest) memory identity + isolated-branch state.
        # Opening a Drive branch swaps ONLY the lessons memory store; the
        # main sqlite file is never touched while a branch is active.
        self._main_memory_db = self.memory.db_path
        self._main_md_log = self.memory.md_log_path
        self.active_branch: dict[str, Any] | None = None
        self._branch_state_path = Path(self.memory.db_path).parent / "active_branch.json"

        # Record 17 (the owner's 1-year rule): sweep registered USER accounts that
        # have been inactive for over a year (auth rows + chats + profile data).
        # The owner account is never purged. Silent on any failure.
        try:
            for _stale_uid in self.auth.purge_stale_users():
                self.chats.purge_user(_stale_uid)
                self.memory.purge_user_data(_stale_uid)
        except Exception:
            pass

        cfg = self.runtime_cfg.get()
        self.suite = AgentMemoryHub(db_path=self.memory.db_path)
        self.voice = VoiceProfileStore(db_path=self.memory.db_path)
        # Record 32: rules store (الظابط) + user reports + tool proposals.
        self.rules = RulesStore(db_path=self.memory.db_path)
        self.reports = ReportsStore(
            db_path=self.memory.db_path,
            reports_dir=Path(config.BASE_DIR) / "data" / "reports",
        )
        self.tool_proposals = ToolProposalsStore(db_path=self.memory.db_path)
        self.face = FaceProfileStore(db_path=self.memory.db_path)
        self.videos_dir = config.get_generated_videos_dir(Path(data_dir).resolve() if data_dir is not None else None)
        # Migrate legacy single global repo once onto the lone legacy chat (never copied to new chats).
        if cfg.get("github_repo"):
            self.chats.migrate_legacy_repo_once(str(cfg["github_repo"]))
        self.registry = build_default_registry(disabled_names=cfg.get("disabled_tools"))
        self.router = ModelRouter(self.memory, self.runtime_cfg, self.registry)
        # Record 32: inject active owner rules into every system prompt.
        self.memory.rules_store = self.rules
        # Record 32b: seed the owner's strict immediate-documentation rule once +
        # proactive owner notifications store (also used by owner_notify tool).
        try:
            self.rules.ensure_defaults()
        except Exception:
            pass
        _seed_private_repo_reminder(self.memory.db_path)
        self.notify = OwnerNotifyStore(db_path=self.memory.db_path)
        self.memory.notify_store = self.notify
        # Record 32c: checkpoints + generation registry + strict seed lessons.
        self.checkpoints = CheckpointStore(db_path=self.memory.db_path)
        self._gen_events: dict[str, threading.Event] = {}
        try:
            seed_owner_lessons(self.memory)
        except Exception:
            pass
        try:
            _seed_master_knowledge(self.memory)
        except Exception:
            pass
        # Record 44: register this batch's named features in the named
        # index (every rule/info/addition/problem has a name + a place),
        # including the audience the owner chooses for each new thing.
        try:
            from zimil.ops.named_index import register as _idx_reg44

            _idx_reg44("feature", "بقولك يا زميل — نداء وصمت",
                       title_ar="نداء «بقولك يا زميل» مع الصمت (يسمع ويستنى)",
                       location="zimil/ops/afar_wake.py WakeFlow + السماع من بعيد",
                       summary_ar="قال النداء بس وسكت → يرد «تحت أمرك يا دووز»؛ قال النداء وطلب → يجمع لحد السكوت وبعدين ينفّذ.",
                       audience="all")
            _idx_reg44("feature", "غرفة الشركة الحية",
                       title_ar="شركة زميل — الموظفون على مكاتبهم مباشر",
                       location="zimil/ops/company.py + نافذة الشركة الحية (#modal-company)",
                       summary_ar="20 موظفًا بتارجت وتقييم حقيقي وترقيات وعقوبات؛ المالك يشوفهم وشغلهم مباشر.",
                       audience="all")
            _idx_reg44("feature", "فيديو الشاشة خطوة بخطوة",
                       title_ar="تحليل فيديو الشاشة وتنفيذ خطواته",
                       location="zimil/ops/video_steps.py + /api/video/analyze + /api/video/execute",
                       summary_ar="يشوف الفيديو لقطة لقطة، يستخرج الخطوات، وبعد موافقة المالك يمشي عليها بتحقق كل خطوة.",
                       audience="all")
            _idx_reg44("feature", "أسلوب الرد واللغة",
                       title_ar="خمسة أساليب كلام + تبديل لغة كامل",
                       location="zimil/ops/reply_styles.py + نافذة أسلوبي (#modal-style)",
                       summary_ar="الافتراضي/الاحترافي/الودود/الصريح/الفعّال + زرار تبديل لغة بدقة ١٠٠٪.",
                       audience="all")
            _idx_reg44("tool", "sculta-3d",
                       title_ar="Sculta — ورشة النمذجة ثلاثية الأبعاد",
                       location="zimil/ops/model3d.py + كتالوج tools_radar",
                       summary_ar="محرك 3D خفيف للوكلاء: سكربت نصي → GLB/STL/PNG، بلا GPU (بحث Record 44).",
                       audience="owner")
            _idx_reg44("problem", "backup:recurrence-watch",
                       title_ar="مراجعة مشاكل النسخ المتصلحة مع كل فحص",
                       location="zimil/ops/solved_ledger.py + backup_watch",
                       summary_ar="أي خطأ نسخ اتصلح بيتسجل باسم وسبب وإصلاح، وبيتراجع مع كل فحص — لو رجع يتبلغ كتكرار.",
                       audience="owner")
        except Exception:
            pass
        # Record 32c: ZiMiL thinks on his own while the server runs (owner bell pings).
        self.thinker = None
        try:
            import os as _os_env

            if _os_env.environ.get("ZIMIL_THINK_LOOP", "1") != "0":
                from zimil.brain.think_loop import ProactiveThinker

                self.thinker = ProactiveThinker(
                    db_path=self.memory.db_path,
                    memory=self.memory,
                    notify=self.notify,
                    rules=self.rules,
                    reports=self.reports,
                    generate_fn=lambda _msgs, _prm, _c: self.router.generate(_msgs, _prm, _c),
                    ctx_factory=lambda: self.tool_context(
                        allow_write=True,
                        chat_id="owner-think",
                        user_id="owner",
                        user_role="owner",
                        assistant_name=self.auth.assistant_name("owner"),
                    ),
                )
                self.thinker.start()
        except Exception:
            self.thinker = None
        # Record 32e: periodic project digest reports (every 3 days at 02:00
        # by default; owner-editable schedule; kill switch ZIMIL_DIGEST=0).
        try:
            self.digests = DigestStore(db_path=self.memory.db_path)
            self.digest_scheduler = ProjectDigestScheduler(
                store=self.digests,
                memory=self.memory,
                rules=self.rules,
                reports=self.reports,
                notify=self.notify,
                proposals=self.tool_proposals,
                generate_fn=lambda _msgs, _prm, _c: self.router.generate(_msgs, _prm, _c),
                ctx_factory=lambda: self.tool_context(
                    allow_write=False,
                    chat_id="owner-digest",
                    user_id="owner",
                    user_role="owner",
                    assistant_name=self.auth.assistant_name("owner"),
                ),
                telegram_fn=lambda _txt: _zimil_owner_telegram_ping(_txt),
                voice_fn=lambda _txt: _zimil_owner_digest_voice(_txt),
                daily_fn=lambda: _zimil_daily_jobs(self),
            )
            if _os_env.environ.get("ZIMIL_DIGEST", "1") != "0":
                self.digest_scheduler.start()
        except Exception:
            self.digests = None
            self.digest_scheduler = None
        # Record 37: twice-daily automatic security self-scan thread.
        self._security_last_run = 0.0
        self._security_last_summary = None
        try:
            if _os_env.environ.get("ZIMIL_SECURITY_SCAN", "1") != "0":
                threading.Thread(target=_zimil_security_watch, args=(self,), daemon=True).start()
        except Exception:
            pass
        # Record 42: silent nightly training + weekly مراقب المكاتب scorecard
        # thread (checks schedule every minute; quiet normal notifications
        # only, never an auto voice alarm).
        try:
            if _os_env.environ.get("ZIMIL_NIGHTLY_TRAINING", "1") != "0":
                threading.Thread(target=_zimil_nightly_training_watch, args=(self,), daemon=True).start()
        except Exception:
            pass
        # Record 43: backup verification watch (startup + every 6h) — after
        # any update/edit ZiMiL confirms the project backup really landed;
        # on failure he diagnoses the reason, auto-fixes, and tells the
        # owner (notification + voice) with the prevention built in.
        try:
            if _os_env.environ.get("ZIMIL_BACKUP_WATCH", "1") != "0":
                threading.Thread(target=_zimil_backup_watch, args=(self,), daemon=True).start()
        except Exception:
            pass
        # Record 38: if a Drive branch was left open across a restart,
        # re-activate it (the main/latest memory file stayed untouched).
        try:
            self.restore_saved_branch()
        except Exception:
            pass
        self.started_at = time.time()

    def build_health_payload(self) -> dict[str, Any]:
        cfg = self.runtime_cfg.get()
        mem_stats = self.memory.stats()
        providers = config.detect_configured_providers()
        live = config.has_live_provider()
        return {
            "status": "ok",
            "app": config.APP_NAME,
            "version": config.APP_VERSION,
            "mode": "live" if live else "demo",
            "active_model": cfg["active_model"],
            "thinking_level": cfg["thinking_level"],
            "include_thoughts": bool(cfg.get("include_thoughts", True)),
            "github_username": cfg.get("github_username") or config.get_github_username(),
            "tts_configured": bool((providers.get("gemini") or {}).get("configured")),
            "lessons": mem_stats["lessons"],
            "active_branch": getattr(self, "active_branch", None),
            "verified_lessons": mem_stats["verified"],
            "pending_lessons": mem_stats["candidates"],
            "stale_lessons": mem_stats["stale_count"],
            "needs_review_lessons": mem_stats["needs_review_count"],
            "total_memory_uses": mem_stats["total_uses"],
            "cache_entries": mem_stats["cache_entries"],
            "tools_count": len(self.registry.list_tools()),
            "search_engine": get_search_engine_label(),
            "auth_setup_required": not self.auth.has_owner(),
            "drive_backup_configured": backup.drive_status()["configured"],
            "providers_configured": [name for name, info in providers.items() if info["configured"]],
            "uptime_seconds": int(time.time() - self.started_at),
        }

    def build_status_payload(self) -> dict[str, Any]:
        health = self.build_health_payload()
        cfg = self.runtime_cfg.get()
        return {
            **health,
            "python_version": sys.version.split()[0],
            "auth_enabled": bool(config.get_access_token()) or self.auth.has_owner(),
            "auto_failover": bool(cfg.get("auto_failover", True)),
            "fallback_models": cfg.get("fallback_models") or [],
            "max_history": cfg.get("max_history", 20),
            "tts_model": cfg.get("tts_model") or config.DEFAULT_TTS_MODELS[0]["id"],
            "tts_voice": cfg.get("tts_voice") or config.DEFAULT_TTS_VOICES[0]["id"],
            "tts_style": cfg.get("tts_style") or "msa_modern",
            "github_token_configured": bool(config.get_github_token()),
            "providers": config.detect_configured_providers(),
            "circuit_breakers": self.router.breaker.snapshot(),
            "plugin_errors": list(self.registry.plugin_errors),
        }

    # Record 32c: live generation registry for stop/resume.
    def _begin_gen(self, chat_id: str) -> threading.Event:
        ev = threading.Event()
        self._gen_events[str(chat_id)] = ev
        return ev

    def _end_gen(self, chat_id: str, ev: threading.Event) -> None:
        if self._gen_events.get(str(chat_id)) is ev:
            self._gen_events.pop(str(chat_id), None)

    def request_stop(self, chat_id: str) -> bool:
        ev = self._gen_events.get(str(chat_id or ""))
        if ev is None:
            return False
        ev.set()
        return True

    # -- Record 38: isolated memory branches (Drive pull without touching
    #    the live server memory; close = swap back + erase the branch). ----
    def _swap_memory(self, store: Any) -> None:
        self.memory = store
        try:
            self.router.memory = store
        except Exception:
            pass
        try:
            store.rules_store = self.rules
            store.notify_store = self.notify
        except Exception:
            pass

    def open_memory_branch(self, branch: dict[str, Any]) -> None:
        db_path = Path(str(branch.get("db_path") or ""))
        store = MemoryStore(db_path=db_path, md_log_path=db_path.parent / "decisions_log.md")
        self._swap_memory(store)
        self.active_branch = {
            "branch_id": str(branch.get("branch_id") or ""),
            "name": str(branch.get("name") or (branch.get("meta") or {}).get("name") or ""),
            "version": branch.get("version", (branch.get("meta") or {}).get("version")),
            "file_id": str(branch.get("file_id") or (branch.get("meta") or {}).get("file_id") or ""),
            "opened_at": time.time(),
        }
        try:
            self._branch_state_path.write_text(
                json.dumps(self.active_branch, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
        except Exception:
            pass

    def restore_saved_branch(self) -> bool:
        """Re-activate a persisted branch after a restart (main stays intact)."""
        try:
            if not self._branch_state_path.exists():
                return False
            info = json.loads(self._branch_state_path.read_text(encoding="utf-8"))
            bid = str(info.get("branch_id") or "")
            from zimil.ops.backup import branch_dir_path

            db_path = branch_dir_path(bid, Path(self._main_memory_db).parent) / "memory.sqlite3"
            if not db_path.exists():
                return False
            self.open_memory_branch({"branch_id": bid, "db_path": str(db_path), **info})
            return True
        except Exception:
            return False

    def close_memory_branch(self) -> dict[str, Any]:
        """Back to latest: swap the main store back and erase the branch."""
        info = dict(self.active_branch or {})
        bid = str(info.get("branch_id") or "")
        main_store = MemoryStore(db_path=self._main_memory_db, md_log_path=self._main_md_log)
        self._swap_memory(main_store)
        self.active_branch = None
        try:
            self._branch_state_path.unlink(missing_ok=True)
        except Exception:
            pass
        deleted = False
        if bid:
            try:
                from zimil.ops.backup import delete_memory_branch

                deleted = bool(delete_memory_branch(bid, Path(self._main_memory_db).parent))
            except Exception:
                deleted = False
        return {"ok": True, "closed_branch": bid, "branch_deleted": deleted, **info}

    def tool_context(
        self,
        allow_write: bool = False,
        chat_id: str | None = None,
        session_repo: str = "",
        user_id: str = "owner",
        user_role: str = "owner",
        event_cb: Any = None,
        assistant_name: str = "",
    ) -> ToolContext:
        return ToolContext(
            source="web",
            allow_write=allow_write,
            memory_api=self.memory,
            chats_api=self.chats,
            status_fn=self.build_health_payload,
            chat_id=chat_id,
            session_repo=session_repo,
            user_id=user_id,
            user_role=user_role,
            event_cb=event_cb,
            assistant_name=assistant_name,
            notify_fn=lambda title, body, kind="ask": self.notify.create(
                title=str(title)[:160], body=str(body)[:600], kind=str(kind)[:40]
            ),
        )


def _telegram_webhook_gate(expected_sec: str, got_sec: str, client_ip: str) -> tuple[bool, str]:
    """Fail-closed Telegram webhook gate (v2.4.8).

    Empty secret => only loopback callers are allowed; set secret => constant-time compare.
    Returns (allowed, error_message).
    """
    if not expected_sec:
        if client_ip in ("127.0.0.1", "::1", "::ffff:127.0.0.1"):
            return True, ""
        return False, "Webhook غير مفعّل (سر تيليجرام غير مضبوط) — رفض للحماية."
    if not hmac.compare_digest(expected_sec, got_sec):
        return False, "Unauthorized webhook secret"
    return True, ""


def _manifest_json() -> dict[str, Any]:
    return {
        "name": "ZiMiL — زميل",
        "short_name": "ZiMiL",
        "version": config.APP_VERSION,
        "description": "زميل دوز (ZiMiL) — فريق 16 وكيلاً ذكياً بذاكرة علمية مستقلة وأمان عالي ومصادر موثوقة مجانية.",
        "start_url": "/",
        "display": "standalone",
        "background_color": "#08131d",
        "theme_color": "#2a8cb5",
        "lang": "ar",
        "dir": "rtl",
        "icons": [
            {
                "src": "/icon-192.png",
                "sizes": "192x192",
                "type": "image/png",
                "purpose": "any maskable",
            },
            {
                "src": "/icon-512.png",
                "sizes": "512x512",
                "type": "image/png",
                "purpose": "any maskable",
            },
            {
                "src": "/icon.svg",
                "sizes": "any",
                "type": "image/svg+xml",
                "purpose": "any",
            },
        ],
    }


def _meta_from_result(res: dict[str, Any]) -> dict[str, Any]:
    meta: dict[str, Any] = {
        "model": res.get("model"),
        "source": res.get("source"),
        "cached": bool(res.get("cached")),
        "latency_ms": res.get("latency_ms", 0),
        "tools_used": res.get("tools_used") or [],
    }
    if res.get("thinking"):
        meta["thinking"] = res["thinking"]
    if res.get("routing_reason"):
        meta["routing_reason"] = res["routing_reason"]
    if res.get("learned_candidates"):
        meta["learned_candidates"] = res["learned_candidates"]
    if res.get("steps"):
        meta["steps"] = res["steps"]
    if res.get("usage"):
        meta["usage"] = res["usage"]
    if res.get("cost_usd") is not None:
        meta["cost_usd"] = res["cost_usd"]
    for key in ("agents", "confidence", "confirm_needed", "selftest", "profile_learned", "learning_nudge"):
        if res.get(key) is not None:
            meta[key] = res[key]
    # Record 38: spelling-correction offer (صح/غلط buttons in the UI).
    if isinstance(res.get("correction"), dict) and res["correction"].get("wrong"):
        meta["correction"] = res["correction"]
    return meta


def make_handler(app_state: DoozAppState):
    """Create a RequestHandler bound to the supplied DoozAppState."""

    # Record 24: biometric cooldown + login lockout live in the auth DB
    # (auth store) so restarts cannot reset an attacker's counters.

    index_path = config.UI_DIR / "index.html"
    icon_path = config.UI_DIR / "icon.svg"

    class DoozHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: Any) -> None:
            return

        def _safe_write(self, data: bytes) -> bool:
            try:
                self.wfile.write(data)
                self.wfile.flush()
                return True
            except (BrokenPipeError, ConnectionResetError, OSError):
                return False

        def _cors_headers(self) -> None:
            origin = self.headers.get("Origin") or ""
            allowed = config.get_allowed_origins()
            if origin and ("*" in allowed or origin in allowed):
                self.send_header("Access-Control-Allow-Origin", "*" if "*" in allowed else origin)
                self.send_header("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, X-Dooz-Token, X-Dooz-Session")
                self.send_header("Vary", "Origin")

        def _security_headers(self) -> None:
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "same-origin")
            self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")

        def _send_json(self, payload: Any, status: int = 200, extra_cookies: list[str] | None = None) -> None:
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            if extra_cookies:
                for c in extra_cookies:
                    self.send_header("Set-Cookie", c)
            self._cors_headers()
            self._security_headers()
            self.end_headers()
            self._safe_write(raw)

        def _send_bytes(
            self,
            data: bytes,
            content_type: str,
            status: int = 200,
            extra_headers: dict[str, str] | None = None,
        ) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            if extra_headers:
                for k, v in extra_headers.items():
                    self.send_header(k, v)
            self._cors_headers()
            self._security_headers()
            self.end_headers()
            self._safe_write(data)

        def _read_json(self) -> dict[str, Any]:
            raw_len = self.headers.get("Content-Length")
            if raw_len is None:
                return {}
            try:
                length = int(raw_len)
            except ValueError as exc:
                raise ValueError("قيمة Content-Length غير صالحة.") from exc
            if length < 0:
                raise ValueError("قيمة Content-Length غير صالحة.")
            if length > config.MAX_REQUEST_BYTES:
                raise OverflowError("حجم الطلب أكبر من الحد المسموح (1 MB).")
            if length == 0:
                return {}
            body = self.rfile.read(length)
            try:
                parsed = json.loads(body.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise ValueError("بيانات JSON غير صالحة.") from exc
            if not isinstance(parsed, dict):
                raise ValueError("يجب إرسال كائن JSON.")
            return parsed

        def _cookie_value(self, name: str) -> str:
            cookie_header = self.headers.get("Cookie") or ""
            if not cookie_header:
                return ""
            cookie = SimpleCookie()
            try:
                cookie.load(cookie_header)
            except Exception:
                return ""
            morsel = cookie.get(name)
            return morsel.value.strip() if morsel else ""

        def _session_cookie_header(self, token: str, clear: bool = False, max_age: int = 30 * 86400) -> str:
            peer_ip = self.client_address[0] if self.client_address else ""
            trusted_proxy = _is_trusted_proxy_peer(
                peer_ip, os.environ.get("ZIMIL_TRUSTED_PROXY_CIDRS", "")
            )
            forwarded_proto = (self.headers.get("X-Forwarded-Proto") or "").split(",", 1)[0].strip().lower()
            direct_tls = isinstance(self.connection, ssl.SSLSocket)
            secure_flag = "; Secure" if direct_tls or (trusted_proxy and forwarded_proto == "https") else ""
            if clear:
                return f"{SESSION_COOKIE_NAME}=; HttpOnly; SameSite=Lax; Path=/; Max-Age=0{secure_flag}"
            return f"{SESSION_COOKIE_NAME}={token}; HttpOnly; SameSite=Lax; Path=/; Max-Age={max(0, int(max_age))}{secure_flag}"

        def _trusted_client_ip(self) -> str:
            peer = str(self.client_address[0] if self.client_address else "") or ""
            return _resolve_trusted_client_ip(
                peer,
                self.headers.get("CF-Ray") or "",
                self.headers.get("CF-Connecting-IP") or "",
                os.environ.get("ZIMIL_TRUSTED_PROXY_CIDRS", ""),
            )

        def _owner_device_fp(self) -> str:
            ua = (self.headers.get("User-Agent") or "").strip()
            return hashlib.sha256(ua.encode("utf-8", "ignore")).hexdigest()[:32] if ua else ""

        def _bio_cooldown_key(self) -> str:
            return self._owner_device_fp() + "|" + self._trusted_client_ip()

        def _guest_mode_here(self) -> dict[str, Any] | None:
            """Active guest config IF it targets this device, else None."""
            try:
                gm = app_state.auth.get_guest_mode()
            except Exception:
                return None
            if not gm.get("enabled"):
                return None
            target = str(gm.get("device_fp") or "")
            here = self._owner_device_fp()
            if target and here and target != here:
                return None
            return gm

        def _guest_blocked(self, path: str, method: str) -> bool:
            """Record 17 guest/phone-restriction gate (the owner): when guest mode
            targets THIS device, requests outside the owner's allowed scopes
            are refused — for user AND owner sessions alike, because the lent
            phone may still hold the owner's login. Unlock surfaces (biometric
            challenge/verify, the guest toggle itself, status/login/logout)
            always pass so the owner can re-authenticate and lift the lock."""
            gm = self._guest_mode_here()
            if not gm:
                return False
            p = path or ""
            if (
                p in ("/api/auth/status", "/api/auth/logout", "/api/auth/guest", "/api/health", "/health/mind", "/health/ping", "/api/auth/login", "/api/auth/register", "/api/auth/verify-email", "/api/auth/resend-code", "/api/auth/password-reset", "/api/auth/password-reset/confirm")
                or p.startswith("/api/auth/biometric/")
            ):
                return False
            if method == "GET" and p in ("/api/settings", "/api/models"):
                return False
            scope = _guest_scope_for_path(p, method)
            if scope is None:
                return method != "GET"
            return scope not in (gm.get("allowed") or [])

        def _canonical_owner_id(self, uid: str = "") -> str:
            """One stable server-side id for all owner biometrics (never stored on devices)."""
            try:
                ow = app_state.auth.get_owner()
                if ow:
                    return str(ow["id"])
            except Exception:
                pass
            return str(uid or "owner")

        def _biometric_requirements(self, owner_id: str) -> tuple[bool, bool, dict[str, Any]]:
            face_needed = app_state.face.has_face(owner_id)
            vstatus = app_state.voice.training_status(owner_id)
            vlock = bool(app_state.voice.get_settings(owner_id).get("lock_enabled"))
            voice_needed = bool(face_needed and vstatus.get("ready") and vlock)
            return face_needed, voice_needed, vstatus

        def _check_biometric_token(self, owner_id: str, token: str, action: str) -> tuple[bool, str]:
            """Camera-first gate (the owner): once a face is enrolled, sensitive owner switches
            need a live, unexpired, face-marked challenge for THIS action. When the
            voiceprint is fully trained AND the voice lock is on, a matched voice
            sample must mark the same challenge too. Before enrollment (bootstrap)
            the challenge is not required — enrollment happens right after login."""
            face_needed, voice_needed, _vs = self._biometric_requirements(owner_id)
            chal = app_state.face.get_challenge(token or "")
            if not face_needed:
                # Bootstrap (no face yet): the only extra demand is the reset chain —
                # when a recovery email is saved, its code is mandatory for a wipe.
                if action == "owner_reset" and app_state.auth.recovery_email():
                    if (
                        chal and not chal.get("expired") and not chal.get("consumed")
                        and str(chal.get("action")) == action
                        and str(chal.get("owner_id")) == str(owner_id)
                        and chal.get("email_ok")
                    ):
                        return True, ""
                    return False, "📧 الريست محتاج كود إيميل الاسترداد — اطلبه من خانة إعادة التعيين واكتبه."
                return True, ""
            if not chal or chal.get("expired") or chal.get("consumed"):
                return False, "📷 لازم تأكيد الكاميرا أولاً — الكاميرا بتفتح لوحدها، خليك قدامها ثانيتين."
            if str(chal.get("action")) != action or str(chal.get("owner_id")) != str(owner_id):
                return False, "تحدي التأكيد ده مش للعملية دي — ابدأ التأكيد من جديد."
            if not chal.get("face_ok"):
                return False, "📷 بصمة وشك لسه مش متأكدة — أكّد بالكاميرا أولاً."
            # Reset chain (the owner record 15): camera + voice together, then the
            # recovery-email code ورا بعض. If the voice keeps failing, a verified
            # email code may substitute for the voice on THIS reset challenge
            # (face is always mandatory); once an email is saved, its code is
            # part of every wipe. Normal owner-on never accepts the email factor.
            if action == "owner_reset":
                if voice_needed and not chal.get("voice_ok") and not chal.get("email_ok"):
                    return False, "🎙️ بصمة صوتك لسه مش متأكدة — جرّب تاني مع الكاميرا، أو كمّل بكود الإيميل."
                if app_state.auth.recovery_email() and not chal.get("email_ok"):
                    return False, "📧 باقي كود إيميل الاسترداد — اكتبه بعد الكاميرا والصوت."
                return True, ""
            if voice_needed and not chal.get("voice_ok"):
                return False, "🎙️ بصمة صوتك مطلوبة مع الكاميرا — قول أي حاجة بصوتك مرة واحدة."
            return True, ""

        def _consume_biometric(self, token: str) -> None:
            if token:
                try:
                    app_state.face.consume(str(token))
                except Exception:
                    pass

        def _token_matches_access_token(self) -> bool:
            required = config.get_access_token()
            if not required:
                return False
            auth = (self.headers.get("Authorization") or "").strip()
            candidate = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
            if not candidate:
                candidate = (self.headers.get("X-Dooz-Token") or "").strip()
            if not candidate:
                candidate = self._cookie_value("dooz_token")
            return bool(candidate) and hmac.compare_digest(candidate, required)

        def _is_local_or_authed(self) -> bool:
            # Preserved for backward compatibility and unit-test patching.
            if config.get_access_token():
                return self._token_matches_access_token()
            return self._is_direct_local()

        def _is_direct_local(self) -> bool:
            """Loopback peer, local Host and no proxy headers: a tunnel or proxy is never local."""
            peer = (self.client_address[0] if self.client_address else "").strip()
            if peer not in ("127.0.0.1", "::1", "::ffff:127.0.0.1"):
                return False
            if any(self.headers.get(h) for h in ("CF-Connecting-IP", "X-Forwarded-For", "X-Forwarded-Host", "Forwarded")):
                return False
            host = urllib.parse.urlsplit("//" + (self.headers.get("Host") or "")).hostname or ""
            return host in ("", "127.0.0.1", "localhost", "::1")

        def _cross_origin_blocked(self) -> bool:
            """Refuse state-changing requests sent by another website's page."""
            origin = (self.headers.get("Origin") or "").strip()
            if not origin or urllib.parse.urlsplit(origin).netloc == (self.headers.get("Host") or ""):
                return False
            allowed = config.get_allowed_origins()
            if "*" in allowed or origin in allowed:
                return False
            self.close_connection = True
            self._send_json({"ok": False, "error": "طلب من موقع غير مسموح."}, 403)
            return True

        def _resolve_actor(self) -> dict[str, Any]:
            has_owner = app_state.auth.has_owner()
            tok_enabled = bool(config.get_access_token())
            session_tok = (self.headers.get("X-Dooz-Session") or "").strip() or self._cookie_value(SESSION_COOKIE_NAME)
            # Record 57: expose the login session to route handlers
            # (text self-edit password unlock is per login session).
            self._zimil_session_key = session_tok
            if session_tok:
                s_user = app_state.auth.get_session_user(session_tok)
                if s_user:
                    if s_user["role"] == "owner":
                        bound_fp = app_state.auth.owner_device_fp()
                        here_fp = self._owner_device_fp()
                        if bound_fp and here_fp and bound_fp != here_fp:
                            # New device: owner session is withheld until the recognition phrase.
                            return {
                                "authenticated": False,
                                "user_id": "",
                                "username": "",
                                "display_name": "",
                                "role": "",
                                "is_owner": False,
                                "auth_mode": "device_challenge",
                                "has_owner": has_owner,
                                "token_auth_enabled": tok_enabled,
                                "device_challenge": True,
                            }
                    return {
                        "authenticated": True,
                        "user_id": s_user["id"],
                        "username": s_user["username"],
                        "display_name": s_user["display_name"],
                        "role": s_user["role"],
                        "is_owner": s_user["role"] == "owner",
                        "auth_mode": "session",
                        "has_owner": has_owner,
                        "token_auth_enabled": tok_enabled,
                        "device_challenge": False,
                    }

            if tok_enabled and self._token_matches_access_token():
                return {
                    "authenticated": True,
                    "user_id": "owner",
                    "username": "owner",
                    "display_name": "المالك",
                    "role": "owner",
                    "is_owner": True,
                    "auth_mode": "token",
                    "has_owner": has_owner,
                    "token_auth_enabled": tok_enabled,
                }

            if has_owner or tok_enabled:
                return {
                    "authenticated": False,
                    "user_id": "",
                    "username": "",
                    "display_name": "",
                    "role": "guest",
                    "is_owner": False,
                    "auth_mode": "required",
                    "has_owner": has_owner,
                    "token_auth_enabled": tok_enabled,
                }

            # Local open mode (no owner account created yet and no DOOZ_ACCESS_TOKEN).
            if self._is_local_or_authed():
                return {
                    "authenticated": True,
                    "user_id": "owner",
                    "username": "owner",
                    "display_name": "المالك (محلي)",
                    "role": "owner",
                    "is_owner": True,
                    "auth_mode": "local_open",
                    "has_owner": False,
                    "token_auth_enabled": False,
                }

            return {
                "authenticated": True,
                "user_id": "guest",
                "username": "guest",
                "display_name": "زائر",
                "role": "user",
                "is_owner": False,
                "auth_mode": "guest",
                "has_owner": False,
                "token_auth_enabled": False,
            }

        def _parsed_url(self) -> tuple[str, dict[str, list[str]]]:
            parsed = urllib.parse.urlparse(self.path)
            return parsed.path.rstrip("/") or "/", urllib.parse.parse_qs(parsed.query)

        def do_OPTIONS(self) -> None:
            self.send_response(204)
            self._cors_headers()
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_GET(self) -> None:
            path, query = self._parsed_url()

            if path == "/hq":
                # Record 53: «المقرّ» — owner-only page, hidden from others.
                _actor = self._resolve_actor()
                if not bool((_actor or {}).get("is_owner")):
                    self._send_bytes(
                        ("<!DOCTYPE html><html lang='ar' dir='rtl'><meta charset='utf-8'>"
                         "<title>المقرّ — ZiMiL</title><body style='font-family:system-ui;background:#0d1117;color:#e6edf3;text-align:center;padding:12vh 20px'>"
                         "<h2>المقرّ مقفول</h2><p>«المقرّ» للمالك فقط ومخفي عن المستخدمين العاديين. "
                         "سجّل دخولك بحساب المالك في ZiMiL ثم ارجع هنا.</p></body></html>").encode("utf-8"),
                        "text/html; charset=utf-8", status=403,
                        extra_headers={"Cache-Control": "no-store, private"})
                    return
                _hq_path = index_path.parent / "hq.html"
                if not _hq_path.exists():
                    self._send_json({"error": "صفحة المقرّ غير موجودة."}, 500)
                    return
                self._send_bytes(
                    _hq_path.read_bytes(),
                    "text/html; charset=utf-8",
                    extra_headers={"Cache-Control": "no-store, private"},
                )
                return

            if path == "/terms":
                self._send_bytes((index_path.parent / "terms.html").read_bytes(), "text/html; charset=utf-8")
                return

            if path == "/":
                if not index_path.exists():
                    self._send_json({"error": "ملف الواجهة ui/index.html غير موجود."}, 500)
                    return
                self._send_bytes(index_path.read_bytes(), "text/html; charset=utf-8")
                return

            if path == "/icon.svg":
                if not icon_path.exists():
                    self._send_json({"error": "الأيقونة غير موجودة."}, 404)
                    return
                self._send_bytes(icon_path.read_bytes(), "image/svg+xml; charset=utf-8")
                return

            if path in ("/icon-192.png", "/icon-512.png"):
                png_path = config.UI_DIR / path.lstrip("/")
                if not png_path.exists():
                    self._send_json({"error": "الأيقونة غير موجودة."}, 404)
                    return
                self._send_bytes(png_path.read_bytes(), "image/png", extra_headers={"Cache-Control": "public, max-age=86400"})
                return

            if path.startswith("/media/video/"):
                fname = path.split("/media/video/", 1)[1]
                if "/" in fname or "\\" in fname or ".." in fname or not fname.endswith(".mp4"):
                    self._send_json({"error": "مسار غير صالح."}, 400)
                    return
                vid_path = (app_state.videos_dir / fname).resolve()
                if not str(vid_path).startswith(str(app_state.videos_dir.resolve())) or not vid_path.is_file():
                    self._send_json({"error": "الفيديو غير موجود."}, 404)
                    return
                self._send_bytes(vid_path.read_bytes(), "video/mp4", extra_headers={"Cache-Control": "public, max-age=3600"})
                return

            if path == "/manifest.json":
                self._send_json(_manifest_json())
                return

            if path == "/sw.js":
                sw_path = index_path.parent / "sw.js"
                if sw_path.is_file():
                    self._send_bytes(sw_path.read_bytes(), "application/javascript; charset=utf-8")
                else:
                    self._send_json({"error": "sw.js missing"}, 404)
                return

            if path == "/analyze-me":
                am_path = index_path.parent / "analyze-me.html"
                if am_path.is_file():
                    self._send_bytes(am_path.read_bytes(), "text/html; charset=utf-8")
                else:
                    self._send_json({"error": "analyze-me.html missing"}, 404)
                return

            if path == "/coaches":
                ch_path = index_path.parent / "coaches.html"
                if ch_path.is_file():
                    self._send_bytes(ch_path.read_bytes(), "text/html; charset=utf-8")
                else:
                    self._send_json({"error": "coaches.html missing"}, 404)
                return

            if path == "/logic-lab":
                ll_path = index_path.parent / "logic-lab.html"
                if ll_path.is_file():
                    self._send_bytes(ll_path.read_bytes(), "text/html; charset=utf-8")
                else:
                    self._send_json({"error": "logic-lab.html missing"}, 404)
                return

            if path == "/hub":
                hub_path = index_path.parent / "v250-hub.html"
                if hub_path.is_file():
                    self._send_bytes(hub_path.read_bytes(), "text/html; charset=utf-8")
                else:
                    self._send_json({"error": "v250-hub.html missing"}, 404)
                return

            if path in ("/app.css", "/app.js", "/zimil-v2.js", "/zimil-avatar.js", "/v250-hub.js", "/zimil-pages.css", "/zimil-design-v4.css", "/hq-immersive.css", "/hq-immersive.js", "/three.module.min.js"):
                asset_path = index_path.parent / path.lstrip("/")
                if asset_path.is_file():
                    ctype = "text/css; charset=utf-8" if path.endswith(".css") else "application/javascript; charset=utf-8"
                    self._send_bytes(asset_path.read_bytes(), ctype)
                else:
                    self._send_json({"error": f"{path} missing"}, 404)
                return

            # Record 38 (owner strict rule 20): the app download link ALWAYS
            # resolves to the newest published build — an env override
            # (ZIMIL_APP_DOWNLOAD_URL, e.g. a store/platform listing) wins,
            # otherwise GitHub's stable "latest release" asset URL is used,
            # so every surface/link updates itself with each new release.
            if path == "/api/app/download":
                _apk_url = (
                    (os.environ.get("ZIMIL_APP_DOWNLOAD_URL") or os.environ.get("ZIMIL_APK_URL") or "").strip()
                    or "https://github.com/fahdoozsource/Dooz-mind-smart/releases/latest/download/ZiMiL.apk"
                )
                self.send_response(302)
                self.send_header("Location", _apk_url)
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                return

            if path == "/api/app/version":
                self._send_json(
                    {
                        "version": config.APP_VERSION,
                        "download_url": "/api/app/download",
                        "update_url": (
                            (os.environ.get("ZIMIL_APP_DOWNLOAD_URL") or os.environ.get("ZIMIL_APK_URL") or "").strip()
                            or f"https://github.com/fahdoozsource/Dooz-mind-smart/releases/latest/download/ZiMiL-v{config.APP_VERSION}.apk"
                        ),
                        "update_url_fallback": "https://github.com/fahdoozsource/Dooz-mind-smart/releases/latest/download/ZiMiL.apk",
                        "note": "الرابط ده بيودّي دايماً لأحدث نسخة منشورة — يتحدث ذاتياً مع كل إصدار (قاعدة صارمة 20).",
                    }
                )
                return

            if path == "/v1/models":
                # Record 41: platform model listing (ZiMiL's own key).
                _pkey = _zimil_platform_key_status(self.headers)
                if _pkey == "not_configured":
                    self._send_json({"error": {"message": "ZiMiL platform key is not configured yet — set ZIMIL_API_KEY in .env (Record 41).", "type": "invalid_request_error", "code": "zimil_key_not_configured"}}, 503)
                    return
                if _pkey != "ok":
                    self._send_json({"error": {"message": "Invalid platform key.", "type": "invalid_request_error", "code": "invalid_api_key"}}, 401)
                    return
                self._send_json({"object": "list", "data": [{"id": "zimil", "object": "model", "created": 0, "owned_by": "zimil"}]})
                return

            if path == "/health/ping":
                # Record 40: ultra-light liveness probe for the UI poll.
                # /health/mind does stats/provider scans and can take
                # seconds on a busy phone; a slow probe must never make a
                # working server look dead (false "server off" banner).
                self._send_json({"status": "ok", "version": config.APP_VERSION})
                return

            if path == "/health/mind":
                self._send_json(app_state.build_health_payload())
                return

            actor = self._resolve_actor()
            if path == "/api/auth/status":
                self._send_json(
                    {
                        "authenticated": actor["authenticated"],
                        "is_owner": actor["is_owner"],
                        "role": actor["role"],
                        "has_owner": actor["has_owner"],
                        "token_auth_enabled": actor["token_auth_enabled"],
                        "auth_mode": actor["auth_mode"],
                        "device_challenge": bool(actor.get("device_challenge")),
                        "passphrase_set": app_state.auth.has_owner_passphrase(),
                        "biometric_face_enrolled": bool(
                            app_state.face.has_face(self._canonical_owner_id(actor.get("user_id") or ""))
                        ) if actor.get("has_owner") else False,
                        "voice_training_ready": bool(
                            app_state.voice.training_status(self._canonical_owner_id(actor.get("user_id") or "")).get("ready")
                        ) if actor.get("has_owner") else False,
                        "recovery_email_set": bool(app_state.auth.recovery_email()) if actor.get("has_owner") else False,
                        "guest_mode": {
                            "active": bool(self._guest_mode_here()),
                            "allowed": (self._guest_mode_here() or {}).get("allowed") or [],
                        },
                        "user": {
                            "id": actor["user_id"],
                            "username": actor["username"],
                            "display_name": actor["display_name"],
                            "role": actor["role"],
                            "assistant_name": app_state.auth.assistant_name(actor["user_id"]),
                        }
                        if actor["authenticated"] and actor["user_id"]
                        else None,
                    }
                )
                return

            if not actor["authenticated"]:
                self._send_json({"error": "مطلوب تسجيل الدخول أولاً.", "auth_mode": actor["auth_mode"]}, 401)
                return

            uid, urole, is_owner = actor["user_id"], actor["role"], bool(actor["is_owner"])

            if self._guest_blocked(path, "GET"):
                self._send_json({"ok": False, "error": "🔒 وضع الضيف مفعّل على الجهاز ده من المالك — الوصول متحدد لأماكن معينة بس دلوقتي.", "guest_mode": True}, 403)
                return

            if path == "/api/bubble/pending":
                # Record 32f: floating-bubble pending quick action (owner UI consumes + clears).
                if not is_owner:
                    self._send_json({"ok": False, "error": "الكرة العائمة للمالك فقط."}, 403)
                    return
                _bpend = str(getattr(app_state, "bubble_pending", "") or "")
                if _bpend:
                    app_state.bubble_pending = ""
                self._send_json({"ok": True, "action": _bpend})
                return

            if path == "/api/auth/users":
                if not is_owner:
                    self._send_json({"ok": False, "error": "إدارة المستخدمين متاحة للمالك فقط."}, 403)
                    return
                self._send_json({"ok": True, "users": app_state.auth.list_users()})
                return

            if path == "/api/status":
                if not is_owner:
                    self._send_json(app_state.build_health_payload())
                    return
                self._send_json(app_state.build_status_payload())
                return

            if path == "/api/chats":
                self._send_json(app_state.chats.summary_payload(uid, urole))
                return

            if path == "/api/chats/export":
                cid = (query.get("id") or [None])[0]
                filename, md = app_state.chats.export_markdown(cid, uid, urole)
                quoted = urllib.parse.quote(filename)
                self._send_bytes(
                    md.encode("utf-8"),
                    "text/markdown; charset=utf-8",
                    extra_headers={"Content-Disposition": f'attachment; filename="dooz-chat.md"; filename*=UTF-8\'\'{quoted}'},
                )
                return

            if path == "/api/models":
                cfg = app_state.runtime_cfg.get()
                models = config.build_available_models(cfg.get("custom_models"))
                providers = config.detect_configured_providers()
                has_live = config.has_live_provider()
                for m in models:
                    m["configured"] = has_live if m["provider"] == "auto" else bool((providers.get(m["provider"]) or {}).get("configured"))
                self._send_json(
                    {
                        "active_model": cfg["active_model"],
                        "fallback_models": cfg.get("fallback_models") or [],
                        "auto_failover": bool(cfg.get("auto_failover", True)),
                        "models": models,
                        "providers": providers if is_owner else {},
                    }
                )
                return

            if path == "/api/github/status":
                active_repo, active_branch = app_state.chats.get_chat_repo(None, uid, urole)
                res = app_state.registry.execute("github_status", {}, app_state.tool_context(session_repo=active_repo, user_id=uid, user_role=urole))
                cfg = app_state.runtime_cfg.get()
                res["linked_repo"] = active_repo
                res["linked_branch"] = active_branch
                res["github_username"] = cfg.get("github_username") or config.get_github_username()
                res["token_configured"] = bool(config.get_github_token())
                self._send_json(res)
                return

            if path == "/api/github/repos":
                cfg = app_state.runtime_cfg.get()
                username = (query.get("user") or [cfg.get("github_username") or config.get_github_username()])[0].strip()
                res = app_state.registry.execute(
                    "github_list_account_repos",
                    {"username": username},
                    app_state.tool_context(user_id=uid, user_role=urole),
                )
                res["token_configured"] = bool(config.get_github_token())
                self._send_json(res, status=200 if res.get("ok") else 400)
                return

            if path == "/api/github/file":
                active_repo, active_branch = app_state.chats.get_chat_repo(None, uid, urole)
                repo = (query.get("repo") or [active_repo])[0].strip()
                sub_path = (query.get("path") or [""])[0].strip()
                branch = (query.get("branch") or [active_branch])[0].strip()
                if not repo or not sub_path:
                    self._send_json({"ok": False, "error": "حدد المستودع ومسار الملف."}, 400)
                    return
                res = app_state.registry.execute(
                    "github_read_file",
                    {"repo": repo, "path": sub_path, "branch": branch},
                    app_state.tool_context(session_repo=active_repo, user_id=uid, user_role=urole),
                )
                self._send_json(res, status=200 if res.get("ok") else 400)
                return

            if path == "/api/github/repo":
                active_repo, active_branch = app_state.chats.get_chat_repo(None, uid, urole)
                repo = (query.get("repo") or [active_repo])[0].strip()
                sub_path = (query.get("path") or [""])[0].strip()
                branch = (query.get("branch") or [active_branch])[0].strip()
                if not repo:
                    self._send_json({"ok": False, "error": "لا يوجد مستودع محدد أو مرتبط بهذه الجلسة."}, 400)
                    return
                res = app_state.registry.execute(
                    "github_list_repo",
                    {"repo": repo, "path": sub_path, "branch": branch},
                    app_state.tool_context(session_repo=active_repo, user_id=uid, user_role=urole),
                )
                self._send_json(res, status=200 if res.get("ok") else 400)
                return

            if path == "/api/memory":
                q = (query.get("q") or [""])[0]
                raw_status = (query.get("status") or [""])[0].strip().lower()
                kind_filter = (query.get("kind") or [""])[0].strip().lower() or None
                tag_filter = (query.get("tag") or [""])[0].strip().lower() or None
                if not is_owner:
                    status_filter = "verified"
                else:
                    status_filter = raw_status if raw_status in ("verified", "candidate", "stale") else None
                try:
                    limit = int((query.get("limit") or ["40"])[0])
                except ValueError:
                    limit = 40
                items = (
                    app_state.memory.search_lessons(q, limit=limit, status=status_filter, kind=kind_filter, tag=tag_filter)
                    if q
                    else app_state.memory.list_lessons(limit=limit, status=status_filter, kind=kind_filter, tag=tag_filter)
                )
                if is_owner and status_filter == "candidate":
                    for item in items:
                        item["conflicts"] = app_state.memory.detect_conflicts(int(item["id"]))
                self._send_json(
                    {
                        "items": items,
                        "stats": app_state.memory.stats(),
                        "categories": config.MEMORY_CATEGORIES,
                        "tags": app_state.memory.list_tags(status=None if status_filter == "stale" else status_filter),
                        "is_owner": is_owner,
                        "stale_days": config.DEFAULT_STALE_DAYS,
                    }
                )
                return

            if path == "/api/memory/conflicts":
                if not is_owner:
                    self._send_json({"ok": False, "error": "فحص التعارضات متاح للمالك فقط."}, 403)
                    return
                raw_id = (query.get("id") or [""])[0]
                if not raw_id.isdigit():
                    self._send_json({"ok": False, "error": "معرّف الدرس غير صالح."}, 400)
                    return
                self._send_json({"ok": True, **app_state.memory.detect_conflicts(int(raw_id))})
                return

            if path == "/api/memory/export":
                if not is_owner:
                    self._send_json({"ok": False, "error": "تصدير الذاكرة متاح للمالك فقط."}, 403)
                    return
                payload = app_state.memory.export_memory()
                raw = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
                self._send_bytes(
                    raw,
                    "application/json; charset=utf-8",
                    extra_headers={"Content-Disposition": 'attachment; filename="dooz-memory.json"'},
                )
                return

            if path == "/api/backups":
                if not is_owner:
                    self._send_json({"ok": False, "error": "النسخ الاحتياطي متاح للمالك فقط."}, 403)
                    return
                d_stat = backup.drive_status()
                d_files: list[dict[str, Any]] = []
                d_err = ""
                if d_stat["configured"]:
                    try:
                        d_files = backup.drive_list_backups()
                    except Exception as exc:
                        d_err = sanitize_output(str(exc))
                self._send_json(
                    {
                        "ok": True,
                        "local": backup.list_local_backups(app_state.backups_dir),
                        "drive": {**d_stat, "files": d_files, "error": d_err},
                    }
                )
                return

            if path == "/api/backups/local/download":
                if not is_owner:
                    self._send_json({"ok": False, "error": "متاح للمالك فقط."}, 403)
                    return
                fname = (query.get("filename") or [""])[0].strip()
                try:
                    raw = backup.read_local_backup_bytes(fname, app_state.backups_dir)
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                    return
                except FileNotFoundError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 404)
                    return
                self._send_bytes(
                    raw,
                    "application/json; charset=utf-8",
                    extra_headers={"Content-Disposition": f'attachment; filename="{fname}"'},
                )
                return

            if path == "/api/usage":
                if not is_owner:
                    self._send_json({"ok": False, "error": "لوحة الاستهلاك والتكلفة متاحة للمالك فقط."}, 403)
                    return
                try:
                    days = int((query.get("days") or ["7"])[0])
                except ValueError:
                    days = 7
                self._send_json({"ok": True, **app_state.memory.usage_summary(days=days)})
                return

            if path == "/api/tools":
                self._send_json(
                    {
                        "tools": app_state.registry.list_tools(),
                        "plugin_errors": list(app_state.registry.plugin_errors),
                    }
                )
                return

            if path == "/api/ui-snapshots":
                # Record 56: list + before/after compare for a label.
                from zimil.ops import ui_snapshots as _snap56g

                _lab56 = str((query.get("label") or ["ui"])[0])
                self._send_json(_snap56g.compare(_lab56))
                return

            if path == "/api/chat/checkpoint":
                # Record 32c: paused-task checkpoint for the active (or given) chat.
                _cid = str((query.get("chat_id") or [""])[0])
                if not _cid:
                    _act = app_state.chats.get_active_chat(uid, urole)
                    _cid = str(_act.get("id") or "")
                _cp_now = app_state.checkpoints.get_active(_cid) if _cid else None
                self._send_json({"ok": True, "checkpoint": _cp_now})
                return

            if path == "/api/reports/file":
                # Record 32: report media is owner-only.
                if not is_owner:
                    self._send_json({"error": "ملفات الشكاوى للمالك فقط."}, 403)
                    return
                _rid = str((query.get("id") or ["0"])[0])
                _fname = Path(str((query.get("name") or [""])[0])).name
                _rdir = app_state.reports.reports_dir / _rid
                _target = _rdir / _fname
                if not _fname or not _target.is_file() or _target.parent.resolve() != _rdir.resolve():
                    self._send_json({"error": "الملف مش موجود."}, 404)
                    return
                _ctypes = {".mp4": "video/mp4", ".webm": "video/webm", ".mov": "video/quicktime", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp", ".gif": "image/gif", ".ogg": "audio/ogg", ".mp3": "audio/mpeg", ".wav": "audio/wav", ".m4a": "audio/mp4"}
                self._send_bytes(_target.read_bytes(), _ctypes.get(_target.suffix.lower(), "application/octet-stream"))
                return

            if path == "/api/agents":
                from zimil.brain.agents import AGENT_ROSTER, PARTNER_ROSTER
                counts = app_state.suite.agent_memory_counts()
                # Record 40/41: assistants are listed right after their primary
                # («مساعد <الأساسي>» = same-specialty assistant, on call only).
                roster40 = []
                _partner_by_base = {a["id"][:-1]: a for a in PARTNER_ROSTER}
                for _a in AGENT_ROSTER:
                    roster40.append(_a)
                    _pw = _partner_by_base.get(_a["id"])
                    if _pw:
                        roster40.append({**_pw, "partner_of": _a["id"]})
                enriched = [{**a, "memory_count": counts.get(a["id"], 0)} for a in roster40]
                self._send_json({"ok": True, "agents": enriched, "total": len(enriched), "votes": app_state.suite.list_peer_votes(10)})
                return

            if path == "/api/providers/guide":
                if not is_owner:
                    self._send_json({"ok": False, "error": "إعداد المزودين متاح للمالك فقط."}, 403)
                    return
                self._send_json({"ok": True, "providers": get_providers_setup_guide()})
                return

            if path == "/api/github/diff":
                if not is_owner:
                    self._send_json({"ok": False, "error": "ملخص diff متاح للمالك فقط."}, 403)
                    return
                repo_q = (query.get("repo") or [""])[0].strip()
                br_q = (query.get("branch") or [""])[0].strip()
                self._send_json(get_github_diff_summary(repo_q, br_q))
                return

            if path == "/api/training/sources":
                # Record 41: curated trusted practice platforms ZiMiL can
                # train/exam himself on (honest access flags per source).
                from zimil.ops.training_lab import list_sources as _list_training_sources

                _skill_q = (query.get("skill") or [""])[0].strip() or None
                self._send_json({"ok": True, "sources": _list_training_sources(_skill_q)})
                return

            if path == "/api/training/status":
                # Record 42: last training report + certified skills library +
                # weekly «مراقب المكاتب» scorecard + nightly schedule — the
                # training modal renders all of it (owner sees everything,
                # others only the public-safe summary flags).
                from zimil.ops.training_lab import (
                    build_scorecard as _build_scorecard,
                    certified_skills as _certified,
                    load_last_report as _last_report,
                    load_schedule as _sched_now,
                )

                self._send_json({
                    "ok": True,
                    "owner": bool(is_owner),
                    "last_report": _last_report() if is_owner else None,
                    "certified_skills": _certified(),
                    "scorecard": _build_scorecard(),
                    "schedule": _sched_now(),
                })
                return

            # Record 46 file-split step 1: every /api/company/* GET route
            # lives in zimil/web/company_routes.py now (connected part).
            if path.startswith("/api/company/"):
                from zimil.web.company_routes import handle_company_get

                if handle_company_get(self, path, is_owner=is_owner):
                    return

            if path == "/media/company3d/office.glb":
                _p = config.DATA_DIR / "company3d" / "office.glb"
                if not _p.is_file():
                    self._send_json({"error": "لم تُبنَ الشركة ثلاثية الأبعاد بعد — ابنِها من زر «ابنِ الشركة 3D»."}, 404)
                    return
                self._send_bytes(_p.read_bytes(), "model/gltf-binary",
                                 extra_headers={"Cache-Control": "public, max-age=300"})
                return

            if path == "/media/company3d/office.png":
                _p = config.DATA_DIR / "company3d" / "office.png"
                if not _p.is_file():
                    self._send_json({"error": "صورة الشركة ثلاثية الأبعاد غير موجودة بعد."}, 404)
                    return
                self._send_bytes(_p.read_bytes(), "image/png",
                                 extra_headers={"Cache-Control": "public, max-age=300"})
                return

            if path == "/api/connections/status":
                # Record 44: connections page (same design as the owner's
                # screenshot list) with HONEST status from real config:
                # Drive from its health record, GitHub from token presence
                # (boolean only, never the value), the rest openly «محتاج ربط».
                from zimil.ops.backup import drive_health_status as _drive_health

                _dh = _drive_health()
                _drive_connected = _dh.get("last_upload_at") is not None
                _gh_connected = bool((os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or "").strip())
                self._send_json({"ok": True, "connections": [
                    {"id": "outlook", "name": "Outlook", "icon": "📧", "is_new": True,
                     "connected": False,
                     "hint_ar": "الربط محتاج إعداد OAuth مرة واحدة (بيانات التطبيق من حساب المالك) — لسه مش مربوط."},
                    {"id": "canva", "name": "Canva", "icon": "🎨", "is_new": True,
                     "connected": False,
                     "hint_ar": "الربط محتاج إعداد OAuth مرة واحدة — لسه مش مربوط."},
                    {"id": "onedrive", "name": "OneDrive", "icon": "☁️", "is_new": True,
                     "connected": False,
                     "hint_ar": "الربط محتاج إعداد OAuth مرة واحدة — لسه مش مربوط."},
                    {"id": "github", "name": "GitHub", "icon": "🐙", "is_new": False,
                     "connected": _gh_connected,
                     "hint_ar": ("مربوط — التوكن مضبوط في إعدادات جهازك." if _gh_connected else
                                 "مش مربوط على الجهاز ده — ضيف التوكن من إعدادات GitHub عند المالك.")},
                    {"id": "google-drive", "name": "Google Drive", "icon": "🔺", "is_new": False,
                     "connected": _drive_connected,
                     "hint_ar": ("مربوط — آخر رفع مسجل وصحّة النسخ ظاهرة في مركز التحكم." if _drive_connected else
                                 "مش مربوط لسه — افتح إعدادات Drive واربطه مرة واحدة، وبعدها النسخ الاحتياطي هيشتغل.")},
                    {"id": "gmail", "name": "Gmail", "icon": "✉️", "is_new": False,
                     "connected": False,
                     "hint_ar": "الربط محتاج إعداد OAuth مرة واحدة — لسه مش مربوط."},
                ]})
                return

            if path == "/api/reply-style":
                # Record 44: reply-style choices (5 styles) + whole-app
                # language switch — per-user prefs + precise i18n table.
                from zimil.ops.reply_styles import ReplyPrefs as _ReplyPrefs

                self._send_json({"ok": True, "style": _ReplyPrefs().public_payload(uid or "owner")})
                return

            if path == "/api/training/candidates":
                # Record 44: today's ≤10 exam candidates — ZiMiL found them
                # himself, explains each in full, and waits for approval.
                if not is_owner:
                    self._send_json({"ok": True, "owner": False, "candidates": [], "cap": 10})
                    return
                from zimil.ops.training_lab import plan_today as _plan_today

                self._send_json({"ok": True, "owner": True, **_plan_today()})
                return

            if path == "/api/wake/afar/status":
                # Record 42: honest capability report for السماع من بعيد.
                from zimil.ops import afar_wake as _afar

                self._send_json({"ok": True, "status": _afar.status()})
                return

            if path == "/api/training/weekly-reports":
                # Record 49: Krombo reports — unread ones stay until seen.
                if not is_owner:
                    self._send_json({"ok": False, "error": "تقارير المفتّش للمالك فقط."}, 403)
                    return
                from urllib.parse import parse_qs as _pqs2, urlparse as _uparse2

                from zimil.ops.weekly_review import list_reports as _lreps
                from zimil.ops.weekly_review import unread_reports_count as _ucount

                _q2 = _pqs2(_uparse2(self.path).query or "")
                _unread = (_q2.get("unread") or ["0"])[0] in ("1", "true", "True")
                self._send_json({"ok": True, "reports": _lreps(unread_only=_unread),
                                 "unread_count": _ucount()})
                return

            if path == "/api/projects" or path == "/api/projects/one":
                # Record 50: list previews (owner: all; user: own) / fetch one.
                if not uid or uid in ("guest", "guest-widget"):
                    self._send_json({"ok": False, "error": "سجّل دخولك الأول."}, 401)
                    return
                from zimil.ops import projects as _projects2

                if path == "/api/projects":
                    self._send_json({"ok": True, "projects": _projects2.list_projects(
                        uid, all_=bool(is_owner))})
                    return
                from urllib.parse import parse_qs as _pqs3, urlparse as _uparse3

                _q3 = _pqs3(_uparse3(self.path).query or "")
                _got3 = _projects2.get_project(str((_q3.get("id") or [""])[0]))
                if not _got3.get("ok"):
                    self._send_json({"ok": False, "error_ar": "المعاينة دي مش موجودة."}, 404)
                    return
                if not _projects2.can_access(_got3["project"], uid, is_owner):
                    self._send_json({"ok": False, "error_ar": "المعاينة دي مش بتاعتك."}, 403)
                    return
                self._send_json({"ok": True, "project": _got3["project"], "html": _got3["html"]})
                return

            if path == "/api/brain/daily":
                # Record 51: daily learning card (topic + verified lesson or
                # the honest to-learn queue) — the brain's daily heartbeat.
                from zimil.brain import daily_learning as _dl51
                from zimil.memory.router_memory import MemoryStore as _MS51

                _rep51 = _dl51.today_report(_MS51())
                self._send_json({"ok": True, "daily": _rep51,
                                 "status": _dl51.status()})
                return

            if path == "/api/research/today":
                # Record 52: daily 10-research board (owner-only brain ops).
                if not is_owner:
                    self._send_json({"ok": False, "error": "بحوث زميل الداخلية للمالك فقط."}, 403)
                    return
                from zimil.brain import research_watch as _rw52

                self._send_json({"ok": True, "research": _rw52.today_research(),
                                 "status": _rw52.status()})
                return

            if path == "/api/github/recommendations":
                # Record 52: GitHub-watch candidates/reserves (owner gate).
                if not is_owner:
                    self._send_json({"ok": False, "error": "ترشيحات الإضافات للمالك فقط."}, 403)
                    return
                from zimil.brain import research_watch as _rw52g

                _st52 = (query.get("status") or [None])[0]
                self._send_json({"ok": True, "items": _rw52g.list_recommendations(_st52),
                                 "status": _rw52g.status()})
                return

            if path == "/api/usage/live":
                # Record 52: live users inside «المقرّ» (owner-only).
                if not is_owner:
                    self._send_json({"ok": False, "error": "متابعة المستخدمين لايف للمالك فقط."}, 403)
                    return
                from zimil.ops.usage_watch import live_summary as _live52

                self._send_json({"ok": True, "usage": _live52()})
                return

            if path == "/api/adblock/status":
                # Record 52: ad-block toggle state (any signed-in user reads).
                if not uid:
                    self._send_json({"ok": False, "error": "سجّل دخولك الأول."}, 401)
                    return
                from zimil.ops import adblock as _ad52

                self._send_json({"ok": True, "adblock": _ad52.status()})
                return

            if path == "/api/practice/history":
                self._send_json({"ok": True, "platforms": PRACTICE_PLATFORMS, "items": app_state.suite.list_practice(25)})
                return

            if path == "/api/agents/memories":
                if not is_owner:
                    self._send_json({"ok": False, "error": "ذاكرة الوكلاء الخاصة متاحة للمالك فقط."}, 403)
                    return
                aid = (query.get("agent_id") or [""])[0].strip() or None
                self._send_json({"ok": True, "items": app_state.suite.list_agent_memories(aid, 60), "counts": app_state.suite.agent_memory_counts()})
                return

            if path == "/api/agents/votes":
                if not is_owner:
                    self._send_json({"ok": False, "error": "التصويت الداخلي متاح للمالك فقط."}, 403)
                    return
                self._send_json({"ok": True, "items": app_state.suite.list_peer_votes(30)})
                return

            if path == "/api/audit/status":
                if not is_owner:
                    self._send_json({"ok": False, "error": "المراجعة الدورية متاحة للمالك فقط."}, 403)
                    return
                cfg = app_state.runtime_cfg.get()
                interval_h = int(cfg.get("audit_interval_hours") or 72)
                last_at = float(cfg.get("last_model_audit_at") or 0.0)
                cleanup_h = int(cfg.get("cleanup_interval_hours") or 240)
                last_clean = float(cfg.get("last_cleanup_at") or 0.0)
                self._send_json({
                    "ok": True,
                    "interval_hours": interval_h,
                    "last_run_at": last_at,
                    "cleanup_interval_hours": cleanup_h,
                    "last_cleanup_at": last_clean,
                    "hr_coaching_tools": HR_COACHING_TOOLS,
                    "pending": app_state.suite.list_audit_findings("pending", 40),
                    "history": app_state.suite.list_audit_findings(None, 40),
                })
                return

            if path == "/api/tools/helper":
                q_name = (query.get("name") or [""])[0].strip()
                self._send_json({"ok": True, "items": get_missing_tool_helper(q_name)})
                return

            if path == "/api/playbooks":
                self._send_json({"ok": True, "items": list_playbooks(app_state.memory.db_path, 60)})
                return

            if path == "/api/memory/graph":
                if not is_owner:
                    self._send_json({"ok": False, "error": "خريطة المعرفة متاحة للمالك فقط."}, 403)
                    return
                self._send_json({"ok": True, "items": list_knowledge_graph(app_state.memory.db_path, 80)})
                return

            if path == "/api/regression":
                self._send_json({"ok": True, "items": list_regression_checks(app_state.memory.db_path, 60)})
                return

            if path == "/api/connectors/guide":
                q_conn = (query.get("q") or [""])[0]
                self._send_json(get_connector_guide(q_conn))
                return

            if path == "/api/drift/scan":
                days = int((query.get("days") or ["14"])[0] or "14")
                self._send_json(check_memory_drift(app_state.memory, max_age_days=days))
                return

            if path == "/api/agents/leaderboard":
                self._send_json(get_agent_leaderboard(app_state.memory.db_path))
                return

            if path == "/api/voice/presets":
                self._send_json({"ok": True, "items": VOICE_PRESET_CATALOG})
                return

            if path == "/api/templates":
                self._send_json({"ok": True, "items": ZIMIL_TEMPLATES})
                return

            if path == "/api/docs":
                self._send_json({"ok": True, "items": list_personal_docs(app_state.memory.db_path)})
                return

            if path == "/api/routines":
                self._send_json({"ok": True, "items": list_routines(app_state.memory.db_path)})
                return

            if path == "/api/digest/telegram/preview":
                self._send_json({"ok": True, "preview": build_daily_digest_text(app_state.memory, app_state.memory.db_path)})
                return

            if path == "/api/live/files":
                self._send_json(get_live_file_activity(Path(__file__).resolve().parent))
                return

            if handle_hub_get(self, app_state, path, query, uid, is_owner, session_key=getattr(self, "_zimil_session_key", "")):
                return

            if path == "/api/notes":
                if not is_owner:
                    self._send_json({"ok": False, "error": "الملاحظات متاحة للمالك فقط."}, 403)
                    return
                nq = (query.get("q") or [""])[0]
                self._send_json({"ok": True, "items": list_notes(app_state.memory.db_path, owner_id=uid, query=nq)})
                return

            if path == "/api/tasks":
                if not is_owner:
                    self._send_json({"ok": False, "error": "المهام متاحة للمالك فقط."}, 403)
                    return
                self._send_json({"ok": True, "items": list_tasks(app_state.memory.db_path, owner_id=uid)})
                return

            if path == "/api/savings/cost":
                self._send_json({"ok": True, **compute_cost_tracker(app_state.memory, app_state.memory.db_path)})
                return

            if path == "/api/workspace/snapshot":
                if not is_owner:
                    self._send_json({"ok": False, "error": "تحميل نسخة المشروع متاح للمالك فقط."}, 403)
                    return
                zbytes = build_workspace_snapshot_zip(Path(__file__).resolve().parent)
                self.send_response(200)
                self.send_header("Content-Type", "application/zip")
                self.send_header("Content-Disposition", 'attachment; filename="zimil-snapshot.zip"')
                self.send_header("Content-Length", str(len(zbytes)))
                self._security_headers()
                self.end_headers()
                self._safe_write(zbytes)
                return


            if path == "/api/profile/name":
                # Record 46 (owner): the clear, fixed place where each user
                # writes HIS OWN name and presses save — stored per-user at
                # ZiMiL and locked (cannot be casually changed/forged).
                if not uid or uid in ("guest", "guest-widget"):
                    self._send_json({"ok": False, "error": "سجّل دخولك الأول عشان تحفظ اسمك عند زميل."}, 401)
                    return
                if is_owner:
                    self._send_json({"ok": True, "name": "دووز (DooZ)", "locked": True, "is_owner": True})
                    return
                _cur = app_state.memory.get_user_name(uid)
                self._send_json({"ok": True, "name": _cur, "locked": False,
                                 "is_owner": False})
                return

            # Record 47: linked family devices (owner account hub) —
            # list mine; the target phone also sees codes minted for its IP.
            if path == "/api/devices":
                if not uid or uid in ("guest", "guest-widget"):
                    self._send_json({"ok": False, "error": "سجّل دخولك الأول عشان تشوف أجهزتك المربوطة."}, 401)
                    return
                from zimil.ops import device_link as _dl
                _my_ip = (self.headers.get("X-Forwarded-For") or "").split(",")[0].strip() \
                    or (self.client_address[0] if self.client_address else "")
                self._send_json({"ok": True, "devices": _dl.list_devices(uid),
                                 "pending_for_my_ip": _dl.pending_for_ip(_my_ip),
                                 "code_ttl_sec": _dl.CODE_TTL_SEC,
                                 "ip_guide_ar": _dl.IP_GUIDE_AR,
                                 "capabilities": _dl.DEVICE_CAPABILITIES,
                                 "bridge_modes": _dl.BRIDGE_MODES_AR,
                                 "commands": _dl.list_commands(uid)})
                return

            # Record 48: the LINKED device's ZiMiL polls its command queue
            # (internet or same-Wi-Fi LAN) and executes with its OWN
            # granted permissions, reporting results back.
            if path == "/api/devices/poll":
                if not uid or uid in ("guest", "guest-widget"):
                    self._send_json({"ok": False, "error": "سجّل دخولك الأول."}, 401)
                    return
                from zimil.ops import device_link as _dl2
                from urllib.parse import parse_qs as _pqs, urlparse as _uparse
                _q = _pqs(_uparse(self.path).query or "")
                _did = (_q.get("device_id") or [""])[0]
                _exec = (_q.get("execute") or ["0"])[0] == "1"
                _cmds = _dl2.poll_commands(_did)
                _out = []
                for _c in _cmds:
                    _row = dict(_c)
                    if _exec:
                        try:
                            if _c.get("kind") == "locate":
                                from zimil.ops.phone_actions import locate_my_device as _loc
                                _lr = _loc(app_state.memory.db_path, uid)
                                _dl2.report_command_result(_c["id"], ok=bool(_lr.get("ok")),
                                                           detail=str(_lr.get("report_ar") or "")[:300])
                                _row["result"] = _lr
                            elif _c.get("kind") == "ping":
                                _dl2.report_command_result(_c["id"], ok=True, detail="ping ✓ الجهاز صاحي ومتصل")
                                _row["result"] = {"ok": True}
                            else:
                                from zimil.ops.phone_actions import execute_phone_intent as _epi
                                _txt = _dl2.command_to_intent_text(_c)
                                _ir = _epi(app_state.memory.db_path, uid, _txt)
                                _dl2.report_command_result(_c["id"], ok=bool(_ir.get("executed")),
                                                           detail=str(_ir.get("message") or _ir.get("prompt_ar") or "")[:300])
                                _row["result"] = _ir
                        except Exception as _ex:
                            _row["result"] = {"ok": False, "error": str(_ex)[:160]}
                    _out.append(_row)
                self._send_json({"ok": True, "commands": _out})
                return

            if path == "/api/voice/profile":
                if not uid or uid in ("guest", "guest-widget"):
                    self._send_json({"ok": False, "error": "سجّل دخولك الأول عشان تشوف بصمة صوتك على حسابك."}, 401)
                    return
                _oid = self._canonical_owner_id(uid) if is_owner else uid
                self._send_json({
                    "ok": True,
                    "settings": app_state.voice.get_settings(_oid),
                    "samples": app_state.voice.list_samples(_oid),
                    "moods": MOOD_LABELS_AR,
                    "voice_training": app_state.voice.training_status(_oid),
                    "voice_learning": app_state.voice.learning_status(_oid),
                    "face_enrolled": app_state.face.has_face(_oid) if is_owner else False,
                    "faces": app_state.face.list_faces(_oid) if is_owner else [],
                })
                return

            if path == "/api/offline-pack":
                # Record 25: compact per-account knowledge pack the client caches
                # so ZiMiL keeps answering from the user's own saved data while
                # the server or the internet is down. Full server power returns
                # automatically on reconnect and queued requests flush in order.
                if not uid or uid in ("guest", "guest-widget"):
                    self._send_json({"ok": False, "error": "تسجيل الدخول مطلوب لحزمة الأوفلاين."}, 403)
                    return
                _lessons = app_state.memory.list_lessons(limit=200, status="verified")
                self._send_json({
                    "ok": True,
                    "version": config.APP_VERSION,
                    "generated_at": time.time(),
                    "assistant_name": app_state.auth.assistant_name(uid),
                    "is_owner": bool(is_owner),
                    "lessons": [
                        {"kind": str(it.get("kind") or ""), "title": str(it.get("title") or ""), "fix": str(it.get("fix") or "")}
                        for it in _lessons
                    ],
                    "profile": app_state.memory.profile_prompt_context(uid),
                })
                return

            if path == "/api/savings":
                self._send_json({"ok": True, **compute_quota_savings(app_state.memory, app_state.memory.db_path)})
                return

            if path == "/api/memory/export/jsonl":
                if not is_owner:
                    self._send_json({"ok": False, "error": "تصدير عقل Zimil متاح للمالك فقط."}, 403)
                    return
                jsonl_data = export_brain_jsonl(app_state.memory, app_state.memory.db_path)
                self._send_bytes(
                    jsonl_data.encode("utf-8"),
                    "application/x-ndjson; charset=utf-8",
                    extra_headers={"Content-Disposition": 'attachment; filename="zimil-brain-dataset.jsonl"'},
                )
                return

            if path == "/api/decisions":
                if not is_owner:
                    self._send_json({"ok": False, "error": "سجل القرارات متاح للمالك فقط."}, 403)
                    return
                self._send_json({"ok": True, "items": app_state.memory.list_decision_log(40)})
                return

            if path == "/api/memory/digest":
                if not is_owner:
                    self._send_json({"ok": False, "error": "ملخص التعلم متاح للمالك فقط."}, 403)
                    return
                self._send_json({"ok": True, **app_state.memory.learning_digest()})
                return

            if path == "/api/profile":
                self._send_json({"ok": True, "user_id": uid, "items": app_state.memory.get_user_profile(uid)})
                return

            if path == "/api/models/radar":
                if not is_owner:
                    self._send_json({"ok": False, "error": "رادار النماذج متاح للمالك فقط."}, 403)
                    return
                all_items = app_state.memory.list_discovered_models()
                bench_map = {b["model_id"]: b for b in app_state.memory.provider_benchmark(14)}
                for m in all_items:
                    bm = bench_map.get(m["id"])
                    if bm:
                        m["requests"] = bm["requests"]
                        m["success_rate"] = bm["success_rate"]
                        m["is_broken"] = bool(bm["requests"] >= 5 and bm["success_rate"] < 35.0)
                    else:
                        m["is_broken"] = False
                pending = [m for m in all_items if m.get("status") == "pending"]
                approved = [m for m in all_items if m.get("status") == "approved"]
                dismissed = [m for m in all_items if m.get("status") == "dismissed"]
                cur_fb = list(app_state.runtime_cfg.get().get("fallback_models") or [])
                self._send_json({
                    "ok": True,
                    "items": pending,
                    "all_items": all_items,
                    "pending": pending,
                    "approved": approved,
                    "dismissed": dismissed,
                    "counts": {"pending": len(pending), "approved": len(approved), "dismissed": len(dismissed)},
                    "fallback_count": len(cur_fb),
                    "fallback_max": config.MAX_FALLBACK_MODELS,
                    "fallback_models": cur_fb,
                })
                return

            if path == "/api/time":
                from zimil.providers.providers_extra import get_synced_time_info
                force = (query.get("force") or ["0"])[0] == "1"
                self._send_json({"ok": True, **get_synced_time_info(force=force)})
                return

            if path == "/api/reminders":
                rems = app_state.memory.build_proactive_reminders(
                    drive_configured=bool(backup.drive_status().get("configured")) if is_owner else None
                )
                self._send_json({"ok": True, "items": rems})
                return

            if path == "/api/skills":
                from zimil.providers.providers_extra import list_installed_skills
                self._send_json({
                    "ok": True,
                    "installed": list_installed_skills(config.SKILLS_DIR),
                    "curated": config.CURATED_GITHUB_SKILLS,
                })
                return

            if path == "/api/benchmark":
                if not is_owner:
                    self._send_json({"ok": False, "error": "مقارنة الأداء متاحة للمالك فقط."}, 403)
                    return
                b_snap = app_state.router.breaker.snapshot()
                rows = app_state.memory.provider_benchmark(14)
                for r in rows:
                    st = b_snap.get(r["model_id"]) or {}
                    r["breaker_state"] = st.get("state") or "closed"
                    r["retry_in_seconds"] = int(st.get("retry_in_seconds") or 0)
                    r["last_error"] = str(st.get("last_error") or "")[:120]
                self._send_json({"ok": True, "items": rows})
                return

            if path == "/api/user/connections":
                self._send_json({"ok": True, "items": app_state.memory.get_user_connections(uid)})
                return

            if path == "/api/image/file":
                import mimetypes
                name = Path((query.get("name") or [""])[0]).name
                gen_dir = config.get_generated_dir().resolve()
                target = (gen_dir / name).resolve()
                if not name or target.parent != gen_dir or not target.is_file():
                    self._send_json({"ok": False, "error": "الصورة غير موجودة."}, 404)
                    return
                ctype = mimetypes.guess_type(target.name)[0] or "image/png"
                raw = target.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("Cache-Control", "private, max-age=3600")
                self.end_headers()
                self.wfile.write(raw)
                return

            # Record 37: key organizer status + last auto security scan (owner-only).
            if path == "/api/keys/status":
                if not is_owner:
                    self._send_json({"error": "حالة مفاتيح المزودين تظهر للمالك فقط."}, 403)
                    return
                from zimil.providers.router_providers import key_pool_status

                self._send_json(key_pool_status())
                return

            if path == "/api/security/status":
                if not is_owner:
                    self._send_json({"error": "الفحص الأمني للمالك فقط."}, 403)
                    return
                self._send_json({"ok": True, "last": getattr(app_state, "_security_last_summary", None)})
                return

            if path == "/api/settings":
                cfg = app_state.runtime_cfg.get()
                active_repo, active_branch = app_state.chats.get_chat_repo(None, uid, urole)
                self._send_json(
                    {
                        "active_model": cfg["active_model"],
                        "fallback_models": cfg.get("fallback_models") or [],
                        "thinking_level": cfg["thinking_level"],
                        "thinking_levels": list(config.VALID_THINKING_LEVELS),
                        "include_thoughts": bool(cfg.get("include_thoughts", True)),
                        "auto_failover": bool(cfg.get("auto_failover", True)),
                        "auto_approve_audited_lessons": bool(cfg.get("auto_approve_audited_lessons", False)),
                        "max_history": int(cfg.get("max_history", 20)),
                        "voice_enabled": bool(cfg.get("voice_enabled", False)),
                        "tts_model": cfg.get("tts_model") or config.DEFAULT_TTS_MODELS[0]["id"],
                        "tts_models": config.DEFAULT_TTS_MODELS,
                        "tts_voice": cfg.get("tts_voice") or config.DEFAULT_TTS_VOICES[0]["id"],
                        "tts_voices": config.DEFAULT_TTS_VOICES,
                        "tts_style": cfg.get("tts_style") or "msa_modern",
                        "tts_configured": bool((config.detect_configured_providers().get("gemini") or {}).get("configured")),
                        "github_repo": active_repo,
                        "github_branch": active_branch,
                        "github_username": cfg.get("github_username") or config.get_github_username(),
                        "github_token_configured": bool(config.get_github_token()),
                        "system_directive": config.load_system_directive(),
                        "can_edit_directive": is_owner,
                        "is_owner": is_owner,
                        "role": urole,
                        "auth_mode": actor["auth_mode"],
                        "has_owner": actor["has_owner"],
                        "user": {
                            "id": uid,
                            "username": actor["username"],
                            "display_name": actor["display_name"],
                            "role": urole,
                        },
                        "categories": config.MEMORY_CATEGORIES,
                        "drive_backup_configured": backup.drive_status()["configured"],
                        "mode": "live" if config.has_live_provider() else "demo",
                    }
                )
                return

            self._send_json({"error": f"المسار غير موجود: {path}"}, 404)

        def do_POST(self) -> None:
            path, query = self._parsed_url()
            if self._cross_origin_blocked():
                return

            try:
                body = self._read_json()
            except OverflowError as exc:
                self.close_connection = True
                self._send_json({"error": str(exc)}, 413)
                return
            except ValueError as exc:
                self.close_connection = True
                self._send_json({"error": str(exc)}, 400)
                return

            if path == "/v1/chat/completions":
                # Record 41: OpenAI-compatible platform endpoint — ZiMiL has
                # its own platform key so external platforms can plug ZiMiL
                # in like any model provider (base URL + key). Replies are
                # public-safe (user audience) by design.
                _pkey = _zimil_platform_key_status(self.headers)
                if _pkey == "not_configured":
                    self._send_json({"error": {"message": "ZiMiL platform key is not configured yet — set ZIMIL_API_KEY in .env (Record 41).", "type": "invalid_request_error", "code": "zimil_key_not_configured"}}, 503)
                    return
                if _pkey != "ok":
                    self._send_json({"error": {"message": "Invalid platform key.", "type": "invalid_request_error", "code": "invalid_api_key"}}, 401)
                    return
                _msgs = body.get("messages") if isinstance(body.get("messages"), list) else []
                _norm_msgs = []
                _last_user = ""
                for _m in _msgs:
                    if not isinstance(_m, dict):
                        continue
                    _role = str(_m.get("role") or "user")
                    _content = _m.get("content")
                    if isinstance(_content, list):
                        _content = " ".join(str(_part.get("text") or "") for _part in _content if isinstance(_part, dict))
                    _content = str(_content or "")
                    if _content.strip():
                        _norm_msgs.append({"role": _role, "content": _content})
                        if _role == "user":
                            _last_user = _content
                if not _last_user:
                    self._send_json({"error": {"message": "messages must include a user message.", "type": "invalid_request_error", "code": "missing_user_message"}}, 400)
                    return
                _pctx = ToolContext(source="platform-api", allow_write=False, memory_api=None, chats_api=None, session_repo="", user_id="platform", user_role="user", assistant_name="ZiMiL")
                _pres = app_state.router.generate(_norm_msgs, _last_user, _pctx, allow_cache=True)
                from zimil.core.privacy_shield import enforce_public_privacy as _zimil_epp

                _answer = _zimil_epp(str(_pres.get("reply") or ""), is_owner=False)
                _cid = "chatcmpl-zimil-" + str(int(time.time()))
                if bool(body.get("stream")):
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                    self.send_header("Cache-Control", "no-cache")
                    self.end_headers()
                    _words = _answer.split(" ")
                    for _i in range(0, len(_words), 8):
                        _chunk = {"id": _cid, "object": "chat.completion.chunk", "model": "zimil", "choices": [{"index": 0, "delta": {"content": (" " if _i else "") + " ".join(_words[_i:_i + 8])}}]}
                        self.wfile.write(("data: " + json.dumps(_chunk, ensure_ascii=False) + "\n\n").encode("utf-8"))
                    self.wfile.write(b"data: [DONE]\n\n")
                    return
                self._send_json({
                    "id": _cid,
                    "object": "chat.completion",
                    "created": int(time.time()),
                    "model": "zimil",
                    "choices": [{"index": 0, "message": {"role": "assistant", "content": _answer}, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
                    "zimil": {"source": _pres.get("source"), "provider_model": _pres.get("model")},
                })
                return

            if path == "/api/stt/offline":
                # Record 32h: on-device dictation fallback (airplane mode).
                # Same-device only; returns {"text", "how", "status"}.
                if str(self.client_address[0] or "") not in ("127.0.0.1", "::1"):
                    self._send_json({"ok": False, "error": "التفريغ المحلي من داخل الجهاز فقط."}, 403)
                    return
                try:
                    import base64 as _b64

                    from zimil.voice.offline_stt import offline_status, offline_transcribe

                    _raw = _b64.b64decode(str(body.get("audio_b64") or ""), validate=False)
                    _ext = str(body.get("ext") or ".webm")
                    _text, _how = offline_transcribe(_raw, _ext) if _raw else ("", "none")
                    self._send_json({"ok": True, "text": _text, "how": _how, "status": offline_status()})
                except Exception as _exc:
                    self._send_json({"ok": False, "error": str(_exc)[:200]})
                return

            if path == "/api/wake/verify-voice":
                # Record 32h: voiceprint gate for the hands-free wake service.
                # Device-local only (same trust boundary as the floating bubble):
                # the Android wake service sends a short clip right after it
                # hears a wake phrase; only the owner's voice proceeds.
                if str(self.client_address[0] or "") not in ("127.0.0.1", "::1"):
                    self._send_json({"ok": False, "error": "التحقق الصوتي من داخل الجهاز فقط."}, 403)
                    return
                _owner_id = self._canonical_owner_id()
                _dec, _score, _matched_user = _verify_any_voice_b64(app_state, _owner_id, str(body.get("audio_b64") or ""))
                _enrolled = False
                _owner_enrolled = False
                try:
                    _owner_enrolled = bool(app_state.voice.list_samples(_owner_id))
                    _enrolled = bool(_enrolled_voice_user_ids(app_state, _owner_id))
                except Exception:
                    _enrolled = _owner_enrolled
                self._send_json({"ok": True, "decision": _dec, "score": _score, "matched_user": _matched_user, "voiceprint_enrolled": _enrolled, "owner_enrolled": _owner_enrolled})
                return

            if path in ("/api/youtube/package", "/api/youtube/analyze"):
                # Record 55/56: the «يوتيوب» tab (owner + users) — drafts only.
                # (Fixed: this was briefly in the GET handler where `body`
                # does not exist — ruff F821 caught it in CI.)
                from zimil.ops import youtube_studio as _yt55

                if path == "/api/youtube/package":
                    _r55 = _yt55.full_package(str(body.get("topic_ar") or ""))
                else:
                    _r55 = _yt55.analyze_channel(str(body.get("channel_ar") or ""),
                                                 audience_ar=str(body.get("audience_ar") or ""))
                self._send_json(_r55, 200 if _r55.get("ok") else 400)
                return

            if path == "/api/voice/primer":
                # Record 56 (owner STRICT voice-speed rule): classify +
                # warm while the owner is still speaking (Live interim).
                from zimil.voice.voice_fast import prime as _prime56

                self._send_json(_prime56(str(body.get("text") or "")))
                return

            if path == "/api/ui-snapshots/capture":
                # Record 56 (owner): before/after screenshots — owner + users.
                from zimil.ops import ui_snapshots as _snap56

                _r56 = _snap56.capture(str(body.get("url") or ""),
                                       str(body.get("label") or "ui"))
                self._send_json(_r56, 200 if _r56.get("ok") else 400)
                return

            if path == "/api/youtube/skill":
                # Record 56: the remaining video skills, each with its
                # own button in the يوتيوب tab (owner + users, drafts only).
                from zimil.ops import youtube_studio as _yt56

                _sk56 = str(body.get("skill") or "")
                _topic56 = str(body.get("topic_ar") or body.get("niche_ar") or "")
                if _sk56 == "script":
                    _r56 = _yt56.script_writer(_topic56)
                elif _sk56 == "thumbnail":
                    _r56 = _yt56.thumbnail_ideas(_topic56)
                elif _sk56 == "cuts":
                    _r56 = _yt56.cut_list_plan(str(body.get("transcript_ar") or ""))
                elif _sk56 == "virality":
                    _r56 = _yt56.virality_plan(_topic56, audience_ar=str(body.get("audience_ar") or ""))
                elif _sk56 == "catalog":
                    _r56 = {"ok": True, "skills": _yt56.skills_catalog()}
                else:
                    _r56 = {"ok": False, "error_ar": "مهارة يوتيوب مش معروفة."}
                self._send_json(_r56, 200 if _r56.get("ok") else 400)
                return

            if path in ("/api/attach/begin", "/api/attach/chunk", "/api/attach/finish"):
                # Record 55: chunked attach uploads up to 1GB (loopback APK only).
                if str(self.client_address[0] or "") not in ("127.0.0.1", "::1"):
                    self._send_json({"ok": False, "error": "من داخل جهاز ZiMiL فقط."}, 403)
                    return
                from zimil.ops import screen_share as _ss55

                if path == "/api/attach/begin":
                    _r55 = _ss55.begin_upload(body.get("name"), body.get("size"))
                elif path == "/api/attach/chunk":
                    _r55 = _ss55.append_chunk(body.get("upload_id"), body.get("offset"), body.get("data_b64"))
                else:
                    _r55 = _ss55.finish_upload(body.get("upload_id"))
                self._send_json({k: _r55.get(k) for k in ("ok", "upload_id", "received", "size", "done", "file", "bytes", "error_ar") if k in _r55},
                                200 if _r55.get("ok") else 400)
                return

            if path in ("/api/screen/frame", "/api/attach/upload"):
                # Record 54: «زميل لايف» phase 2 — consented screen frames
                # and picked attachments from the APK overlay. Loopback
                # only (same-phone APK), strict validation in helpers.
                if str(self.client_address[0] or "") not in ("127.0.0.1", "::1"):
                    self._send_json({"ok": False, "error": "من داخل جهاز ZiMiL فقط."}, 403)
                    return
                from zimil.ops import screen_share as _ss54

                if path == "/api/screen/frame":
                    _r54 = _ss54.save_frame(body.get("image_b64"))
                else:
                    _r54 = _ss54.save_attachment(body.get("name"), body.get("data_b64"))
                self._send_json({"ok": bool(_r54.get("ok")), "file": _r54.get("file", ""),
                                 "error": _r54.get("error_ar", "")},
                                200 if _r54.get("ok") else 400)
                return

            if path == "/api/bubble/action":
                # Record 32f: floating-bubble quick actions from the Android shell.
                # Device-local only: loopback callers (the ZiMiL APK bubble service
                # running on the same phone) — never reachable from the network.
                if str(self.client_address[0] or "") not in ("127.0.0.1", "::1"):
                    self._send_json({"ok": False, "error": "الكرة العائمة من داخل الجهاز فقط."}, 403)
                    return
                _bact = str(body.get("action") or "").strip().lower()
                if _bact == "stop":
                    _stopped = False
                    try:
                        _act = app_state.chats.get_active_chat()
                        _cid2 = str(_act.get("id") or "")
                        _stopped = bool(_cid2 and app_state.request_stop(_cid2))
                    except Exception:
                        _stopped = False
                    self._send_json({"ok": True, "stopped": _stopped})
                    return
                if _bact in ("live", "camera", "screen"):
                    app_state.bubble_pending = _bact
                    self._send_json({"ok": True, "queued": _bact})
                    return
                self._send_json({"ok": False, "error": "إجراء غير معروف."}, 400)
                return

            if path == "/api/telegram/webhook":
                # Public sandboxed Telegram Bot webhook (text + FREE voice note transcription, read-only, zero tools)
                import os as _os
                from zimil.web.telegram_bot import (
                    extract_telegram_input,
                    get_chat_prefs,
                    handle_bot_command,
                    send_telegram_reply,
                    send_telegram_voice_bytes,
                )
                from zimil.providers.provider_health import record_provider_call
                expected_sec = (_os.environ.get("TELEGRAM_WEBHOOK_SECRET") or "").strip()
                got_sec = str(self.headers.get("X-Telegram-Bot-Api-Secret-Token") or "").strip()
                _wg_ok, _wg_err = _telegram_webhook_gate(expected_sec, got_sec, str(self.client_address[0] or ""))
                if not _wg_ok:
                    self._send_json({"ok": False, "error": _wg_err}, 403)
                    return
                msg_obj = body.get("message") or body.get("edited_message") or {}
                tok_tg = (_os.environ.get("TELEGRAM_BOT_TOKEN") or "").strip()
                parsed_tg = extract_telegram_input(msg_obj, tok_tg)
                if not parsed_tg.get("ok"):
                    chat_err = str(parsed_tg.get("chat_id") or "")
                    err_reply = str(parsed_tg.get("error_reply") or "")
                    if tok_tg and chat_err and err_reply:
                        send_telegram_reply(tok_tg, chat_err, err_reply)
                    self._send_json({"ok": True, "ignored": bool(parsed_tg.get("ignored")), "input_type": parsed_tg.get("input_type", "unknown")})
                    return
                txt_tg = str(parsed_tg["text"])
                chat_id_tg = str(parsed_tg["chat_id"])
                # Record 18 (the owner): voice-dictated lent-phone mode — a voice
                # note from ANYWHERE («تلفوني هيكون مع صاحبي، خليه يقدر
                # يستخدم كذا وكذا بس») wakes ZiMiL for THIS intent, but runs
                # ONLY after the speaker is proven the owner by voiceprint
                # (when enrolled); typed text keeps the owner-chat rule. A
                # proven stranger is refused out loud, never executed.
                if parsed_tg.get("input_type") == "voice":
                    from zimil.web.unified_commands import detect_guest_dictation as _detect_gdict
                    from zimil.web.unified_commands import detect_guest_mode_phrase as _detect_gphrase

                    if _detect_gdict(txt_tg) or _detect_gphrase(txt_tg):
                        from zimil.core.privacy_shield import is_owner_telegram as _is_owner_tg_early

                        _v_dec, _v_score = _verify_owner_voice_b64(
                            app_state, self._canonical_owner_id(), str(parsed_tg.get("audio_b64") or "")
                        )
                        _owner_chat_early = _is_owner_tg_early(chat_id_tg)
                        if _v_dec == "not_owner":
                            _refuse = "⛔ الصوت ده مش صوت المالك — ما نفّذتش وضع الضيف. لو أنت المالك: سجّل بصمة صوتك من ZiMiL (بصمة الوجه + الصوت) أو ابعت الأمر كتابةً من شات المالك."
                            send_telegram_reply(tok_tg, chat_id_tg, _refuse)
                            self._send_json({"ok": True, "chat_id": chat_id_tg, "input_type": "voice", "guest_voice": "refused", "reply": _refuse})
                            return
                        if _v_dec == "unavailable" and not _owner_chat_early:
                            _refuse2 = "⛔ ما قدرتش أتأكد إن الصوت صوت المالك (بصمة الصوت لسه مش مفعّلة أو الصوت قصير/مش مفهوم) — فعّل «بصمة الوجه + الصوت» في ZiMiL الأول وبعدين ابعت تاني، أو اكتب الأمر من شات المالك."
                            send_telegram_reply(tok_tg, chat_id_tg, _refuse2)
                            self._send_json({"ok": True, "chat_id": chat_id_tg, "input_type": "voice", "guest_voice": "unverified", "reply": _refuse2})
                            return
                        from zimil.web.unified_commands import handle_unified_command as _huc_guest

                        _gres = _huc_guest(
                            txt_tg,
                            db_path=app_state.memory.db_path,
                            channel="telegram",
                            user_id=chat_id_tg,
                            is_owner=(_v_dec == "owner") or _owner_chat_early,
                            voice_verified=True if _v_dec == "owner" else None,
                        )
                        _greply = str((_gres or {}).get("reply") or "تم.")
                        if _v_dec == "owner":
                            _greply = "🎙️ تم التحقق بالصوت: الصوت صوت المالك ✅\n" + _greply
                        elif _v_dec == "unavailable":
                            _greply = "⚠️ ملحوظة: بصمة الصوت لسه مش مفعّلة على السيرفر — نفّذت بناءً على شات المالك. فعّل بصمة صوتك في ZiMiL لتأكيد إضافي بالصوت قبل أي تنفيذ عن بُعد.\n" + _greply
                        send_telegram_reply(tok_tg, chat_id_tg, _greply)
                        self._send_json({"ok": True, "chat_id": chat_id_tg, "input_type": "voice", "guest_voice": _v_dec, "reply": _greply})
                        return
                cmd_res = handle_bot_command(txt_tg, chat_id_tg, app_state.memory.db_path)
                if cmd_res is not None:
                    send_telegram_reply(tok_tg, chat_id_tg, cmd_res["reply"])
                    self._send_json({
                        "ok": True,
                        "chat_id": chat_id_tg,
                        "input_type": "command",
                        "command": cmd_res["command"],
                        "reply": cmd_res["reply"],
                    })
                    return
                # the owner directive (bridge record 9): wake gating applies to VOICE ONLY —
                # any text is answered freely; a voice note wakes ZiMiL ONLY on the
                # 2 strict phrases («بقولك يا زميل» / «بقول لك يا زميل»), otherwise silent.
                if parsed_tg.get("input_type") == "voice":
                    from zimil.voice.wake_intent import evaluate_wake_intent
                    wv_tg = evaluate_wake_intent(txt_tg)
                    if not wv_tg.get("should_reply"):
                        self._send_json({"ok": True, "ignored": True, "input_type": "voice", "wake": "silenced"})
                        return
                    if wv_tg.get("mode") == "ack":
                        ack_tg = str(wv_tg.get("ack_reply") or "سامعك، أمرك.")
                        send_telegram_reply(tok_tg, chat_id_tg, ack_tg)
                        self._send_json({"ok": True, "chat_id": chat_id_tg, "input_type": "voice", "reply": ack_tg, "wake": "ack"})
                        return
                    txt_tg = str(wv_tg.get("command_tail") or txt_tg)[:600]
                from zimil.core.privacy_shield import enforce_public_privacy, guard_identity_reply, is_owner_telegram
                from zimil.voice.greeting_engine import format_turn_reply
                from zimil.ops.quota_guard import record_and_check_quota
                from zimil.memory.conversation_memory import (
                    consume_pending_confirmation,
                    get_history,
                    maybe_set_pending_action,
                    save_turn,
                )
                tg_is_owner = is_owner_telegram(chat_id_tg)
                # Passive voice learning (the owner record 15): the owner's own voice
                # notes quietly teach the voiceprint degree-by-degree from real
                # conversation — long before the voice lock becomes a primary factor.
                if tg_is_owner and parsed_tg.get("input_type") == "voice" and parsed_tg.get("audio_b64"):
                    try:
                        from zimil.web.telegram_bot import convert_audio_to_wav16
                        from zimil.voice.voice_guard import classify_voice_state

                        _raw = base64.b64decode(str(parsed_tg["audio_b64"]))
                        _wav = convert_audio_to_wav16(_raw, ".ogg")
                        if _wav:
                            _feats = extract_wav_features(_wav)
                            if float(_feats.get("duration_s") or 0.0) >= 1.2:
                                _mood = str((classify_voice_state(_feats) or {}).get("state") or "normal")
                                if _mood not in ("normal", "tired", "happy", "calm", "loud"):
                                    _mood = "normal"
                                app_state.voice.enroll(
                                    _feats, mood=_mood, label="محادثة صوتية",
                                    owner_id=self._canonical_owner_id(),
                                )
                    except Exception:
                        pass
                # Handle yes/start/cancel confirmations against the previous turn (e.g. "افتح كاميرا" -> "ابدا")
                conf_tg = consume_pending_confirmation(app_state.memory.db_path, chat_id_tg, txt_tg)
                if conf_tg is not None:
                    rep_cf = enforce_public_privacy(conf_tg["reply"], is_owner=tg_is_owner)
                    save_turn(app_state.memory.db_path, chat_id_tg, "user", txt_tg)
                    save_turn(app_state.memory.db_path, chat_id_tg, "assistant", rep_cf)
                    send_telegram_reply(tok_tg, chat_id_tg, rep_cf)
                    self._send_json({
                        "ok": True,
                        "chat_id": chat_id_tg,
                        "input_type": parsed_tg.get("input_type", "text"),
                        "reply": rep_cf,
                        "source": "pending-confirm",
                    })
                    return
                guarded_tg = guard_identity_reply(txt_tg, chat_id_tg, app_state.memory.db_path, is_owner=tg_is_owner)
                if guarded_tg is not None:
                    send_telegram_reply(tok_tg, chat_id_tg, guarded_tg)
                    self._send_json({
                        "ok": True,
                        "chat_id": chat_id_tg,
                        "input_type": parsed_tg.get("input_type", "text"),
                        "reply": guarded_tg,
                        "source": "privacy-shield",
                    })
                    return
                now_ts = time.time()
                bkey = f"tg:{chat_id_tg}"
                with _GUEST_RATE_LOCK:
                    bucket = [t for t in _GUEST_RATE_BUCKETS.get(bkey, []) if now_ts - t < 60.0]
                    if len(bucket) >= 12:
                        self._send_json({"ok": True, "rate_limited": True})
                        return
                    bucket.append(now_ts)
                    _GUEST_RATE_BUCKETS[bkey] = bucket
                q_info = record_and_check_quota(app_state.memory.db_path, bkey, "messages")
                turn_idx = max(0, q_info["used"] - 1)
                t0_tg = time.time()
                tg_ctx = ToolContext(
                    source="web" if tg_is_owner else "guest",
                    # Record 48 (owner: «المفروض يقدر يعدل ويحفظ أي تعديل بعد
                    # ما أوافق من أي مكان أدخل منه على زميل»): the owner
                    # channel writes from Telegram exactly like the web —
                    # guests stay read-only.
                    allow_write=bool(tg_is_owner),
                    memory_api=app_state.memory if tg_is_owner else None,
                    chats_api=None,
                    session_repo="",
                    user_id="owner" if tg_is_owner else bkey,
                    user_role="owner" if tg_is_owner else "user",
                    assistant_name=app_state.auth.assistant_name("owner") if tg_is_owner else "",
                )
                tg_msgs = get_history(app_state.memory.db_path, chat_id_tg, limit=8) + [{"role": "user", "content": txt_tg}]
                res_tg = app_state.router.generate(tg_msgs, txt_tg, tg_ctx, allow_cache=True)
                ms_tg = int((time.time() - t0_tg) * 1000)
                src_tg = str(res_tg.get("source") or res_tg.get("model") or "local").split(":")[0]
                record_provider_call(app_state.memory.db_path, src_tg, ok=True, latency_ms=ms_tg)
                # Record 47 (owner: "why no visible thinking/steps like on
                # the server?"): the router already emits step payloads —
                # Telegram now shows them to the owner too.
                _steps_tg = res_tg.get("steps") or []
                _steps_txt = ""
                if tg_is_owner and isinstance(_steps_tg, list) and _steps_tg:
                    _titles: list[str] = []
                    for _st in _steps_tg:
                        if isinstance(_st, dict):
                            _t = str(_st.get("title") or _st.get("detail") or "").strip()
                            if _t and _t not in _titles:
                                _titles.append(_t)
                    if _titles:
                        _steps_txt = "🧠 خطوات تفكيري:\n" + "\n".join(f"• {t}" for t in _titles[:6]) + "\n\n"
                reply_tg = format_turn_reply(txt_tg, str(res_tg.get("reply") or ""), turn_index=turn_idx, seed=bkey)
                if _steps_txt:
                    reply_tg = (_steps_txt + reply_tg)[:3800]
                reply_tg = enforce_public_privacy(reply_tg, is_owner=tg_is_owner)[:3800]
                save_turn(app_state.memory.db_path, chat_id_tg, "user", txt_tg)
                save_turn(app_state.memory.db_path, chat_id_tg, "assistant", reply_tg)
                maybe_set_pending_action(app_state.memory.db_path, chat_id_tg, txt_tg, reply_tg)
                if q_info["warning"]:
                    reply_tg = (reply_tg + "\n\n" + q_info["warning"])[:3800]
                if parsed_tg.get("input_type") == "voice":
                    reply_tg = f"🎙️ سمعتك: «{txt_tg[:140]}»\n\n{reply_tg}"[:3800]
                try:
                    from zimil.memory.offline_vault import record_vault_entry
                    record_vault_entry("telegram_" + parsed_tg.get("input_type", "text"), txt_tg, reply_tg, source=src_tg, vault_path=app_state.memory.db_path.parent / "learning_vault.jsonl")
                except Exception:
                    pass
                prefs_tg = get_chat_prefs(app_state.memory.db_path, chat_id_tg)
                sent_voice_tg = False
                if tg_is_owner and prefs_tg["voice_reply"] and reply_tg and len(reply_tg) <= 600:
                    try:
                        cfg_tts = app_state.runtime_cfg.get()
                        audio_tg, mime_tg, _meta_tg = synthesize_tts_gemini(
                            text=reply_tg,
                            model_id=str(cfg_tts.get("tts_model") or "").strip() or None,
                            voice=str(cfg_tts.get("tts_voice") or "").strip() or None,
                            style_key=str(cfg_tts.get("tts_style") or "zimil_voice").strip(),
                        )
                        if audio_tg:
                            sent_voice_tg = send_telegram_voice_bytes(
                                tok_tg, chat_id_tg, audio_tg,
                                filename="zimil_reply.wav", mime_type=mime_tg,
                            )
                    except Exception:
                        sent_voice_tg = False
                if not sent_voice_tg:
                    send_telegram_reply(tok_tg, chat_id_tg, reply_tg)
                self._send_json({
                    "ok": True,
                    "chat_id": chat_id_tg,
                    "input_type": parsed_tg.get("input_type", "text"),
                    "stt": parsed_tg.get("stt", "none"),
                    "voice_reply_pref": prefs_tg["voice_reply"],
                    "voice_sent": sent_voice_tg,
                    "reply": reply_tg,
                    "source": str(res_tg.get("source") or res_tg.get("model") or "local"),
                })
                return

            if path == "/api/guest/chat":
                # Sandboxed read-only Guest Widget API (for external sites like Dooz Fix Phone on Cloudflare).
                # Publicly callable (no owner cookie needed), ZERO tools, zero file/repo/env access,
                # strict per-IP rate limit (default 12 rpm) & 600-char prompt cap.
                msg = str(body.get("message") or "").strip()
                if not msg:
                    self._send_json({"ok": False, "error": "اكتب سؤالك أولاً."}, 400)
                    return
                if len(msg) > 600:
                    self._send_json({"ok": False, "error": "الرسالة طويلة جداً للضيف (الحد 600 حرف)."}, 400)
                    return
                client_ip = self._trusted_client_ip() or "anon"
                import os as _os
                rpm = max(3, min(60, int(_os.environ.get("DOOZ_GUEST_RPM") or "12")))
                now_ts = time.time()
                with _GUEST_RATE_LOCK:
                    bucket = [t for t in _GUEST_RATE_BUCKETS.get(client_ip, []) if now_ts - t < 60.0]
                    if len(bucket) >= rpm:
                        self._send_json({"ok": False, "error": "تجاوزت الحد المؤقت للزوار — انتظر دقيقة وجرب تاني."}, 429)
                        return
                    bucket.append(now_ts)
                    _GUEST_RATE_BUCKETS[client_ip] = bucket
                from zimil.core.privacy_shield import enforce_public_privacy, guard_identity_reply
                from zimil.voice.greeting_engine import format_turn_reply
                from zimil.ops.quota_guard import record_and_check_quota
                guarded_g = guard_identity_reply(msg, client_ip, app_state.memory.db_path, is_owner=False)
                if guarded_g is not None:
                    self._send_json({"ok": True, "reply": guarded_g, "source": "privacy-shield", "latency_ms": 0})
                    return
                qg = record_and_check_quota(app_state.memory.db_path, f"guest:{client_ip}", "messages")
                guest_ctx = ToolContext(
                    source="guest",
                    allow_write=False,
                    memory_api=None,
                    chats_api=None,
                    session_repo="",
                    user_id="guest-widget",
                    user_role="user",
                )
                res_g = app_state.router.generate([{"role": "user", "content": msg}], msg, guest_ctx, allow_cache=True)
                g_reply = format_turn_reply(msg, str(res_g.get("reply") or ""), turn_index=max(0, qg["used"] - 1), seed=client_ip)
                g_reply = enforce_public_privacy(g_reply, is_owner=False)
                if qg["warning"]:
                    g_reply += "\n\n" + qg["warning"]
                self._send_json({
                    "ok": True,
                    "reply": g_reply,
                    "source": str(res_g.get("source") or res_g.get("model") or "guest"),
                    "latency_ms": int(res_g.get("latency_ms") or 0),
                })
                return

            if path == "/api/auth/register":
                # Record 18 (the owner): the user registers HIMSELF with his own
                # email + password — the owner no longer creates accounts
                # one by one. When SMTP is configured on the server, the
                # inbox must be proven with the emailed code before any
                # session exists (Record 31: also without SMTP — the account
                # stays pending, no session, until SMTP is set + verified).
                if not app_state.auth.has_owner():
                    self._send_json({"ok": False, "error": "لسه مفيش حساب مالك على السيرفر — الإعداد الأول من جهاز السيرفر."}, 409)
                    return
                if body.get("accept_terms") is not True:
                    self._send_json({"ok": False, "error": "لازم توافق على شروط الاستخدام علشان تكمل التسجيل."}, 400)
                    return
                try:
                    _reg_user = app_state.auth.create_self_user(
                        str(body.get("email") or ""), str(body.get("password") or "")
                    )
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                    return
                if _smtp_configured():
                    _mail_sent = False
                    try:
                        _reg_code = app_state.auth.issue_email_code(_reg_user["email"], "register")
                        _mail_sent = _zimil_send_smtp_email(
                            _reg_user["email"],
                            "ZiMiL — كود تأكيد حسابك",
                            f"كود تأكيد حسابك في ZiMiL هو: {_reg_code}\n"
                            "الكود صالح 10 دقائق واستخدام واحد فقط. لو ما طلبتش إنشاء الحساب، تجاهل الرسالة.",
                        )
                    except ValueError:
                        _mail_sent = False
                    if not _mail_sent:
                        # Record 31 (the owner): never silently strand the user at a
                        # code prompt for a code that never arrived. The
                        # account stays pending-unverified; resend works once
                        # SMTP is fixed via `dooz key`.
                        self._send_json({"ok": False, "error": "الحساب اتعمل لكن تعذّر إرسال كود التأكيد إلى إيميلك — تأكد من ضبط SMTP على السيرفر بأمر (dooz key) في Termux ثم اطلب كوداً جديداً من زر «إعادة إرسال الكود». لن يتم أي تسجيل دخول قبل تأكيد الإيميل بالكود.", "mail_sent": False, "email": _reg_user["email"]}, 503)
                        return
                    self._send_json({"ok": True, "needs_verification": True, "email": _reg_user["email"], "mail_sent": _mail_sent, "message": "📧 الحساب اتعمل — اكتب كود التأكيد اللي وصلّك على إيميلك (صالح 10 دقائق)."})
                    return
                # Record 31 (the owner): NO silent unconfirmed accounts. Without
                # SMTP no code can arrive, so the account stays pending and
                # NO session is issued — it activates once SMTP is set via
                # `dooz key` and the emailed code is verified (resend works
                # then). Login is gated for unverified emails in auth.py.
                self._send_json({"ok": False, "error": "الحساب اتعمل لكن سيرفر الإيميل (SMTP) مش مضبوط على السيرفر بعد، فمفيش كود تأكيد هيوصلك دلوقتي. من فضلك كلّم الإدارة تضبط SMTP بأمر (dooz key) في Termux، وبعدين اطلب كود جديد من زر «ابعت تاني» — الحساب هيتفعّل فوراً أول ما تكتب الكود. لن يتم أي تسجيل دخول قبل تأكيد الإيميل.", "mail_sent": False, "email": _reg_user["email"]}, 503)
                return

            if path == "/api/auth/verify-email":
                _ver_email = str(body.get("email") or "")
                if app_state.auth.verify_email_code(_ver_email, str(body.get("code") or ""), "register"):
                    _ver_user = app_state.auth.confirm_user_email(_ver_email)
                    if not _ver_user:
                        self._send_json({"ok": False, "error": "الحساب مش موجود."}, 404)
                        return
                    _ver_token = app_state.auth.create_session_for_user(_ver_user["id"])
                    self._send_json(
                        {"ok": True, "user": {"id": _ver_user["id"], "username": _ver_user["username"], "display_name": _ver_user["display_name"], "role": _ver_user["role"], "email": _ver_user["email"], "email_verified": True}, "message": "✅ إيميلك اتأكد — أهلاً بيك في ZiMiL."},
                        extra_cookies=[self._session_cookie_header(_ver_token)],
                    )
                    return
                self._send_json({"ok": False, "error": "الكود غلط أو انتهى (10 دقائق/3 محاولات) — اطلب كود جديد."}, 400)
                return

            if path in ("/api/auth/resend-code", "/api/auth/password-reset"):
                # Record 18: code delivery for register/reset — always a
                # generic {"ok": true} so nobody can probe which emails exist.
                _rc_purpose = "reset" if path == "/api/auth/password-reset" else "register"
                _rc_email = str(body.get("email") or "")
                if _rc_purpose == "reset":
                    _rc_user = app_state.auth.user_by_email(_rc_email)
                    _rc_role = ""
                    if _rc_user:
                        try:
                            _rc_role = str(_rc_user.get("role") or "")  # type: ignore[attr-defined]
                        except Exception:
                            try:
                                _rc_role = str(_rc_user["role"] or "")  # type: ignore[index]
                            except Exception:
                                _rc_role = ""
                    if _rc_role == "owner" and _rc_email.strip().lower() != _owner_reset_email():
                        self._send_json({"ok": False, "error": "استرداد كلمة مرور حساب المالك يتم فقط عبر إيميل المالك المعتمد المعرّف على السيرفر."}, 403)
                        return
                if not _smtp_configured():
                    self._send_json({"ok": False, "error": "سيرفر الإيميل (SMTP) مش مهيأ على السيرفر — ضيف DOOZ_SMTP_USER وDOOZ_SMTP_PASS بـ dooz key (للجيميل: App Password)."}, 503)
                    return
                if app_state.auth.user_by_email(_rc_email):
                    try:
                        _rc_code = app_state.auth.issue_email_code(_rc_email, _rc_purpose)
                        if _rc_purpose == "reset":
                            _zimil_send_smtp_email(
                                _rc_email.strip().lower(),
                                "ZiMiL — كود استرداد كلمة المرور",
                                f"كود استرداد كلمة مرور حسابك في ZiMiL هو: {_rc_code}\n"
                                "الكود صالح 10 دقائق واستخدام واحد فقط. لو ما طلبتش الاسترداد، تجاهل الرسالة وغيّر كلمة مرور بريدك لو حد غيرك طلبه.",
                            )
                        else:
                            _zimil_send_smtp_email(
                                _rc_email.strip().lower(),
                                "ZiMiL — كود تأكيد حسابك",
                                f"كود تأكيد حسابك في ZiMiL هو: {_rc_code}\n"
                                "الكود صالح 10 دقائق واستخدام واحد فقط. لو ما طلبتش إنشاء الحساب، تجاهل الرسالة.",
                            )
                    except ValueError:
                        pass  # resend cooldown — stay generic
                    except Exception:
                        pass
                self._send_json({"ok": True})
                return

            if path == "/api/auth/password-reset/confirm":
                _rp_email = str(body.get("email") or "")
                try:
                    _rp_ok = app_state.auth.reset_user_password_by_code(
                        _rp_email, str(body.get("code") or ""), str(body.get("password") or "")
                    )
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                    return
                if not _rp_ok:
                    self._send_json({"ok": False, "error": "الكود غلط أو انتهى — اطلب كود استرداد جديد."}, 400)
                    return
                _rp_user = app_state.auth.user_by_email(_rp_email)
                _rp_payload = {"ok": True, "message": "✅ كلمة المرور اتغيّرت — أهلاً بيك من جديد."}
                if _rp_user:
                    if _rp_user.get("role") == "owner":
                        # Keep recovery-issued owner sessions on the same short
                        # lifetime as setup/login owner sessions.
                        _rp_token = app_state.auth.create_session_for_user(
                            _rp_user["id"], ttl_seconds=OWNER_SESSION_TTL_SECONDS
                        )
                        _rp_cookie = self._session_cookie_header(
                            _rp_token, max_age=OWNER_SESSION_TTL_SECONDS
                        )
                    else:
                        _rp_token = app_state.auth.create_session_for_user(_rp_user["id"])
                        _rp_cookie = self._session_cookie_header(_rp_token)
                    self._send_json(_rp_payload, extra_cookies=[_rp_cookie])
                    return
                self._send_json(_rp_payload)
                return

            if path == "/api/auth/setup":
                if app_state.auth.has_owner():
                    self._send_json({"ok": False, "error": "تم إعداد حساب المالك بالفعل."}, 409)
                    return
                if not self._is_local_or_authed():
                    self._send_json({"ok": False, "error": "إعداد حساب المالك لأول مرة مسموح من الجهاز المحلي فقط."}, 403)
                    return
                try:
                    owner = app_state.auth.setup_owner(
                        str(body.get("username") or ""),
                        str(body.get("password") or ""),
                        str(body.get("display_name") or ""),
                    )
                    token = app_state.auth.create_session_for_user(owner["id"], ttl_seconds=OWNER_SESSION_TTL_SECONDS)
                    app_state.auth.bind_owner_device(self._owner_device_fp())
                    self._send_json(
                        {"ok": True, "user": owner, "is_owner": True},
                        extra_cookies=[self._session_cookie_header(token, max_age=OWNER_SESSION_TTL_SECONDS)],
                    )
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                except PermissionError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 409)
                return

            if path == "/api/auth/login":
                # Support username/password accounts AND legacy DOOZ_ACCESS_TOKEN login.
                _client_ip = self._trusted_client_ip() or "unknown"
                if body.get("username") or body.get("password"):
                    _uname_key = "user:" + str(body.get("username") or "").strip().lower()
                    _ip_key = "ipuser:" + _client_ip
                    if app_state.auth.login_locked(_uname_key) or app_state.auth.login_locked(_ip_key, max_failures=15):
                        self._send_json(
                            {"ok": False, "error": "تم إيقاف تسجيل الدخول مؤقتاً بعد محاولات فاشلة متتالية — حاول بعد دقائق قليلة."},
                            429,
                        )
                        return
                    try:
                        res = app_state.auth.authenticate(
                            str(body.get("username") or ""),
                            str(body.get("password") or ""),
                        )
                    except ValueError:
                        # Record 31: correct password but the inbox was never
                        # verified — guide to code confirmation, no lockout hit.
                        self._send_json({"ok": False, "needs_verification": True, "email": str(body.get("username") or "").strip().lower(), "error": "الحساب لسه مش متفعل — أكّد إيميلك بكود التأكيد الأول (خانة «إنشاء حساب جديد» ← اكتب الكود)، أو اطلب كود جديد من «ابعت تاني» بعد ضبط SMTP."})
                        return
                    if not res:
                        app_state.auth.record_login_failure(_uname_key)
                        app_state.auth.record_login_failure(_ip_key)
                        self._send_json({"ok": False, "error": "بيانات الدخول غير صحيحة."}, 401)
                        return
                    app_state.auth.record_login_success(_uname_key)
                    app_state.auth.record_login_success(_ip_key)
                    token, user = res
                    if user.get("role") == "user" and not user.get("email_verified") and _smtp_configured():
                        # Record 18: account created by email but not yet proven
                        # — no session until the emailed code is confirmed.
                        self._send_json({"ok": False, "needs_verification": True, "email": user.get("email") or "", "error": "أكّد إيميلك بالكود اللي وصلّك على بريدك الأول (خانة «حساب جديد بالإيميل» ← تأكيد الكود)، أو اطلب كود جديد."})
                        return
                    if user.get("role") == "owner":
                        app_state.auth.bind_owner_device(self._owner_device_fp())
                    self._send_json(
                        {"ok": True, "user": user, "is_owner": user["role"] == "owner"},
                        extra_cookies=[self._session_cookie_header(token, max_age=OWNER_SESSION_TTL_SECONDS if user.get("role") == "owner" else 30 * 86400)],
                    )
                    return

                required = config.get_access_token()
                if not required:
                    if app_state.auth.has_owner():
                        self._send_json({"ok": False, "error": "أدخل اسم المستخدم وكلمة المرور."}, 400)
                        return
                    self._send_json({"ok": True, "auth_enabled": False})
                    return
                _token_key = "ip:" + _client_ip
                if app_state.auth.login_locked(_token_key):
                    self._send_json(
                        {"ok": False, "error": "تم إيقاف تسجيل الدخول مؤقتاً بعد محاولات فاشلة متتالية — حاول بعد دقائق قليلة."},
                        429,
                    )
                    return
                provided = str(body.get("token") or "").strip()
                if not provided or not hmac.compare_digest(provided, required):
                    app_state.auth.record_login_failure(_token_key)
                    self._send_json({"ok": False, "error": "رمز الدخول غير صحيح."}, 401)
                    return
                app_state.auth.record_login_success(_token_key)
                proto = (self.headers.get("X-Forwarded-Proto") or "").lower()
                secure_flag = "; Secure" if proto == "https" else ""
                self._send_json(
                    {"ok": True, "auth_enabled": True, "is_owner": True},
                    extra_cookies=[f"dooz_token={provided}; HttpOnly; SameSite=Lax; Path=/{secure_flag}"],
                )
                return

            if path == "/api/auth/logout":
                tok = (self.headers.get("X-Dooz-Session") or "").strip() or self._cookie_value(SESSION_COOKIE_NAME)
                if tok:
                    app_state.auth.revoke_session(tok)
                self._send_json(
                    {"ok": True},
                    extra_cookies=[
                        self._session_cookie_header("", clear=True),
                        "dooz_token=; HttpOnly; SameSite=Lax; Path=/; Max-Age=0"
                        + ("; Secure" if (self.headers.get("X-Forwarded-Proto") or "").lower() == "https" else ""),
                    ],
                )
                return

            if path == "/api/auth/owner/phrase":
                # Owner recognition from a NEW device via the small secret phrase (the owner directive).
                if not app_state.auth.has_owner():
                    self._send_json({"ok": False, "error": "لا يوجد حساب مالك بعد."}, 409)
                    return
                if not app_state.auth.has_owner_passphrase():
                    self._send_json(
                        {"ok": False, "error": "لم يتم تعيين كلمة التعرف بعد — سجّل دخولك الأول من جهازك ثم اعمل «تعيين كلمة التعرف»."},
                        409,
                    )
                    return
                _pk = "phrase:owner"
                if app_state.auth.login_locked(_pk):
                    self._send_json({"ok": False, "error": "تم إيقاف التعرف مؤقتاً بعد محاولات فاشلة — حاول بعد دقائق قليلة."}, 429)
                    return
                if not app_state.auth.verify_owner_passphrase(str(body.get("phrase") or "")):
                    app_state.auth.record_login_failure(_pk)
                    self._send_json({"ok": False, "error": "كلمة التعرف غير صحيحة."}, 401)
                    return
                app_state.auth.record_login_success(_pk)
                owner_row = app_state.auth.get_owner()
                if not owner_row:
                    self._send_json({"ok": False, "error": "حساب المالك غير موجود."}, 409)
                    return
                # Camera-first (the owner): once the owner's face is enrolled, the phrase
                # alone no longer opens owner mode — a live camera-marked challenge is required.
                _bio_tok = str(body.get("biometric_token") or "")
                _bio_ok, _bio_err = self._check_biometric_token(str(owner_row["id"]), _bio_tok, "owner_on")
                if not _bio_ok:
                    self._send_json({"ok": False, "error": _bio_err, "camera_required": True}, 403)
                    return
                self._consume_biometric(_bio_tok)
                token = app_state.auth.create_session_for_user(owner_row["id"], ttl_seconds=OWNER_SESSION_TTL_SECONDS)
                app_state.auth.bind_owner_device(self._owner_device_fp())
                self._send_json(
                    {"ok": True, "is_owner": True, "user": owner_row},
                    extra_cookies=[self._session_cookie_header(token, max_age=OWNER_SESSION_TTL_SECONDS)],
                )
                return

            # ---- Owner biometrics: camera-first challenges + voice training (server-only data) ----
            if path == "/api/auth/biometric/challenge":
                _action = str(body.get("action") or "owner_on")
                if _action not in _BIO_VALID_ACTIONS:
                    self._send_json({"ok": False, "error": "إجراء غير معروف للتأكيد البيومتري."}, 400)
                    return
                if app_state.auth.has_owner():
                    _oid = self._canonical_owner_id()
                else:
                    _a0 = self._resolve_actor()
                    if not (_a0.get("is_owner") and _a0.get("auth_mode") == "local_open"):
                        self._send_json({"ok": False, "error": "لا يوجد حساب مالك بعد — فعّل حساب المالك أولاً من الجهاز المحلي."}, 409)
                        return
                    _oid = "owner"
                _wait = app_state.auth.bio_cooldown_until(self._bio_cooldown_key()) - time.time()
                if _wait > 0:
                    self._send_json({"ok": False, "error": f"⛔ استنى {int(_wait) + 1} ثانية وبعدين جرّب تاني.", "locked": True}, 429)
                    return
                _chal = app_state.face.create_challenge(_oid, _action, channel="web")
                _face_needed, _voice_needed, _vstatus = self._biometric_requirements(_oid)
                self._send_json({
                    "ok": True,
                    "token": _chal["token"],
                    "action": _action,
                    "expires_in": _chal["expires_in"],
                    "face_enrolled": _face_needed,
                    "voice_needed": _voice_needed,
                    "voice_training": _vstatus,
                })
                return

            if path == "/api/auth/biometric/face/enroll":
                _a0 = self._resolve_actor()
                if not _a0.get("authenticated") or not _a0.get("is_owner"):
                    self._send_json({"ok": False, "error": "تسجيل بصمة الوجه متاح للمالك بعد تسجيل الدخول فقط."}, 403)
                    return
                _oid = self._canonical_owner_id(_a0.get("user_id") or "")
                try:
                    _rec = app_state.face.enroll_face(_oid, body.get("frames") or [], str(body.get("label") or ""), embedding=body.get("embedding"))
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                    return
                self._send_json({"ok": True, **_rec, "face_enrolled": True})
                return

            if path == "/api/auth/biometric/face/verify":
                _tok = str(body.get("token") or "")
                _chal = app_state.face.get_challenge(_tok)
                if not _chal or _chal.get("expired") or _chal.get("consumed"):
                    self._send_json({"ok": False, "error": "تحدي التأكيد خلص أو غلط — ابدأ التأكيد من جديد (3 دقائق).", "camera_required": True}, 403)
                    return
                _oid = str(_chal.get("owner_id") or "owner")
                try:
                    _vres = app_state.face.verify_face(_oid, body.get("frames") or [], embedding=body.get("embedding"))
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                    return
                _attempts_left = _BIO_MAX_FAILURES
                _locked = False
                if _vres.get("matched"):
                    app_state.face.mark_face(_tok, float(_vres.get("score") or 0.0))
                elif _vres.get("enrolled"):
                    _fails = app_state.face.bump_failure(_tok, "face")
                    _attempts_left = max(0, _BIO_MAX_FAILURES - _fails)
                    _locked = _fails >= _BIO_MAX_FAILURES
                    if _locked:
                        app_state.face.consume(_tok)
                        app_state.auth.set_bio_cooldown(self._bio_cooldown_key(), 60)
                _face_needed, _voice_needed, _vstatus = self._biometric_requirements(_oid)
                self._send_json({
                    **_vres,
                    "face_ok": bool(_vres.get("matched")),
                    "attempts_left": _attempts_left,
                    "locked": _locked,
                    "lock_message": "⛔ محاولات غلط كتير — اتقفل التحدي ده، ابدأ من جديد." if _locked else None,
                    "action": _chal.get("action"),
                    "voice_needed": _voice_needed,
                    "voice_ready": bool(_vstatus.get("ready")),
                    "voice_training": _vstatus,
                })
                return

            if path == "/api/auth/biometric/voice/verify":
                _tok = str(body.get("token") or "")
                _chal = app_state.face.get_challenge(_tok)
                if not _chal or _chal.get("expired") or _chal.get("consumed"):
                    self._send_json({"ok": False, "error": "تحدي التأكيد خلص أو غلط — ابدأ التأكيد من جديد (3 دقائق).", "camera_required": True}, 403)
                    return
                _oid = str(_chal.get("owner_id") or "owner")
                if app_state.face.has_face(_oid) and not _chal.get("face_ok"):
                    self._send_json({"ok": False, "error": "📷 أكّد بالكاميرا أولاً — وبعدها نحفظ صوتك.", "camera_required": True}, 403)
                    return
                try:
                    _feats = body.get("features")
                    if not _feats and body.get("wav_b64"):
                        _feats = extract_wav_features(base64.b64decode(str(body["wav_b64"]), validate=True))
                    if not isinstance(_feats, dict):
                        self._send_json({"ok": False, "error": "أرسل wav_b64 (مقطع صوتي قصير)."}, 400)
                        return
                    _vset = app_state.voice.get_settings(_oid)
                    _vbefore = app_state.voice.training_status(_oid)
                    if _vbefore.get("ready") and _vset.get("lock_enabled"):
                        _vr = app_state.voice.verify(_feats, owner_id=_oid)
                        # the owner record 16: once the FACE has passed live, the gate
                        # stays with him on voice (noise/other voices around him):
                        # he gets more voice retries to bring the mic closer and
                        # re-speak — the challenge TTL still bounds brute force.
                        _voice_cap = 6 if _chal.get("face_ok") else _BIO_MAX_FAILURES
                        _attempts_left = _voice_cap
                        _locked = False
                        if _vr.get("speaker_is_owner"):
                            app_state.face.mark_voice(_tok, float(_vr.get("score") or 0.0))
                        else:
                            _fails = app_state.face.bump_failure(_tok, "voice")
                            _attempts_left = max(0, _voice_cap - _fails)
                            _locked = _fails >= _voice_cap
                            if _locked:
                                app_state.face.consume(_tok)
                                app_state.auth.set_bio_cooldown(self._bio_cooldown_key(), 60)
                        self._send_json({
                            "ok": True, "mode": "verify", **_vr,
                            "face_ok": bool(_chal.get("face_ok")),
                            "voice_ok": bool(_vr.get("speaker_is_owner")),
                            "attempts_left": _attempts_left,
                            "locked": _locked,
                            "lock_message": "⛔ جرّبت كتير والصوت لسه مش متأكد — اتقفل التحدي ده، ابدأ من جديد (في مكان أهدى أو المايك أقرب)." if _locked else None,
                            "voice_training": _vbefore,
                        })
                        return
                    if float(_feats.get("duration_s") or 0.0) < 1.2:
                        self._send_json({"ok": False, "error": "المقطع قصير زيادة — اتكلم ثانيتين على الأقل عشان بصمة صوتك تتقاس صح."}, 400)
                        return
                    _mood = str(body.get("mood") or "")
                    if _mood not in ("normal", "tired", "happy", "calm", "loud"):
                        _mood = (_vbefore.get("missing_moods") or ["normal"])[0]
                    _rec = app_state.voice.enroll(_feats, mood=_mood, owner_id=_oid)
                    _vafter = app_state.voice.training_status(_oid)
                    self._send_json({
                        "ok": True, "mode": "enroll", "item": _rec,
                        "face_ok": bool(_chal.get("face_ok")),
                        "voice_ok": bool(_chal.get("voice_ok")),
                        "voice_training": _vafter,
                        "message": _vafter.get("message"),
                    })
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/api/auth/biometric/email/start":
                _tok = str(body.get("token") or "")
                _chal = app_state.face.get_challenge(_tok)
                if not _chal or _chal.get("expired") or _chal.get("consumed") or str(_chal.get("action")) != "owner_reset":
                    self._send_json({"ok": False, "error": "ابدأ إعادة التعيين الأول (وضع المالك ← نسيت كل حاجة) وبعدين اطلب كود الإيميل."}, 403)
                    return
                _oid = str(_chal.get("owner_id") or "owner")
                _stored_email = app_state.auth.recovery_email()
                if not _stored_email:
                    self._send_json({"ok": False, "error": "لسه مفيش إيميل استرداد محفوظ — احفظه من الإعدادات: «بصمة الوجه + الصوت» وبكلمة مرورك.", "camera_required": True}, 409)
                    return
                import os as _os

                _smtp_user = (_os.environ.get("DOOZ_SMTP_USER") or "").strip()
                _smtp_pass = (_os.environ.get("DOOZ_SMTP_PASS") or "").strip()
                if not _smtp_user or not _smtp_pass:
                    self._send_json({"ok": False, "error": "سيرفر الإيميل (SMTP) مش مهيأ على السيرفر — ضيف DOOZ_SMTP_USER وDOOZ_SMTP_PASS بـ dooz key (للجيميل: App Password).", "camera_required": True}, 503)
                    return
                if time.time() - app_state.face.last_email_code_at(_oid) < 60:
                    self._send_json({"ok": False, "error": "استنى دقيقة قبل طلب كود جديد."}, 429)
                    return
                _code = app_state.face.create_email_code(_oid, _stored_email)
                def _deliver_recovery() -> None:
                    _zimil_send_smtp_email(
                        _stored_email,
                        "ZiMiL — كود إعادة تعيين حساب المالك",
                        f"كود إعادة تعيين حساب المالك في ZiMiL هو: {_code}\n"
                        "الكود صالح 10 دقائق واستخدام واحد فقط. لو ما طلبتوش، تجاهل الرسالة (وغيّر كلمة مرور جيميلك لو حد غيرك طلبه).",
                    )

                threading.Thread(target=_deliver_recovery, daemon=True).start()
                _mail_masked = (_stored_email[0] + "***@" + _stored_email.split("@", 1)[-1]) if "@" in _stored_email else "إيميلك"
                self._send_json({"ok": True, "message": f"📧 الكود اتبعت على {_mail_masked} — صالح 10 دقائق."})
                return

            if path == "/api/auth/biometric/email/verify":
                _tok = str(body.get("token") or "")
                _chal = app_state.face.get_challenge(_tok)
                if not _chal or _chal.get("expired") or _chal.get("consumed") or str(_chal.get("action")) != "owner_reset":
                    self._send_json({"ok": False, "error": "ابدأ إعادة التعيين الأول وبعدين أكّد كود الإيميل."}, 403)
                    return
                _oid = str(_chal.get("owner_id") or "owner")
                if app_state.face.verify_email_code(_oid, str(body.get("code") or "")):
                    app_state.face.mark_email(_tok)
                    self._send_json({"ok": True, "email_ok": True, "message": "✅ الإيميل اتأكد — دوس «إعادة تعيين» وهيتنفّذ."})
                    return
                self._send_json({"ok": False, "error": "الكود غلط أو خلص — اكتب أحدث كود من إيميلك (3 محاولات كحد أقصى وبعدها الكود بيتلغي)."})
                return

            if path == "/api/auth/owner/reset":
                _tok = str(body.get("token") or body.get("code") or "")
                _chal = app_state.face.get_challenge(_tok)
                if not _chal or _chal.get("expired") or _chal.get("consumed"):
                    self._send_json({"ok": False, "error": "التحدي خلص أو غلط — ابدأ من تيليجرام بـ /ownerreset تاني.", "camera_required": True}, 403)
                    return
                _oid = str(_chal.get("owner_id") or "owner")
                _face_needed, _voice_needed, _vst = self._biometric_requirements(_oid)
                _ok_bio, _err_bio = self._check_biometric_token(_oid, _tok, "owner_reset")
                _telegram_bootstrap = (not _face_needed) and str(_chal.get("channel")) == "telegram"
                if not _ok_bio or (not _face_needed and not _chal.get("email_ok") and not _telegram_bootstrap):
                    # Channels that may wipe the account: face+voice challenge,
                    # a verified recovery-email code, or (pre-enrollment only) a
                    # code issued inside the OWNER's Telegram chat. Never an
                    # anonymous web hit.
                    self._send_json({
                        "ok": False,
                        "error": _err_bio or "لإعادة التعيين: أكّد بالكاميرا (+الصوت) أو بكود إيميل الاسترداد — أو ابدأ من تيليجرام بـ /ownerreset confirm.",
                        "camera_required": True,
                    }, 403)
                    return
                _res = app_state.auth.reset_owner_account()
                if not _res.get("ok"):
                    self._send_json({"ok": False, "error": str(_res.get("error") or "تعذر المسح.")}, 409)
                    return
                self._send_json({"ok": True, "message": "✅ تم مسح حساب المالك وكل بصماته من السيرفر. أنشئ حساباً جديداً من تيليجرام بـ /ownercreate أو من الجهاز المحلي."})
                return

            # Native Android live overlay posts voice commands over loopback
            # without a browser cookie. Keep this narrow: only local peers,
            # only channel=live + voice_command=true, and never owner privilege.
            if (
                path == "/api/command"
                and str(body.get("channel") or "").strip().lower() == "live"
                and body.get("voice_command") is True
            ):
                try:
                    _native_peer = ipaddress.ip_address(str(self.client_address[0]))
                except (ValueError, TypeError, IndexError):
                    _native_peer = None
                if _native_peer is not None and _native_peer.is_loopback:
                    if self._guest_blocked(path, "POST"):
                        self._send_json({"ok": False, "error": "🔒 وضع الضيف يمنع الأمر الصوتي ده.", "guest_mode": True}, 403)
                        return
                    if handle_hub_post(self, app_state, path, body, "android-live", False, ""):
                        return
                    self._send_json({"ok": False, "error": "تعذر معالجة الأمر الصوتي المحلي."}, 404)
                    return

            actor = self._resolve_actor()
            if not actor["authenticated"]:
                self._send_json({"error": "مطلوب تسجيل الدخول أولاً.", "auth_mode": actor["auth_mode"], "device_challenge": bool(actor.get("device_challenge"))}, 401)
                return

            uid, urole, is_owner = actor["user_id"], actor["role"], bool(actor["is_owner"])

            if self._guest_blocked(path, "POST"):
                self._send_json({"ok": False, "error": "🔒 وضع الضيف مفعّل على الجهاز ده من المالك — الوصول متحدد لأماكن معينة بس دلوقتي.", "guest_mode": True}, 403)
                return

            # Record 48 (owner): weekly zero-error review of everything
            # pending — full Arabic report (reviewed/saved/problems/sources).
            if path == "/api/training/weekly-review":
                if not is_owner:
                    self._send_json({"ok": False, "error": "المراجعة الأسبوعية للمالك فقط."}, 403)
                    return
                from zimil.ops.weekly_review import run_weekly_review as _weekly

                _res = _weekly(app_state.memory.db_path, mem=app_state.memory, persist=True)
                self._send_json({"ok": True, "weekly_review": _res})
                return

            if path == "/api/training/memory-review":
                # Record 49: Inspector Krombo's 20-day full memory/data review.
                if not is_owner:
                    self._send_json({"ok": False, "error": "مراجعة الذاكرة للمفتّش والمالك فقط."}, 403)
                    return
                from zimil.ops.weekly_review import run_memory_review as _memrev

                _resm = _memrev(app_state.memory.db_path, mem=app_state.memory,
                                force=bool(body.get("force")))
                self._send_json({"ok": True, "memory_review": _resm})
                return

            if path == "/api/training/weekly-reports/seen":
                # Record 49: owner marks a Krombo report as read.
                if not is_owner:
                    self._send_json({"ok": False, "error": "تقارير المفتّش للمالك فقط."}, 403)
                    return
                from zimil.ops.weekly_review import mark_report_seen as _seen

                _okseen = _seen(str(body.get("id") or ""))
                self._send_json({"ok": True, "marked_seen": _okseen})
                return

            if path == "/api/company/design-audit":
                # Record 49: the design reviewer's five-round audit report.
                if not is_owner:
                    self._send_json({"ok": False, "error": "مراجعة التصميم للمالك فقط."}, 403)
                    return
                from zimil.ops.design_audit import audit_design as _daudit

                _shots_dir = None
                if body.get("capture"):
                    # Record 50: photograph the running UI first (needs
                    # Chromium on the device; honest skip otherwise).
                    from zimil.core.config import DATA_DIR as _DD
                    from zimil.ops.design_shots import capture_screenshots as _capshots

                    _shots_dir = _DD / "design_shots"
                    _port = 0
                    try:
                        _port = int(self.server.server_address[1])
                    except Exception:
                        _port = 0
                    _base = str(body.get("base_url") or
                                (f"http://127.0.0.1:{_port}/" if _port else "http://127.0.0.1:8765/"))
                    _capshots(_base, _shots_dir)
                else:
                    from zimil.core.config import DATA_DIR as _DD2

                    _existing = _DD2 / "design_shots"
                    _shots_dir = _existing if _existing.exists() else None
                self._send_json({"ok": True, "design_audit": _daudit(shots_dir=_shots_dir)})
                return

            if path == "/api/brain/daily":
                # Record 51: daily self-exam — start it, or answer & score it.
                from zimil.brain import daily_learning as _dl51b
                from zimil.memory.router_memory import MemoryStore as _MS51b

                _act51 = str(body.get("action") or "today")
                if _act51 == "start":
                    _r51 = _dl51b.start_test(_MS51b())
                elif _act51 == "answer":
                    _ans51 = body.get("answers") if isinstance(body.get("answers"), list) else []
                    _r51 = _dl51b.answer_test([str(a) for a in _ans51])
                else:
                    _r51 = _dl51b.today_report(_MS51b())
                self._send_json({"ok": bool(_r51.get("ok", True)), **_r51})
                return

            if path in ("/api/research/finding", "/api/research/auto", "/api/github/watch",
                        "/api/reserves/review", "/api/adblock", "/api/corrections"):
                # Record 52: brain-growth writes are owner-only.
                if not is_owner:
                    self._send_json({"ok": False, "error": "العمليات دي للمالك فقط."}, 403)
                    return
                from zimil.brain import research_watch as _rw52p
                from zimil.memory.router_memory import MemoryStore as _MS52p

                if path == "/api/research/finding":
                    _rr52 = _rw52p.record_finding(
                        str(body.get("topic_ar") or ""), str(body.get("summary_ar") or ""),
                        list(body.get("sources") or []), mem=_MS52p(),
                        area_ar=str(body.get("area_ar") or "عام"),
                        general=bool(body.get("general", True)))
                    self._send_json({"ok": bool(_rr52.get("ok")), **_rr52})
                    return
                if path == "/api/research/auto":
                    _ra52 = _rw52p.auto_research_today(_MS52p())
                    self._send_json({"ok": True, **_ra52})
                    return
                if path == "/api/github/watch":
                    _gw52 = _rw52p.github_watch()
                    self._send_json({"ok": True, **_gw52})
                    return
                if path == "/api/reserves/review":
                    _rv52 = _rw52p.review_recommendation(
                        str(body.get("name") or ""), bool(body.get("approve")))
                    self._send_json({"ok": bool(_rv52.get("ok")), **_rv52})
                    return
                if path == "/api/adblock":
                    from zimil.ops import adblock as _ad52p

                    _st52p = _ad52p.set_enabled(bool(body.get("enabled")))
                    self._send_json({"ok": True, "adblock": _st52p})
                    return
                if path == "/api/corrections":
                    from zimil.voice.corrections import learn_correction as _lc52

                    _lc52r = _lc52(str(body.get("wrong") or ""), str(body.get("correct") or ""),
                                   kind_ar=str(body.get("kind_ar") or "نطق"), mem=_MS52p())
                    self._send_json({"ok": bool(_lc52r.get("ok")), **_lc52r})
                    return

            if path == "/api/pipeline/run":
                # Record 52: sandbox-first pipeline for any signed-in requester.
                if not uid or uid in ("guest", "guest-widget"):
                    self._send_json({"ok": False, "error": "سجّل دخولك الأول عشان تشغّل مهمة في الساند بوكس."}, 401)
                    return
                from zimil.ops.task_pipeline import run_pipeline as _pipe52

                _pr52 = _pipe52(str(body.get("task_ar") or ""),
                                requester_ar="المالك" if is_owner else "مستخدم",
                                verify_cmd=body.get("verify_cmd"),
                                output_text=str(body.get("output_text") or ""))
                self._send_json({"ok": True, "pipeline": _pr52})
                return

            if path in ("/api/projects/preview", "/api/projects/approve", "/api/projects/revise"):
                # Record 50: project previews — interact before final approval.
                if not uid or uid in ("guest", "guest-widget"):
                    self._send_json({"ok": False, "error": "سجّل دخولك الأول عشان تعمل أو تشوف معاينة."}, 401)
                    return
                from zimil.ops import projects as _projects

                if path == "/api/projects/preview":
                    _created = _projects.create_preview(
                        str(body.get("title_ar") or "مشروع بدون اسم"),
                        str(body.get("kind") or "site"),
                        str(body.get("html") or ""), uid)
                    self._send_json({"ok": bool(_created.get("ok")), **_created},
                                    200 if _created.get("ok") else 400)
                    return
                _pid = str(body.get("id") or "")
                _got = _projects.get_project(_pid)
                if not _got.get("ok"):
                    self._send_json({"ok": False, "error_ar": "المعاينة دي مش موجودة."}, 404)
                    return
                if not _projects.can_access(_got["project"], uid, is_owner):
                    self._send_json({"ok": False, "error_ar": "المعاينة دي مش بتاعتك."}, 403)
                    return
                if path == "/api/projects/approve":
                    _done = _projects.approve_project(_pid)
                else:
                    _done = _projects.revise_project(_pid, str(body.get("html") or ""))
                self._send_json({"ok": bool(_done.get("ok")), **_done},
                                200 if _done.get("ok") else 400)
                return

            if path == "/api/training/run":
                # Record 41: autonomous training/exams — ZiMiL trains himself
                # on trusted practice platforms (or an owner-given page) and
                # reports back with score, level, and the five-round audit.
                if not is_owner:
                    self._send_json({"ok": False, "error": "التدريب الذاتي للمالك فقط."}, 403)
                    return
                from zimil.ops.training_lab import run_training as _run_training

                _trep = _run_training(
                    skill=str(body.get("skill") or "programming"),
                    url=(str(body.get("url") or "").strip() or None),
                    auto_search=bool(body.get("auto_search", True)),
                    target=float(body.get("target") or 100),
                    max_rounds=int(body.get("max_rounds") or 3),
                    limit=int(body.get("limit") or 10),
                )
                try:
                    app_state.notify.create(
                        title=f"🥋 تقرير تدريب ذاتي — {_trep.get('skill')}: {_trep.get('final_score') if _trep.get('final_score') is not None else '—'}%",
                        body=str(_trep.get("report_ar") or "")[:1500],
                        kind="training",
                        chat_id="owner-training",
                    )
                except Exception:
                    pass
                self._send_json({"ok": bool(_trep.get("ok")), "report": _trep})
                return

            if path == "/api/platform-keys":
                # Record 42: named ZiMiL platform keys — owner creates a fresh
                # random key with a chosen name (shown once), lists masked
                # keys, revokes any key. Keys only ever unlock /v1 as a
                # normal/public user; owner powers stay owner-only.
                if not is_owner:
                    self._send_json({"ok": False, "error": "مفاتيح المنصات للمالك فقط."}, 403)
                    return
                from zimil.ops import platform_keys as _pkeys

                _act = str(body.get("action") or "list")
                if _act == "generate":
                    _rec, _plain = _pkeys.generate_key(str(body.get("name") or ""))
                    self._send_json({"ok": True, "key": _plain, "record": _rec})
                elif _act == "revoke":
                    _revoked = _pkeys.revoke_key(str(body.get("id") or ""))
                    self._send_json({"ok": bool(_revoked), "keys": _pkeys.list_keys()})
                else:
                    self._send_json({"ok": True, "keys": _pkeys.list_keys(),
                                     "env_key_configured": bool((os.environ.get("ZIMIL_API_KEY") or "").strip())})
                return

            if path == "/api/backup/verify":
                # Record 43: owner runs the backup verification now — diagnose
                # the real reason if the project backup is missing/stale,
                # auto-fix (local + Drive), and report reason + fix +
                # prevention (notification + agreed voice note on problems).
                if not is_owner:
                    self._send_json({"ok": False, "error": "التحقق من النسخ الاحتياطي للمالك فقط."}, 403)
                    return
                from zimil.ops.backup_watch import verify_and_report as _verify_backup_now

                _brep = _verify_backup_now(app_state, voice_fn=_zimil_owner_digest_voice, force_report=True)
                self._send_json({"ok": True, "report": _brep})
                return

            if path == "/api/training/nightly":
                # Record 42: silent nightly training toggle (owner). When on,
                # ZiMiL trains while the phone charges/quiet and leaves a
                # NORMAL notification + report — never an auto voice alarm.
                if not is_owner:
                    self._send_json({"ok": False, "error": "إعداد التدريب الليلي للمالك فقط."}, 403)
                    return
                from zimil.ops.training_lab import save_schedule as _save_sched

                _sched = _save_sched(enabled=body.get("enabled"), hour=body.get("hour"))
                self._send_json({"ok": True, "schedule": _sched})
                return

            if path == "/api/training/candidates":
                # Record 44: owner approves/rejects a found exam (after the
                # full-detail explanation), then solving starts immediately.
                if not is_owner:
                    self._send_json({"ok": False, "error": "التدريب والموافقة على الامتحانات للمالك فقط."}, 403)
                    return
                from zimil.ops.training_lab import (
                    approve_candidate as _approve_cand,
                    solve_candidate as _solve_cand,
                )

                _act = str(body.get("action") or "approve")
                _cid = str(body.get("id") or "")
                if _act == "solve":
                    _res = _solve_cand(_cid)
                    if _res.get("ok") or _res.get("report"):
                        try:
                            app_state.notify.create(
                                title=f"🥋 تقرير امتحان بموافقتك — {_res.get('candidate', {}).get('name')}",
                                body=str((_res.get("report") or {}).get("report_ar") or "")[:1500],
                                kind="training", chat_id="owner-training")
                        except Exception:
                            pass
                    self._send_json({"ok": bool(_res.get("ok")), **_res})
                else:
                    _res = _approve_cand(_cid, approve=(_act != "reject"))
                    self._send_json({"ok": bool(_res.get("ok")), **_res})
                return

            # Record 46 file-split step 1: every /api/company/* POST route
            # lives in zimil/web/company_routes.py now (connected part).
            # NOTE: /api/company/record semantics unchanged (moved verbatim).
            if path.startswith("/api/company/"):
                from zimil.web.company_routes import handle_company_post

                if handle_company_post(self, path, body, is_owner=is_owner):
                    return

            # Record 47: family-device linking — mint a rotating code for
            # a target IP, confirm it on that device, unlink anytime.
            if path in ("/api/devices/link-code", "/api/devices/confirm",
                        "/api/devices/unlink", "/api/devices/ping",
                        "/api/devices/command", "/api/devices/command-result"):
                from zimil.ops import device_link as _dl
                if path == "/api/devices/confirm":
                    _res = _dl.confirm_link(str(body.get("code") or ""),
                                            device_name=str(body.get("device_name") or ""),
                                            platform=str(body.get("platform") or ""))
                    self._send_json({"ok": bool(_res.get("ok")), **_res},
                                    200 if _res.get("ok") else 400)
                    return
                if not uid or uid in ("guest", "guest-widget"):
                    self._send_json({"ok": False, "error": "سجّل دخولك الأول عشان تربط أجهزة بحسابك."}, 401)
                    return
                if path == "/api/devices/link-code":
                    _res = _dl.request_link_code(uid, str(body.get("ip") or ""),
                                                 label_ar=str(body.get("label_ar") or ""),
                                                 serial=str(body.get("serial") or ""))
                    self._send_json({"ok": bool(_res.get("ok")), **_res},
                                    200 if _res.get("ok") else 400)
                    return
                if path == "/api/devices/unlink":
                    _res = _dl.unlink_device(uid, str(body.get("device_id") or ""))
                    self._send_json({"ok": bool(_res.get("ok")), **_res},
                                    200 if _res.get("ok") else 404)
                    return
                if path == "/api/devices/command":
                    _res = _dl.queue_command(uid, str(body.get("device_id") or ""),
                                             str(body.get("kind") or ""),
                                             payload=body.get("payload") if isinstance(body.get("payload"), dict) else {})
                    self._send_json({"ok": bool(_res.get("ok")), **_res},
                                    200 if _res.get("ok") else 400)
                    return
                if path == "/api/devices/command-result":
                    _res = _dl.report_command_result(str(body.get("command_id") or ""),
                                                     ok=bool(body.get("ok")),
                                                     detail=str(body.get("detail") or ""))
                    self._send_json({"ok": bool(_res.get("ok")), **_res},
                                    200 if _res.get("ok") else 404)
                    return
                _ok = _dl.touch_device(str(body.get("device_id") or ""))
                self._send_json({"ok": bool(_ok)}, 200 if _ok else 404)
                return

            if path == "/api/profile/name":
                # Record 46: save MY name once — locked afterwards so it
                # can't be casually edited or confused with anyone else's.
                # The owner can fix a user's name with {user_id, name}.
                if not uid or uid in ("guest", "guest-widget"):
                    self._send_json({"ok": False, "error": "سجّل دخولك الأول عشان تحفظ اسمك عند زميل."}, 401)
                    return
                _target = str(body.get("user_id") or uid)
                _name = " ".join(str(body.get("name") or "").split())[:40]
                if len(_name) < 2:
                    self._send_json({"ok": False, "error": "اكتب اسمك الكامل الأول (حرفين على الأقل)."}, 400)
                    return
                if is_owner and _target != uid:
                    _ok = app_state.memory.set_user_name(_target, _name)
                    self._send_json({"ok": bool(_ok), "name": _name, "locked": False,
                                     "report_ar": f"✅ اتحفظ اسم المستخدم {_target} عند زميل: «{_name}»." if _ok else "ما قدرتش أحفظ الاسم."})
                    return
                if is_owner:
                    self._send_json({"ok": True, "name": "دووز (DooZ)", "locked": True,
                                     "report_ar": "اسمك يا دووز محفوظ وثابت عند زميل دايمًا: «دووز»."})
                    return
                # Record 47 (owner correction): the name stays EDITABLE
                # normally — he can change it anytime from the same place;
                # ZiMiL simply always uses the latest saved name for THIS
                # account only (never confused with anyone else's).
                _ok = app_state.memory.set_user_name(uid, _name)
                self._send_json({"ok": bool(_ok), "name": _name if _ok else "",
                                 "locked": False,
                                 "report_ar": f"✅ اتحفظ اسمك عند زميل: «{_name}» — هناديك بيه على طول، وتقدر تعدّله في أي وقت من نفس المكان." if _ok else "ما قدرتش أحفظ الاسم دلوقتي."})
                return

            if path == "/api/reply-style":
                # Record 44: save this user's reply style / app language.
                from zimil.ops.reply_styles import ReplyPrefs as _ReplyPrefs

                _prefs = _ReplyPrefs()
                _saved = _prefs.set(uid or "owner",
                                    style=(str(body.get("style")) if body.get("style") else None),
                                    lang=(str(body.get("lang")) if body.get("lang") else None))
                self._send_json({"ok": True, "prefs": _saved,
                                 "style": _prefs.public_payload(uid or "owner")})
                return

            if path == "/api/connections":
                # Record 44: connect intent — always honest: configured
                # services point to their real settings; OAuth services say
                # exactly what setup is missing instead of faking a link.
                _svc = str(body.get("service") or "").strip().lower()
                _hints = {
                    "google-drive": ("افتح بطاقة Drive في مركز التحكم (الجهاز والنسخ الاحتياطي) واربط حسابك مرة واحدة — بعدها زميل يرفع النسخ تلقائيًا.", "#owner-device-card"),
                    "github": ("ضيف توكن GitHub من إعدادات المالك على الجهاز — التوكن بيتخزن على جهازك بس ومش بيظهر لأي حد.", "#owner-device-card"),
                }
                if _svc in _hints:
                    _msg, _url = _hints[_svc]
                    self._send_json({"ok": True, "service": _svc, "message_ar": _msg, "action_url": _url})
                else:
                    self._send_json({"ok": True, "service": _svc,
                                     "message_ar": ("الربط هنا محتاج خطوة إعداد OAuth واحدة من المالك "
                                                    "(تسجيل التطبيق وحفظ بياناته على الجهاز) — لسه مش جاهز، "
                                                    "ومش هعمل نفسي مربوط وهو مش مربوط. قولي «فعّل ربط Outlook» "
                                                    "لما تبقى جاهز ببيانات التطبيق وأنا أفعّله.")})
                return

            if path == "/api/tools/request":
                # Record 44: ask for ANY tool by name or by its task; the
                # audience question comes first for anything new.
                if not is_owner:
                    self._send_json({"ok": False, "error": "طلب الأدوات وتثبيتها للمالك فقط."}, 403)
                    return
                from zimil.studio.tools_radar import request_tool as _request_tool

                _res = _request_tool(str(body.get("query") or ""),
                                     audience=(str(body.get("audience")) if body.get("audience") else None))
                self._send_json({"ok": bool(_res.get("ok")), **_res})
                return

            if path == "/api/video/analyze":
                # Record 44: owner sends a screen video (path under the
                # data dir, e.g. an uploaded chat attachment) — ZiMiL
                # watches it frame-by-frame and returns the ordered steps.
                if not is_owner:
                    self._send_json({"ok": False, "error": "تحليل فيديو الشاشة للمالك فقط."}, 403)
                    return
                from zimil.core.config import DATA_DIR as _DD44
                from zimil.ops.video_steps import analyze_video as _analyze_video

                _rel = str(body.get("path") or "").strip()
                _target = (_DD44 / _rel).resolve() if _rel else None
                if _target is None or _DD44 not in _target.parents and str(_target) != str(_DD44):
                    self._send_json({"ok": False, "error_ar": "مسار الفيديو لازم يكون ملف مرفوع جوه بيانات زميل."}, 400)
                    return
                if not _target.exists():
                    self._send_json({"ok": False, "error_ar": f"الملف مش موجود: {_rel}"}, 404)
                    return
                _reader = None
                try:
                    from zimil.ops.video_steps import ocr_reader as _ocr_reader

                    _reader = _ocr_reader
                except Exception:
                    _reader = None
                _res44 = _analyze_video(_target, reader_fn=_reader)
                self._send_json({"ok": bool(_res44.get("ok")), **_res44})
                return

            if path == "/api/video/execute":
                # Record 44: walk the approved steps himself, one by one,
                # through the phone-actions actuator — stopping honestly
                # at the first step that does not execute.
                if not is_owner:
                    self._send_json({"ok": False, "error": "تنفيذ خطوات الفيديو للمالك فقط."}, 403)
                    return
                from zimil.ops.phone_actions import execute_phone_intent as _phone_intent
                from zimil.ops.video_steps import execute_steps as _exec_steps

                def _actuator44(_step):
                    _text = str(_step.get("text") or "").strip()
                    if not _text:
                        return {"executed": False, "message": "الخطوة دي من غير نص مفهوم (صورة بس) — محتاجة مراجعتك البصرية."}
                    _r = _phone_intent(app_state.memory.db_path, uid or "owner", _text)
                    return {"executed": bool(_r.get("executed")),
                            "message": str(_r.get("message") or _r.get("prompt_ar") or "")}

                _steps44 = body.get("steps") if isinstance(body.get("steps"), list) else []
                _res44 = _exec_steps(_steps44, approved=bool(body.get("approved")),
                                     actuator=_actuator44)
                self._send_json({"ok": bool(_res44.get("ok")), **_res44})
                return

            if path == "/api/wake/afar":
                # Record 42: السماع من بعيد (owner toggle) — server-side ear
                # through Termux mic recording. Body {enabled: bool}.
                if not is_owner:
                    self._send_json({"ok": False, "error": "السماع من بعيد لإعدادات المالك فقط."}, 403)
                    return
                from zimil.ops import afar_wake as _afar

                _ok = _afar.set_enabled(bool(body.get("enabled")), app_state=app_state)
                self._send_json({"ok": True, "status": _afar.status()})
                return

            if path == "/api/auth/assistant-name":
                try:
                    app_state.auth.set_assistant_name(uid or "", str(body.get("name") or ""))
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                    return
                self._send_json({"ok": True})
                return

            if path == "/api/auth/guest":
                # Record 17: owner toggles the lent-phone restriction. Enabling
                # targets THIS device fingerprint; lifting it needs the live
                # biometric gate (action guest_toggle) like other sensitive
                # switches. Telegram (owner chat) toggles via unified phrases.
                if not is_owner:
                    self._send_json({"ok": False, "error": "وضع الضيف يتحكم فيه المالك فقط."}, 403)
                    return
                _gtok = str(body.get("biometric_token") or "")
                _gok, _gerr = self._check_biometric_token(self._canonical_owner_id(uid), _gtok, "guest_toggle")
                if not _gok:
                    self._send_json({"ok": False, "error": _gerr, "camera_required": True}, 403)
                    return
                _genabled = bool(body.get("enabled"))
                _gallowed = body.get("allowed") if isinstance(body.get("allowed"), list) else None
                _gm2 = app_state.auth.set_guest_mode(_genabled, _gallowed, self._owner_device_fp() if _genabled else "")
                self._consume_biometric(_gtok)
                self._send_json({"ok": True, "guest_mode": _gm2})
                return

            if path == "/api/auth/me/email":
                # Record 17: a regular user attaches the email that restores
                # his account data on a new phone (password-checked).
                if urole != "user" or is_owner:
                    self._send_json({"ok": False, "error": "إيميل الاسترجاع للمستخدمين العاديين — المالك بيحفظ إيميل الاسترداد من خانته الخاصة."}, 403)
                    return
                try:
                    _mer = app_state.auth.set_user_email_checked(
                        uid, str(body.get("password") or ""), str(body.get("email") or "")
                    )
                except PermissionError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 403)
                    return
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                    return
                self._send_json({"ok": True, **_mer})
                return

            if path == "/api/auth/owner/passphrase":
                if not is_owner:
                    self._send_json({"ok": False, "error": "تعيين كلمة التعرف متاح للمالك فقط."}, 403)
                    return
                _bio_tok = str(body.get("biometric_token") or "")
                _bio_ok, _bio_err = self._check_biometric_token(self._canonical_owner_id(uid), _bio_tok, "passphrase_set")
                if not _bio_ok:
                    self._send_json({"ok": False, "error": _bio_err, "camera_required": True}, 403)
                    return
                try:
                    app_state.auth.set_owner_passphrase_checked(
                        uid, str(body.get("password") or ""), str(body.get("phrase") or "")
                    )
                except PermissionError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 403)
                    return
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                    return
                app_state.auth.bind_owner_device(self._owner_device_fp())
                self._consume_biometric(_bio_tok)
                self._send_json({"ok": True, "message": "تم تعيين كلمة التعرف وربط هذا الجهاز."})
                return

            if path == "/api/auth/owner/email":
                if not is_owner or uid == "owner" or not app_state.auth.has_owner():
                    self._send_json({"ok": False, "error": "حفظ إيميل الاسترداد متاح لحساب المالك المسجل فقط."}, 403)
                    return
                try:
                    _saved = app_state.auth.set_recovery_email_checked(
                        uid, str(body.get("password") or ""), str(body.get("email") or "")
                    )
                except PermissionError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 403)
                    return
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                    return
                self._send_json({"ok": True, "message": "اتحفظ إيميل الاسترداد على السيرفر ✓ — هيتبعت عليه كود عند إعادة التعيين فقط."})
                return

            if path == "/api/auth/owner/unbind":
                if not is_owner:
                    self._send_json({"ok": False, "error": "فك الارتباط متاح للمالك فقط."}, 403)
                    return
                app_state.auth.unbind_owner_device()
                self._send_json({"ok": True, "message": "تم فك ارتباط الجهاز — يُطلب التعرف من أي جهاز عند الدخول القادم."})
                return

            if path == "/api/auth/owner/update":
                if not is_owner or not app_state.auth.has_owner():
                    self._send_json({"ok": False, "error": "تعديل بيانات المالك متاح لحساب المالك فقط."}, 403)
                    return
                if uid == "owner":
                    self._send_json({"ok": False, "error": "سجّل دخولك بحساب المالك أولاً."}, 401)
                    return
                _bio_tok = str(body.get("biometric_token") or "")
                _bio_ok, _bio_err = self._check_biometric_token(self._canonical_owner_id(uid), _bio_tok, "owner_update")
                if not _bio_ok:
                    self._send_json({"ok": False, "error": _bio_err, "camera_required": True}, 403)
                    return
                try:
                    updated = app_state.auth.update_owner(
                        owner_id=uid,
                        current_password=str(body.get("current_password") or ""),
                        new_username=str(body.get("new_username") or ""),
                        new_password=str(body.get("new_password") or ""),
                        new_display_name=str(body.get("new_display_name") or ""),
                    )
                    self._consume_biometric(_bio_tok)
                    fresh_token = app_state.auth.create_session_for_user(updated["id"], ttl_seconds=OWNER_SESSION_TTL_SECONDS)
                    self._send_json(
                        {"ok": True, "user": updated, "is_owner": True},
                        extra_cookies=[self._session_cookie_header(fresh_token, max_age=OWNER_SESSION_TTL_SECONDS)],
                    )
                except PermissionError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 403)
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/api/auth/users":
                if not is_owner:
                    self._send_json({"ok": False, "error": "إضافة المستخدمين متاحة للمالك فقط."}, 403)
                    return
                try:
                    created = app_state.auth.create_user(
                        str(body.get("username") or ""),
                        str(body.get("password") or ""),
                        str(body.get("display_name") or ""),
                        role="user",
                        email=str(body.get("email") or ""),
                    )
                    self._send_json({"ok": True, "created": created, "users": app_state.auth.list_users()})
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/reset":
                payload = app_state.chats.clear_active_chat(uid, urole)
                self._send_json({"ok": True, **payload})
                return

            if path == "/api/chats/new":
                try:
                    title = body.get("title")
                    repo = str(body.get("github_repo") or body.get("repo") or "").strip()
                    branch = str(body.get("github_branch") or body.get("branch") or "").strip()
                    _cid = str(body.get("chat_id") or "").strip()
                    if _cid and not (is_owner and _cid.startswith("owner-")):
                        _cid = ""
                    self._send_json(
                        app_state.chats.create_chat(
                            str(title) if title else None,
                            github_repo=repo,
                            github_branch=branch,
                            user_id=uid,
                            user_role=urole,
                            chat_id=_cid,
                        )
                    )
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/api/chats/switch":
                cid = str(body.get("id") or "").strip()
                self._send_json(app_state.chats.switch_chat(cid, uid, urole))
                return

            if path == "/api/chats/repo":
                try:
                    cid = str(body.get("id") or "").strip() or None
                    raw_repo = str(body.get("repo") or "").strip()
                    branch = str(body.get("branch") or "").strip()
                    updated = app_state.chats.set_chat_repo(raw_repo, branch=branch, chat_id=cid, user_id=uid, user_role=urole)
                    self._send_json({"ok": True, **updated, **app_state.chats.summary_payload(uid, urole)})
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/api/chats/rename":
                try:
                    cid = str(body.get("id") or "").strip()
                    title = str(body.get("title") or "").strip()
                    self._send_json(app_state.chats.rename_chat(cid, title, uid, urole))
                except ValueError as exc:
                    self._send_json({"error": str(exc)}, 400)
                return

            if path == "/api/chats/delete":
                cid = str(body.get("id") or "").strip()
                self._send_json(app_state.chats.delete_chat(cid, uid, urole))
                return

            if path == "/api/models":
                try:
                    new_custom = str(body.get("add_model") or "").strip()
                    if new_custom:
                        if not is_owner:
                            self._send_json({"error": "إضافة نماذج مخصصة متاح للمالك فقط."}, 403)
                            return
                        app_state.runtime_cfg.add_custom_model(
                            new_custom, provider=body.get("provider"), label=body.get("label")
                        )
                    patch: dict[str, Any] = {}
                    if "active_model" in body:
                        active_id = str(body.get("active_model") or "").strip()
                        if active_id:
                            known_ids = {m["id"] for m in config.build_available_models(app_state.runtime_cfg.get().get("custom_models"))}
                            if active_id not in known_ids:
                                if not is_owner:
                                    self._send_json({"error": "النموذج غير معروف."}, 400)
                                    return
                                app_state.runtime_cfg.add_custom_model(active_id)
                            else:
                                patch["active_model"] = active_id
                    if "fallback_models" in body and is_owner:
                        patch["fallback_models"] = body["fallback_models"]
                    if "auto_failover" in body and is_owner:
                        patch["auto_failover"] = body["auto_failover"]
                    if patch:
                        app_state.runtime_cfg.update(patch)
                    cfg = app_state.runtime_cfg.get()
                    models = config.build_available_models(cfg.get("custom_models"))
                    providers = config.detect_configured_providers()
                    has_live = config.has_live_provider()
                    for m in models:
                        m["configured"] = has_live if m["provider"] == "auto" else bool((providers.get(m["provider"]) or {}).get("configured"))
                    self._send_json(
                        {
                            "ok": True,
                            "active_model": cfg["active_model"],
                            "fallback_models": cfg.get("fallback_models") or [],
                            "auto_failover": bool(cfg.get("auto_failover", True)),
                            "models": models,
                        }
                    )
                except ValueError as exc:
                    self._send_json({"error": str(exc)}, 400)
                return

            if path == "/api/memory":
                try:
                    kind = str(body.get("kind") or "lesson").strip()
                    title = str(body.get("title") or "").strip()
                    root_cause = str(body.get("root_cause") or "").strip()
                    fix = str(body.get("fix") or "").strip()
                    tags = body.get("tags") or ""
                    raw_status = str(body.get("status") or ("verified" if is_owner else "candidate")).strip().lower()
                    status_val = (raw_status if raw_status in ("verified", "candidate") else "verified") if is_owner else "candidate"
                    source_model = str(body.get("source_model") or (actor["username"] or "user")).strip()
                    evidence = str(body.get("evidence") or ("user_manual" if status_val == "verified" else "user_suggestion")).strip()
                    conflicts = app_state.memory.detect_conflicts({"kind": kind, "title": title, "root_cause": root_cause, "fix": fix, "tags": tags})
                    saved = app_state.memory.save_lesson(
                        kind,
                        title,
                        root_cause,
                        fix,
                        status=status_val,
                        source_model=source_model,
                        confidence=1.0 if status_val == "verified" else 0.7,
                        evidence=evidence,
                        tags=tags,
                    )
                    self._send_json(
                        {
                            "ok": True,
                            "saved": saved,
                            "conflicts": conflicts,
                            "items": app_state.memory.list_lessons(40, status=None if is_owner else "verified"),
                            "stats": app_state.memory.stats(),
                            "tags": app_state.memory.list_tags(status=None if is_owner else "verified"),
                        }
                    )
                except ValueError as exc:
                    self._send_json({"error": str(exc)}, 400)
                return

            if path == "/api/memory/edit":
                # Record 32g: memory mirror — owner edits a saved lesson.
                if not is_owner:
                    self._send_json({"ok": False, "error": "تعديل الذاكرة للمالك فقط."}, 403)
                    return
                try:
                    _lid = int(body.get("id") or 0)
                except (TypeError, ValueError):
                    _lid = 0
                if not _lid:
                    self._send_json({"ok": False, "error": "رقم الدرس غير صالح."}, 400)
                    return
                _upd = app_state.memory.update_lesson(
                    _lid,
                    title=body.get("title"),
                    root_cause=body.get("root_cause"),
                    fix=body.get("fix"),
                    tags=body.get("tags"),
                )
                self._send_json({"ok": bool(_upd), "lesson": _upd})
                return

            if path == "/api/memory/delete":
                # Record 32g: memory mirror — owner deletes a saved lesson.
                if not is_owner:
                    self._send_json({"ok": False, "error": "حذف الذاكرة للمالك فقط."}, 403)
                    return
                try:
                    _dlisted = int(body.get("id") or 0)
                except (TypeError, ValueError):
                    _dlisted = 0
                if not _dlisted:
                    self._send_json({"ok": False, "error": "رقم الدرس غير صالح."}, 400)
                    return
                _del = app_state.memory.delete_lesson(_dlisted)
                self._send_json({"ok": bool(_del)})
                return

            if path == "/api/memory/verify":
                if not is_owner:
                    self._send_json({"ok": False, "error": "اعتماد الدروس متاح للمالك فقط."}, 403)
                    return
                try:
                    lesson_id = int(body.get("id"))
                except (TypeError, ValueError):
                    self._send_json({"ok": False, "error": "معرّف الدرس غير صالح."}, 400)
                    return
                merge_into_id = None
                if body.get("merge_into_id") is not None:
                    try:
                        merge_into_id = int(body["merge_into_id"])
                    except (TypeError, ValueError):
                        self._send_json({"ok": False, "error": "معرّف الدمج غير صالح."}, 400)
                        return
                replace_id = None
                if body.get("replace_id") is not None:
                    try:
                        replace_id = int(body["replace_id"])
                    except (TypeError, ValueError):
                        self._send_json({"ok": False, "error": "معرّف الاستبدال غير صالح."}, 400)
                        return

                conflicts = app_state.memory.detect_conflicts(lesson_id)
                if body.get("require_clean") and not body.get("force") and merge_into_id is None and replace_id is None:
                    if conflicts["status"] in ("conflict", "duplicate"):
                        self._send_json({"ok": False, "needs_confirmation": True, "conflicts": conflicts}, 409)
                        return

                prev_row = app_state.memory.get_lesson(lesson_id)
                prev_status = str((prev_row or {}).get("status") or "candidate")
                updated = app_state.memory.verify_lesson(lesson_id, merge_into_id=merge_into_id, replace_id=replace_id)
                if not updated:
                    self._send_json({"ok": False, "error": "الدرس غير موجود."}, 404)
                    return
                decision_id = app_state.memory.record_decision(
                    action="verify_lesson",
                    title=str(updated.get("title") or f"درس #{lesson_id}"),
                    summary="تم اعتماد الدرس في الذاكرة الدائمة (متاح التراجع خلال 5 دقائق)",
                    lesson_id=lesson_id,
                    prev_status=prev_status,
                    new_status="verified",
                    user_id=uid,
                )
                self._send_json(
                    {
                        "ok": True,
                        "verified": updated,
                        "decision_id": decision_id,
                        "conflicts": conflicts,
                        "items": app_state.memory.list_lessons(40),
                        "stats": app_state.memory.stats(),
                        "tags": app_state.memory.list_tags(),
                    }
                )
                return

            # Record 38: user verdict (صح/غلط) on a suggested spelling
            # correction. Confirmed corrections become candidate dialect
            # lessons (owner-auditable); rejections are simply dropped.
            if path == "/api/corrections/feedback":
                wrong = " ".join(str(body.get("wrong") or "").split())[:80]
                right = " ".join(str(body.get("right") or "").split())[:80]
                confirmed = bool(body.get("confirmed"))
                if not wrong or not right or wrong == right:
                    self._send_json({"ok": False, "error": "بيانات التصحيح ناقصة."}, 400)
                    return
                saved = False
                if confirmed:
                    try:
                        saved = bool(
                            app_state.memory.save_lesson(
                                kind="knowledge",
                                title=f"تصحيح لغوي مؤكد: «{wrong}» ← «{right}»",
                                root_cause=f"المستخدم أكّد أن قصده «{right}» من السياق، لا «{wrong}» (Record 38).",
                                fix=f"افهم «{wrong}» في سياق مشابه على إنها «{right}» — مع الانتباه إن اللهجات المقصودة (عاوز/دلوقتي) ليست أخطاء.",
                                status="candidate",
                                source_model="user-correction-feedback",
                                evidence=f"correction-feedback:{uid}"[:240],
                                tags="dialect,spelling",
                            )
                        )
                    except Exception:
                        saved = False
                self._send_json({"ok": True, "saved": saved})
                return

            if path == "/api/memory/audit":
                if not is_owner:
                    self._send_json({"ok": False, "error": "فحص المِستر متاح للمالك فقط."}, 403)
                    return
                try:
                    lesson_id = int(body.get("id"))
                except (TypeError, ValueError):
                    self._send_json({"ok": False, "error": "معرّف الدرس غير صالح."}, 400)
                    return
                try:
                    max_rounds = max(1, min(5, int(body.get("max_rounds") or 5)))
                except (TypeError, ValueError):
                    max_rounds = 5
                allow_web = body.get("allow_web", True) is not False
                res = app_state.router.audit_lesson(lesson_id, max_rounds=max_rounds, allow_web=allow_web)
                if not res.get("ok"):
                    self._send_json(res, 404)
                    return
                self._send_json({**res, "stats": app_state.memory.stats()})
                return

            if path == "/api/memory/feedback":
                try:
                    lesson_id = int(body.get("id"))
                except (TypeError, ValueError):
                    self._send_json({"ok": False, "error": "معرّف الدرس غير صالح."}, 400)
                    return
                vote = str(body.get("vote") or "").strip().lower()
                if vote == "reviewed" and not is_owner:
                    self._send_json({"ok": False, "error": "تأكيد صلاحية الدرس متاح للمالك فقط."}, 403)
                    return
                try:
                    updated = app_state.memory.record_feedback(lesson_id, vote)
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                    return
                if not updated:
                    self._send_json({"ok": False, "error": "الدرس غير موجود."}, 404)
                    return
                self._send_json({"ok": True, "item": updated, "stats": app_state.memory.stats()})
                return

            if path == "/api/memory/import":
                if not is_owner:
                    self._send_json({"ok": False, "error": "استيراد الذاكرة متاح للمالك فقط."}, 403)
                    return
                try:
                    target_payload = body.get("data") if "data" in body else body
                    result = app_state.memory.import_memory(target_payload)
                    self._send_json({"ok": True, **result, "stats": app_state.memory.stats(), "tags": app_state.memory.list_tags()})
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/api/backups/local":
                if not is_owner:
                    self._send_json({"ok": False, "error": "متاح للمالك فقط."}, 403)
                    return
                created = backup.create_local_backup(app_state.memory, app_state.backups_dir)
                self._send_json({"ok": True, "backup": created, "local": backup.list_local_backups(app_state.backups_dir)})
                return

            if path == "/api/backups/local/restore":
                if not is_owner:
                    self._send_json({"ok": False, "error": "متاح للمالك فقط."}, 403)
                    return
                fname = str(body.get("filename") or "").strip()
                try:
                    res = backup.restore_local_backup(app_state.memory, fname, app_state.backups_dir)
                    self._send_json({"ok": True, **res, "stats": app_state.memory.stats()})
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                except FileNotFoundError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 404)
                return

            if path == "/api/backups/drive/list":
                if not is_owner:
                    self._send_json({"ok": False, "error": "متاح للمالك فقط."}, 403)
                    return
                try:
                    self._send_json({"ok": True, "items": backup.drive_list_backups()})
                except Exception as exc:
                    self._send_json({"ok": False, "error": sanitize_output(str(exc))}, 502)
                return

            if path == "/api/backups/drive/upload":
                if not is_owner:
                    self._send_json({"ok": False, "error": "متاح للمالك فقط."}, 403)
                    return
                try:
                    res = backup.drive_upload_backup(app_state.memory)
                    self._send_json(res)
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                except Exception as exc:
                    self._send_json({"ok": False, "error": sanitize_output(str(exc))}, 502)
                return

            if path == "/api/backups/drive/restore":
                if not is_owner:
                    self._send_json({"ok": False, "error": "متاح للمالك فقط."}, 403)
                    return
                fid = str(body.get("file_id") or "").strip()
                try:
                    res = backup.drive_restore_backup(app_state.memory, fid)
                    self._send_json({"ok": True, **res, "stats": app_state.memory.stats()})
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                except Exception as exc:
                    self._send_json({"ok": False, "error": sanitize_output(str(exc))}, 502)
                return

            if path == "/api/backups/drive/replace-latest":
                # Record 35 (owner two-button rule): pull the newest Drive
                # copy and FULLY replace ZiMiL's memory with it (safety
                # snapshot of the current copy is taken first). Owner only.
                if not is_owner:
                    self._send_json({"ok": False, "error": "متاح للمالك فقط."}, 403)
                    return
                try:
                    res = backup.drive_replace_latest(app_state.memory)
                    self._send_json({**res, "stats": app_state.memory.stats()})
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                except Exception as exc:
                    self._send_json({"ok": False, "error": sanitize_output(str(exc))}, 502)
                return

            if path == "/api/backups/drive/replace-version":
                # Record 36 (owner Drive versions): pull ONE specific numbered
                # Drive version and FULLY replace memory with it. Before
                # replacing, the current server copy is kept as a local
                # safety snapshot AND (for non-latest versions) uploaded to
                # Drive as a new numbered version, so rolling back is one
                # tap. Owner only.
                if not is_owner:
                    self._send_json({"ok": False, "error": "متاح للمالك فقط."}, 403)
                    return
                fid = str(body.get("file_id") or "").strip()
                try:
                    res = backup.drive_replace_version(app_state.memory, fid)
                    self._send_json({**res, "stats": app_state.memory.stats()})
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                except Exception as exc:
                    self._send_json({"ok": False, "error": sanitize_output(str(exc))}, 502)
                return

            # Record 38 (owner rule #17 replacement): open ONE Drive version
            # as an ISOLATED memory branch. The live/latest server memory is
            # never modified — closing the branch erases it completely.
            if path == "/api/backups/drive/open-version":
                if not is_owner:
                    self._send_json({"ok": False, "error": "متاح للمالك فقط."}, 403)
                    return
                if getattr(app_state, "active_branch", None):
                    self._send_json({"ok": False, "error": "فيه فرع مفتوح دلوقتي — ارجع للأحدث الأول (الفرع بيتمسح) وبعدين افتح غيره."}, 409)
                    return
                fid = str(body.get("file_id") or "").strip()
                try:
                    res = backup.drive_open_branch(fid, base_dir=Path(app_state._main_memory_db).parent)
                    app_state.open_memory_branch(res)
                    self._send_json(
                        {
                            "ok": True,
                            "branch": app_state.active_branch,
                            "counts": res.get("counts") or {},
                            "stats": app_state.memory.stats(),
                            "note": "النسخة الأحدث على السيرفر كما هي لم تتغير — أنت دلوقتي على الفرع المعزول. «ارجع للأحدث» هيمسح الفرع نهائياً.",
                        }
                    )
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                except Exception as exc:
                    self._send_json({"ok": False, "error": sanitize_output(str(exc))}, 502)
                return

            if path == "/api/backups/drive/branch/close":
                if not is_owner:
                    self._send_json({"ok": False, "error": "متاح للمالك فقط."}, 403)
                    return
                if not getattr(app_state, "active_branch", None):
                    self._send_json({"ok": False, "error": "مفيش فرع مفتوح — إحنا أصلاً على أحدث نسخة."}, 409)
                    return
                try:
                    res = app_state.close_memory_branch()
                    self._send_json({**res, "stats": app_state.memory.stats()})
                except Exception as exc:
                    self._send_json({"ok": False, "error": sanitize_output(str(exc))}, 502)
                return

            if path == "/api/backups/drive/branches":
                if not is_owner:
                    self._send_json({"ok": False, "error": "متاح للمالك فقط."}, 403)
                    return
                self._send_json(
                    {
                        "ok": True,
                        "active_branch": getattr(app_state, "active_branch", None),
                        "branches": backup.list_memory_branches(Path(app_state._main_memory_db).parent),
                    }
                )
                return

            if path == "/api/tools/toggle":
                if not is_owner:
                    self._send_json({"error": "تفعيل أو تعطيل الأدوات متاح للمالك فقط."}, 403)
                    return
                name = str(body.get("name") or "").strip()
                enabled = bool(body.get("enabled", True))
                if not app_state.registry.set_enabled(name, enabled):
                    self._send_json({"error": f"الأداة غير موجودة: {name}"}, 404)
                    return
                disabled = [t["name"] for t in app_state.registry.list_tools() if not t["enabled"]]
                app_state.runtime_cfg.update({"disabled_tools": disabled})
                self._send_json({"ok": True, "tools": app_state.registry.list_tools()})
                return

            if path == "/api/tools/run":
                name = str(body.get("name") or "").strip()
                args = body.get("args") if isinstance(body.get("args"), dict) else {}
                tool = app_state.registry.get(name)
                if not tool:
                    self._send_json({"error": f"الأداة غير موجودة: {name}"}, 404)
                    return
                active = app_state.chats.get_active_chat(uid, urole)
                allow_write = tool.permission == "workspace_write" and is_owner
                res = app_state.registry.execute(
                    name,
                    args,
                    app_state.tool_context(
                        allow_write=allow_write,
                        chat_id=active["id"],
                        session_repo=active.get("github_repo") or "",
                        user_id=uid,
                        user_role=urole,
                        assistant_name=app_state.auth.assistant_name(uid),
                    ),
                )
                self._send_json(res, status=200 if res.get("ok") else 400)
                return

            if path == "/api/github/link":
                # Binds ONLY to the active session/page — never leaks across sessions!
                try:
                    raw_repo = str(body.get("repo") or "").strip()
                    branch = str(body.get("branch") or "").strip()
                    cid = str(body.get("chat_id") or "").strip() or None
                    updated = app_state.chats.set_chat_repo(raw_repo, branch=branch, chat_id=cid, user_id=uid, user_role=urole)
                    self._send_json({"ok": True, **updated})
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/api/github/connect":
                if not is_owner:
                    self._send_json({"ok": False, "error": "ربط حساب GitHub مسموح للمالك فقط."}, 403)
                    return
                try:
                    if "github_username" in body:
                        uname = str(body.get("github_username") or "").strip().lstrip("@")
                        app_state.runtime_cfg.update({"github_username": uname})
                        config.save_env_key("GITHUB_USERNAME", uname)
                    if body.get("clear_token"):
                        config.save_env_key("GITHUB_TOKEN", "")
                    elif "github_token" in body and str(body.get("github_token") or "").strip():
                        tok = str(body.get("github_token") or "").strip()
                        if len(tok) < 10 or any(ch.isspace() for ch in tok):
                            raise ValueError("صيغة رمز GitHub غير صالحة.")
                        config.save_env_key("GITHUB_TOKEN", tok)
                    cfg = app_state.runtime_cfg.get()
                    self._send_json(
                        {
                            "ok": True,
                            "github_username": cfg.get("github_username") or config.get_github_username(),
                            "token_configured": bool(config.get_github_token()),
                        }
                    )
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/api/tts":
                text = str(body.get("text") or "").strip()
                if not text:
                    self._send_json({"ok": False, "error": "النص فارغ."}, 400)
                    return
                # Record 52 (owner): speak it the CORRECTED way — the
                # owner's live pronunciation corrections are applied
                # to outgoing speech before synthesis, every time.
                try:
                    from zimil.voice.corrections import apply_lexicon as _apply_lex52

                    text = _apply_lex52(text)
                except Exception:
                    pass
                cfg = app_state.runtime_cfg.get()
                tts_model = str(body.get("model") or cfg.get("tts_model") or config.DEFAULT_TTS_MODELS[0]["id"]).strip()
                tts_voice = str(body.get("voice") or cfg.get("tts_voice") or config.DEFAULT_TTS_VOICES[0]["id"]).strip()
                tts_style = str(body.get("style") or cfg.get("tts_style") or "zimil_voice").strip()
                try:
                    audio_bytes, mime, meta = synthesize_tts_gemini(text=text, model_id=tts_model, voice=tts_voice, style_key=tts_style)
                    self._send_bytes(
                        audio_bytes,
                        mime,
                        extra_headers={
                            "X-Dooz-TTS-Model": meta["model"],
                            "X-Dooz-TTS-Voice": meta["voice"],
                            "X-Dooz-TTS-Style": meta["style"],
                        },
                    )
                except ValueError as exc:
                    self._send_json({"ok": False, "fallback": True, "error": str(exc)}, 400)
                except Exception as exc:
                    self._send_json({"ok": False, "fallback": True, "error": str(exc)}, 503)
                return

            if path == "/api/decisions/undo":
                if not is_owner:
                    self._send_json({"ok": False, "error": "التراجع متاح للمالك فقط."}, 403)
                    return
                try:
                    did = int(body.get("id"))
                except (TypeError, ValueError):
                    self._send_json({"ok": False, "error": "معرّف القرار غير صالح."}, 400)
                    return
                res_u = app_state.memory.undo_decision(did)
                self._send_json({**res_u, "decisions": app_state.memory.list_decision_log(40), "items": app_state.memory.list_lessons(40), "stats": app_state.memory.stats()}, status=200 if res_u.get("ok") else 400)
                return

            if path == "/api/memory/parse":
                parsed = app_state.memory.parse_natural_lesson(str(body.get("text") or ""))
                self._send_json(parsed, status=200 if parsed.get("ok") else 400)
                return

            if path == "/api/feedback/message":
                vote = str(body.get("vote") or "").strip().lower()
                if vote == "down":
                    app_state.memory.record_mistake_pattern(
                        uid,
                        str(body.get("prompt") or ""),
                        str(body.get("note") or "قيّم المستخدم هذا الرد بأنه غير دقيق أو غير مناسب (👎)"),
                        str(body.get("model") or ""),
                    )
                self._send_json({"ok": True, "vote": vote})
                return

            if path == "/api/profile":
                if not app_state.memory.upsert_profile_fact(
                    uid,
                    str(body.get("category") or "preference"),
                    str(body.get("key") or "note"),
                    str(body.get("value") or ""),
                    source="manual",
                    confidence=1.0,
                ):
                    self._send_json({"ok": False, "error": "بيانات الملاحظة غير مكتملة."}, 400)
                    return
                self._send_json({"ok": True, "items": app_state.memory.get_user_profile(uid)})
                return

            if path == "/api/profile/clear":
                cleared = app_state.memory.clear_user_profile(uid)
                self._send_json({"ok": True, "cleared": cleared, "items": []})
                return

            if path == "/api/models/radar/scan":
                if not is_owner:
                    self._send_json({"ok": False, "error": "فحص الرادار متاح للمالك فقط."}, 403)
                    return
                from zimil.providers.providers_extra import scan_free_models_radar
                known = {m["id"] for m in config.DEFAULT_MODEL_CATALOG}
                scan = scan_free_models_radar(existing_ids=known)
                cands = []
                for it in scan.get("candidates") or []:
                    cands.append({
                        "id": it.get("id"),
                        "provider": it.get("provider"),
                        "label": it.get("label"),
                        "tier": it.get("tier") or "balanced",
                        "summary": it.get("summary") or it.get("install_hint") or "",
                        "install_steps": it.get("install_steps") or it.get("install_hint") or "",
                        "auto_addable": it.get("auto_addable", True),
                    })
                added = app_state.memory.save_discovered_models(cands)
                self._send_json({
                    "ok": True,
                    "new_count": added,
                    "scanned_sources": scan.get("sources_checked") or [],
                    "errors": scan.get("errors") or [],
                    "items": app_state.memory.list_discovered_models(),
                })
                return

            if path == "/api/models/radar/resolve":
                if not is_owner:
                    self._send_json({"ok": False, "error": "قرار النماذج متاح للمالك فقط."}, 403)
                    return
                mid = str(body.get("id") or "").strip()
                action = str(body.get("action") or "").strip().lower()
                res_m = app_state.memory.resolve_discovered_model(mid, action)
                cur_cfg = app_state.runtime_cfg.get()
                fbs = list(cur_cfg.get("fallback_models") or [])
                if res_m.get("ok") and action == "approve":
                    if mid not in fbs:
                        if len(fbs) >= config.MAX_FALLBACK_MODELS:
                            self._send_json({"ok": False, "error": f"وصلت للحد الأقصى ({config.MAX_FALLBACK_MODELS} نموذج احتياطي). احذف واحداً أولاً من المضافة."}, 400)
                            return
                        fbs.append(mid)
                        app_state.runtime_cfg.update({"fallback_models": fbs})
                elif res_m.get("ok") and action in ("remove", "dismiss"):
                    if mid in fbs:
                        fbs = [x for x in fbs if x != mid]
                        app_state.runtime_cfg.update({"fallback_models": fbs})
                cur_fb = list(app_state.runtime_cfg.get().get("fallback_models") or [])
                all_items = app_state.memory.list_discovered_models()
                self._send_json({
                    **res_m,
                    "items": [m for m in all_items if m.get("status") == "pending"],
                    "counts": {
                        "pending": sum(1 for m in all_items if m.get("status") == "pending"),
                        "approved": sum(1 for m in all_items if m.get("status") == "approved"),
                        "dismissed": sum(1 for m in all_items if m.get("status") == "dismissed"),
                    },
                    "fallback_count": len(cur_fb),
                    "fallback_max": config.MAX_FALLBACK_MODELS,
                }, status=200 if res_m.get("ok") else 400)
                return

            if path == "/api/models/radar/ping":
                if not is_owner:
                    self._send_json({"ok": False, "error": "اختبار النماذج متاح للمالك فقط."}, 403)
                    return
                from zimil.providers.providers_extra import ping_model_quick
                mid = str(body.get("id") or "").strip()
                if not mid:
                    self._send_json({"ok": False, "error": "اختر نموذجاً أولاً."}, 400)
                    return
                self._send_json(ping_model_quick(mid))
                return

            if path == "/api/models/radar/benchmark":
                if not is_owner:
                    self._send_json({"ok": False, "error": "اختبار الجودة متاح للمالك فقط."}, 403)
                    return
                mid = str(body.get("id") or "").strip()
                if not mid:
                    self._send_json({"ok": False, "error": "اختر نموذجاً أولاً."}, 400)
                    return
                self._send_json(benchmark_model_quality(mid))
                return

            if path == "/api/practice/submit":
                try:
                    rec = app_state.suite.record_practice(
                        platform=str(body.get("platform") or "codeforces"),
                        problem_title=str(body.get("problem_title") or ""),
                        verdict=str(body.get("verdict") or "pending"),
                        problem_url=str(body.get("problem_url") or ""),
                        notes=str(body.get("notes") or ""),
                        solution_snippet=str(body.get("solution_snippet") or ""),
                        memory_store=app_state.memory,
                    )
                    self._send_json({"ok": True, "item": rec, "items": app_state.suite.list_practice(25)})
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/api/agents/memories":
                if not is_owner:
                    self._send_json({"ok": False, "error": "ذاكرة الوكلاء متاحة للمالك فقط."}, 403)
                    return
                try:
                    rec = app_state.suite.add_agent_memory(
                        agent_id=str(body.get("agent_id") or "captain"),
                        note=str(body.get("note") or ""),
                        kind=str(body.get("kind") or "lesson"),
                        correction=str(body.get("correction") or ""),
                        rounds=int(body.get("rounds") or 1),
                        source=str(body.get("source") or "self-review"),
                    )
                    self._send_json({"ok": True, "item": rec, "counts": app_state.suite.agent_memory_counts()})
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/api/agents/votes":
                if not is_owner:
                    self._send_json({"ok": False, "error": "التصويت الداخلي متاح للمالك فقط."}, 403)
                    return
                res_v = app_state.suite.cast_peer_vote(
                    proposal_id=str(body.get("proposal_id") or ""),
                    target_agent=str(body.get("target_agent") or ""),
                    proposer_agent=str(body.get("proposer_agent") or "watcher"),
                    issue=str(body.get("issue") or ""),
                    proposed_fix=str(body.get("proposed_fix") or ""),
                    voter_agent=str(body.get("voter_agent") or "captain"),
                    vote=str(body.get("vote") or "agree"),
                    evidence=str(body.get("evidence") or ""),
                )
                self._send_json({"ok": True, **res_v, "items": app_state.suite.list_peer_votes(30)})
                return

            if path == "/api/audit/run":
                if not is_owner:
                    self._send_json({"ok": False, "error": "المراجعة الدورية متاحة للمالك فقط."}, 403)
                    return
                cfg = app_state.runtime_cfg.get()
                interval_h = int(body.get("interval_hours") or cfg.get("audit_interval_hours") or 72)
                force = bool(body.get("force", True))
                mh = {b["model_id"]: b for b in app_state.memory.provider_benchmark(14)}
                res_a = app_state.suite.run_periodic_audit(
                    memory_store=app_state.memory,
                    model_health=mh,
                    fallback_models=list(cfg.get("fallback_models") or []),
                    interval_hours=interval_h,
                    last_run_at=float(cfg.get("last_model_audit_at") or 0.0),
                    force=force,
                )
                if not res_a.get("skipped"):
                    app_state.runtime_cfg.update({"last_model_audit_at": res_a["ran_at"], "audit_interval_hours": interval_h})
                self._send_json(res_a)
                return

            if path == "/api/audit/resolve":
                if not is_owner:
                    self._send_json({"ok": False, "error": "قرار المراجعة متاح للمالك فقط."}, 403)
                    return
                res_r = app_state.suite.resolve_finding(
                    finding_id=int(body.get("id") or 0),
                    action=str(body.get("action") or ""),
                    memory_store=app_state.memory,
                    runtime_cfg=app_state.runtime_cfg,
                )
                self._send_json({**res_r, "pending": app_state.suite.list_audit_findings("pending", 40)}, status=200 if res_r.get("ok") else 400)
                return

            if path == "/api/audit/cleanup":
                if not is_owner:
                    self._send_json({"ok": False, "error": "التنظيف الدوري متاح للمالك فقط."}, 403)
                    return
                cfg = app_state.runtime_cfg.get()
                cleanup_h = int(body.get("interval_hours") or cfg.get("cleanup_interval_hours") or 240)
                force = bool(body.get("force", True))
                res_c = run_deep_maintenance(
                    db_path=app_state.memory.db_path,
                    data_dir=app_state.memory.db_path.parent,
                    interval_hours=cleanup_h,
                    last_cleanup_at=float(cfg.get("last_cleanup_at") or 0.0),
                    force=force,
                )
                if not res_c.get("skipped"):
                    app_state.runtime_cfg.update({"last_cleanup_at": res_c["ran_at"], "cleanup_interval_hours": cleanup_h})
                self._send_json(res_c)
                return

            if path == "/api/playbooks":
                if not is_owner:
                    self._send_json({"ok": False, "error": "حفظ الوصفات متاح للمالك فقط."}, 403)
                    return
                try:
                    rec = save_playbook(
                        db_path=app_state.memory.db_path,
                        title=str(body.get("title") or ""),
                        steps=str(body.get("steps") or ""),
                        domain=str(body.get("domain") or "general"),
                        triggers=str(body.get("triggers") or ""),
                    )
                    self._send_json({"ok": True, "item": rec, "items": list_playbooks(app_state.memory.db_path, 60)})
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/api/playbooks/use":
                raw_id = body.get("id") or (query.get("id") or [""])[0]
                if not str(raw_id).isdigit():
                    self._send_json({"ok": False, "error": "معرّف الوصفة غير صالح."}, 400)
                    return
                rec = increment_playbook_use(app_state.memory.db_path, int(raw_id))
                if not rec:
                    self._send_json({"ok": False, "error": "الوصفة غير موجودة."}, 404)
                    return
                self._send_json({"ok": True, "item": rec})
                return

            if path == "/api/memory/graph/scan":
                if not is_owner:
                    self._send_json({"ok": False, "error": "فحص خريطة المعرفة متاح للمالك فقط."}, 403)
                    return
                self._send_json(scan_knowledge_graph(app_state.memory, app_state.memory.db_path))
                return

            if path == "/api/memory/graph/context":
                if not is_owner:
                    self._send_json({"ok": False, "error": "تعديل سياق التعارض متاح للمالك فقط."}, 403)
                    return
                raw_rid = body.get("id")
                if not str(raw_rid or "").isdigit():
                    self._send_json({"ok": False, "error": "معرّف الرابط غير صالح."}, 400)
                    return
                updated = set_relation_context(app_state.memory.db_path, int(raw_rid), str(body.get("context_note") or ""))
                self._send_json({"ok": bool(updated), "item": updated}, 200 if updated else 404)
                return

            if path == "/api/regression":
                if not is_owner:
                    self._send_json({"ok": False, "error": "إضافة اختبارات عدم التكرار متاحة للمالك فقط."}, 403)
                    return
                try:
                    item = save_regression_check(
                        app_state.memory.db_path,
                        str(body.get("title") or ""),
                        str(body.get("query") or ""),
                        str(body.get("must_contain") or ""),
                        str(body.get("must_not_contain") or ""),
                    )
                    self._send_json({"ok": True, "item": item, "items": list_regression_checks(app_state.memory.db_path, 60)})
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/api/regression/run":
                if not is_owner:
                    self._send_json({"ok": False, "error": "تشغيل اختبارات عدم التكرار متاح للمالك فقط."}, 403)
                    return
                self._send_json(run_regression_checks(app_state.memory.db_path, app_state.memory))
                return

            if path == "/api/voice/enroll":
                if not uid or uid in ("guest", "guest-widget"):
                    self._send_json({"ok": False, "error": "سجّل دخولك الأول عشان تسجّل بصمة صوتك على حسابك."}, 403)
                    return
                try:
                    feats = body.get("features")
                    if not feats and body.get("wav_b64"):
                        feats = extract_wav_features(base64.b64decode(str(body["wav_b64"]), validate=True))
                    if not isinstance(feats, dict):
                        self._send_json({"ok": False, "error": "أرسل features أو wav_b64."}, 400)
                        return
                    rec = app_state.voice.enroll(
                        feats,
                        mood=_zimil_auto_voice_mood(body.get("mood"), feats),
                        label=str(body.get("label") or ""),
                        owner_id=uid,
                    )
                    _zimil_voiceprint_maybe_notify(app_state, uid)
                    self._send_json({"ok": True, "item": rec, "samples": app_state.voice.list_samples(uid), "voice_learning": app_state.voice.learning_status(uid)})
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/api/voice/verify":
                try:
                    feats = body.get("features")
                    if not feats and body.get("wav_b64"):
                        feats = extract_wav_features(base64.b64decode(str(body["wav_b64"]), validate=True))
                    if not isinstance(feats, dict):
                        self._send_json({"ok": False, "error": "أرسل features أو wav_b64."}, 400)
                        return
                    self._send_json(app_state.voice.verify(feats, owner_id=uid))
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/api/voice/lock":
                if not uid or uid in ("guest", "guest-widget"):
                    self._send_json({"ok": False, "error": "سجّل دخولك الأول عشان تفعّل قفل بصمة صوتك على حسابك."}, 403)
                    return
                thr = body.get("threshold")
                st_v = app_state.voice.set_lock(
                    enabled=bool(body.get("enabled", False)),
                    threshold=float(thr) if thr is not None else None,
                    owner_id=uid,
                )
                self._send_json({"ok": True, "settings": st_v})
                return

            if path == "/api/voice/approve":
                if not uid or uid in ("guest", "guest-widget"):
                    self._send_json({"ok": False, "error": "سجّل دخولك الأول لتفعيل بصمة صوتك."}, 403)
                    return
                self._send_json({"ok": True, "settings": app_state.voice.approve(owner_id=uid)})
                return

            if path == "/api/digest-reports":
                # Record 32e: periodic project digest reports — owner only.
                if not is_owner:
                    self._send_json({"ok": False, "error": "تقارير المشروع للمالك فقط."}, 403)
                    return
                _act = str(body.get("action") or "list")
                try:
                    if _act == "list":
                        _reps = app_state.digests.list_reports(limit=30) if app_state.digests else []
                        _sched = app_state.digests.get_schedule() if app_state.digests else {}
                        _pend = app_state.digests.pending_count() if app_state.digests else 0
                        self._send_json({"ok": True, "reports": _reps, "schedule": _sched, "pending": _pend})
                    elif _act == "hide":
                        _row = app_state.digests.hide_report(int(body.get("id") or 0)) if app_state.digests else None
                        # Record 32f: archiving — a reviewed report becomes a dated memory lesson.
                        if _row and _row.get("id"):
                            try:
                                _lp = digest_lesson_payload(_row)
                                app_state.memory.save_lesson(
                                    kind=_lp["kind"],
                                    title=_lp["title"],
                                    root_cause=_lp["root_cause"],
                                    fix=_lp["fix"],
                                    status="verified",
                                    source_model="system",
                                    tags=_lp["tags"],
                                    plain_summary=_lp["plain_summary"],
                                )
                            except Exception:
                                pass
                        self._send_json({"ok": bool(_row and _row.get("id")), "report": _row})
                    elif _act == "schedule":
                        _sch = app_state.digests.set_schedule(
                            interval_days=body.get("interval_days"),
                            hour=body.get("hour"),
                            minute=body.get("minute"),
                            next_due=body.get("next_due"),
                        )
                        self._send_json({"ok": True, "schedule": _sch})
                    elif _act == "generate_now":
                        _row2 = app_state.digest_scheduler.generate_now("manual") if app_state.digest_scheduler else None
                        self._send_json({"ok": bool(_row2), "report": _row2})
                    else:
                        self._send_json({"ok": False, "error": "إجراء غير معروف."}, 400)
                except ValueError as _ve:
                    self._send_json({"ok": False, "error": str(_ve)}, 400)
                except Exception as _ex:
                    self._send_json({"ok": False, "error": f"تعذر تنفيذ طلب التقرير: {sanitize_output(str(_ex))[:160]}"}, 400)
                return

            if path == "/api/rules":
                # Record 32: owner standing rules (rules office) — owner only.
                if not is_owner:
                    self._send_json({"ok": False, "error": "مكان القواعد للمالك فقط."}, 403)
                    return
                _act = str(body.get("action") or "list")
                try:
                    if _act == "create":
                        _r = app_state.rules.create(
                            str(body.get("body") or ""),
                            title=str(body.get("title") or ""),
                            category=str(body.get("category") or ""),
                            applies_to=str(body.get("applies_to") or "all"),
                            audience=str(body.get("audience") or "owner"),
                        )
                        self._send_json({"ok": True, "rule": _r})
                    elif _act == "update":
                        _r = app_state.rules.update(
                            int(body.get("id") or 0),
                            title=body.get("title"),
                            body=body.get("body"),
                            category=body.get("category"),
                            applies_to=body.get("applies_to"),
                            audience=body.get("audience"),
                        )
                        self._send_json({"ok": bool(_r), "rule": _r})
                    elif _act == "delete":
                        _r = app_state.rules.delete(int(body.get("id") or 0))
                        self._send_json({"ok": bool(_r)})
                    elif _act == "audit":
                        _rule = app_state.rules.get(int(body.get("id") or 0))
                        if not _rule:
                            self._send_json({"ok": False, "error": "القاعدة مش موجودة."}, 404)
                        else:
                            self._send_json({"ok": True, "rule": _rule, "evaluation": evaluate_rule_quality(_rule)})
                    elif _act == "reaffirm":
                        # Record 35: «خلّي زميل يحفظها تاني» — re-teach the rule into
                        # verified memory so it is re-memorized with its evaluation.
                        _rule = app_state.rules.get(int(body.get("id") or 0))
                        if not _rule:
                            self._send_json({"ok": False, "error": "القاعدة مش موجودة."}, 404)
                        else:
                            _ev = evaluate_rule_quality(_rule)
                            # Record 39: advance the 7x attestation counter
                            # (resets automatically on any content edit).
                            _rule_after = app_state.rules.reaffirm(int(body.get("id") or 0)) or _rule
                            _ev["attest_count"] = int(_rule_after.get("attest_count") or 0)
                            _ev["attest_done"] = int(_rule_after.get("attest_done") or 0)
                            _ev["attest_target"] = 7
                            app_state.memory.save_lesson(
                                kind="rule",
                                title=f"قاعدة مُعاد تأكيدها: {str(_rule.get('title') or '')[:90]}",
                                root_cause="أعاد المالك تأكيد القاعدة من مكتب القواعد — زميل يعيد حفظها وتثبيتها في ذاكرته الموثقة.",
                                fix=str(_rule.get("body") or "")[:800],
                                status="verified",
                                source_model="owner_reaffirm",
                                confidence=max(0.5, min(1.0, float(_ev.get("confidence_pct") or 70) / 100.0)),
                                evidence=f"rule:{_rule.get('id')}",
                                tags=f"rule-reaffirm,{_rule.get('category') or ''}",
                                plain_summary=str(_rule.get("body") or "")[:300],
                            )
                            self._send_json({"ok": True, "evaluation": _ev})
                    elif _act == "suggest":
                        self._send_json({"ok": True, "category": suggest_category(str(body.get("body") or ""))})
                    else:
                        self._send_json({"ok": True, "grouped": app_state.rules.list_grouped(), "categories": RULE_CATEGORIES})
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/api/reports/create":
                # Record 32: any logged-in user can flag a problem on a reply.
                if not uid or uid in ("guest", "guest-widget"):
                    self._send_json({"ok": False, "error": "سجّل دخولك الأول عشان تبعت بلاغ."}, 403)
                    return
                _media_in = body.get("media") or []
                if not isinstance(_media_in, list):
                    _media_in = []
                _rep = app_state.reports.create(
                    user_id=uid,
                    username=str(body.get("username") or uid)[:60],
                    chat_id=str(body.get("chat_id") or ""),
                    reply_excerpt=str(body.get("reply_excerpt") or ""),
                    note=str(body.get("note") or ""),
                )
                _exts = {
                    "image": {".jpg", ".jpeg", ".png", ".webp", ".gif"},
                    "video": {".mp4", ".webm", ".mov"},
                    "audio": {".webm", ".ogg", ".mp4", ".mp3", ".wav", ".m4a"},
                }
                _saved = []
                for _i, _m in enumerate(_media_in[:6]):
                    if not isinstance(_m, dict):
                        continue
                    _kind = str(_m.get("kind") or "image")
                    if _kind not in _exts:
                        continue
                    _oname = Path(str(_m.get("name") or f"file{_i}")).name
                    _ext = Path(_oname).suffix.lower()
                    if _ext not in _exts[_kind]:
                        continue
                    _b64 = str(_m.get("b64") or "")
                    if _b64.startswith("data:") and "," in _b64:
                        _b64 = _b64.split(",", 1)[1]
                    try:
                        _raw = base64.b64decode(_b64, validate=False)
                    except Exception:
                        continue
                    if not _raw or len(_raw) > 25 * 1024 * 1024:
                        continue
                    _dest = app_state.reports.report_dir(_rep["id"]) / f"{_i}{_ext}"
                    _dest.write_bytes(_raw)
                    _saved.append({"kind": _kind, "name": _dest.name, "orig_name": _oname[:80], "size": len(_raw)})
                if _saved:
                    app_state.reports.set_media(_rep["id"], _saved)
                self._send_json({"ok": True, "report": app_state.reports.get(_rep["id"])})
                return

            if path == "/api/reports/list":
                if not is_owner:
                    self._send_json({"ok": False, "error": "شكاوى المستخدمين للمالك فقط."}, 403)
                    return
                self._send_json({"ok": True, "reports": app_state.reports.list_reports(limit=100)})
                return

            if path == "/api/owner/corrections":
                # Record 32: owner fixes ZimiL's mistake from anywhere — saved as a lesson.
                # Record 32b: owner may attach screenshot/photo/video showing the error.
                if not is_owner:
                    self._send_json({"ok": False, "error": "تصحيح زميل متاح للمالك فقط."}, 403)
                    return
                _corr = str(body.get("correction") or "").strip()
                _media_in = body.get("media") or []
                if not isinstance(_media_in, list):
                    _media_in = []
                if len(_corr) < 3 and not _media_in:
                    self._send_json({"ok": False, "error": "اكتب التصحيح الأول أو ارفق صورة/فيديو الغلط."}, 400)
                    return
                _saved_names = []
                if _media_in:
                    _cdir = Path(config.BASE_DIR) / "data" / "corrections" / str(int(time.time()))
                    _cdir.mkdir(parents=True, exist_ok=True)
                    _exts = {
                        "image": {".jpg", ".jpeg", ".png", ".webp", ".gif"},
                        "video": {".mp4", ".webm", ".mov"},
                        "audio": {".webm", ".ogg", ".mp4", ".mp3", ".wav", ".m4a"},
                    }
                    for _i, _m in enumerate(_media_in[:6]):
                        if not isinstance(_m, dict):
                            continue
                        _kind = str(_m.get("kind") or "image")
                        if _kind not in _exts:
                            continue
                        _oname = Path(str(_m.get("name") or f"file{_i}")).name
                        _ext = Path(_oname).suffix.lower()
                        if _ext not in _exts[_kind]:
                            continue
                        _b64 = str(_m.get("b64") or "")
                        if _b64.startswith("data:") and "," in _b64:
                            _b64 = _b64.split(",", 1)[1]
                        try:
                            _raw = base64.b64decode(_b64, validate=False)
                        except Exception:
                            continue
                        if not _raw or len(_raw) > 25 * 1024 * 1024:
                            continue
                        _dest = _cdir / f"{_i}{_ext}"
                        _dest.write_bytes(_raw)
                        _saved_names.append(f"{_dest.name} ({_oname[:40]})")
                _fix = _corr[:2000]
                if _saved_names:
                    _fix = (_fix + "\n[مرفقات توضح الغلط محفوظة في: " + ", ".join(_saved_names) + "]").strip()
                try:
                    app_state.router.memory.save_lesson(
                        kind="correction",
                        title="تصحيح المالك على رد زميل",
                        root_cause=f"رد سابق: {str(body.get('original') or '')[:300]}",
                        fix=_fix or "انظر مرفقات الغلط المحفوظة.",
                        status="verified",
                        source_model="owner",
                        tags="owner-correction",
                    )
                    self._send_json({"ok": True, "message": "✅ اتحفظ التصحيح كدرس — زميل هيتعلم منه"})
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 500)
                return

            if path == "/api/tools/proposals":
                # Record 32: proposed tools with approval-gated self-install — owner only.
                if not is_owner:
                    self._send_json({"ok": False, "error": "اقتراحات الأدوات للمالك فقط."}, 403)
                    return
                _act = str(body.get("action") or "list")
                try:
                    if _act == "create":
                        _fields = {
                            k: body.get(k)
                            for k in ("name", "title_ar", "purpose_ar", "why_ar", "strength_pct", "kind", "source_url", "install_cmd", "probe", "trust_ar")
                            if body.get(k) is not None
                        }
                        _p = app_state.tool_proposals.create(**_fields)
                        self._send_json({"ok": True, "proposal": _p})
                    elif _act == "install":
                        _prop = app_state.tool_proposals.get(int(body.get("id") or 0))
                        if not _prop:
                            self._send_json({"ok": False, "error": "الاقتراح مش موجود."}, 404)
                            return
                        _updated = install_proposal(
                            app_state.tool_proposals,
                            _prop,
                            tools_dir=Path(config.BASE_DIR) / "data" / "tools",
                        )
                        self._send_json({"ok": bool(_updated and _updated.get("status") == "installed"), "proposal": _updated})
                    else:
                        self._send_json({"ok": True, "proposals": app_state.tool_proposals.list_proposals(), "trusted_note": TRUSTED_SOURCES_NOTE})
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 500)
                return

            if path == "/api/owner/notify":
                # Record 32b: ZiMiL's proactive pings to the owner — owner only.
                if not is_owner:
                    self._send_json({"ok": False, "error": "تنبيهات زميل للمالك فقط."}, 403)
                    return
                _act = str(body.get("action") or "list")
                try:
                    if _act == "create":
                        _n = app_state.notify.create(
                            title=str(body.get("title") or ""),
                            body=str(body.get("body") or ""),
                            kind=str(body.get("kind") or "ask"),
                            chat_id=str(body.get("chat_id") or ""),
                        )
                        self._send_json({"ok": True, "notification": _n, "pending": app_state.notify.pending_count()})
                    elif _act == "resolve":
                        _n = app_state.notify.resolve(int(body.get("id") or 0))
                        self._send_json({"ok": bool(_n), "notification": _n, "pending": app_state.notify.pending_count()})
                    else:
                        self._send_json({"ok": True, "items": app_state.notify.list_items(limit=50), "pending": app_state.notify.pending_count()})
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 500)
                return

            if path == "/api/owner/sandbox-credentials":
                # Record 39: ephemeral sandbox credentials — owner only.
                # Actions: list (no secrets ever) / set (supply secret for a
                # pending request) / wipe (destroy without using).
                if not is_owner:
                    self._send_json({"ok": False, "error": "أسرار صناديق الرمل للمالك فقط."}, 403)
                    return
                from zimil.ops.sandbox_profiles import (
                    list_profiles as _sb_profiles,
                    public_requests as _sb_requests,
                    set_credential as _sb_set,
                    wipe_credential as _sb_wipe,
                )

                _act = str(body.get("action") or "list")
                try:
                    if _act == "set":
                        _ok = _sb_set(str(body.get("request_id") or ""), str(body.get("secret") or ""))
                        self._send_json({"ok": _ok, "message": "اتخزن مؤقتاً وهيُستخدم مرة واحدة في المعمل ثم يُمحى كاملاً." if _ok else "الطلب مش موجود أو حالته مش pending."})
                    elif _act == "wipe":
                        _ok = _sb_wipe(str(body.get("request_id") or ""))
                        self._send_json({"ok": _ok})
                    else:
                        self._send_json({"ok": True, "requests": _sb_requests(), "profiles": _sb_profiles()})
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 500)
                return

            if path == "/api/chat/stop":
                # Record 32c: stop the running generation in this chat (handler checkpoints it).
                _cid = str(body.get("chat_id") or "").strip()
                if not _cid:
                    _act = app_state.chats.get_active_chat(uid, urole)
                    _cid = str(_act.get("id") or "")
                _ok = app_state.request_stop(_cid)
                self._send_json({"ok": _ok, "message": "⏹ اتوقف عند أقرب نقطة آمنة واتحفظ مكان المهمة — كمّل في أي وقت" if _ok else "مفيش توليد شغال في الشات ده دلوقتي."})
                return

            if path == "/api/chat/resume":
                # Record 32c: resume a paused task from its checkpoint, folding in any new instruction.
                _cid = str(body.get("chat_id") or "").strip()
                if not _cid:
                    _act = app_state.chats.get_active_chat(uid, urole)
                    _cid = str(_act.get("id") or "")
                _cp = app_state.checkpoints.get_active(_cid)
                if not _cp:
                    self._send_json({"ok": False, "error": "مفيش مهمة واقفة في الشات ده دلوقتي."}, 404)
                    return
                _instr = str(body.get("instruction") or "").strip()
                _visible = "▶️ كمّل المهمة من مكان ما وقفت" + (f" — {_instr}" if _instr else "")
                app_state.chats.append_message("user", _visible, chat_id=_cid, user_id=uid, user_role=urole)
                _max_hist = int(app_state.runtime_cfg.get().get("max_history") or 20)
                _win = app_state.chats.get_context_window(_max_hist, chat_id=_cid, user_id=uid, user_role=urole)
                _win = [
                    {"role": "user", "content": build_continuation_prompt(_cp, _instr or "كمّل")},
                    {"role": "model", "content": "حاضر — هكمل المهمة من مكان ما وقفت بالظبط من غير ما أعيد اللي اتعمل."},
                    *_win,
                ]
                try:
                    _repo_now, _ = app_state.chats.get_chat_repo(_cid, uid, urole)
                except Exception:
                    _repo_now = ""
                _steps_acc3: list[dict[str, Any]] = []

                def _collect3(_ev2: str, _pl2: Any) -> None:
                    if _ev2 == "step" and isinstance(_pl2, dict):
                        _steps_acc3.append(_pl2)

                _rctx = app_state.tool_context(
                    allow_write=is_owner,
                    chat_id=_cid,
                    session_repo=str(_repo_now or ""),
                    user_id=uid,
                    user_role=urole,
                    event_cb=_collect3,
                    assistant_name=app_state.auth.assistant_name(uid),
                )
                _ev3 = app_state._begin_gen(_cid)
                try:
                    _rctx.cancel_event = _ev3
                except Exception:
                    pass
                try:
                    _res = app_state.router.generate(_win, _visible, _rctx)
                    _meta = _meta_from_result(_res)
                    app_state.chats.append_message("model", _res["reply"], meta=_meta, chat_id=_cid, user_id=uid, user_role=urole)
                    app_state.checkpoints.clear(_cid)
                    self._send_json({"ok": True, "reply": _res["reply"], "meta": _meta, "active_id": _cid})
                except GenerationStopped:
                    app_state.checkpoints.save(chat_id=_cid, user_id=uid, prompt=str(_cp.get("prompt") or _visible), steps=_steps_acc3, note="أوقفها المستخدم أثناء الاستئناف", status="paused")
                    _pt = "⏸️ وقفت تاني أثناء الاستئناف واتحفظ مكانها — تقدر تكملها تاني في أي وقت."
                    app_state.chats.append_message("model", _pt, meta={"stopped": True}, chat_id=_cid, user_id=uid, user_role=urole)
                    self._send_json({"ok": False, "stopped": True, "reply": _pt, "active_id": _cid})
                except Exception as exc:
                    app_state.checkpoints.save(chat_id=_cid, user_id=uid, prompt=str(_cp.get("prompt") or _visible), steps=_steps_acc3, note=f"انقطع الاتصال أثناء الاستئناف: {str(exc)[:140]}", status="paused")
                    _pt = "⏸️ حصل انقطاع أثناء الاستئناف فاتحفظ مكانها تاني — كمّل تاني في أي وقت."
                    app_state.chats.append_message("model", _pt, meta={"stopped": True}, chat_id=_cid, user_id=uid, user_role=urole)
                    self._send_json({"ok": False, "stopped": True, "reply": _pt, "active_id": _cid})
                finally:
                    app_state._end_gen(_cid, _ev3)
                return

            if path == "/api/tools/install_catalog":
                # Record 32b: install a lifecycle-catalog tool from INSIDE ZiMiL — the tap IS the approval.
                if not is_owner:
                    self._send_json({"ok": False, "error": "تثبيت الأدوات من الكتالوج للمالك فقط."}, 403)
                    return
                try:
                    from zimil.studio.tool_catalog import build_catalog as _bc

                    _tid = str(body.get("tool_id") or body.get("id") or "").strip()
                    _cat = _bc(app_state.registry.list_tools())
                    _entry = None
                    for _e in (_cat.get("available") or []):
                        if str(_e.get("id") or "") == _tid:
                            _entry = _e
                            break
                    if not _entry:
                        self._send_json({"ok": False, "error": "الأداة مش في قائمة المتاح للتثبيت (يمكن تكون مثبّتة خلاص)."}, 404)
                        return
                    _prop = app_state.tool_proposals.create(**catalog_install_fields(_entry))
                    _updated = install_proposal(app_state.tool_proposals, _prop, tools_dir=Path(config.BASE_DIR) / "data" / "tools")
                    self._send_json({
                        "ok": bool(_updated and _updated.get("status") == "installed"),
                        "proposal": _updated,
                        "catalog": _bc(app_state.registry.list_tools()),
                        "trusted_note": TRUSTED_SOURCES_NOTE,
                    })
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 500)
                return

            if path == "/api/reports/review":
                # Record 32b: ZiMiL himself reviews a user report WITH its media, then
                # presents understanding + fix options and waits for «تمام اشتغل».
                if not is_owner:
                    self._send_json({"ok": False, "error": "مراجعة الشكاوى للمالك فقط."}, 403)
                    return
                _rep = app_state.reports.get(int(body.get("id") or 0))
                if not _rep:
                    self._send_json({"ok": False, "error": "البلاغ مش موجود."}, 404)
                    return
                _rdir = app_state.reports.report_dir(int(_rep["id"]))
                _inv: list[str] = []
                _vision_parts: list[str] = []
                _mimes = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp", ".gif": "image/gif", ".mp4": "video/mp4", ".webm": "video/webm", ".mov": "video/quicktime"}
                for _m in (_rep.get("media") or []):
                    if not isinstance(_m, dict):
                        continue
                    _fname = Path(str(_m.get("name") or "")).name
                    _shown = str(_m.get("orig_name") or _fname or "ملف")
                    _media_path = _rdir / _fname
                    if _fname and _media_path.is_file():
                        _inv.append(f"{_m.get('kind')}: {_shown} ({_m.get('size')} بايت)")
                        _cap = 4_000_000 if str(_m.get("kind")) == "video" else 2_000_000
                        if str(_m.get("kind")) in ("image", "video") and len(_vision_parts) < 2 and _media_path.stat().st_size <= _cap:
                            try:
                                from zimil.providers.providers_extra import analyze_media_gemini

                                _ans = analyze_media_gemini(
                                    "ده مرفق في شكوى مستخدم على رد ذكاء اصطناعي. صِف بدقة بالعربية: إيه اللي ظاهر، وفين الغلط أو المشكلة بالظبط؟",
                                    media_b64=base64.b64encode(_media_path.read_bytes()).decode("ascii"),
                                    mime_type=_mimes.get(_media_path.suffix.lower(), "image/jpeg"),
                                )
                                _txt = ""
                                if isinstance(_ans, dict):
                                    _txt = str(_ans.get("text") or _ans.get("answer") or _ans.get("reply") or "")
                                    if not _txt and _ans.get("ok") is False:
                                        _txt = ""
                                if _txt.strip():
                                    _vision_parts.append(f"[تحليل مرفق {_shown}]\n{_txt.strip()[:1500]}")
                            except Exception:
                                pass
                    else:
                        _inv.append(f"{_m.get('kind')}: {_shown} (الملف مش موجود على الجهاز)")
                _rprompt = (
                    "🚩 راجِع شكوى مستخدم على أحد ردودك — بالملفات والمرفقات — وبعدين اعرض فهمك وحلّك، واستنى «تمام اشتغل» من المالك قبل أي تعديل.\n"
                    f"المستخدم: {str(_rep.get('username') or _rep.get('user_id') or 'مستخدم')} (بلاغ رقم {_rep['id']})\n"
                    f"ملاحظة المستخدم: {str(_rep.get('note') or '—')}\n"
                    f"مقتطف الرد اللي اعترض عليه: {str(_rep.get('reply_excerpt') or '—')[:600]}\n"
                    f"المرفقات: {('; '.join(_inv) if _inv else 'مفيش مرفقات')}\n"
                    + (("\n".join(_vision_parts) + "\n") if _vision_parts else "")
                    + "راجِع كويس وقول بالترتيب: ١) فهمت إيه من الشكوى والمرفقات؟ ٢) المشكلة فين بالظبط وحصلت ليه؟ "
                    "٣) هنعدّل إيه وفين بالظبط؟ ٤) لو فيه أكتر من حل اعرضهم، واقترح من عندك الحل الأضمن والأذكى لو فيه فكرة أحسن. "
                    "٥) لو محتاجين أداة جديدة (من GitHub أو منصة موثوقة) قولّي اسمها ودرجة ثقتها وقوتها وطريقة تثبيتها — ومتثبّتش حاجة غير بعد موافقة المالك."
                )
                try:
                    _thread = "owner-private-reports"
                    _payload = app_state.chats.summary_payload(uid, urole)
                    if _thread not in {c["id"] for c in (_payload.get("chats") or [])}:
                        app_state.chats.create_chat("🚩 مراجعة الشكاوى", user_id=uid, user_role=urole, chat_id=_thread)
                    app_state.chats.append_message("user", _rprompt, chat_id=_thread, user_id=uid, user_role=urole)
                    _max_hist = int(app_state.runtime_cfg.get().get("max_history") or 20)
                    _win = app_state.chats.get_context_window(_max_hist, chat_id=_thread, user_id=uid, user_role=urole)
                    _rctx = app_state.tool_context(
                        allow_write=True,
                        chat_id=_thread,
                        user_id=uid,
                        user_role=urole,
                        assistant_name=app_state.auth.assistant_name(uid),
                    )
                    _res = app_state.router.generate(_win, _rprompt, _rctx)
                    _meta = _meta_from_result(_res)
                    app_state.chats.append_message("model", _res["reply"], meta=_meta, chat_id=_thread, user_id=uid, user_role=urole)
                    self._send_json({"ok": True, "reply": _res["reply"], "chat_id": _thread})
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 500)
                return

            if path == "/api/tools/catalog":
                # Record 31: full tool lifecycle belongs to the owner's bridge.
                if not is_owner:
                    self._send_json({"ok": False, "error": "كتالوج الأدوات الكامل متاح للمالك فقط."}, 403)
                    return
                try:
                    from zimil.studio.tool_catalog import build_catalog

                    self._send_json({"ok": True, "catalog": build_catalog(app_state.registry.list_tools())})
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 500)
                return

            if path == "/api/agents/attempt":
                if not is_owner:
                    self._send_json({"ok": False, "error": "تسجيل تقييم الوكلاء متاح للمالك فقط."}, 403)
                    return
                res_a = record_agent_attempt(
                    app_state.memory.db_path,
                    str(body.get("agent_id") or "captain"),
                    bool(body.get("ok_first_try", True)),
                    int(body.get("attempts") or 1),
                    str(body.get("task_kind") or "general"),
                )
                self._send_json(res_a)
                return

            if path == "/api/drift/scan":
                days = int(body.get("days") or 14)
                self._send_json(check_memory_drift(app_state.memory, max_age_days=days))
                return

            if path == "/api/docs":
                if not is_owner:
                    self._send_json({"ok": False, "error": "فهرسة الملفات الشخصية متاحة للمالك فقط."}, 403)
                    return
                try:
                    res_d = index_personal_doc(app_state.memory.db_path, str(body.get("doc_name") or ""), str(body.get("content") or ""))
                    self._send_json({**res_d, "items": list_personal_docs(app_state.memory.db_path)})
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/api/docs/ask":
                self._send_json(ask_personal_docs(app_state.memory.db_path, str(body.get("query") or "")))
                return

            if path == "/api/routines":
                if not is_owner:
                    self._send_json({"ok": False, "error": "إضافة البروتوكولات متاحة للمالك فقط."}, 403)
                    return
                try:
                    it = save_routine(app_state.memory.db_path, str(body.get("title") or ""), str(body.get("action_kind") or "health_full"), str(body.get("schedule_hint") or "أسبوعي"))
                    self._send_json({"ok": True, "item": it, "items": list_routines(app_state.memory.db_path)})
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/api/routines/run":
                if not is_owner:
                    self._send_json({"ok": False, "error": "تشغيل البروتوكولات متاح للمالك فقط."}, 403)
                    return
                raw_id = body.get("id")
                if not str(raw_id or "").isdigit():
                    self._send_json({"ok": False, "error": "معرّف غير صالح."}, 400)
                    return
                ran = run_routine(app_state.memory.db_path, app_state.memory, int(raw_id))
                self._send_json(ran or {"ok": False, "error": "البروتوكول غير موجود."}, 200 if ran else 404)
                return

            if path == "/api/digest/telegram/send":
                if not is_owner:
                    self._send_json({"ok": False, "error": "إرسال الملخص متاح للمالك فقط."}, 403)
                    return
                self._send_json(send_telegram_digest(app_state.memory, app_state.memory.db_path))
                return

            if path == "/api/arena/compare":
                try:
                    self._send_json(run_arena_compare(str(body.get("prompt") or ""), app_state.router, user_id=uid))
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if handle_hub_post(self, app_state, path, body, uid, is_owner, session_key=getattr(self, "_zimil_session_key", "")):
                return

            if path == "/api/notes":
                if not is_owner:
                    self._send_json({"ok": False, "error": "الملاحظات متاحة للمالك فقط."}, 403)
                    return
                try:
                    nitem = add_note(app_state.memory.db_path, uid, str(body.get("content") or ""), title=str(body.get("title") or ""))
                    self._send_json({"ok": True, "item": nitem, "items": list_notes(app_state.memory.db_path, owner_id=uid)})
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/api/tasks":
                if not is_owner:
                    self._send_json({"ok": False, "error": "المهام متاحة للمالك فقط."}, 403)
                    return
                try:
                    titem = add_task(app_state.memory.db_path, uid, str(body.get("title") or ""), due_hint=str(body.get("due_hint") or ""))
                    self._send_json({"ok": True, "item": titem, "items": list_tasks(app_state.memory.db_path, owner_id=uid)})
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/api/tasks/toggle":
                if not is_owner:
                    self._send_json({"ok": False, "error": "المهام متاحة للمالك فقط."}, 403)
                    return
                raw_tid = str(body.get("id") or "")
                if not raw_tid.isdigit():
                    self._send_json({"ok": False, "error": "معرّف المهمة غير صالح."}, 400)
                    return
                done_val = body.get("done") if isinstance(body.get("done"), bool) else None
                tupdated = toggle_task(app_state.memory.db_path, uid, int(raw_tid), done=done_val)
                self._send_json({"ok": tupdated is not None, "item": tupdated, "items": list_tasks(app_state.memory.db_path, owner_id=uid)}, status=200 if tupdated else 404)
                return

            if path == "/api/media/video":
                prompt_v = str(body.get("prompt") or "").strip()
                dur_v = int(body.get("duration_sec") or 5)
                res_vid = generate_video_storyboard(prompt_v, out_dir=app_state.videos_dir, duration_sec=dur_v)
                self._send_json(res_vid, status=200 if res_vid.get("ok") else 400)
                return

            if path == "/api/skills/install":
                if not is_owner:
                    self._send_json({"ok": False, "error": "تثبيت المهارات متاح للمالك فقط."}, 403)
                    return
                from zimil.providers.providers_extra import inspect_and_install_github_skill, list_installed_skills
                repo_str = str(body.get("repo") or "").strip()
                res_sk = inspect_and_install_github_skill(repo_str, skills_dir=config.SKILLS_DIR)
                self._send_json({**res_sk, "installed": list_installed_skills(config.SKILLS_DIR)}, status=200 if res_sk.get("ok") else 400)
                return

            if path == "/api/skills/toggle":
                if not is_owner:
                    self._send_json({"ok": False, "error": "إدارة المهارات متاحة للمالك فقط."}, 403)
                    return
                from zimil.providers.providers_extra import list_installed_skills, set_skill_enabled
                ok_t = set_skill_enabled(str(body.get("id") or ""), bool(body.get("enabled", True)), skills_dir=config.SKILLS_DIR)
                self._send_json({"ok": ok_t, "installed": list_installed_skills(config.SKILLS_DIR)}, status=200 if ok_t else 404)
                return

            if path == "/api/skills/delete":
                if not is_owner:
                    self._send_json({"ok": False, "error": "حذف المهارات متاح للمالك فقط."}, 403)
                    return
                from zimil.providers.providers_extra import delete_installed_skill, list_installed_skills
                ok_d = delete_installed_skill(str(body.get("id") or ""), skills_dir=config.SKILLS_DIR)
                self._send_json({"ok": ok_d, "installed": list_installed_skills(config.SKILLS_DIR)}, status=200 if ok_d else 404)
                return

            if path == "/api/image/generate":
                from zimil.providers.providers_extra import generate_image_cloudflare
                prompt_img = str(body.get("prompt") or "").strip()
                if not prompt_img:
                    self._send_json({"ok": False, "error": "اكتب وصف الصورة المطلوبة أولاً."}, 400)
                    return
                try:
                    img_res = generate_image_cloudflare(prompt_img, out_dir=config.get_generated_dir())
                    self._send_json(img_res)
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 503)
                return

            if path == "/api/media/local":
                from tools.builtin import extract_document_bytes, extract_youtube_transcript, ocr_image_bytes_local

                mode = str(body.get("mode") or "").strip().lower()
                youtube_url = str(body.get("youtube_url") or "").strip()
                filename = str(body.get("filename") or "upload.txt").strip()
                data_b64 = str(body.get("data_b64") or "").strip()
                lang = str(body.get("lang") or "").strip()
                try:
                    if mode == "youtube" or (not data_b64 and youtube_url):
                        self._send_json(extract_youtube_transcript(youtube_url, lang=lang or "ar,en"))
                        return
                    if not data_b64:
                        self._send_json({"ok": False, "error": "ارفع صورة أو ملف PDF/DOCX/TXT أو الصق رابط YouTube."}, 400)
                        return
                    raw_bytes = base64.b64decode(data_b64, validate=True)
                    ext = Path(filename).suffix.lower()
                    if mode == "ocr" or (mode != "document" and ext in (".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif", ".tif", ".tiff")):
                        self._send_json(ocr_image_bytes_local(raw_bytes, lang=lang))
                        return
                    self._send_json(extract_document_bytes(filename, raw_bytes))
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)[:220]}, 400)
                return

            if path == "/api/media/analyze":
                from zimil.providers.providers_extra import analyze_media_gemini
                prompt_m = str(body.get("prompt") or "حلّل هذا المرفق بدقة وبالعربية.").strip()
                youtube_url = str(body.get("youtube_url") or "").strip()
                mime_type = str(body.get("mime_type") or "").strip()
                data_b64 = str(body.get("data_b64") or "").strip()
                try:
                    if youtube_url:
                        ans = analyze_media_gemini(prompt_m, youtube_url=youtube_url)
                    elif data_b64 and mime_type:
                        base64.b64decode(data_b64, validate=True)
                        ans = analyze_media_gemini(prompt_m, media_b64=data_b64, mime_type=mime_type)
                    else:
                        self._send_json({"ok": False, "error": "أرفق صورة/فيديو قصير أو رابط YouTube عام."}, 400)
                        return
                    self._send_json(ans)
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/api/user/connections":
                svc = str(body.get("service") or "").strip().lower()
                label = str(body.get("label") or "").strip()
                secret = str(body.get("token") or "").strip()
                meta = body.get("meta") if isinstance(body.get("meta"), dict) else {}
                saved = app_state.memory.save_user_connection(uid, svc, label=label, secret_value=secret, meta=meta)
                self._send_json({**saved, "items": app_state.memory.get_user_connections(uid)}, status=200 if saved.get("ok") else 400)
                return

            if path == "/api/github/pr":
                if not is_owner:
                    self._send_json({"ok": False, "error": "إنشاء Pull Request متاح للمالك فقط."}, 403)
                    return
                from tools.builtin import create_github_pr_safe
                try:
                    pr = create_github_pr_safe(
                        str(body.get("repo") or ""),
                        str(body.get("path") or ""),
                        str(body.get("content") or ""),
                        str(body.get("title") or ""),
                        str(body.get("summary") or ""),
                    )
                    self._send_json(pr)
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/api/tools/inspect":
                if not is_owner:
                    self._send_json({"ok": False, "error": "فحص الأدوات الخارجية متاح للمالك فقط."}, 403)
                    return
                from tools.builtin import inspect_github_plugin
                try:
                    report = inspect_github_plugin(str(body.get("repo") or ""))
                    self._send_json(report)
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/api/settings":
                try:
                    if not is_owner and any(k in body for k in ("system_directive", "auto_failover", "active_model", "auto_approve_audited_lessons")):
                        self._send_json({"error": "هذه الإعدادات متاحة للمالك فقط."}, 403)
                        return
                    patch = {}
                    for field in (
                        "thinking_level", "include_thoughts", "auto_failover", "auto_approve_audited_lessons", "max_history",
                        "voice_enabled", "active_model", "tts_model", "tts_voice", "tts_style",
                    ):
                        if field in body:
                            patch[field] = body[field]
                    if "github_repo" in body:
                        app_state.chats.set_chat_repo(str(body.get("github_repo") or ""), user_id=uid, user_role=urole)
                    if patch:
                        app_state.runtime_cfg.update(patch)
                    if "system_directive" in body:
                        if not is_owner:
                            self._send_json({"error": "تعديل التوجيه الأساسي مسموح للمالك فقط."}, 403)
                            return
                        config.save_system_directive(str(body["system_directive"] or ""))
                    cfg = app_state.runtime_cfg.get()
                    active_repo, active_branch = app_state.chats.get_chat_repo(None, uid, urole)
                    self._send_json(
                        {
                            "ok": True,
                            "active_model": cfg["active_model"],
                            "thinking_level": cfg["thinking_level"],
                            "include_thoughts": bool(cfg.get("include_thoughts", True)),
                            "auto_failover": bool(cfg.get("auto_failover", True)),
                            "auto_approve_audited_lessons": bool(cfg.get("auto_approve_audited_lessons", False)),
                            "max_history": int(cfg.get("max_history", 20)),
                            "voice_enabled": bool(cfg.get("voice_enabled", False)),
                            "tts_model": cfg.get("tts_model"),
                            "tts_voice": cfg.get("tts_voice"),
                            "tts_style": cfg.get("tts_style"),
                            "github_repo": active_repo,
                            "github_branch": active_branch,
                            "system_directive": config.load_system_directive(),
                        }
                    )
                except ValueError as exc:
                    self._send_json({"error": str(exc)}, 400)
                return

            # Record 37: owner's full self-inspection + security scan buttons.
            if path == "/api/self-inspect":
                if not is_owner:
                    self._send_json({"error": "فحص كود زميل نفسه متاح للمالك فقط."}, 403)
                    return
                from zimil.ops.inspect_security import run_self_inspect

                self._send_json(run_self_inspect())
                return

            # Record 38: safe cleanup after inspection (regenerable caches
            # only; source files are never touched automatically).
            if path == "/api/faults":
                # Record 38 faults place (owner-only): grouped by similar
                # use; a fix proceeds ONLY after the owner's approval here.
                if not is_owner:
                    self._send_json({"error": "مكان الأعطال متاح للمالك فقط."}, 403)
                    return
                from zimil.ops import faults as _faults

                _faction = str(body.get("action") or "list")
                if _faction == "list":
                    self._send_json(_faults.grouped_faults(status=str(body.get("status") or "") or None))
                elif _faction == "add":
                    self._send_json({"ok": True, "fault": _faults.add_fault(
                        kind=str(body.get("kind") or "system"),
                        title=str(body.get("title") or ""),
                        cause=str(body.get("cause") or ""),
                        solution=str(body.get("solution") or ""),
                        problem_pct=body.get("problem_pct"),
                        benefit_pct=body.get("benefit_pct"),
                        method=str(body.get("method") or ""),
                        links=body.get("links"),
                        group=str(body.get("group") or ""),
                    )})
                elif _faction == "propose":
                    _rec = _faults.propose_fix(str(body.get("fault_id") or ""), str(body.get("solution") or ""), str(body.get("method") or ""), body.get("links"))
                    self._send_json({"ok": _rec is not None, "fault": _rec}, 200 if _rec else 404)
                elif _faction == "approve":
                    _rec = _faults.approve_fault(str(body.get("fault_id") or ""))
                    self._send_json({"ok": _rec is not None, "fault": _rec}, 200 if _rec else 409)
                elif _faction == "fixed":
                    _rec = _faults.mark_fixed(str(body.get("fault_id") or ""))
                    self._send_json({"ok": _rec is not None, "fault": _rec}, 200 if _rec else 409)
                elif _faction == "dismiss":
                    _rec = _faults.dismiss_fault(str(body.get("fault_id") or ""))
                    self._send_json({"ok": _rec is not None, "fault": _rec}, 200 if _rec else 404)
                else:
                    self._send_json({"error": f"action غير معروف: {_faction}"}, 400)
                return

            if path == "/api/self-inspect/cleanup":
                if not is_owner:
                    self._send_json({"error": "تنظيف زميل نفسه متاح للمالك فقط."}, 403)
                    return
                from zimil.ops.inspect_security import run_cleanup

                self._send_json(run_cleanup(apply=bool(body.get("apply", True))))
                return

            if path == "/api/security/scan":
                if not is_owner:
                    self._send_json({"error": "الفحص الأمني متاح للمالك فقط."}, 403)
                    return
                from zimil.ops.inspect_security import run_security_scan

                _scan_res = run_security_scan(auto_fix=bool(body.get("auto_fix", True)))
                app_state._security_last_run = time.time()
                app_state._security_last_summary = {
                    "scanned_at": _scan_res.get("scanned_at"),
                    "counts": _scan_res.get("counts"),
                    "verdict": _scan_res.get("verdict"),
                    "auto_fixed": _scan_res.get("auto_fixed") or [],
                }
                self._send_json(_scan_res)
                return

            if path in ("/chat", "/chat/stream"):
                # Record 32: owner-private chat («أنا وزميلي» / rules) is owner-only.
                if str(body.get("chat_id") or "").startswith("owner-") and not is_owner:
                    self._send_json({"error": "شاشة «أنا وزميلي» وقواعد المالك خاصة بالمالك فقط."}, 403)
                    return
                prompt = str(body.get("prompt") or "").strip()
                # Record 37 (owner rule 18): hide any pasted key/token BEFORE
                # storage/routing; the reply carries an immediate warning.
                prompt, _secrets_found = _redact_pasted_secrets(prompt)
                # Record 38: a user correction is a learnable lesson — record
                # it (candidate, owner-auditable) before routing the reply.
                _record_user_correction(app_state, uid, prompt)
                if not prompt:
                    self._send_json({"error": "الرسالة فارغة."}, 400)
                    return
                if len(prompt) > 20000:
                    self._send_json({"error": "الرسالة أطول من الحد المسموح (20,000 حرف)."}, 400)
                    return

                active_chat = app_state.chats.get_active_chat(uid, urole)
                chat_id = active_chat["id"]
                session_repo = str(active_chat.get("github_repo") or "")

                app_state.chats.append_message("user", prompt, chat_id=chat_id, user_id=uid, user_role=urole)
                max_history = int(app_state.runtime_cfg.get().get("max_history") or 20)
                window = app_state.chats.get_context_window(max_history, chat_id=chat_id, user_id=uid, user_role=urole)
                _hints = [
                    h for h in (
                        format_style_directive(app_state.memory.db_path, uid),
                        format_shared_brain_hint(app_state.memory.db_path, prompt),
                    ) if h
                ]
                if _hints:
                    window = [
                        {"role": "user", "content": "\n\n".join(_hints)},
                        {"role": "model", "content": "حاضر — هلتزم بأسلوبك وهستعين بالمعرفة العامة الموثّقة لو ناسبت السؤال."},
                        *window,
                    ]

                # Record 32c: paused-task continuation — a new message while a task
                # is paused folds into it: resume from the checkpoint WITH the new
                # instruction applied (stop-then-redirect flow). Generation is
                # registered so /api/chat/stop can halt it at the nearest safe point.
                _cp_base_prompt = prompt
                _cp_active = app_state.checkpoints.get_active(chat_id)
                if _cp_active and str(_cp_active.get("status") or "") == "paused":
                    _cp_base_prompt = str(_cp_active.get("prompt") or prompt)
                    window = [
                        {"role": "user", "content": build_continuation_prompt(_cp_active, prompt)},
                        {"role": "model", "content": "حاضر — هكمل المهمة من مكان ما وقفت بالظبط وهطبق تعديلك الجديد معاها من غير ما أعيد اللي اتعمل."},
                        *window,
                    ]
                _gen_ev = app_state._begin_gen(chat_id)

                if path == "/chat":
                    _steps_acc: list[dict[str, Any]] = []

                    def _collect_step(_ev: str, _pl: Any) -> None:
                        if _ev == "step" and isinstance(_pl, dict):
                            _steps_acc.append(_pl)

                    ctx = app_state.tool_context(
                        allow_write=is_owner,
                        chat_id=chat_id,
                        session_repo=session_repo,
                        user_id=uid,
                        user_role=urole,
                        event_cb=_collect_step,
                        assistant_name=app_state.auth.assistant_name(uid),
                    )
                    try:
                        ctx.cancel_event = _gen_ev
                    except Exception:
                        pass
                    try:
                        res = app_state.router.generate(window, prompt, ctx)
                        if _secrets_found:
                            res = {**res, "reply": (res.get("reply") or "") + _KEY_WARNING_TEXT}
                        res = _lift_correction_marker(res)
                        meta = _meta_from_result(res)
                        app_state.chats.append_message("model", res["reply"], meta=meta, chat_id=chat_id, user_id=uid, user_role=urole)
                        app_state.checkpoints.clear(chat_id)
                        updated_repo, _ = app_state.chats.get_chat_repo(chat_id, uid, urole)
                        self._send_json(
                            {
                                "reply": res["reply"],
                                "meta": meta,
                                "active_id": chat_id,
                                "github_repo": updated_repo,
                            }
                        )
                    except GenerationStopped:
                        app_state.checkpoints.save(chat_id=chat_id, user_id=uid, prompt=_cp_base_prompt, steps=_steps_acc, note="أوقفها المستخدم", status="paused")
                        _ptext = "⏸️ وقفت المهمة وحفظت مكانها بالظبط — ابعت «كمّل» أو أي تعديل جديد وهكمل من مكان ما وقفت من غير ما أعيد اللي اتعمل."
                        app_state.chats.append_message("model", _ptext, meta={"stopped": True}, chat_id=chat_id, user_id=uid, user_role=urole)
                        self._send_json({"reply": _ptext, "meta": {"stopped": True}, "active_id": chat_id, "stopped": True})
                    except Exception as exc:
                        app_state.checkpoints.save(chat_id=chat_id, user_id=uid, prompt=_cp_base_prompt, steps=_steps_acc, note=f"انقطع الاتصال أثناء التنفيذ: {str(exc)[:140]}", status="paused")
                        _ptext = "⏸️ حصل انقطاع أثناء تنفيذ المهمة فحفظتها في مكانها بالظبط — لما ترجع ابعت «كمّل» وهكمل من نفس النقطة من غير مشاكل."
                        app_state.chats.append_message("model", _ptext, meta={"stopped": True}, chat_id=chat_id, user_id=uid, user_role=urole)
                        self._send_json({"reply": _ptext, "meta": {"stopped": True}, "active_id": chat_id, "stopped": True})
                    finally:
                        app_state._end_gen(chat_id, _gen_ev)
                    return

                # Server-Sent Events streaming endpoint (/chat/stream) with live step & thinking events
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Connection", "close")
                self.send_header("X-Accel-Buffering", "no")
                self._cors_headers()
                self._security_headers()
                self.end_headers()

                def _emit(event: str, payload: dict[str, Any]) -> bool:
                    packet = f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"
                    return self._safe_write(packet.encode("utf-8"))

                ctx = app_state.tool_context(
                    allow_write=is_owner,
                    chat_id=chat_id,
                    session_repo=session_repo,
                    user_id=uid,
                    user_role=urole,
                    event_cb=_emit,
                    assistant_name=app_state.auth.assistant_name(uid),
                )
                try:
                    ctx.cancel_event = _gen_ev
                except Exception:
                    pass
                _steps_acc2: list[dict[str, Any]] = []

                def _emit2(event: str, payload: dict[str, Any]) -> bool:
                    if event == "step" and isinstance(payload, dict):
                        _steps_acc2.append(payload)
                    return _emit(event, payload)

                try:
                    _emit("status", {"message": "جاري التحليل والتنفيذ..."})
                    res = app_state.router.generate(window, prompt, ctx, event_cb=_emit2)
                    if _secrets_found:
                        res = {**res, "reply": (res.get("reply") or "") + _KEY_WARNING_TEXT}
                    res = _lift_correction_marker(res)
                    meta = _meta_from_result(res)
                    # Record 32c/32d: persist BEFORE streaming so a net cut never
                    # loses a finished answer; emit voice segments in sync with
                    # the visible text when the client asked for voice.
                    app_state.chats.append_message("model", res["reply"], meta=meta, chat_id=chat_id, user_id=uid, user_role=urole)
                    app_state.checkpoints.clear(chat_id)
                    updated_repo, _ = app_state.chats.get_chat_repo(chat_id, uid, urole)
                    if res.get("thinking"):
                        if not _emit("thinking", {"text": res["thinking"]}):
                            return
                    _voice_on = bool(body.get("voice")) if isinstance(body, dict) else False
                    _segs = split_tts_segments(res["reply"]) if _voice_on else []
                    # Record 57 (owner approved): synthesize segment audio on the
                    # server AS segments complete (thread pool) and push tts_audio
                    # events (base64) beside tts_segment, so the client plays with
                    # no per-segment fetch round-trip. Any failure degrades silently
                    # to the client fetch path.
                    _aud_pool57 = None
                    _aud_futs57: dict[int, Any] = {}
                    _aud_text57: dict[int, str] = {}
                    _aud_next57 = 0
                    _aud_dead57 = False
                    if _voice_on and _segs:
                        try:
                            from concurrent.futures import ThreadPoolExecutor as _TPE57
                            _aud_pool57 = _TPE57(max_workers=3)
                        except Exception:
                            _aud_pool57 = None
                    def _synth57(_txt: str):
                        _t57 = (_txt or "").strip()
                        if not _t57:
                            return (b"", "")
                        _a57, _m57, _mt57 = synthesize_tts_gemini(text=_t57[:900])
                        return (_a57, _m57)
                    def _kick57(_sg: dict[str, Any]) -> None:
                        if _aud_pool57 is None or _aud_dead57:
                            return
                        _i57 = int(_sg.get("index", 0))
                        _aud_text57[_i57] = str(_sg.get("text") or "")
                        try:
                            _aud_futs57[_i57] = _aud_pool57.submit(_synth57, _aud_text57[_i57])
                        except Exception:
                            pass
                    def _drain57(wait: bool = False) -> bool:
                        nonlocal _aud_next57, _aud_dead57
                        if _aud_pool57 is None:
                            return True
                        while _aud_next57 in _aud_futs57 and not _aud_dead57:
                            _f57 = _aud_futs57[_aud_next57]
                            if not _f57.done():
                                if not wait:
                                    break
                                try:
                                    _f57.result()
                                except Exception:
                                    pass
                            _idx57 = _aud_next57
                            _aud_next57 += 1
                            _a57, _m57 = b"", ""
                            try:
                                _a57, _m57 = _aud_futs57.pop(_idx57).result()
                            except Exception:
                                _aud_futs57.pop(_idx57, None)
                            if _a57:
                                try:
                                    import base64 as _b64_57
                                    if not _emit("tts_audio", {"index": _idx57, "mime": _m57 or "audio/mpeg", "text": _aud_text57.get(_idx57, ""), "audio_b64": _b64_57.b64encode(_a57).decode("ascii")}):
                                        _aud_dead57 = True
                                        return False
                                except Exception:
                                    pass
                        return True
                    _seg_i = 0
                    _pos = 0
                    for piece in app_state.router.stream_chunks(res):
                        if not _emit("delta", {"text": piece}):
                            return
                        _pos += len(piece)
                        while _seg_i < len(_segs) and _segs[_seg_i]["end"] <= _pos:
                            _kick57(_segs[_seg_i])
                            if not _emit("tts_segment", _segs[_seg_i]):
                                return
                            _seg_i += 1
                        if not _drain57():
                            return
                    while _seg_i < len(_segs):
                        _kick57(_segs[_seg_i])
                        if not _emit("tts_segment", _segs[_seg_i]):
                            return
                        _seg_i += 1
                    if not _drain57(wait=True):
                        return
                    if _aud_pool57 is not None:
                        try:
                            _aud_pool57.shutdown(wait=False)
                        except Exception:
                            pass
                    _emit("done", {"reply": res["reply"], "meta": meta, "active_id": chat_id, "github_repo": updated_repo})
                except GenerationStopped:
                    app_state.checkpoints.save(chat_id=chat_id, user_id=uid, prompt=_cp_base_prompt, steps=_steps_acc2, note="أوقفها المستخدم", status="paused")
                    _ptext = "⏸️ وقفت المهمة وحفظت مكانها بالظبط — ابعت «كمّل» أو أي تعديل جديد وهكمل من مكان ما وقفت من غير ما أعيد اللي اتعمل."
                    app_state.chats.append_message("model", _ptext, meta={"stopped": True}, chat_id=chat_id, user_id=uid, user_role=urole)
                    _emit("stopped", {"reply": _ptext, "steps": _steps_acc2})
                except Exception as exc:
                    app_state.checkpoints.save(chat_id=chat_id, user_id=uid, prompt=_cp_base_prompt, steps=_steps_acc2, note=f"انقطع الاتصال أثناء التنفيذ: {str(exc)[:140]}", status="paused")
                    _ptext = "⏸️ حصل انقطاع أثناء تنفيذ المهمة فحفظتها في مكانها بالظبط — لما ترجع ابعت «كمّل» وهكمل من نفس النقطة من غير مشاكل."
                    app_state.chats.append_message("model", _ptext, meta={"stopped": True}, chat_id=chat_id, user_id=uid, user_role=urole)
                    _emit("stopped", {"reply": _ptext, "steps": _steps_acc2})
                finally:
                    app_state._end_gen(chat_id, _gen_ev)
                return

            self._send_json({"error": f"المسار غير موجود: {path}"}, 404)

        def do_DELETE(self) -> None:
            path, query = self._parsed_url()
            if self._cross_origin_blocked():
                return
            actor = self._resolve_actor()
            if not actor["authenticated"]:
                self._send_json({"error": "مطلوب تسجيل الدخول أولاً."}, 401)
                return
            is_owner = bool(actor["is_owner"])
            uid = str(actor["user_id"])

            if path == "/api/auth/users":
                if not is_owner:
                    self._send_json({"ok": False, "error": "متاح للمالك فقط."}, 403)
                    return
                uid_del = (query.get("id") or [""])[0].strip()
                deleted = app_state.auth.delete_user(uid_del)
                self._send_json({"ok": deleted, "users": app_state.auth.list_users()}, status=200 if deleted else 404)
                return

            if path == "/api/decisions":
                if not is_owner:
                    self._send_json({"ok": False, "error": "متاح للمالك فقط."}, 403)
                    return
                raw_id = (query.get("id") or [""])[0]
                if not raw_id.isdigit():
                    self._send_json({"ok": False, "error": "معرّف غير صالح."}, 400)
                    return
                deleted = app_state.memory.delete_decision(int(raw_id))
                self._send_json({"ok": deleted, "items": app_state.memory.list_decision_log(40)}, status=200 if deleted else 404)
                return

            if path == "/api/profile":
                fk = (query.get("key") or [""])[0].strip()
                deleted = app_state.memory.delete_profile_fact(uid, fk)
                self._send_json({"ok": deleted, "items": app_state.memory.get_user_profile(uid)}, status=200 if deleted else 404)
                return

            if path == "/api/playbooks":
                if not is_owner:
                    self._send_json({"ok": False, "error": "حذف الوصفات متاح للمالك فقط."}, 403)
                    return
                raw_id = (query.get("id") or [""])[0]
                if not raw_id.isdigit():
                    self._send_json({"error": "معرّف الوصفة غير صالح."}, 400)
                    return
                ok_del = delete_playbook(app_state.memory.db_path, int(raw_id))
                self._send_json({"ok": ok_del, "items": list_playbooks(app_state.memory.db_path, 60)}, status=200 if ok_del else 404)
                return

            if path == "/api/voice/sample":
                if not uid or uid in ("guest", "guest-widget"):
                    self._send_json({"ok": False, "error": "سجّل دخولك الأول عشان تحذف عينات صوتك."}, 403)
                    return
                raw_id = (query.get("id") or [""])[0]
                if not raw_id.isdigit():
                    self._send_json({"error": "معرّف غير صالح."}, 400)
                    return
                ok_del = app_state.voice.delete_sample(int(raw_id), owner_id=uid)
                self._send_json({"ok": ok_del, "samples": app_state.voice.list_samples(uid)}, status=200 if ok_del else 404)
                return

            if path == "/api/docs":
                if not is_owner:
                    self._send_json({"ok": False, "error": "متاح للمالك فقط."}, 403)
                    return
                dn = (query.get("name") or [""])[0]
                ok_del = delete_personal_doc(app_state.memory.db_path, dn)
                self._send_json({"ok": ok_del, "items": list_personal_docs(app_state.memory.db_path)}, status=200 if ok_del else 404)
                return

            if path == "/api/routines":
                if not is_owner:
                    self._send_json({"ok": False, "error": "متاح للمالك فقط."}, 403)
                    return
                raw_id = (query.get("id") or [""])[0]
                if not raw_id.isdigit():
                    self._send_json({"error": "معرّف غير صالح."}, 400)
                    return
                ok_del = delete_routine(app_state.memory.db_path, int(raw_id))
                self._send_json({"ok": ok_del, "items": list_routines(app_state.memory.db_path)}, status=200 if ok_del else 404)
                return

            if handle_hub_delete(self, app_state, path, query, uid, is_owner, session_key=getattr(self, "_zimil_session_key", "")):
                return

            if path == "/api/notes":
                if not is_owner:
                    self._send_json({"ok": False, "error": "متاح للمالك فقط."}, 403)
                    return
                raw_id = (query.get("id") or [""])[0]
                if not raw_id.isdigit():
                    self._send_json({"error": "معرّف غير صالح."}, 400)
                    return
                ok_del = delete_note(app_state.memory.db_path, uid, int(raw_id))
                self._send_json({"ok": ok_del, "items": list_notes(app_state.memory.db_path, owner_id=uid)}, status=200 if ok_del else 404)
                return

            if path == "/api/tasks":
                if not is_owner:
                    self._send_json({"ok": False, "error": "متاح للمالك فقط."}, 403)
                    return
                raw_id = (query.get("id") or [""])[0]
                if not raw_id.isdigit():
                    self._send_json({"error": "معرّف غير صالح."}, 400)
                    return
                ok_del = delete_task(app_state.memory.db_path, uid, int(raw_id))
                self._send_json({"ok": ok_del, "items": list_tasks(app_state.memory.db_path, owner_id=uid)}, status=200 if ok_del else 404)
                return

            if path == "/api/memory":
                if not is_owner:
                    self._send_json({"ok": False, "error": "حذف أو رفض الدروس متاح للمالك فقط."}, 403)
                    return
                raw_id = (query.get("id") or [""])[0]
                if not raw_id.isdigit():
                    self._send_json({"error": "معرّف الدرس غير صالح."}, 400)
                    return
                deleted = app_state.memory.delete_lesson(int(raw_id))
                self._send_json(
                    {"ok": deleted, "items": app_state.memory.list_lessons(40), "stats": app_state.memory.stats()},
                    status=200 if deleted else 404,
                )
                return
            self._send_json({"error": f"المسار غير موجود: {path}"}, 404)

    return DoozHandler


def create_server(
    host: str | None = None,
    port: int | None = None,
    data_dir: Path | None = None,
    load_env: bool = True,
) -> tuple[ThreadingHTTPServer, DoozAppState]:
    """Instantiate a configured ThreadingHTTPServer ready for run or testing."""
    app_state = DoozAppState(data_dir=data_dir, load_env=load_env)
    globals()["app_state"] = app_state  # Record 40: module-level helpers (digest voice) resolve state from here
    bind_host = host if host is not None else config.get_host()
    bind_port = port if port is not None else config.get_port()
    server = ThreadingHTTPServer((bind_host, bind_port), make_handler(app_state))
    server.daemon_threads = True
    return server, app_state


def main() -> None:
    server, state = create_server()
    host, port = server.server_address[:2]
    mode_label = "الذكاء الاصطناعي الحي" if config.has_live_provider() else "وضع المعاينة المحلي (بدون مفتاح API)"
    auth_label = "حسابات مالك/مستخدمين" if state.auth.has_owner() else ("رمز دخول مفعّل" if config.get_access_token() else "مفتوح محلياً (قابل لتفعيل حساب مالك)")
    print(f"\n✅ {config.APP_NAME} v{config.APP_VERSION}")
    print(f"🌐 الرابط: http://{host}:{port}")
    print(f"🧠 الوضع: {mode_label}")
    print(f"🔒 الحماية: {auth_label}")
    print(f"🧰 الأدوات المسجّلة: {len(state.registry.list_tools())}\n")
    # Record 53 (owner): daily jobs run deferred in the background —
    # design review, model watch, creature-linguist session. Each is
    # day-cached inside its module, so this costs one check per day.
    try:
        import threading as _threading53

        def _daily_jobs53() -> None:
            try:
                import time as _time53

                _time53.sleep(30)
                from zimil.ops.hq_state import _ensure_daily as _ensure53

                _ensure53(state.memory.db_path)
            except Exception:
                pass

        _threading53.Thread(target=_daily_jobs53, daemon=True,
                            name="zimil-daily-53").start()
    except Exception:
        pass
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n🛑 تم إيقاف السيرفر بأمان.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
