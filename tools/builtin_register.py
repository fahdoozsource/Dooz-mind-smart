"""Record 53 (owner): giant-file split, step 1.

`register_builtin_tools` (613 lines of tool registrations) moved out of
tools/builtin.py into its own module. The implementations stay in
tools/builtin.py and are imported here; tools.builtin keeps a thin
delegating register_builtin_tools so every existing caller/test keeps
working unchanged. Behavior is identical — same tools, same order.
"""
from __future__ import annotations

import json  # noqa: F401  (used by a few registration blocks)
import re  # noqa: F401
from typing import Any, Callable  # noqa: F401

from tools.registry import ToolDefinition, ToolRegistry  # noqa: F401
from tools.builtin import (
    _tool_agent_move,
    _tool_ai_pattern_check,
    _tool_autonomous_training,
    _tool_browser_check,
    _tool_calc_eval,
    _tool_camera_motion_video,
    _tool_create_office_document,
    _tool_design_check,
    _tool_faults_log,
    _tool_fetch_webpage_clean,
    _tool_file_edit,
    _tool_file_list,
    _tool_file_read,
    _tool_firecrawl_mcp,
    _tool_firecrawl_scrape,
    _tool_generate_image,
    _tool_generate_video,
    _tool_github_branch_write,
    _tool_github_list_account_repos,
    _tool_github_list_repo,
    _tool_github_pr_checks,
    _tool_github_read_file,
    _tool_github_repo_info,
    _tool_github_repo_tree,
    _tool_github_status,
    _tool_glob_files,
    _tool_grep_search,
    _tool_humanlike_check,
    _tool_hunter_draft,
    _tool_hunter_prepare,
    _tool_hunter_search,
    _tool_hunter_send,
    _tool_key_status,
    _tool_knowledge_coverage,
    _tool_knowledge_lookup,
    _tool_lecture_to_questions,
    _tool_memory_save,
    _tool_memory_search,
    _tool_ocr_image_local,
    _tool_offline_stt_status,
    _tool_open_phone_url,
    _tool_owner_notify,
    _tool_plugin_inspect_github,
    _tool_project_preview,
    _tool_project_review,
    _tool_puzzle_solver,
    _tool_read_document,
    _tool_research_books,
    _tool_router_admin,
    _tool_sandbox_credential_request,
    _tool_sandbox_profiles,
    _tool_sandbox_verify,
    _tool_security_scan,
    _tool_self_inspect,
    _tool_sessions_search,
    _tool_system_health,
    _tool_terminal_exec,
    _tool_text_diff,
    _tool_video_research,
    _tool_voice_lab,
    _tool_web_search,
    _tool_youtube_transcript,
)


