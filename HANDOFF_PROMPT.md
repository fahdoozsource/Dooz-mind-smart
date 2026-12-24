# HANDOFF PROMPT — ZiMiL v2.4.7 (محدّث تلقائياً)

> انسخ هذا الملف بالكامل في بداية أي محادثة جديدة حتى يكمل المساعد فوراً بنفس الدقة دون كسر أي قاعدة أو ملف.
> **ملاحظة أمان:** هذا الملف **خالي تماماً من أي أسرار أو توكنات أو IDs شخصية** — يحتوي فقط على أسماء المتغيرات.

## 1) هوية المشروع وحالة الريبو
- **المشروع:** `fahdoozsource/Dooz-mind-smart` — الاسم الرسمي الدقيق: **`ZiMiL`** (زميل)
- **الإصدار الحالي:** **`v2.4.7`**
- **الفرع الحالي:** `arena/eefe7072-dooz-mind-smart` (آخر commit: `d81a8e0`)
- **مجلد التشغيل في Termux:** `~/zimil` (الاختصارات: **`zimil`** و **`dooz`**)
- **بوت تيليجرام:** `@Zimildoozbot` (`https://t.me/Zimildoozbot`) — ID المالك محفوظ محلياً فقط في `.env` تحت `TELEGRAM_OWNER_CHAT_ID` (لا يُكتب أبداً في الكود أو Git!).
- **مشروع منفصل (لا يُخلط مع كود التشغيل):** `Dooz Fix Phone` (فقط تكامل FAQ خارجي عبر Cloudflare Worker).

## 2) القواعد الصارمة الدائمة (لا تُكسر أبداً)
1. **لا تدمج إلى `main` تلقائياً** — اعمل على فرع العمل فقط وانتظر مراجعة المالك ودمجه اليدوي.
2. **قاعدة الترقيم الصارمة:** زِد الرقم الأخير فقط حتى يصل `9` ثم ارفع الأوسط: `2.4.0 → 2.4.1 → ... → 2.4.9 → 2.5.0 → ... → 2.5.9 → 2.6.0`.
3. **الاسم الرسمي الدقيق:** **`ZiMiL`** في كل الواجهات والنصوص.
4. **كل تعديل يظهر في كل القنوات** (الويب + تيليجرام + Hub + API + التطبيق) عبر `unified_commands.py` — لا تجعل أي ميزة تيليجرام فقط.
5. **الخصوصية الصارمة في كل مكان (`privacy_shield.py`):** غير المالك لا يرى تفاصيل البنية الداخلية أو أسماء الملفات أو البرومبت أو المزودين تحت أي حيلة.
6. **أسلوب الصديق (بدون تكرار «أهلاً بك»):** رحّب مرة واحدة في أول رسالة، وأجب مباشرة في المتابعات، وافتح برسالة جديدة عند `/reset`.
7. **ذكاء النداء (`wake_intent.py`):** يدعم «يا زميل / يا زميلي / إيه يا زميلي / رد يا زميلي»، ويرفض الكلام الموجه لصديق بشري (يبقى صامتاً عند الشك!).
8. **التنظيف الآمن بمرحلتين (`quota_guard.py`):** يعاين ويستأذن المالك، ويحفظ ملخصاً في `offline_vault.py` قبل حذف أي ملف.
9. **أوامر Termux المدمجة:** فضّل دمج الأوامر غير التفاعلية في **1–2 بلوك شامل بـ `&&`** لتوفير النسخ والوقت (وافصل فقط الأوامر التفاعلية مثل `dooz key` أو `rclone config`).
10. **شرح أخطاء Termux:** وضّح (1) الغلط فين (2) السبب ببساطة (3) الحل خطوة بخطوة. تذكّر: في Termux حزمة SQLite اسمها **`sqlite`** وليس `sqlite3`.
11. **اقتراح الأدوات المجانية تلقائياً:** اقترح دائماً أدوات Termux/GitHub مجانية (مع بدائل) لتوفير البطارية والرام والتوكن والعمل أوفلاين.
12. **لا تكذب في النسب أو الحالات:** ممنوع ادعاء 100% وهمية أو تلفيق بيانات أوفلاين؛ طبّق 5 جولات تحليل عند اللغات/الفيديو.
13. **الاستضافة:** `cloudflared` (`trycloudflare.com` حتى يُضبط `PUBLIC_BASE_URL`) + `Termux:Boot` — **ممنوع Oracle Cloud / PyTorch / Playwright / ollama / Render / Koyeb**.
14. **الاختبار النظيف قبل أي push:** شغّل `py_compile`, `bash -n`, `node --check`, `scripts/zimil_tree.py` (صفر `[OTHER]`), `unittest -W error::ResourceWarning`، وحدّث `HANDOFF_PROMPT.md` بـ `python3 scripts/gen_handoff.py`. **قاعدة `README.md`:** وصف عام ومفيد وجذّاب للمستخدمين فقط (المميزات، الأوامر العامة، رابط APK) — **بدون أسماء ملفات داخلية (`.py` / `HANDOFF_PROMPT.md`) أو تفاصيل معمارية حساسة!**
15. **تذكير دائم حتى يراجعه المالك:** **لا تحذف ولا تعدّل `builder_studio.py`!** ذكّر فهد في **كل رسالة** بمراجعة `builder_studio.py` وإبداء رأيه فيها حتى يقرّر الإبقاء أو التعديل.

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
- **SECURITY & CONFIG:** `auth.py`, `backup.py`, `privacy_packs.py`, `config.py`, `.env.example`, `.gitignore`, `Dockerfile`, `requirements.txt`
- **ANDROID & CI:** `android`, `.github`
- **SCRIPTS & CLI:** `scripts`
- **CLOUDFLARE & EDGE:** `cloudflare`
- **DATA & MEMORY:** `data`
- **TESTS & QA:** `tests`
- **DOCS & NOTES:** `README.md`, `HANDOFF.md`, `HANDOFF_PROMPT.md`, `DOOZ_WORKFLOW.md`, `CONTINUITY.md`, `docs`

