# HANDOFF PROMPT — ZiMiL (محدّث تلقائياً)

> انسخ هذا الملف بالكامل في بداية أي محادثة جديدة حتى يكمل المساعد الجديد الشغل دون كسر أي قاعدة أو ملف. ملاحظة أمان: هذا الملف لا يحتوي على أي أسرار أو توكنات أو IDs شخصية — يحتوي فقط على أسماء المتغيرات ووصف القدرات والقواعد.

## (1) هوية المشروع وحالته الآن

- **المشروع:** ZiMiL (زميل) — مساعد ذكاء اصطناعي عربي شخصي، محلي أولاً ومجاني.
- **الفرع الحالي:** `arena/b2e7a0ed-dooz-mind-smart` (آخر commit: `5282c0e`)
- **إصدار كاش الواجهة (SW):** `zimil-v2.8.4`
- **الإصدار الحالي:** ZiMiL v2.8.4
- **عدد الأدوات الداخلية:** 57 أداة
- **مجلد التشغيل في Termux:** `~/zimil` (الاختصارات: `zimil` و`dooz`)
- **بوت تيليجرام:** `@Zimildoozbot` (المالك فقط) — `TELEGRAM_OWNER_CHAT_ID` يُكتب في `.env` على الجهاز فقط، صفر أسرار في الكود.
- **أسماء متغيرات البيئة المطلوبة (قيمها في `.env` على الجهاز فقط):**
  - `GEMINI_API_KEY`
  - `GROQ_API_KEY`
  - `OPENROUTER_API_KEY`
  - `CLOUDFLARE_ACCOUNT_ID`
  - `CLOUDFLARE_API_TOKEN`
  - `MISTRAL_API_KEY`
  - `COHERE_API_KEY`
  - `DEEPSEEK_API_KEY`
  - `FIRECRAWL_API_KEY`
  - `OPENAI_API_KEY`
  - `OPENAI_BASE_URL`
  - `OPENAI_MODEL`
  - `ANTHROPIC_API_KEY`
  - `ANTHROPIC_MODEL`
  - `OLLAMA_BASE_URL`
  - `GEMINI_API_KEY_2`
  - `GROQ_API_KEY_2`
  - `OPENROUTER_API_KEY_2`
  - `ANTHROPIC_API_KEY_2`
  - `OPENAI_API_KEY_2`
  - `MISTRAL_API_KEY_2`
  - `COHERE_API_KEY_2`
  - `DEEPSEEK_API_KEY_2`
  - `DEEPSEEK_API_KEY_3`
  - `ZIMIL_SECURITY_SCAN`
  - `ZIMIL_SECURITY_SCAN_HOURS`
  - `DOOZ_HOST`
  - `DOOZ_PORT`
  - `DOOZ_ACCESS_TOKEN`
  - `DOOZ_ALLOWED_ORIGINS`
  - `DOOZ_REQUEST_TIMEOUT`
  - `DOOZ_MAX_HISTORY`
  - `DOOZ_THINKING_LEVEL`
  - `DOOZ_STALE_DAYS`
  - `GITHUB_TOKEN`
  - `GITHUB_USERNAME`
  - `DOOZ_DEFAULT_GITHUB_REPO`
  - `GOOGLE_DRIVE_CLIENT_ID`
  - `GOOGLE_DRIVE_CLIENT_SECRET`
  - `GOOGLE_DRIVE_REFRESH_TOKEN`
  - `GOOGLE_DRIVE_ACCESS_TOKEN`
  - `GOOGLE_DRIVE_FOLDER_ID`
  - `DOOZ_SMTP_HOST`
  - `DOOZ_SMTP_PORT`
  - `DOOZ_SMTP_USER`
  - `DOOZ_SMTP_PASS`
  - `ZIMIL_AGENT_MODELS`
  - `ZIMIL_IMAGE_DAILY_CAP`
  - `ZIMIL_VIDEO_DAILY_CAP`
  - `TELEGRAM_BOT_TOKEN`
  - `TELEGRAM_OWNER_CHAT_ID`
  - `TELEGRAM_WEBHOOK_SECRET`
  - `PUBLIC_BASE_URL`
  - `ZIMIL_API_KEY`
