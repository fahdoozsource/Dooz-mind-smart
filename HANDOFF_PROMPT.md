# HANDOFF PROMPT — ZiMiL v2.5.0 (محدّث تلقائياً)

> انسخ هذا الملف بالكامل في بداية أي محادثة جديدة حتى يكمل المساعد فوراً بنفس الدقة دون كسر أي قاعدة أو ملف.
> **ملاحظة أمان:** هذا الملف **خالي تماماً من أي أسرار أو توكنات أو IDs شخصية** — يحتوي فقط على أسماء المتغيرات.

## 1) هوية المشروع وحالة الريبو
- **المشروع:** `fahdoozsource/Dooz-mind-smart` — الاسم الرسمي الدقيق: **`ZiMiL`** (زميل)
- **الإصدار الحالي:** **`v2.5.0`**
- **الفرع الحالي:** `arena/b2e7a0ed-dooz-mind-smart` (آخر commit: `b7ec52c`)
- **مجلد التشغيل في Termux:** `~/zimil` (الاختصارات: **`zimil`** و **`dooz`**)
- **بوت تيليجرام:** `@Zimildoozbot` (`https://t.me/Zimildoozbot`) — ID المالك محفوظ محلياً فقط في `.env` تحت `TELEGRAM_OWNER_CHAT_ID` (لا يُكتب أبداً في الكود أو Git!).
- **مشروع منفصل (لا يُخلط مع كود التشغيل):** `Dooz Fix Phone` (فقط تكامل FAQ خارجي عبر Cloudflare Worker).