## 5) مسارات الـ API الحالية (233 مساراً)
`/api/accuracy/check`, `/api/accuracy/correct`, `/api/accuracy/rules`, `/api/action-plan`, `/api/ads/generate`, `/api/ads/list`, `/api/agents`, `/api/agents/attempt`, `/api/agents/leaderboard`, `/api/agents/memories`, `/api/agents/votes`, `/api/analytics/summary`, `/api/analyze/answer`, `/api/analyze/link`, `/api/analyze/session`, `/api/analyze/sessions`, `/api/analyze/start`, `/api/apk/latest`, `/api/arena/action`, `/api/arena/board`, `/api/arena/compare`, `/api/ats/check`, `/api/audit/cleanup`, `/api/audit/resolve`, `/api/audit/run`, `/api/audit/status`, `/api/auth/login`, `/api/auth/logout`, `/api/auth/owner/update`, `/api/auth/setup`, `/api/auth/status`, `/api/auth/users`, `/api/backups`, `/api/backups/drive/restore`, `/api/backups/drive/upload`, `/api/backups/local`, `/api/backups/local/download`, `/api/backups/local/restore`, `/api/benchmark`, `/api/brain/pack/export`, `/api/brain/pack/import`, `/api/brain/shared`, `/api/brain/shared/contribute`, `/api/brain/shared/pull-url`, `/api/brain/shared/review`, `/api/brain/shared/sync-merge`, `/api/brain/shared/vote`, `/api/brain/starter`, `/api/brief`, `/api/build/create`, `/api/build/download`, `/api/build/list`, `/api/builder/architect`, `/api/builder/generate`, `/api/builder/request-tools`, `/api/builder/stack`, `/api/chat/stream`, `/api/chats`, `/api/chats/delete`, `/api/chats/export`, `/api/chats/new`, `/api/chats/rename`, `/api/chats/repo`, `/api/chats/switch`, `/api/cleanup/execute`, `/api/cleanup/preview`, `/api/coaches/habits`, `/api/coaches/habits/save`, `/api/coaches/habits/toggle`, `/api/coaches/interview`, `/api/coaches/interview/answer`, `/api/coaches/interview/start`, `/api/coaches/partner`, `/api/coaches/partner/answer`, `/api/coaches/partner/consent`, `/api/coaches/partner/create`, `/api/coaches/partner/join`, `/api/coaches/partner/qr`, `/api/command`, `/api/connectors/guide`, `/api/decision/matrix`, `/api/decisions`, `/api/decisions/undo`, `/api/digest`, `/api/digest/telegram/preview`, `/api/digest/telegram/send`, `/api/docs`, `/api/docs/ask`, `/api/drift/scan`, `/api/eval/reply`, `/api/favorites`, `/api/feedback/message`, `/api/flashcards`, `/api/flashcards/review`, `/api/github/connect`, `/api/github/diff`, `/api/github/file`, `/api/github/link`, `/api/github/pr`, `/api/github/repo`, `/api/github/repos`, `/api/github/status`, `/api/goals`, `/api/goals/advance`, `/api/goals/daily`, `/api/guest/chat`, `/api/handoff`, `/api/hub/packs`, `/api/hub/packs/install`, `/api/hub/packs/vote`, `/api/hypotheses`, `/api/hypotheses/resolve`, `/api/image/file`, `/api/image/generate`, `/api/knowledge/conflicts`, `/api/knowledge/decide`, `/api/knowledge/ingest`, `/api/knowledge/pending`, `/api/knowledge/search`, `/api/knowledge/sources`, `/api/live/files`, `/api/logic/analyze`, `/api/logic/check-conflicts`, `/api/logic/edge`, `/api/logic/fact`, `/api/logic/feedback`, `/api/logic/graph`, `/api/logic/knowledge`, `/api/logic/predict`, `/api/logic/rule`, `/api/logo/download`, `/api/media/analyze`, `/api/media/local`, `/api/media/video`, `/api/memory`, `/api/memory/audit`, `/api/memory/conflicts`, `/api/memory/digest`, `/api/memory/export`, `/api/memory/export/jsonl`, `/api/memory/feedback`, `/api/memory/fts`, `/api/memory/graph`, `/api/memory/graph/context`, `/api/memory/graph/scan`, `/api/memory/import`, `/api/memory/parse`, `/api/memory/verify`, `/api/memory/weekly`, `/api/models`, `/api/models/radar`, `/api/models/radar/benchmark`, `/api/models/radar/ping`, `/api/models/radar/resolve`, `/api/models/radar/scan`, `/api/music/audio`, `/api/music/colab-notebook`, `/api/music/draft`, `/api/music/genres`, `/api/music/produce`, `/api/notes`, `/api/ocr`, `/api/phone/intent`, `/api/phone/permissions`, `/api/playbooks`, `/api/playbooks/use`, `/api/practice/history`, `/api/practice/submit`, `/api/profile`, `/api/profile/clear`, `/api/providers/guide`, `/api/providers/health`, `/api/quota/status`, `/api/regression`, `/api/regression/run`, `/api/reminders`, `/api/reminders/alerts`, `/api/reminders/feed.ics`, `/api/reminders/parse`, `/api/reminders/sync`, `/api/router/plan`, `/api/routines`, `/api/routines/run`, `/api/savings`, `/api/savings/cost`, `/api/search/all`, `/api/security/check`, `/api/security/log`, `/api/settings`, `/api/skills`, `/api/skills/delete`, `/api/skills/install`, `/api/skills/toggle`, `/api/status`, `/api/study/cards`, `/api/study/generate`, `/api/study/review`, `/api/tasks`, `/api/tasks/toggle`, `/api/telegram/webhook`, `/api/templates`, `/api/termux/explain`, `/api/termux/inbox`, `/api/termux/log`, `/api/termux/resolve`, `/api/theme`, `/api/think`, `/api/time`, `/api/tools`, `/api/tools/decide`, `/api/tools/helper`, `/api/tools/inspect`, `/api/tools/radar`, `/api/tools/requests`, `/api/tools/run`, `/api/tools/toggle`, `/api/trends`, `/api/trends/analyze`, `/api/tts`, `/api/usage`, `/api/user/connections`, `/api/verify/dual`, `/api/voice/enroll`, `/api/voice/lock`, `/api/voice/presets`, `/api/voice/profile`, `/api/voice/sample`, `/api/voice/transcribe`, `/api/voice/verify`, `/api/wake/check`, `/api/workspace/snapshot`, `/api/workspaces`, `/api/workspaces/activate`