- **مسارات API الحالية:** `/api/accuracy/check`، `/api/accuracy/correct`، `/api/accuracy/rules`، `/api/action-plan`، `/api/ads/generate`، `/api/ads/list`، `/api/agents`، `/api/agents/attempt`، `/api/agents/leaderboard`، `/api/agents/memories`، `/api/agents/votes`، `/api/analytics/summary`، `/api/analyze/answer`، `/api/analyze/link`، `/api/analyze/session`، `/api/analyze/sessions`، `/api/analyze/start`، `/api/apk/latest`، `/api/app/download`، `/api/app/version`، `/api/arena/action`، `/api/arena/board`، `/api/arena/compare`، `/api/ats/check`، `/api/audit/cleanup`، `/api/audit/resolve`، `/api/audit/run`، `/api/audit/status`، `/api/auth/assistant-name`، `/api/auth/biometric/`، `/api/auth/biometric/challenge`، `/api/auth/biometric/email/start`، `/api/auth/biometric/email/verify`، `/api/auth/biometric/face/enroll`، `/api/auth/biometric/face/verify`، `/api/auth/biometric/voice/verify`، `/api/auth/guest`، `/api/auth/login`، `/api/auth/logout`، `/api/auth/me/email`، `/api/auth/owner/email`، `/api/auth/owner/passphrase`، `/api/auth/owner/phrase`، `/api/auth/owner/reset`، `/api/auth/owner/unbind`، `/api/auth/owner/update`، `/api/auth/password-reset`، `/api/auth/password-reset/confirm`، `/api/auth/register`، `/api/auth/resend-code`، `/api/auth/setup`، `/api/auth/status`، `/api/auth/users`، `/api/auth/verify-email`، `/api/backup/verify`، `/api/backups`، `/api/backups/drive/branch/close`، `/api/backups/drive/branches`، `/api/backups/drive/list`، `/api/backups/drive/open-version`، `/api/backups/drive/replace-latest`، `/api/backups/drive/replace-version`، `/api/backups/drive/restore`، `/api/backups/drive/upload`، `/api/backups/local`، `/api/backups/local/download`، `/api/backups/local/restore`، `/api/benchmark`، `/api/brain/pack/export`، `/api/brain/pack/import`، `/api/brain/shared`، `/api/brain/shared/contribute`، `/api/brain/shared/pull-url`، `/api/brain/shared/review`، `/api/brain/shared/sync-merge`، `/api/brain/shared/vote`، `/api/brain/starter`، `/api/brief`، `/api/bubble/action`، `/api/bubble/pending`، `/api/build/create`، `/api/build/download`، `/api/build/list`، `/api/builder/architect`، `/api/builder/generate`، `/api/builder/request-tools`، `/api/builder/stack`، `/api/chat/checkpoint`، `/api/chat/resume`، `/api/chat/stop`، `/api/chat/stream`، `/api/chats`، `/api/chats/delete`، `/api/chats/export`، `/api/chats/new`، `/api/chats/rename`، `/api/chats/repo`، `/api/chats/switch`، `/api/cleanup/execute`، `/api/cleanup/preview`، `/api/coaches/habits`، `/api/coaches/habits/save`، `/api/coaches/habits/toggle`، `/api/coaches/interview`، `/api/coaches/interview/answer`، `/api/coaches/interview/start`، `/api/coaches/partner`، `/api/coaches/partner/answer`، `/api/coaches/partner/consent`، `/api/coaches/partner/create`، `/api/coaches/partner/join`، `/api/coaches/partner/qr`، `/api/command`، `/api/company/`، `/api/connections`، `/api/connections/status`، `/api/connectors`، `/api/connectors/guide`، `/api/corrections/feedback`، `/api/decision/matrix`، `/api/decisions`، `/api/decisions/undo`، `/api/devices`، `/api/devices/confirm`، `/api/devices/link-code`، `/api/devices/ping`، `/api/devices/unlink`، `/api/digest`، `/api/digest-reports`، `/api/digest/telegram/preview`، `/api/digest/telegram/send`، `/api/docs`، `/api/docs/ask`، `/api/drift/scan`، `/api/eval/reply`، `/api/faults`، `/api/favorites`، `/api/feedback/message`، `/api/flashcards`، `/api/flashcards/review`، `/api/github`، `/api/github/connect`، `/api/github/diff`، `/api/github/file`، `/api/github/link`، `/api/github/pr`، `/api/github/repo`، `/api/github/repos`، `/api/github/status`، `/api/goals`، `/api/goals/advance`، `/api/goals/daily`، `/api/guest/chat`، `/api/handoff`، `/api/health`، `/api/hub/packs`، `/api/hub/packs/install`، `/api/hub/packs/vote`، `/api/hypotheses`، `/api/hypotheses/resolve`، `/api/image/file`، `/api/image/generate`، `/api/keys/status`، `/api/knowledge/conflicts`، `/api/knowledge/decide`، `/api/knowledge/ingest`، `/api/knowledge/pending`، `/api/knowledge/search`، `/api/knowledge/sources`، `/api/lessons`، `/api/live`، `/api/live/files`، `/api/logic/analyze`، `/api/logic/check-conflicts`، `/api/logic/edge`، `/api/logic/fact`، `/api/logic/feedback`، `/api/logic/graph`، `/api/logic/knowledge`، `/api/logic/predict`، `/api/logic/rule`، `/api/logo/download`، `/api/media/analyze`، `/api/media/local`، `/api/media/video`، `/api/memory`، `/api/memory/audit`، `/api/memory/conflicts`، `/api/memory/delete`، `/api/memory/digest`، `/api/memory/edit`، `/api/memory/export`، `/api/memory/export/jsonl`، `/api/memory/feedback`، `/api/memory/fts`، `/api/memory/graph`، `/api/memory/graph/context`، `/api/memory/graph/scan`، `/api/memory/import`، `/api/memory/parse`، `/api/memory/verify`، `/api/memory/weekly`، `/api/models`، `/api/models/radar`، `/api/models/radar/benchmark`، `/api/models/radar/ping`، `/api/models/radar/resolve`، `/api/models/radar/scan`، `/api/music/audio`، `/api/music/colab-notebook`، `/api/music/draft`، `/api/music/genres`، `/api/music/produce`، `/api/notes`، `/api/ocr`، `/api/offline-pack`، `/api/owner-memory`، `/api/owner/corrections`، `/api/owner/notify`، `/api/owner/sandbox-credentials`، `/api/phone/intent`، `/api/phone/permissions`، `/api/platform-keys`، `/api/playbooks`، `/api/playbooks/use`، `/api/practice/history`، `/api/practice/submit`، `/api/profile`، `/api/profile/clear`، `/api/profile/name`، `/api/providers`، `/api/providers/guide`، `/api/providers/health`، `/api/quota/status`، `/api/regression`، `/api/regression/run`، `/api/reminders`، `/api/reminders/alerts`، `/api/reminders/parse`، `/api/reminders/sync`، `/api/reply-style`، `/api/reports/create`، `/api/reports/file`، `/api/reports/list`، `/api/reports/review`، `/api/router/plan`، `/api/routines`، `/api/routines/run`، `/api/rules`، `/api/savings`، `/api/savings/cost`، `/api/search`، `/api/search/all`، `/api/security/check`، `/api/security/log`، `/api/security/scan`، `/api/security/status`، `/api/self-inspect`، `/api/self-inspect/cleanup`، `/api/settings`، `/api/skills`، `/api/skills/delete`، `/api/skills/install`، `/api/skills/toggle`، `/api/status`، `/api/stt/offline`، `/api/study/cards`، `/api/study/generate`، `/api/study/review`، `/api/system`، `/api/tasks`، `/api/tasks/toggle`، `/api/telegram/webhook`، `/api/templates`، `/api/termux/explain`، `/api/termux/inbox`، `/api/termux/log`، `/api/termux/resolve`، `/api/theme`، `/api/think`، `/api/time`، `/api/tools`، `/api/tools/catalog`، `/api/tools/decide`، `/api/tools/helper`، `/api/tools/inspect`، `/api/tools/install_catalog`، `/api/tools/proposals`، `/api/tools/radar`، `/api/tools/request`، `/api/tools/requests`، `/api/tools/run`، `/api/tools/toggle`، `/api/training/candidates`، `/api/training/nightly`، `/api/training/run`، `/api/training/sources`، `/api/training/status`، `/api/trends`، `/api/trends/analyze`، `/api/tts`، `/api/usage`، `/api/user/connections`، `/api/verify/dual`، `/api/video/analyze`، `/api/video/execute`، `/api/voice`، `/api/voice/approve`، `/api/voice/enroll`، `/api/voice/lock`، `/api/voice/presets`، `/api/voice/profile`، `/api/voice/sample`، `/api/voice/transcribe`، `/api/voice/verify`، `/api/wake/afar`، `/api/wake/afar/status`، `/api/wake/check`، `/api/wake/verify-voice`، `/api/workspace/snapshot`، `/api/workspaces`، `/api/workspaces/activate`.