## 2) القواعد الصارمة الدائمة (20 قاعدة — لا تُكسر أبداً)
1. **لا دمج تلقائي إلى `main`** — PR للمراجعة فقط وانتظر موافقة فهد.
2. **الترقيم الصارم:** `+0.0.1` فقط حتى `9` ثم الأوسط (`2.4.7 → 2.4.8 → 2.4.9 → 2.5.0`).
3. **الاسم الرسمي الدقيق:** **`ZiMiL`**.
4. **مزامنة كل القنوات** (`unified_commands.py`: ويب + تيليجرام + Hub + API + APK + `zimil`/`dooz`).
5. **الخصوصية الصارمة** (`privacy_shield.py`) وعزل `guest` في `router_memory.py`.
6. **`README.md` للجمهور فقط** (صفر `.py` / `HANDOFF_PROMPT.md` / أسرار).
7. **فلتر النداء الصارم:** **«رد يا زميل»** و**«بقول لك يا زميل»** (`بقولك يا زميل` / `رد يازميل`) **فقط** — وكل ما عداهما يُتجاهَل (بما فيها **«يا زميل رد»** الصيغة القديمة و«يا زميلي» و«إيه يا زميلي» و«يا زميل» لوحدها)!
8. **الهوية البصرية:** `#339ec9` متوازن + لمسة علم مصر الهادئة + الحفاظ على `ui/icon-192.png` و`ui/icon-512.png` + المجسّم الهولوجرامي بدون صندوق + `/hub` بـ 4 تبويبات فقط + `arena-clean` + `⌘` + إخفاء العناصر المثبّتة.
9. **الفيديو المباشر المستمر `<video>`** داخل الصوت الحي (+ الصدق حول `30fps WebRTC`).
10. **استوديو الأغاني على مرحلتين** (`موزّع` #16) + Colab T4 `.ipynb`.
11. **`knowledge_autopilot.py`** دمج تلقائي عند **`>= 90%`** وصفر تعارضات فقط + `accuracy_guard.py` + إخلاء المسؤولية غير الطبي وغير القانوني.
12. **أسلوب الصديق** (ترحيب مرة واحدة في أول رسالة/بعد `/reset`) وعربية واضحة.
13. **التنظيف الآمن بمرحلتين** (`quota_guard.py`) + حفظ ملخص في `offline_vault.py`.
14. **Termux:** `~/zimil`، CLI إنجليزي LTR، أوامر مدمجة بـ `&&` (وافصل التفاعلي)، حزمة **`sqlite`** وليس `sqlite3`، وشرح الأخطاء (1) الغلط (2) السبب (3) الحل.
15. **رادار الأدوات المجانية** الاستباقي بموافقة صريحة فقط (نصف Termux / نصف `/tools`).
16. **الممنوعات:** `Oracle Cloud`, `PyTorch`, `Playwright`, `ollama`, `Render`, `Koyeb`, `HF_TOKEN`, `remotion-dev/remotion`, `pip install rank-bm25`.
17. **`cloudflared` + `Termux:Boot`**، رابط بوت تيليجرام `https://t.me/Zimildoozbot`، الكاميرا/المايك/الصوت اختيارية، قيد الضغطة الواحدة لـ Android APK، صفر أسرار في Git أو `HANDOFF_PROMPT.md`، `scripts/zimil_tree.py` = **0 `[OTHER]`**.
18. **الفحص الإلزامي قبل كل push** (`py_compile`, `bash -n`, `node --check`, `zimil_tree.py`, `gen_handoff.py`, `unittest -W error::ResourceWarning`).
19. **مقفول تماماً:** **ممنوع تعديل أو حذف `builder_studio.py`** — ذكّر فهد بها في **كل رد**!
20. **تحديث إلزامي لـ `HANDOFF_PROMPT.md` بعد كل تعديل (حتى حرف واحد!)** عبر `scripts/gen_handoff.py`، ومراجعة أي تشخيص من دردشة الصور على الكود الفعلي أولاً!

## 3) الفريق الرسمي (16 وكيلاً بلا تداخل اختصاصات)
1. **القبطان** (`bashmodeer`) — القيادة والتوجيه العام فقط
2. **مرصاد** (`modakikko`) — مراجع فائق الصرامة والذكاء في كل المجالات (بشر، حيوان، طبيعة، دين، علوم، كود، أمان) قبل التسليم
3. **خوارزمي** (`mohandisko`) — كتابة وتعديل الكود فقط
4. **فتّاش** (`bahthangy`) — جلب البيانات والمصادر والترندات وتحليل ما يبحث عنه الناس فقط
5. **ذات نفسي** (`zekrayato`) — حفظ وتنظيم الذاكرة فقط
6. **رسّام** (`baseerangy`) — الإعلام البصري وتوليد الصور والفيديو فقط
7. **حارس** (`mahmeeko`) — الأمان والحماية وصدّ الاحتيال والاختراق والهندسة الاجتماعية والنسخ الاحتياطي فقط
8. **جسر** (`marbootko`) — الربط والأدوات والمهارات الخارجية فقط
9. **المِستر** (`mohaqqeqko`) — التحقق العلمي وتبسيط الدروس حتى 5 جولات فقط
10. **مرايا** (`nafsangy`) — تحليل السلوك ولغة الجسد والتواصل (غير طبي) فقط
11. **HR أفندي** (`hr_modarreb`) — تأهيل وتدريب وتقييم الوكلاء الجدد والقدامى فقط
12. **غربال** (`moragaa`) — الفحص الدوري (3 أيام) والتنظيف الشامل (10 أيام) فقط
13. **مختبرجي** (`mokhtabargy`) — اختبارات السرعة والجودة الفعلية فقط
14. **ميزان** (`meezan`) — القانون العالمي والمحلي والحقوق وتبسيط العقود (توعية قانونية فقط)
15. **بنّاء** (`bannaa`) — بناء التطبيقات والألعاب والمواقع وبرامج الكمبيوتر والهاتف بأحدث الأدوات فقط
16. **موزّع** (`muzawzea`) — تأليف وتلحين وتوزيع وإنتاج الأغاني والموسيقى بكل الأنواع فقط

## 4) خريطة الملفات الحية
- **CORE AI & BRAIN:** `agent.py`, `agents.py`, `logic_brain.py`, `decision_lab.py`, `knowledge_tools.py`, `sync_reminders.py`, `provider_health.py`, `self_eval.py`, `smart_router.py`, `memory_linker.py`, `memory_fts.py`, `cross_verify.py`, `study_coach.py`, `music_studio.py`, `goal_radar.py`, `accuracy_guard.py`, `privacy_shield.py`, `security_sentinel.py`, `conversation_memory.py`, `deep_thinker.py`, `offline_vault.py`, `termux_helper.py`, `greeting_engine.py`, `agent_arena.py`, `quota_guard.py`, `unified_commands.py`, `wake_intent.py`, `trend_radar.py`, `tools_radar.py`, `ad_studio.py`, `knowledge_autopilot.py`, `builder_studio.py`, `builder_architect.py`, `apk_updater.py`, `v241_toolkit.py`, `router_memory.py`, `router_text_utils.py`, `router_providers.py`, `zimil_suite.py`, `analyze_me.py`, `coaches_hub.py`, `shared_brain.py`, `goal_hub.py`, `phone_actions.py`, `voice_guard.py`, `providers_extra.py`, `system_directive.txt`
- **WEB SERVER & UI:** `web_app.py`, `web_routes_hub.py`, `v250_routes.py`, `v260_routes.py`, `telegram_bot.py`, `ui`, `tools`
- **SECURITY & CONFIG:** `auth.py`, `owner_biometrics.py`, `backup.py`, `privacy_packs.py`, `config.py`, `.env.example`, `.gitignore`, `.dockerignore`, `Dockerfile`, `requirements.txt`
- **ANDROID & CI:** `android`, `.github`
- **SCRIPTS & CLI:** `scripts`
- **CLOUDFLARE & EDGE:** `cloudflare`
- **DATA & MEMORY:** `data`
- **TESTS & QA:** `tests`
- **DOCS & NOTES:** `README.md`, `HANDOFF.md`, `HANDOFF_PROMPT.md`, `DOOZ_WORKFLOW.md`, `CONTINUITY.md`, `docs`

## 4b) FILE_NOTES — دليل ملف بملف (وظيفة كل ملف ومن يلمسه)
- `agent.py` — وكيل CLI محلي — تنفيذ أوامر شيل بحماية: denylist + رفض محارف الحقن + shlex/shell=False + تأكيد يدوي.
- `agents.py` — سجل الـ16 وكيلاً الرسمي (AGENT_ROSTER) + توزيع المهام — المصدر الوحيد لعدد الوكلاء وأسمائهم.
- `logic_brain.py` — منطق الاستدلال والتحقق من التعارضات المنطقية.
- `decision_lab.py` — مصفوفة/سجل القرارات مع التراجع (undo) وتسجيل الأسباب.
- `knowledge_tools.py` — أدوات المعرفة: بحث/استرجاع/تدقيق الدرس الموثّق.
- `sync_reminders.py` — مزامنة التذكيرات بين القنوات (تقويم ICS + تنبيهات).
- `provider_health.py` — صحة المزودات الحية + مؤشرات مثل telegram_secret_set + تسجيل الاستدعاءات.
- `self_eval.py` — التقييم الذاتي لجودة الردود وشارة الثقة.
- `smart_router.py` — توجيه سريع للموديل المناسب حسب نوع الطلب.
- `memory_linker.py` — ربط الدروس والذكريات ببعضها (رسوم معرفة).
- `memory_fts.py` — بحث نصي كامل FTS5 داخل SQLite (صفر API).
- `cross_verify.py` — تحقق مزدوج من المعلومات قبل التسليم.
- `study_coach.py` — كوتش المذاكرة وبطاقات المراجعة.
- `music_studio.py` — استوديو الأغاني مرحلتين (موزّع #16): مسودة ← موافقة ← إنتاج + Colab .ipynb.
- `goal_radar.py` — أولويات اليوم والأهداف اليومية.
- `accuracy_guard.py` — مقياس صدق المعلومات + قواعد التصحيح الدائمة (dooz rules).
- `privacy_shield.py` — درع الخصوصية: عزل غير المالك + تنظيف الردود + كشف تسريب الأسرار — لا يُفكّك أبداً.
- `security_sentinel.py` — سجل صدّ الاحتيال والهندسة الاجتماعية والاختبارات الأمنية.
- `conversation_memory.py` — ذاكرة المحادثة المؤقتة + تأكيدات الأفعال المؤجلة.
- `deep_thinker.py` — وضع التفكير المتأني متعدد الجولات.
- `offline_vault.py` — ڤولت الإجابات المؤكدة أوفلاين (JSONL) + ملخصات ما قبل الحذف — يُقرأ ولا يُهمل.
- `termux_helper.py` — شرح أخطاء Termux بالعربية (الغلط/السبب/الحل) + صندوق الأخطاء.
- `greeting_engine.py` — محرك الترحيب: ترحيب واحد فقط في أول رسالة/بعد /reset — بلا تكرار.
- `agent_arena.py` — أداء الوكلاء: ترتيب، مكافآت، عقوبات، 3 محاولات ثم إحالة لـ HR أفندي.
- `quota_guard.py` — حدود الاستخدام اليومية + التنظيف بمرحلتين (معاينة ← إذن ← حفظ ملخص ← حذف).
- `unified_commands.py` — طبقة الأوامر الموحّدة لكل القنوات (/help /wake /plan …) — أي ميزة جديدة تمر من هنا.
- `wake_intent.py` — فلتر النداء الصارم: «رد يا زميل» (أو «رد يازميل») و«بقول لك يا زميل» (أو «بقولك يا زميل») فقط — كل ما عداهما يُتجاهَل بما فيها «يا زميل رد» القديمة.
- `trend_radar.py` — رصد الترندات ونية البحث (فتّاش) — وضع أوفلاين آمن.
- `tools_radar.py` — رادار الأدوات المجانية الاستباقي بموافقة صريحة فقط.
- `ad_studio.py` — استوديو الحملات الإعلانية الكاملة.
- `knowledge_autopilot.py` — الدمج التلقائي للدروس عند >= 90% وصفر تعارضات فقط + إخلاء المسؤولية.
- `builder_studio.py` — 🔒 مقفول تماماً — ممنوع تعديل أو حذفه! ذكّر فهد بمراجعته في كل رد حتى يقرّر.
- `builder_architect.py` — مولّد المعمارية والمخططات للبناء (بنّاء #15).
- `apk_updater.py` — فحص أحدث إصدار APK + روابط التنزيل والبناء.
- `v241_toolkit.py` — أدوات مساعدة لإصدارات 2.4.x (حسابات وتحديثات سريعة).
- `router_memory.py` — الذاكرة والراوتر: جلسات، دروس، توجيه الموديلات، عزل guest، سجل القرارات — ملف ضخم حساس.
- `router_text_utils.py` — دوال نصية مساعدة للراوتر (تنظيف/تصنيف).
- `router_providers.py` — تعريفات مزودات الراوتر وسلالم الفشل.
- `zimil_suite.py` — الفحوصات الدورية: audit/leaderboard/playbooks/regression.
- `analyze_me.py` — صفحة «حلّلني» — تحليل الشخصية/السلوك غير الطبي (مرايا #10).
- `coaches_hub.py` — مركز الكوتشات: عادات، مقابلات، شريك — غير طبي دائماً.
- `shared_brain.py` — العقل المشترك: مشاركة الدروس المؤكدة بين المستخدمين مع مراجعة.
- `goal_hub.py` — محرك الأهداف: تقسيم الهدف على الـ16 وكيلاً + إيقاف عند الخطوات الحساسة.
- `phone_actions.py` — أفعال الهاتف: فتح روابط/نوافذ آمنة (https فقط) + ملاحظات.
- `voice_guard.py` — بصمة الصوت وقفل «اسمع صوتي أنا بس» + خصائص الصوت.
- `providers_extra.py` — مزودات إضافية مجانية (Cloudflare/Mistral/Cohere/بحث الويب/رادار النماذج).
- `system_directive.txt` — الموجّه الداخلي للوكيل (16 وكيلاً) — يُقرأ في كل تشغيل؛ عدّله بحذر شديد مع تحديث العدد فوراً.
- `web_app.py` — الخادم الرئيسي stdlib HTTP + كل المسارات + المصادقة (قفل دخول 429) + قفل webhook (fail-closed).
- `web_routes_hub.py` — طبقة توجيه Hub: يمرر إلى v250 ثم v260 (سلسلة boolean-return).
- `v250_routes.py` — مسارات إصدار 2.5/2.6 + تمرير لـ v260.
- `v260_routes.py` — أحدث المسارات (wake/check, trends, security …).
- `telegram_bot.py` — بوت تيليجرام: استقبال، أوامر، تفريغ صوت، مع خصوصية صارمة.
- `auth.py` — مصادقة المالك/المستخدم: PBKDF2-200k + جلسات SQLite + قفل مؤقت بعد 5 محاولات فاشلة.
- `backup.py` — نسخ احترافي محلي + Google Drive + استعادة آمنة (المالك فقط).
- `privacy_packs.py` — حزم خصوصية وتنظيف متقدمة.
- `config.py` — الإعدادات: APP_VERSION + BRAND_THEME (#339ec9) + المسارات — حدّث الإصدار هنا أولاً.
- `tools/` — أدوات الشل الآمنة: قراءة/كتابة محجوبة + فحص GitHub + بحث الويب + حماية الأسرار.
- `ui/` — الواجهة: index/hub/analyze-me/coaches/logic-lab + الأيقونات 🔒 icon-192/icon-512 ممنوع استبدالها.
- `scripts/` — سكربتات Termux: dooz.sh (CLI) + start/stop/restart + gen_handoff + zimil_tree + tg_poll + dooz_key.
- `.github/workflows/ci.yml` — فحص تلقائي عند كل push/PR: py_compile + bash -n + node --check + zimil_tree + unittest.
- `.github/workflows/build-apk.yml` — بناء APK عند تاج v*-apk ونشره في Releases.
- `Dockerfile + .dockerignore` — نشر Docker: ينسخ كل *.py و tools/ui/scripts — لا تُحذف أسطر الـ COPY.
- `tests/` — 83+ اختباراً: test_zimil_v2 (الأساسي) + web/auth/tools/router + test_v248_hardening.
- `HANDOFF_PROMPT.md` — 🔒 مولَّد بالكامل عبر gen_handoff.py — ممنوع التعديل اليدوي أبداً (سبب تعارض git pull).
- `HANDOFF.md` — أرشيف تاريخي v2.0.0 فقط — المرجع الحي هو HANDOFF_PROMPT.md.
- `README.md` — للجمهور فقط: مميزات وأوامر عامة ورابط APK — صفر أسماء ملفات داخلية أو أسرار.

## 5) مسارات الـ API الحالية (244 مساراً)
`/api/accuracy/check`, `/api/accuracy/correct`, `/api/accuracy/rules`, `/api/action-plan`, `/api/ads/generate`, `/api/ads/list`, `/api/agents`, `/api/agents/attempt`, `/api/agents/leaderboard`, `/api/agents/memories`, `/api/agents/votes`, `/api/analytics/summary`, `/api/analyze/answer`, `/api/analyze/link`, `/api/analyze/session`, `/api/analyze/sessions`, `/api/analyze/start`, `/api/apk/latest`, `/api/arena/action`, `/api/arena/board`, `/api/arena/compare`, `/api/ats/check`, `/api/audit/cleanup`, `/api/audit/resolve`, `/api/audit/run`, `/api/audit/status`, `/api/auth/biometric/challenge`, `/api/auth/biometric/email/start`, `/api/auth/biometric/email/verify`, `/api/auth/biometric/face/enroll`, `/api/auth/biometric/face/verify`, `/api/auth/biometric/voice/verify`, `/api/auth/login`, `/api/auth/logout`, `/api/auth/owner/email`, `/api/auth/owner/passphrase`, `/api/auth/owner/phrase`, `/api/auth/owner/reset`, `/api/auth/owner/unbind`, `/api/auth/owner/update`, `/api/auth/setup`, `/api/auth/status`, `/api/auth/users`, `/api/backups`, `/api/backups/drive/restore`, `/api/backups/drive/upload`, `/api/backups/local`, `/api/backups/local/download`, `/api/backups/local/restore`, `/api/benchmark`, `/api/brain/pack/export`, `/api/brain/pack/import`, `/api/brain/shared`, `/api/brain/shared/contribute`, `/api/brain/shared/pull-url`, `/api/brain/shared/review`, `/api/brain/shared/sync-merge`, `/api/brain/shared/vote`, `/api/brain/starter`, `/api/brief`, `/api/build/create`, `/api/build/download`, `/api/build/list`, `/api/builder/architect`, `/api/builder/generate`, `/api/builder/request-tools`, `/api/builder/stack`, `/api/chat/stream`, `/api/chats`, `/api/chats/delete`, `/api/chats/export`, `/api/chats/new`, `/api/chats/rename`, `/api/chats/repo`, `/api/chats/switch`, `/api/cleanup/execute`, `/api/cleanup/preview`, `/api/coaches/habits`, `/api/coaches/habits/save`, `/api/coaches/habits/toggle`, `/api/coaches/interview`, `/api/coaches/interview/answer`, `/api/coaches/interview/start`, `/api/coaches/partner`, `/api/coaches/partner/answer`, `/api/coaches/partner/consent`, `/api/coaches/partner/create`, `/api/coaches/partner/join`, `/api/coaches/partner/qr`, `/api/command`, `/api/connectors/guide`, `/api/decision/matrix`, `/api/decisions`, `/api/decisions/undo`, `/api/digest`, `/api/digest/telegram/preview`, `/api/digest/telegram/send`, `/api/docs`, `/api/docs/ask`, `/api/drift/scan`, `/api/eval/reply`, `/api/favorites`, `/api/feedback/message`, `/api/flashcards`, `/api/flashcards/review`, `/api/github/connect`, `/api/github/diff`, `/api/github/file`, `/api/github/link`, `/api/github/pr`, `/api/github/repo`, `/api/github/repos`, `/api/github/status`, `/api/goals`, `/api/goals/advance`, `/api/goals/daily`, `/api/guest/chat`, `/api/handoff`, `/api/hub/packs`, `/api/hub/packs/install`, `/api/hub/packs/vote`, `/api/hypotheses`, `/api/hypotheses/resolve`, `/api/image/file`, `/api/image/generate`, `/api/knowledge/conflicts`, `/api/knowledge/decide`, `/api/knowledge/ingest`, `/api/knowledge/pending`, `/api/knowledge/search`, `/api/knowledge/sources`, `/api/live/files`, `/api/logic/analyze`, `/api/logic/check-conflicts`, `/api/logic/edge`, `/api/logic/fact`, `/api/logic/feedback`, `/api/logic/graph`, `/api/logic/knowledge`, `/api/logic/predict`, `/api/logic/rule`, `/api/logo/download`, `/api/media/analyze`, `/api/media/local`, `/api/media/video`, `/api/memory`, `/api/memory/audit`, `/api/memory/conflicts`, `/api/memory/digest`, `/api/memory/export`, `/api/memory/export/jsonl`, `/api/memory/feedback`, `/api/memory/fts`, `/api/memory/graph`, `/api/memory/graph/context`, `/api/memory/graph/scan`, `/api/memory/import`, `/api/memory/parse`, `/api/memory/verify`, `/api/memory/weekly`, `/api/models`, `/api/models/radar`, `/api/models/radar/benchmark`, `/api/models/radar/ping`, `/api/models/radar/resolve`, `/api/models/radar/scan`, `/api/music/audio`, `/api/music/colab-notebook`, `/api/music/draft`, `/api/music/genres`, `/api/music/produce`, `/api/notes`, `/api/ocr`, `/api/phone/intent`, `/api/phone/permissions`, `/api/playbooks`, `/api/playbooks/use`, `/api/practice/history`, `/api/practice/submit`, `/api/profile`, `/api/profile/clear`, `/api/providers/guide`, `/api/providers/health`, `/api/quota/status`, `/api/regression`, `/api/regression/run`, `/api/reminders`, `/api/reminders/alerts`, `/api/reminders/feed.ics`, `/api/reminders/parse`, `/api/reminders/sync`, `/api/router/plan`, `/api/routines`, `/api/routines/run`, `/api/savings`, `/api/savings/cost`, `/api/search/all`, `/api/security/check`, `/api/security/log`, `/api/settings`, `/api/skills`, `/api/skills/delete`, `/api/skills/install`, `/api/skills/toggle`, `/api/status`, `/api/study/cards`, `/api/study/generate`, `/api/study/review`, `/api/tasks`, `/api/tasks/toggle`, `/api/telegram/webhook`, `/api/templates`, `/api/termux/explain`, `/api/termux/inbox`, `/api/termux/log`, `/api/termux/resolve`, `/api/theme`, `/api/think`, `/api/time`, `/api/tools`, `/api/tools/decide`, `/api/tools/helper`, `/api/tools/inspect`, `/api/tools/radar`, `/api/tools/requests`, `/api/tools/run`, `/api/tools/toggle`, `/api/trends`, `/api/trends/analyze`, `/api/tts`, `/api/usage`, `/api/user/connections`, `/api/verify/dual`, `/api/voice/enroll`, `/api/voice/lock`, `/api/voice/presets`, `/api/voice/profile`, `/api/voice/sample`, `/api/voice/transcribe`, `/api/voice/verify`, `/api/wake/check`, `/api/workspace/snapshot`, `/api/workspaces`, `/api/workspaces/activate`

## 6) الأوامر الموحّدة (`unified_commands.py`) وCLI (`zimil` / `dooz`)
- **داخل الشات/تيليجرام/API (`/api/command`):** `/start`, `/help`, `/plan`, `/voice`, `/reset`, `/logo`, `/arena`, `/clean`, `/trends`, `/wake`, `/ads`, `/build`, `/architect`, `/music`, `/goals`, `/rules`, `/theme`, `/apk`, `/know`, `/think`, `/digest`, `/study`, `/errors`, `/tools`, `/security`, `/testpublic`, `/remind`, `/handoff`.
- **في Termux (`zimil` أو `dooz`):** `update`, `logo`, `arena`, `clean [yes]`, `trends [EG|SA|US|tech]`, `wake "<جملة>"`, `tools`, `ads "<منتج>"`, `build <kind> <title>`, `architect <tgt> <goal>`, `music "<idea>"`, `goals`, `rules`, `theme`, `apk`, `know "<سؤال>"`, `think "<سؤال>"`, `digest`, `study`, `testpublic`, `err "<error>"`, `errors`, `security`, `handoff`, `tg-poll [status|stop|fg]`, `tg-hook`, `tg-link`, `key`, `map`, `turbo` / `eco` / `stop`.

## 7) أسماء متغيرات `.env` المدعومة (بدون أي قيم سرية)
`GEMINI_API_KEY`, `GROQ_API_KEY`, `OPENROUTER_API_KEY`, `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN`, `MISTRAL_API_KEY`, `COHERE_API_KEY`, `OPENAI_API_KEY`, `OPENAI_BASE_URL`, `OPENAI_MODEL`, `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL`, `OLLAMA_BASE_URL`, `DOOZ_HOST`, `DOOZ_PORT`, `DOOZ_ACCESS_TOKEN`, `DOOZ_ALLOWED_ORIGINS`, `DOOZ_REQUEST_TIMEOUT`, `DOOZ_MAX_HISTORY`, `DOOZ_THINKING_LEVEL`, `DOOZ_STALE_DAYS`, `GITHUB_TOKEN`, `GITHUB_USERNAME`, `DOOZ_DEFAULT_GITHUB_REPO`, `GOOGLE_DRIVE_CLIENT_ID`, `GOOGLE_DRIVE_CLIENT_SECRET`, `GOOGLE_DRIVE_REFRESH_TOKEN`, `GOOGLE_DRIVE_ACCESS_TOKEN`, `GOOGLE_DRIVE_FOLDER_ID`, `DOOZ_SMTP_HOST`, `DOOZ_SMTP_PORT`, `DOOZ_SMTP_USER`, `DOOZ_SMTP_PASS`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_OWNER_CHAT_ID`, `TELEGRAM_WEBHOOK_SECRET`, `PUBLIC_BASE_URL`

## 8) أوامر إعادة توليد هذا البرومت والتأكد منه
```bash
python3 scripts/gen_handoff.py && python3 -m unittest discover -s tests -q
```