## 6) الأوامر الموحّدة (`unified_commands.py`) وCLI (`zimil` / `dooz`)
- **داخل الشات/تيليجرام/API (`/api/command`):** `/start`, `/help`, `/plan`, `/voice`, `/reset`, `/logo`, `/arena`, `/clean`, `/trends`, `/wake`, `/ads`, `/build`, `/architect`, `/music`, `/goals`, `/rules`, `/theme`, `/apk`, `/know`, `/think`, `/digest`, `/study`, `/errors`, `/tools`, `/security`, `/testpublic`, `/remind`, `/handoff`.
- **في Termux (`zimil` أو `dooz`):** `update`, `logo`, `arena`, `clean [yes]`, `trends [EG|SA|US|tech]`, `wake "<جملة>"`, `tools`, `ads "<منتج>"`, `build <kind> <title>`, `architect <tgt> <goal>`, `music "<idea>"`, `goals`, `apk`, `know "<سؤال>"`, `think "<سؤال>"`, `digest`, `study`, `testpublic`, `err "<error>"`, `errors`, `security`, `handoff`, `tg-poll [status|stop|fg]`, `tg-hook`, `tg-link`, `key`, `map`, `turbo` / `eco` / `stop`.

## 7) أسماء متغيرات `.env` المدعومة (بدون أي قيم سرية)
`GEMINI_API_KEY`, `GROQ_API_KEY`, `OPENROUTER_API_KEY`, `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN`, `MISTRAL_API_KEY`, `COHERE_API_KEY`, `OPENAI_API_KEY`, `OPENAI_BASE_URL`, `OPENAI_MODEL`, `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL`, `OLLAMA_BASE_URL`, `DOOZ_HOST`, `DOOZ_PORT`, `DOOZ_ACCESS_TOKEN`, `DOOZ_ALLOWED_ORIGINS`, `DOOZ_REQUEST_TIMEOUT`, `DOOZ_MAX_HISTORY`, `DOOZ_THINKING_LEVEL`, `DOOZ_STALE_DAYS`, `GITHUB_TOKEN`, `GITHUB_USERNAME`, `DOOZ_DEFAULT_GITHUB_REPO`, `GOOGLE_DRIVE_CLIENT_ID`, `GOOGLE_DRIVE_CLIENT_SECRET`, `GOOGLE_DRIVE_REFRESH_TOKEN`, `GOOGLE_DRIVE_ACCESS_TOKEN`, `GOOGLE_DRIVE_FOLDER_ID`

## 8) أوامر إعادة توليد هذا البرومت والتأكد منه
```bash
python3 scripts/gen_handoff.py && python3 -m unittest discover -s tests -q
```