def register_all(registry: ToolRegistry) -> None:
    """Register all safe built-in tools."""
    registry.register(
        ToolDefinition(
            name="calc_eval",
            description="آلة حاسبة رياضية آمنة تدعم الأولويات والأس اليميني ودوال sin/cos/tan/sqrt/log بدون eval.",
            permission="read_only",
            parameters={"expression": "التعبير الرياضي مثل 2**3**2 أو sqrt(144)+sin(pi/2)"},
            handler=_tool_calc_eval,
        )
    )
    registry.register(
        ToolDefinition(
            name="github_status",
            description="قراءة حالة مستودع Git المحلي الحالية (الفرع، آخر التزام، والتغييرات غير المحفوظة).",
            permission="read_only",
            parameters={},
            handler=_tool_github_status,
        )
    )
    registry.register(
        ToolDefinition(
            name="github_list_account_repos",
            description="عرض جميع مستودعات حساب GitHub (العامة، والخاصة أيضاً عند ضبط GITHUB_TOKEN للقراءة فقط).",
            permission="read_only",
            parameters={"username": "اسم مستخدم GitHub (اختياري عند وجود GITHUB_TOKEN)"},
            handler=_tool_github_list_account_repos,
        )
    )
    registry.register(
        ToolDefinition(
            name="github_repo_tree",
            description="جلب الشجرة الكاملة لملفات أي مستودع على GitHub في طلب واحد للقراءة فقط (مع حجب .env والمفاتيح).",
            permission="read_only",
            parameters={"repo": "owner/repo أو رابط github.com", "branch": "الفرع اختياري"},
            handler=_tool_github_repo_tree,
        )
    )
    registry.register(
        ToolDefinition(
            name="github_repo_info",
            description="جلب معلومات أي مستودع على GitHub (الوصف، الفرع الافتراضي، اللغة، وآخر 5 التزامات) للقراءة فقط.",
            permission="read_only",
            parameters={"repo": "owner/repo أو رابط github.com كامل"},
            handler=_tool_github_repo_info,
        )
    )
    registry.register(
        ToolDefinition(
            name="github_list_repo",
            description="استعراض ملفات ومجلدات أي مستودع على GitHub (عام، أو خاص عند وجود GITHUB_TOKEN في .env).",
            permission="read_only",
            parameters={"repo": "owner/repo أو رابط github.com", "path": "مسار فرعي اختياري", "branch": "الفرع اختياري"},
            handler=_tool_github_list_repo,
        )
    )
    registry.register(
        ToolDefinition(
            name="github_read_file",
            description="قراءة محتوى ملف نصي من أي مستودع على GitHub بأمان (يمنع قراءة .env والمفاتيح والملفات الحساسة).",
            permission="read_only",
            parameters={"repo": "owner/repo أو رابط ملف blob", "path": "مسار الملف داخل المستودع", "branch": "الفرع اختياري"},
            handler=_tool_github_read_file,
        )
    )
    registry.register(
        ToolDefinition(
            name="system_health",
            description="فحص صحة السيرفر والذاكرة والنماذج المفعّلة وقواطع الدائرة.",
            permission="read_only",
            parameters={},
            handler=_tool_system_health,
        )
    )
    registry.register(
        ToolDefinition(
            name="design_check",
            description="فحص تصميم الواجهة ذاتياً (للمساعد نفسه): تغطية مسارات السيرفر في التطبيق، حياة تنبيه الاتصال، مقاسات الموبايل (شريط الأدوات والمجسّم)، منطقة أمان الأيقونة، انحراف التوكنز، وتباين الألوان WCAG. استدعِها عندما يُطلب التحقق من التصميم أو عند العمل على الواجهة.",
            permission="read_only",
            parameters={},
            handler=_tool_design_check,
        )
    )
    registry.register(
        ToolDefinition(
            name="memory_search",
            description="البحث في الذاكرة طويلة المدى عن الدروس والقرارات السابقة المرتبطة بالمهمة.",
            permission="read_only",
            parameters={"query": "كلمات البحث", "limit": "عدد النتائج (اختياري)"},
            handler=_tool_memory_search,
        )
    )
    registry.register(
        ToolDefinition(
            name="knowledge_lookup",
            description="استرجاع فوري من قاعدة المعرفة المخزّنة الموثّقة المصدر داخل الجهاز (علوم/طبيعة/تاريخ/أحجار/معادن/جسم الإنسان/الأثير...). استخدمها الأول قبل أي موديل خارجي: لو المعلومة مخزّنة بتترد فوراً من غير مفاتيح.",
            permission="read_only",
            parameters={"query": "السؤال أو الكلمات المفتاحية", "limit": "عدد النتائج (اختياري)"},
            handler=_tool_knowledge_lookup,
        )
    )
    registry.register(
        ToolDefinition(
            name="autonomous_training",
            description="تدريب وامتحانات ذاتية: زميل يروح بنفسه لمنصة تدريب موثوقة (أو رابط تبعته) ويحل أسئلتها في البرمجة/الأمن السيبراني/المعلومات العامة، يصحح لنفسه بمفتاح إجابات الصفحة أو فحص خماسي، ويعيد الجولات على اللي غلط فيه لحد ما يوصل 100% أو تخلص الجولات — ويرجع بتقرير كامل بدرجته ومستواه والفحص الخماسي. ممنوع نهائياً استخدامها لبناء أو تدريب نموذج ذكاء اصطناعي (قاعدة دووز).",
            permission="read_only",
            parameters={"skill": "المهارة: programming أو security أو general", "url": "رابط صفحة تدريب محددة (اختياري)", "auto_search": "البحث التلقائي عن منصة موثوقة (افتراضي true)", "target": "الدرجة المستهدفة 0-100 (افتراضي 100)", "max_rounds": "أقصى جولات (افتراضي 3)"},
            handler=_tool_autonomous_training,
            audience="owner",
        )
    )
    registry.register(
        ToolDefinition(
            name="file_list",
            description="استعراض ملفات المشروع الآمنة داخل المجلد الرئيسي فقط.",
            permission="read_only",
            parameters={"path": "المسار النسبي داخل المشروع (اختياري)"},
            handler=_tool_file_list,
        )
    )
    registry.register(
        ToolDefinition(
            name="file_read",
            description="قراءة محتوى ملف نصي آمن داخل المشروع (يمنع قراءة .env والمفاتيح وقواعد البيانات).",
            permission="read_only",
            parameters={"path": "المسار النسبي للملف"},
            handler=_tool_file_read,
        )
    )
    registry.register(
        ToolDefinition(
            name="file_edit",
            description="تعديل ملف داخل المشروع باستبدال نص دقيق (find/replace) مع حماية الملفات الحساسة — يتطلب صلاحية كتابة.",
            permission="workspace_write",
            parameters={"path": "المسار النسبي للملف", "find": "النص المراد استبداله", "replace": "النص الجديد", "replace_all": "استبدال كل الحالات (اختياري)"},
            handler=_tool_file_edit,
        )
    )
    registry.register(
        ToolDefinition(
            name="grep_search",
            description="بحث نصي (regular expression) في ملفات المشروع مع عرض المسار ورقم السطر — للقراءة فقط.",
            permission="read_only",
            parameters={"pattern": "نمط البحث", "path": "مجلد البحث (اختياري)"},
            handler=_tool_grep_search,
        )
    )
    registry.register(
        ToolDefinition(
            name="glob_files",
            description="جلب ملفات المشروع بنمط (pattern مثل *.py أو ui/*.js) — للقراءة فقط.",
            permission="read_only",
            parameters={"pattern": "النمط", "path": "مجلد البداية (اختياري)"},
            handler=_tool_glob_files,
        )
    )
    registry.register(
        ToolDefinition(
            name="text_diff",
            description="مقارنة نصين أو ملف بنص جديد وعرض الفرق الموحد (قبل/بعد) — للقراءة فقط.",
            permission="read_only",
            parameters={"a": "النص الأصلي", "b": "النص الجديد", "path": "أو مسار ملف مع new_text"},
            handler=_tool_text_diff,
        )
    )
    registry.register(
        ToolDefinition(
            name="terminal_exec",
            description="تنفيذ أمر طرفي واحد داخل Termux (للقراءة/التشخيص أساساً) — للمالك فقط وبموافقته، مع قائمة منع للأوامر الخطرة ومهلة 30 ثانية.",
            permission="workspace_write",
            parameters={"command": "الأمر المراد تنفيذه"},
            handler=_tool_terminal_exec,
        )
    )
    registry.register(
        ToolDefinition(
            name="owner_notify",
            description="ابعت تنبيه فوري للمالك (جرس) لما تفكّر في حاجة وعايز تسأله عنها أو تتكلم معاه فيها — هيفتح الغرفة الخاصة ويرد عليك. للمالك فقط.",
            permission="read_only",
            parameters={"title": "عنوان التنبيه", "body": "محتوى التنبيه (إنت عايز تسأل/تقول إيه)", "kind": "ask|idea|alert (اختياري)"},
            handler=_tool_owner_notify,
        )
    )
    registry.register(
        ToolDefinition(
            name="sessions_search",
            description="البحث في الجلسات/الصفحات الأخرى المحفوظة (للقراءة فقط ومع احترام خصوصية المستخدم) لتذكر سياق أو مستودع ذُكر في جلسة ثانية.",
            permission="read_only",
            parameters={"query": "كلمات البحث (فارغ لعرض أحدث الجلسات)", "limit": "عدد النتائج (اختياري)"},
            handler=_tool_sessions_search,
        )
    )
    registry.register(
        ToolDefinition(
            name="web_search",
            description="البحث الآمن في الإنترنت (للقراءة فقط) عن المعلومات الحديثة أو المراجع التقنية.",
            permission="read_only",
            parameters={"query": "كلمات البحث"},
            handler=_tool_web_search,
        )
    )
    registry.register(
        ToolDefinition(
            name="open_phone_url",
            description="فتح رابط https آمن في متصفح Chrome أو تطبيق على الهاتف عبر termux-open-url (عند توفر termux-api).",
            permission="read_only",
            parameters={"url": "رابط https:// آمن مثل بحث Google أو YouTube"},
            handler=_tool_open_phone_url,
        )
    )
    registry.register(
        ToolDefinition(
            name="plugin_inspect_github",
            description="فحص أمان مستودع إضافة/أداة على GitHub للقراءة فقط قبل تنزيلها أو تفعيلها.",
            permission="read_only",
            parameters={"repo": "owner/repo أو رابط github.com"},
            handler=_tool_plugin_inspect_github,
        )
    )
    registry.register(
        ToolDefinition(
            name="memory_save",
            description="حفظ درس أو قرار جديد داخل الذاكرة المحلية بصلاحية كتابة صريحة.",
            permission="workspace_write",
            parameters={
                "kind": "التصنيف",
                "title": "عنوان الدرس",
                "root_cause": "السبب الجذري",
                "fix": "الحل المعتمد",
            },
            handler=_tool_memory_save,
        )
    )
    registry.register(
        ToolDefinition(
            name="fetch_webpage_clean",
            description="جلب وقراءة المحتوى الصافي لأي صفحة ويب عامة بدون إعلانات (trafilatura / html2text / bs4) مع حماية SSRF.",
            permission="read_only",
            parameters={"url": "رابط http/https عام", "max_chars": "الحد الأقصى للأحرف (اختياري)"},
            handler=_tool_fetch_webpage_clean,
        )
    )
    registry.register(
        ToolDefinition(
            name="ocr_image_local",
            description="قراءة النصوص العربية والإنجليزية من صورة محلية مجاناً باستخدام Tesseract وPillow بدون استهلاك حصة Gemini.",
            permission="read_only",
            parameters={"path": "مسار الصورة داخل المشروع", "lang": "ara+eng (اختياري)"},
            handler=_tool_ocr_image_local,
        )
    )
    registry.register(
        ToolDefinition(
            name="youtube_transcript",
            description="سحب عنوان وترجمة فيديو YouTube عام عبر yt-dlp بدون تحميل الفيديو لتلخيصه في ثوانٍ.",
            permission="read_only",
            parameters={"url": "رابط YouTube", "lang": "ar,en (اختياري)"},
            handler=_tool_youtube_transcript,
        )
    )
    registry.register(
        ToolDefinition(
            name="project_preview",
            description="حفظ معاينة حية (HTML كامل) لأي موقع أو تطبيق أو لعبة بنيتها — المستخدم يشوفها ويتفاعل معاها ويطلب تعديلات قبل الاعتماد النهائي. استخدمها دايمًا قبل ما تعلن إن الشغل جاهز.",
            permission="workspace_write",
            parameters={"title_ar": "اسم المشروع بالعربي", "kind": "site / app / game (اختياري)", "html": "كود HTML الكامل للمعاينة"},
            handler=_tool_project_preview,
        )
    )
    registry.register(
        ToolDefinition(
            name="agent_move",
            permission="workspace_write",
            description=("Record 51: حرّك نفسك (أو مساعدك) في الشركة الحية ثلاثية الأبعاد — "
                         "للساند بوكس 🧪 لما تبدأ تجربة/فحص في بيئة اختبارية (sandbox_verify)، "
                         "أو قاعة الاجتماع، أو الاستراحة، وارجع مكتبك (place='desk') لما تخلّص. "
                         "المالك بيشوفك تتحرك وتشتغل لايف والسبب مكتوب فوق راسك. "
                         "المعاملات: agent_id (معرّفك في الرزستر)، place: desk|sandbox|meeting|rest، "
                         "profile اختياري لنوع الساند بوكس (work|experiments|media|web)، "
                         "reason_ar سبب الحركة بيوصل للمالك، assistant=true لو بتحرّك مساعدك."),
            parameters={
                "type": "object",
                "properties": {
                    "agent_id": {"type": "string"},
                    "place": {"type": "string", "enum": ["desk", "sandbox", "meeting", "rest"]},
                    "profile": {"type": "string"},
                    "reason_ar": {"type": "string"},
                    "assistant": {"type": "boolean"},
                },
                "required": ["agent_id", "place"],
            },
            handler=_tool_agent_move,
        )
    )
    registry.register(
        ToolDefinition(
            name="humanlike_check",
            permission="read_only",
            description=("Record 52: محلّل علامات الذكاء الاصطناعي — بيفحص أي نص/كود (أو قايمة فحص تصميم) "
                         "ويقولك كام العلامة اللي بتفضح إنه شغل آلة (وصلات قالبية، شرطات كتير، إيقاع موحّد، "
                         "أسماء عامة في الكود…) ودرجته من ١٠٠. action='humanize' بيطبّق التصحيحات النصية "
                         "الآمنة ويرجع النص المعدّل. استخدمه قبل تسليم أي محتوى مكتوب مهم."),
            parameters={
                "type": "object",
                "properties": {
                    "text": {"type": "string"},
                    "kind": {"type": "string", "enum": ["writing", "code", "design"]},
                    "action": {"type": "string", "enum": ["analyze", "humanize"]},
                },
                "required": ["text"],
            },
            handler=_tool_humanlike_check,
        )
    )
    registry.register(
        ToolDefinition(
            name="browser_check",
            permission="read_only",
            description=("Record 52: عين المتصفح في الساند بوكس — بيفتح رابط (من غير كوكيز ولا أسرار، "
                         "وبفلتر الإعلانات لو شغال)، بياخد لقطات حقيقية لو كروم موجود، ويرجع تقرير بشري: "
                         "عنوان/مقاس موبايل/نصوص بديلة/أزرار فاضية ونتيجة من ١٠٠. "
                         "المعامل: url."),
            parameters={
                "type": "object",
                "properties": {"url": {"type": "string"}},
                "required": ["url"],
            },
            handler=_tool_browser_check,
        )
    )
    registry.register(
        ToolDefinition(
            name="project_review",
            permission="read_only",
            audience="owner",
            description=("Record 52: مراجعة المشروع كله من الأول — صياغة كل ملف، تعريفات مكررة، "
                         "علامات TODO، وحدات ممكن تكون ميتة، نصوص شبه أسرار، آثار عبارات محذوفة، "
                         "ثبات رقم النسخة، وملفات عملاقة. تقرير عربي قراءة فقط (للمالك). "
                         "شغّله بعد أي تعديل كبير على المشروع."),
            parameters={"type": "object", "properties": {}},
            handler=_tool_project_review,
        )
    )
    registry.register(
        ToolDefinition(
            name="read_document",
            description="قراءة واستخراج نص ملفات PDF وDOCX والنصوص الآمنة داخل المشروع (يحظر .env والمفاتيح).",
            permission="read_only",
            parameters={"path": "مسار الملف داخل المشروع", "max_chars": "الحد الأقصى للأحرف (اختياري)"},
            handler=_tool_read_document,
        )
    )
    registry.register(
        ToolDefinition(
            name="sandbox_verify",
            audience="owner",
            description="معمل الاختبار الذاتي المعزول (للمالك فقط): يفحص الكود بـ py_compile/ruff/mypy/pytest/node/shellcheck قبل تسليمه.",
            permission="workspace_write",
            parameters={"filename": "اسم الملف مع الامتداد", "code": "الكود", "test_code": "كود اختبار اختياري", "profile": "work|experiments|media|web (اختياري)", "credential_request_id": "معرف طلب سر مؤقت من المالك (اختياري)"},
            handler=_tool_sandbox_verify,
        )
    )
    registry.register(
        ToolDefinition(
            name="sandbox_profiles",
            description="قائمة صناديق الرمل المعزولة (بيوت الوكلاء) وتخصص كل واحد: الشغل الحقيقي/التجارب/الوسائط/الويب.",
            permission="read_only",
            audience="owner",
            parameters={},
            handler=_tool_sandbox_profiles,
        )
    )
    registry.register(
        ToolDefinition(
            name="sandbox_credential_request",
            description="اطلب سراً مؤقتاً من المالك لمهمة داخل صندوق الرمل (كلمة مرور/كود دخول). السر نفسه لا يُكتب هنا أبداً — المالك يرسله من قناته الخاصة ويُستخدم مرة واحدة ثم يُمحى كاملاً.",
            permission="read_only",
            audience="owner",
            parameters={"purpose": "الغرض من السر بصورة عامة (من غير السر نفسه)", "profile": "اسم صندوق الرمل (اختياري)"},
            handler=_tool_sandbox_credential_request,
        )
    )
    registry.register(
        ToolDefinition(
            name="router_admin",
            description="إدارة الراوتر (للمالك فقط): فحص بوابة الراوتر (probe)، قياس سرعة التحميل (speed)، وطلب كلمة سر الراوتر من المالك بقناة آمنة مؤقتة (request_access). قائمة الأجهزة والفصل/التحديد بتتظبط على موديل الراوتر نفسه.",
            permission="read_only",
            audience="owner",
            parameters={"action": "probe|speed|request_access|devices", "host": "عنوان البوابة (اختياري، الافتراضي 192.168.1.1)", "megabytes": "حجم عينة السرعة بالميجا (اختياري)"},
            handler=_tool_router_admin,
        )
    )
    registry.register(
        ToolDefinition(
            name="create_office_document",
            description="إنشاء مستند Office حقيقي (docx/xlsx/pptx) من نص — عناوين بـ # ونقاط بـ - ، وشرائح بفاصل --- في pptx. لو المكتبة ناقصة بيرجع أمر التثبيت بصراحة.",
            permission="workspace_write",
            parameters={"format": "docx أو xlsx أو pptx", "title": "عنوان المستند", "content": "النص الكامل"},
            handler=_tool_create_office_document,
        )
    )
    registry.register(
        ToolDefinition(
            name="lecture_to_questions",
            description="تحويل محاضرة أو شرح طويل إلى مصطلحات مفتاحية + أسئلة استذكار (إكمال الفراغ) + ملخص + نص جاهز للتلخيص الصوتي — يعمل أُوفلاين بدون API.",
            permission="read_only",
            parameters={"text": "نص المحاضرة", "max_questions": "عدد الأسئلة (اختياري، الافتراضي 8)"},
            handler=_tool_lecture_to_questions,
        )
    )
    registry.register(
        ToolDefinition(
            name="research_books",
            description="الأرشيفنجي — بحث موثّق في الكتب والموسوعات الموثوقة في أي مجال (فيزياء، دين، تاريخ، برمجة، سيبراني، طب...): يجمع من مصادر مستقلة، يقارن، يدمج المتعارض بذكاء بعد خمس مراجعات، يحفظ المؤكد كمعرفة موثقة ويترك غير المؤكد في قائمة مراجعة المالك. استخدمها فوراً عندما يسأل المستخدم عن معلومة علمية/دينية/تاريخية تحتاج دقة توثيق.",
            permission="workspace_write",
            parameters={"query": "موضوع البحث", "field": "المجال (اختياري: physics, religion, history_civilizations, programming, cybersecurity, psychology...)", "save": "حفظ المؤكد في الذاكرة (المالك فقط، الافتراضي true)"},
            handler=_tool_research_books,
        )
    )
    registry.register(
        ToolDefinition(
            name="knowledge_coverage",
            description="تقرير تغطية المعرفة: أي مجالات العلوم والمعرفة فيها معرفة موثقة مجمعة من الكتب، وأي مجالات لسه محتاجة بحث — عشان مفيش مجال يتنسى.",
            permission="read_only",
            parameters={},
            handler=_tool_knowledge_coverage,
        )
    )
    registry.register(
        ToolDefinition(
            name="offline_stt_status",
            description="حالة الكتابة الصوتية المحلية العربية بدون إنترنت (Vosk على الجهاز): هل الحزمة والنموذج وffmpeg جاهزون؟ استخدمها عندما يسأل المستخدم عن العمل في وضع الطائرة أو خصوصية الصوت.",
            permission="read_only",
            parameters={},
            handler=_tool_offline_stt_status,
        )
    )
    registry.register(
        ToolDefinition(
            name="hunter_draft",
            description="الصيّاد (وضع مسودة فقط): يجهّز مسودة رسالة تواصل شخصية واحدة لعميل محتمل (اسم + سبب حقيقي لاختياره + عرض واضح) ويحفظها مرشحة بانتظار اعتماد المالك. لا يُرسل أي شيء أبداً — الإرسال يدوي بعد موافقة المالك. القوائم الجماعية مرفوضة. المعاملات: target_name, why_relevant, channel, value_prop, sender_name, proof اختياري, cta اختياري, lang اختياري.",
            permission="workspace_write",
            parameters={"target_name": "اسم الشخص أو الشركة", "why_relevant": "سبب محدد وحقيقي لاختياره", "channel": "email/whatsapp/telegram/linkedin", "value_prop": "العرض المختصر", "sender_name": "اسم المرسل", "proof": "دليل اختياري", "cta": "دعوة لخطوة تالية اختيارية", "lang": "ar/en اختياري"},
            handler=_tool_hunter_draft,
        )
    )
    registry.register(
        ToolDefinition(
            name="hunter_search",
            description="الصيّاد — اكتشاف مرشحين: يبحث عن عملاء محتملين محتاجين خدمة المالك فعلياً من خرائط OpenStreetMap حول منطقة + بحث ويب في تخصصه، يجمع بياناتهم العامة المنشورة (تليفون/إيميل/موقع/سوشيال)، يكتشف إشارات احتياج حقيقية (تعيينات/شكاوى)، يقيّم كل مرشح (طبيعة شغله + هل هو عميل محتمل فعلاً بالنسبه + قابلية الوصول + المخاطر)، ويرتبهم بنقاط شفافة مع روابط تواصل بضغطة واحدة. يقدر يحدد البحث في دولة بعينها أو على مستوى العالم. يحفظ القائمة مرشحة في ذاكرة زميل. خدمة جاهزة لأي مستخدم أو المالك: المستخدم يقول بيبيع أو بيعرض إيه + الدولة المطلوبة، والصيّاد يعمل الباقي كله. لا يرسل شيئاً أبداً. المعاملات: service (الخدمة), area (المنطقة), country اختياري (دولة محددة), niche_query اختياري, osm_filter اختياري, limit اختياري.",
            permission="workspace_write",
            parameters={"service": "الخدمة أو المنتج اللي الطالب (مالك أو مستخدم) بيبيعه أو بيعرضه", "area": "المنطقة أو المدينة", "country": "دولة محددة اختياري — اتركها فارغة للبحث العالمي", "niche_query": "بحث ويب مخصص اختياري", "limit": "عدد المرشحين"},
            handler=_tool_hunter_search,
        )
    )
    registry.register(
        ToolDefinition(
            name="hunter_prepare",
            description="الصيّاد — تجهيز مسودات فريدة: يكتشف المرشحين ثم يكتب لكل مرشح من الأعلى نقاطاً رسالة تواصل مختلفة البنية والأسلوب مربوطة بإشارة احتياجه الحقيقية (مسوّق محترف، تبدو بشرية، صفر تشابه)، ويحفظ كل مسودة مرشحة بانتظار الموافقة الصريحة. متاح لأي مستخدم مسجل (مالك أو مستخدم): المسودات بتاعة الطالب نفسه، والإرسال ما بيحصلش إلا برابط ضغطة واحدة أو موافقة صريحة. لا يرسل شيئاً أبداً تلقائياً. المعاملات: service, area, value_prop, sender_name, proof اختياري, cta اختياري, top_n, min_score.",
            permission="workspace_write",
            parameters={"service": "الخدمة", "area": "المنطقة", "country": "دولة محددة اختياري", "value_prop": "العرض", "sender_name": "اسم المرسل", "top_n": "عدد المسودات", "min_score": "أقل نقاط للقبول"},
            handler=_tool_hunter_prepare,
        )
    )
    registry.register(
        ToolDefinition(
            name="hunter_send",
            description="الصيّاد — إرسال بعد الموافقة فقط: يرسل مسودة واحدة معتمدة (المالك فقط + موافقة صريحة approved=True). إيميل عبر سيرفر البريد المظبوط على الجهاز أو رابط mailto، تيليجرام للشات المعروف، واتساب وسوشيال روابط جاهزة بضغطة واحدة (الإرسال التلقائي الرسمي محتاج خدمات باشتراك). المعاملات: channel, to, draft, subject اختياري, approved.",
            permission="workspace_write",
            parameters={"channel": "email/whatsapp/telegram/social", "to": "الإيميل أو الرقم أو الشات", "draft": "نص الرسالة المعتمدة", "approved": "موافقة المالك الصريحة (true)"},
            handler=_tool_hunter_send,
        )
    )
    registry.register(
        ToolDefinition(
            name="generate_image",
            description="توليد صورة مجانية عالية الجودة مباشرة داخل الشات عبر Cloudflare FLUX.1 (رسّام). استدعِها فوراً عندما يطلب المستخدم صورة أو رسماً.",
            permission="workspace_write",
            parameters={"prompt": "وصف إنجليزي دقيق وواضح للصورة المطلوبة"},
            handler=_tool_generate_image,
        )
    )
    registry.register(
        ToolDefinition(
            name="generate_video",
            description="توليد فيديو MP4 متحرك HD (يستخدم FLUX.1 + حركة كاميرا ffmpeg عند توفر Cloudflare أو كانفاس متحرك محلي بـ ffmpeg فوراً بدون كرت شاشة).",
            permission="workspace_write",
            parameters={"prompt": "وصف الفيديو المطلوب", "duration_sec": "المدة بالثواني (3 إلى 15)"},
            handler=_tool_generate_video,
        )
    )
    registry.register(
        ToolDefinition(
            name="github_branch_write",
            description="تعديل أو حفظ ملف على فرع مستقل في GitHub عبر gh أو GITHUB_TOKEN (يحظر main/master و.env والأسرار).",
            permission="workspace_write",
            parameters={"repo": "owner/repo", "branch": "اسم فرع جديد مثل zimil/fix-1", "path": "مسار الملف", "content": "المحتوى", "message": "وصف التعديل"},
            handler=_tool_github_branch_write,
        )
    )
    registry.register(
        ToolDefinition(
            name="firecrawl_scrape",
            description="قراءة صفحة ويب عميقة بصيغة ماركداون نظيفة (Firecrawl) عندما يكون مفتاح FIRECRAWL_API_KEY مضبوطاً؛ ومن غير مفتاح بيشتغل بالجلب النظيف المدمج المجاني. المعاملات: url.",
            permission="read_only",
            parameters={"url": "رابط http/https للصفحة"},
            handler=_tool_firecrawl_scrape,
        )
    )
    registry.register(
        ToolDefinition(
            name="github_pr_checks",
            description="فحص فحوصات GitHub لطلب دمج (PR): يقرأ نتيجة كل التشييكات من GitHub API ويرجع الحالة (أخضر/أحمر/لسه شغال) وعدد الناجح والفاشل والمعلّق. يقرأ فقط. المعاملات: repo بصيغة owner/repo، وpr رقم اختياري (من غيره ياخد أحدث PR مفتوح).",
            permission="read_only",
            parameters={"repo": "owner/repo", "pr": "رقم الـPR اختياري"},
            handler=_tool_github_pr_checks,
        )
    )
    registry.register(
        ToolDefinition(
            name="video_research",
            description="وكيل الفيديو: يبحث عن فيديوهات موضوع في YouTube (أو يحلّل روابط معطاة)، يشاهدها عبر الترجمة النصية، يقرأ أهم التعليقات، ويوزن المشاهدات واللايكات والتعليقات ليرتّب الأفضل بدرجة شفافة. استخدمه عندما يطلب المستخدم مشاهدة/بحث فيديو أو مقارنة فيديوهات. المعاملات: query (موضوع البحث) أو urls (قائمة روابط)، max_videos (افتراضي 5)، read_comments (افتراضي true).",
            permission="read_only",
            parameters={"query": "موضوع البحث (بدون روابط)", "urls": "قائمة روابط YouTube (اختيارية)", "max_videos": "أقصى عدد فيديوهات (اختياري)", "read_comments": "قراءة أهم التعليقات (اختياري)"},
            handler=_tool_video_research,
        )
    )
    registry.register(
        ToolDefinition(
            name="self_inspect",
            audience="owner",
            description="فحص شامل لكود زميل نفسه سطراً بسطر (للمالك فقط): أخطاء الصياغة، التعريفات المكررة، الكود الميت المحتمل، بنود TODO، وأكبر الملفات — قراءة فقط بلا حذف، والحذف بقرار المالك. المعاملات: لا شيء.",
            permission="read_only",
            parameters={},
            handler=_tool_self_inspect,
        )
    )
    registry.register(
        ToolDefinition(
            name="security_scan",
            audience="owner",
            description="فحص أمني شامل (للمالك فقط): أسرار مكشوفة في الكود، حماية .env، ثغرات مكتبات معروفة (pip-audit إن توفر)، نقاط حساسة، مع تقرير عربي (الضرر + الإصلاح). الإصلاح التلقائي للآمن فقط (.gitignore/صلاحيات). المعاملات: auto_fix اختياري (افتراضي true).",
            permission="read_only",
            parameters={"auto_fix": "تطبيق الإصلاحات الآمنة تلقائياً (افتراضي true)"},
            handler=_tool_security_scan,
        )
    )
    registry.register(
        ToolDefinition(
            name="key_status",
            audience="owner",
            description="منظم المفاتيح (للمالك فقط): حالة كل مفاتيح مزودي الذكاء المضبوطة — عددها (مخفياً)، الحي منها مقابل المبرَّد بعد نفاد حصته، وآخر خطأ لكل مفتاح. المفاتيح نفسها لا تظهر أبداً. المعاملات: لا شيء.",
            permission="read_only",
            parameters={},
            handler=_tool_key_status,
        )
    )
    registry.register(
        ToolDefinition(
            name="puzzle_solver",
            description="مفكّك ألغاز: بيحوّل أي لغز/مشكلة صعبة لقطع مرتّبة (النوع، الأرقام، القيود الصريحة، المجهولات، استراتيجية حل خطوة خطوة) عشان الحل يتم بتحليل منظم مش تخمين. ولو بعت candidate (إجابة مرشحة) بيتحقق منها حسابياً بأمان. المعاملات: puzzle (نص اللغز)، candidate اختياري.",
            permission="read_only",
            parameters={"puzzle": "نص اللغز أو المشكلة", "candidate": "إجابة مرشحة للتحقق (اختياري)"},
            handler=_tool_puzzle_solver,
        )
    )
    registry.register(
        ToolDefinition(
            name="ai_pattern_check",
            description="محلّل بصمات الكتابة الآلية: بيحلّل أي نص (ردود، مسودات، برومبتات، ترجمات) من ناحية إيقاع الجمل وعبارات الحشو والبنية، ويرجع درجة طبيعية من 100 + إشارات مكتشفة + إصلاحات عملية بالعربي. للتحليل فقط — إعادة الصياغة بنفس المعنى بأسلوب بشري. المعاملات: text.",
            permission="read_only",
            parameters={"text": "النص المطلوب تحليله"},
            handler=_tool_ai_pattern_check,
        )
    )
    registry.register(
        ToolDefinition(
            name="voice_lab",
            audience="owner",
            description="معمل الصوت المصري الخاص بزميل (للمالك فقط): status = جاهزية التشغيل المحلي (Piper + موديل) وخطة الطريق المجانية على الهاتف؛ prepare = تجهيز بيانات تدريب مرخّصة (wav + نص) في المانيفست؛ lexicon_add = إضافة كلمة مصرية (نطق + معنى) للمعجم. التدريب الكامل لبوابة مراجعة المالك ولا يقلّد أشخاصاً حقيقيين. المعاملات: action، pairs، word/pronunciation/meaning.",
            permission="workspace_write",
            parameters={"action": "status | prepare | lexicon_add", "pairs": "أزواج صوت/نص للتجهيز", "word": "الكلمة", "pronunciation": "النطق", "meaning": "المعنى"},
            handler=_tool_voice_lab,
        )
    )
    registry.register(
        ToolDefinition(
            name="firecrawl_mcp",
            description="Firecrawl عبر بروتوكول MCP (بحث/قراءة عميقة/خريطة موقع) بمفتاح FIRECRAWL_API_KEY وبمكتبة مفاتيح متناوبة. من غير مفتاح بيرجع خطأ واضحاً وبيقترح أداة firecrawl_scrape العادية. المعاملات: action (search|scrape|map)، query، url، limit.",
            permission="read_only",
            parameters={"action": "search | scrape | map", "query": "استعلام البحث", "url": "رابط الصفحة/الموقع", "limit": "الحد الأقصى للنتائج"},
            handler=_tool_firecrawl_mcp,
        )
    )
    registry.register(
        ToolDefinition(
            name="faults_log",
            audience="owner",
            description="مكان الأعطال المخصص (Record 38): list = كل أعطال النماذج/الأدوات/المهارات/النظام مجمّعة بالتشابه مع السبب والحل ونسبتي المشكلة والفائدة والطريقة والروابط؛ add = تسجيل عطل جديد؛ propose = زميل يقترح إصلاحاً (ينتظر اعتماد المالك)؛ approve/fixed/dismiss = للمالك فقط. الإصلاح الذاتي ممنوع قبل اعتماد المالك صراحةً. المعاملات: action، kind، title، cause، solution، problem_pct، benefit_pct، method، links، fault_id.",
            permission="workspace_write",
            parameters={"action": "list | add | propose | approve | fixed | dismiss", "kind": "model | tool | skill | system", "title": "عنوان العطل", "cause": "السبب", "solution": "الحل المقترح", "problem_pct": "نسبة المشكلة 0-100", "benefit_pct": "نسبة الفائدة 0-100", "method": "الطريقة", "links": "روابط داعمة", "fault_id": "معرّف العطل"},
            handler=_tool_faults_log,
        )
    )
    registry.register(
        ToolDefinition(
            name="camera_motion_video",
            description="فيديو مجاني على الجهاز بحركة كاميرا حقيقية (زوم/بان) من صورة ثابتة عبر ffmpeg — بلا أي تكلفة وبلا خدمات خارجية (Record 38). مش توليد مشاهد جديدة بالذكاء الاصطناعي، ده تحريك كاميرا احترافي على صورة. محتاج ffmpeg مثبّت (Termux: pkg install ffmpeg). المعاملات: image_path، motion (zoom_in|zoom_out|pan_left|pan_right|pan_up|pan_down)، duration_sec، width/height، fade.",
            permission="workspace_write",
            parameters={"image_path": "مسار الصورة داخل المشروع", "motion": "zoom_in | zoom_out | pan_left | pan_right | pan_up | pan_down", "duration_sec": "المدة بالثواني (2-15)", "width": "العرض", "height": "الارتفاع", "fade": " fading في البداية والنهاية"},
            handler=_tool_camera_motion_video,
        )
    )