## (2) القواعد الصارمة الدائمة — لا تُكسر أبداً

1. **لا دمج تلقائي إلى `main`** — الشغل يُرفع على فرع المراجعة في PR ليوافق المالك ويدمج بنفسه.
2. **الترقيم الموحّد (قاعدة المالك الصارمة — Record 32f):** رقم إصدار زميل يُعدَّل في كل مكان يظهر فيه (الكود والواجهة والوصف والاختبارات والتطبيق) دفعة واحدة عبر `scripts/bump_version.py`؛ الزيادة على آخر عدد، فإذا وصل ٩ صُفّر وزاد اللي قبله واحداً، وهكذا ترحيلاً لليسار؛ و`--check` + اختبار يمنعان أي انحراف.
3. **الاسم الرسمي الدقيق:** `ZiMiL`.
4. **مزامنة كل القنوات:** كل التعديلات تنعكس على الويب والتيليجرام والتطبيق ونفس الأوامر في Termux — تعديل واحد في مكان واحد ينعكس على الكل.
5. **الخصوصية الصارمة (`zimil/core/privacy_shield.py`):** حساب المستخدم العام منفصل تماماً عن المالك — صفر أسرار، صفر تفاصيل مشروع، صفر إعدادات مالك تصل لغير المالك.
6. **`README.md` للجمهور فقط** (صفر أسماء ملفات داخلية / صفر ذكر لهذا الملف / صفر أسرار) — ويُعاد كتابته كاملاً من الصفر مع كل تعديل أو ميزة جديدة، بكل الإضافات والتغييرات وفوائدها للمستخدم؛ ممنوع الترقيع الجزئي.
7. **ممنوع منعاً باتاً ذكر اسم المالك الشخصي أو أي أسماء/تفاصيل عن البنية الداخلية** في أي ملف أو كود أو رد أو واجهة عامة — تُذكر القدرات والفوائد فقط.
8. **القواعد الجديدة بموافقة المالك أولاً:** أي قاعدة تُعرض بصياغتها على المالك، ولا تُحفظ في قواعد زميل إلا بعد تأكيده الصريح «موافقة».
9. **التوثيق الفوري الصارم:** أي مشكلة وحل أو معلومة مؤكدة جديدة تُحفظ فوراً في ذاكرة زميل وقواعده أثناء الحديث — من غير انتظار ومن غير نسيان.
10. **صفر خطأ في الإيقاف والاستئناف:** إيقاف في أي لحظة يحفظ مكان المهمة بالظبط، والاستئناف يطوي أي أمر أو إضافة جديدة، وانقطاع الشبكة يجمّد في المكان نفسه ثم يُكمل عند رجوعها.
11. **أسلوب النداء الصارم:** الصوت لا يستدعي زميل إلا بعبارتي النداء «بقولك يا زميل» أو «بقول لك يا زميل» فقط — وكل ما عداهما تجاهل عام؛ الترحيب مرة واحدة في أول رسالة فقط ثم دخول مباشر للإجابة (عبارة «بقولك يا زميل» مرفوضة صراحةً).
12. الهوية البصرية: سماوي متوازن `#339ec9` + لمسة مصرية راقية + أيقونة `ui/icon-512.png` و`ui/icon-192.png` + `arena-clean`.
13. الفيديو الحي داخل المحادثة الصوتية عبر WebRTC (صور لحظية) — وأداة `browser_check` الداخلية للقطات وقياس الواجهة.
14. استوديو الأغاني: موافقة المستخدم خطوة خطوة قبل الإنتاج (كلمات ← موافقة ← عيّنة حقيقية + برومبت احترافي).
15. **العقل المشترك للمعرفة:** دمج تلقائي عندما يتجاوز تطابق الدرس 90% + صفر تعارضات فقط + إخلاء المسؤولية غير الطبي وغير القانوني.
16. أسلوب الصديق: ترحيب مرة واحدة (reset/) + شرح الخطوات (عمل إيه ← لقيت إيه) في كل رد.
17. التنظيف الدوري مرتين: مراجعة الحصص (quota guard) + حفظ ملخص في `zimil/memory/offline_vault.py`.
18. Termux CLI: `~/zimil` — أوامر مدمجة بـ `&&` (وإلا فشل فعلي) — **حزمة `sqlite3` وليس `sqlite`**، وشرح الأخطاء في (1) السبب (2) الحل (3) النتيجة.
19. **مقفول تماماً:** ممنوع تعديل أو حذف `zimil/studio/builder_studio.py` — ذكّر المالك بمراجعته وإبداء رأيه فيها قبل أي قرار يخصه.
20. **تحديث إلزامي لهذا الملف بعد كل تعديل (حتى حرف واحد!)** عبر `scripts/gen_handoff.py` — هذا الملف يُولَّد آلياً ولا يُعدَّل يدوياً أبداً.
21. بناء أدوات الصيانة الاستباقية بموافقة صريحة وخطوات Termux:
   - **الأدوات الثقيلة تُثبّت من داخل زميل بلمسة موافقة واحدة** (كتالوج دورة الحياة) وتعمل مدمجة داخل الكود حيث أمكن — وأمر Termux اليدوي لأي أداة يُعرض فقط عندما يتعذر تضمينها أو تثبيتها من الداخل.
22. **المنعيات:** Oracle Cloud, PyTorch, Playwright, ollama, Render, Koyeb, `HF_TOKEN`, `remotion-dev/remotion` — ممنوعة؛ البديل المحلي الوحيد `pip install rank-bm25`.
23. `cloudflared` + `Termux:Boot`، رابط بوت تيليجرام `@Zimildoozbot`، الكاميرا/المايك/الصوت اختيارية، قيد الضغطة الواحدة لـ Android APK، صفر أسرار في Git أو في هذا الملف، و`scripts/zimil_tree.py` = **0 `[OTHER]`**.
24. الفحص الإلزامي قبل أي نشر: `py_compile` كل ملفات بايثون ص، `bash -n`، `node --check`، `git` نظافة، ومراجعة أي تشخيص في دردشة الصور على الكود الفعلي أولاً.
25. **المراجعة الثلاثية (Record 32f/32g):** تعديل زميل لنفسه = قاعدة مالك صارمة فقط (مراجعة ملفاً ملفاً وكوداً كوداً وسطراً سطراً وأمراً أمراً، 3 مرات قبل و3 بعده)؛ وأي مهمة يطلبها المالك أو أي مستخدم تُراجَع ثلاث مرات قبل التنفيذ (فهم ومدخلات وخطة ومخاطر) وثلاث مرات بعدها (ناتج وآثار ونواقص). الهدف: صفر أخطاء؛ أي خطأ يُبلَّغ ويُصلح فوراً.
26. **زميل يعرف كل شيء (Record 32f):** كل المعلومات والقواعد والأوامر وكل ما تحدثنا فيه والاقتراحات والتعديلات والمشاكل وحلولها محفوظة في ذاكرته (بذور `master-knowledge` + التوثيق الفوري) — لا ينقصه شيء.
27. **فحص التعريفات المكررة (Record 32f):** قبل تعديل أي ملف كبير ابحث عن أي دالة/كلاس معرّف أكثر من مرة — الأول ميت ولا يتنفّذ — وعدّل في النسخة الحية الوحيدة فقط؛ فحص `F811` في CI ضمان دائم ضد التكرار.
28. **الكرة العائمة والتقرير (Record 32f/32g):** كرة زميل المنزلقة (أيقونة «كرة زميل العائمة» في درج التطبيقات) تفتح محادثة حية/كاميرا/شاشة/فتح زميل/إيقاف عبر `/api/bubble/action` (loopback فقط)؛ والتقرير الدوري يُشعِر المالك (جرس + تيليجرام + أمر `/digest` للبوت) وعند إخفائه يُحفظ كدرس مؤرشف بالتاريخ والساعة. إشعارات المالك تصل على كل الأسطح المرتبطة (تطبيق/موقع/بوت) وللمالك فقط.
29. **خصوصية التقارير (Record 32g):** تقارير التطوير والتعديلات الداخلية تظهر للمالك فقط على أسطحه الخاصة — ممنوع نشرها في تعليقات أو أماكن عامة؛ والعناوين والأوصاف العامة العامة مختصرة محايدة.
30. **النداء الصوتي الحر (Record 32g):** خدمة أندرويد دائمة (`ZimilWakeService` Java) تسمع النداء من غير لمس: «بقولك يا زميل» أو «بقول لك يا زميل» فقط عبر فحص الخادم `/api/wake/check` (وكل ما عداهما صمت تام)، وعند النداء تردّ صوتياً وتفتح المحادثة الحية — حتى والموبايل بعيد. تفعيلها: ميكروفون من زر الواجهة + «الاستماع لندائي» من لوحة الكرة. ملفات القوالب الأصلية في المشروع Java حصراً (المشروع المولّد بلا Kotlin).

### ملاحظات ملفات مفتاحية (FILE_NOTES)

- `zimil/studio/builder_studio.py` — 🔒 مقفول تماماً — ممنوع تعديله أو حذفه! ذكّر المالك بمراجعته وإبداء رأيه فيه قبل أي قرار يخصه.
- `zimil/voice/wake_intent.py` — منطق كشف عبارة النداء الصوتي «بقولك يا زميل» — أي تعديل هنا يمر بمراجعة صوتية كاملة.
- `zimil/studio/trend_radar.py` — رصد الترندات وما يبحث عنه الناس وتحليل نية البحث (مصادر حية + وضع أوفلاين آمن).
- `HANDOFF_PROMPT.md` — 🔒 مولّد بالكامل عبر gen_handoff.py — ممنوع التعديل اليدوي أبداً (سبب تعارض git pull).
- `HANDOFF.md` — أرشيف تاريخي — المرجع الحي هو HANDOFF_PROMPT.md.
- `scripts/zimil_tree.py` — خريطة ملفات المشروع — كل ملف جديد يُسجَّل هنا ويبقى `[OTHER]` صفراً.
- `CONTINUITY.md` — السجل الحي للتعديلات والقرارات — يُحدَّث مع كل دفعة.
- `DOOZ_WORKFLOW.md` — طريقة الشغل العامة والقواعد الرسمية المحفوظة.
- `README.md` — وصف المشروع للجمهور — يُعاد كتابته كاملاً من الصفر مع كل تعديل.

## (3) القدرات العامة للنظام

- طبقات مراجعة صارمة متعددة قبل أي تسليم (جودة ودقة وأمان) على مستوى الكود والردود والدروس.
- قواعد دائمة يعلّمها المالك لزميل بكلامه الطبيعي، تُراجَع قبل الحفظ وتُحقن في ذاكرة زميل مع كل رد، مع فصل جمهور (المالك فقط / الكل).
- تفكير ذاتي استباقي: زميل يفكّر من نفسه أثناء عمل السيرفر على جهاز المالك ويرسل إشعاراً عند وجود فكرة أو سؤال يستحق.
- إيقاف واستئناف في أي لحظة مع حفظ نقطة دقيقة، واستئناف يدمج الأوامر والإضافات الجديدة.
- مزامنة صوت وكتابة كلمة بكلمة أثناء البث مع تمييز الكلمة الجاري نطقها على الشاشة.
- ذاكرة محلية ذكية: دروس موثقة، تصحيحات تتحول لقواعد، وردود أوفلاين مدروسة عند انقطاع الاتصال.
- بحث وترندات وتحليل نية بحث الناس من مصادر حية موثوقة.
- بناء مواقع وتطبيقات وألعاب وبرامج، واستوديو أغاني من الكلمات حتى الإنتاج بموافقة خطوة خطوة.
- تحليل وتوليد صور وفيديو داخل المحادثة، وفيديو حي مباشر مع الكاميرا والشاشة.
- حماية أمان وخصوصية صارمة: فصل حسابات، أسرار على السيرفر فقط، وصد الاحتيال والتلاعب.
- أدوات خارجية تُثبّت من داخل زميل بلمسة موافقة واحدة عند الحاجة، وأوامر Termux جاهزة للنسخ عند الضرورة.

## (4) التشغيل السريع

- على الهاتف (Termux): `zimil` أو `dooz` ثم اختر التشغيل — السيرفر المحلي على المنفذ `8080`.
- أوامر مفيدة (أوامر إضافية: `rules`, `theme`): `zimil update` • `zimil logo` • `zimil trends` • `zimil ads` • `zimil build` • `zimil apk` • `zimil tg-poll` • `zimil map` • `dooz rest` (استعادة حساب المالك).
- خريطة ملفات المشروع الكاملة: `python3 scripts/zimil_tree.py` (كل ملف مصنّف، و`[OTHER]` يجب أن تبقى صفراً).
- السجل الحي للتعديلات والقرارات: `CONTINUITY.md` — وطريقة الشغل العامة: `DOOZ_WORKFLOW.md`.
