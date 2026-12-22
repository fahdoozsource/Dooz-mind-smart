# Dooz Mind Smart ⚡ (v2.4.0)

مساعد ذكاء اصطناعي ووكيل برمجي خفيف، منظم، ومتعدد النماذج — مصمم ليعمل مباشرة على **أندرويد (Termux)** بدون اعتماديات ثقيلة، وجاهز للربط لاحقاً بموقع سحابي أو واجهة **Cloudflare** وتطبيق موبايل.

## المميزات الأساسية
- **توجيه ذكي تلقائي (`auto`) + Failover و Circuit Breaker:** يختار تلقائياً النموذج الأنسب ومستوى التفكير لكل رسالة: سريع للمحادثات الخفيفة (`gemini-3.5-flash-lite`)، متوازن للشرح والتصميم (`gemini-3.6-flash`)، وعميق للكود وتحليل GitHub (`gemini-3.8-flash` بمستوى تفكير `high`). يدعم أيضاً مزودي OpenAI-Compatible (OpenAI / Groq / OpenRouter / Ollama) وAnthropic Claude مع وضع معاينة محلي واضح (`demo-local`).
- **عرض خطوات التفكير (`🧠 خطوات التفكير`):** يلتقط أجزاء التفكير الفعلية (`thought: true`) من نماذج Gemini 3.x ويعرضها منفصلة في بطاقة قابلة للطي فوق الرد عبر بث SSE حي، مع خيار تشغيل/إيقاف `include_thoughts` من الإعدادات.
- **ذاكرة تعلّم ذاتي موثّقة من مستويين (مع لوحة اعتماد ظاهرة على الصفحة الرئيسية + استيراد JSON + تصنيفات ووسوم):**
  1. `موثّقة (verified)`: دروس اعتمدها المالك أو أضافها يدوياً — هي **الوحيدة** التي تدخل إجابات النظام وتُسجَّل في `data/decisions_log.md` مع عدّاد استخدام (`uses`).
  2. `بانتظار الاعتماد (candidate)`: دروس يقترحها النظام عبر `<<LEARN>>...<</LEARN>>` أو تُستورد من ملف JSON (`POST /api/memory/import`) — تبقى معزولة تماماً حتى يضغط المالك `اعتماد ✓` أو `رفض ✕` من **لوحة الذاكرة الظاهرة مباشرة أعلى الصفحة** (مقيّدة بـ `is_owner` لتهيئة دخول المالك لاحقاً) أو من درج الذاكرة.
  3. **فئات ووسوم (`kind` + `tags`):** 7 تصنيفات جاهزة (`درس`، `خطأ وإصلاح`، `GitHub`، `معمارية`، `برومبت`، `أمان`، `أداة`) مع وسوم قابلة للنقر والبحث والترحيل التلقائي لقاعدة SQLite.
- **استغناء عن الاعتماديات الثقيلة:** يعمل بمكتبة بايثون القياسية مباشرة (`ThreadingHTTPServer` + `urllib`)، مع دعم اختياري لحزمة `google-genai`.
- **ذاكرة دائمة من 3 طبقات:**
  1. `system_directive.txt` (مصدر وحيد للهوية والقواعد اللغوية وبوابة التحقق قبل الرد).
  2. جلسات محادثات متعددة محفوظة ذرياً في `data/chats_history.json` (إنشاء، تبديل، تسمية، حذف، بحث، تصدير Markdown، ونافذة سياق محدودة).
  3. دروس وقرارات دائمة في SQLite (`WAL`) مع بحث بالصلة، وترحيل تلقائي متوافق مع قواعد البيانات القديمة (`ALTER TABLE`)، وكاش مركّب بمدة انتهاء (TTL).
- **نظام أدوات وإضافات قابل للتوسعة (`tools/`):** بصلاحيات واضحة (`read_only` / `workspace_write` / `shell_confirm`)، يشمل حاسبة AST آمنة (`calc_eval`)، وحالة Git، وصحة النظام، والبحث في الذاكرة، وقراءة ملفات المشروع ضمن Sandbox آمن، ومجلد `tools/plugins/`.
- **ربط حساب ومستودعات GitHub مباشرة (قراءة فقط):** أدوات `github_list_account_repos`، `github_repo_tree`، `github_repo_info`، `github_list_repo`، و`github_read_file` مع درج **GitHub** مخصص لعرض مشاريعك وتصفح الملفات وإرسال أي ملف للشات بضغطة واحدة، وأوامر `/ghrepos` و`/gh` و`/ghread` و`/ghlink`.
- **صوت عصبي عربي حديث (Gemini 3.8 TTS):** مسار `POST /api/tts` يعيد ملف `audio/wav` بصوت عربي فصيح حديث عبر نفس مفتاح `GEMINI_API_KEY` (`gemini-3.8-flash-lite-tts` أو `gemini-3.8-flash-tts`) مع بديل متصفح آمن.
- **واجهة موبايل RTL احترافية:** بث مباشر للردود والتفكير (SSE)، عرض Markdown كامل، كتل كود مستقلة وزر نسخ لكل كود ورسالة، واجهة placeholders نظيفة ومختصرة (`اكتب رسالتك`)، مايك، وملف PWA قابل للتثبيت.
- **جاهز للسحابة والأمان:** ربط افتراضي آمن على `127.0.0.1` في Termux، رمز دخول اختياري (`DOOZ_ACCESS_TOKEN`)، تحكم بـ CORS (`DOOZ_ALLOWED_ORIGINS`)، و`Dockerfile`.

## هيكلة المشروع
```text
Dooz-mind-smart/
├── config.py                 # الإعدادات وتحميل .env وفهرس النماذج (مع auto)
├── router_memory.py          # التوجيه الذكي، الذاكرة ثنائية المستوى، التفكير، والكاش
├── web_app.py                # سيرفر HTTP/SSE وكل المسارات البرمجية
├── agent.py                  # وكيل سطر الأوامر مع حماية وتأكيد لأوامر الشيل
├── system_directive.txt      # الهوية والقواعد الصارمة وقواعد <<LEARN>>
├── HANDOFF.md                # وثيقة الاستمرار والدروس المستفادة للجلسات القادمة
├── tools/
│   ├── registry.py           # سجل الأدوات ومحمل الإضافات
│   ├── builtin.py            # الأدوات الآمنة المدمجة (12 أداة)
│   └── plugins/              # ضع إضافاتك المستقبلية هنا
├── ui/
│   ├── index.html            # الواجهة الكاملة المتوافقة مع الموبايل
│   └── icon.svg              # أيقونة PWA
├── scripts/                  # سكربتات Termux (install, start, stop, status, dooz)
├── tests/                    # اختبارات الوحدة والتكامل (unittest)
├── Dockerfile                # حاوية جاهزة للنشر السحابي
├── .env.example              # قالب المتغيرات السرية
└── requirements.txt          # اختياري: google-genai
```

## التشغيل والتحديث على Termux بأمر واحد (`dooz`)
```bash
bash scripts/install_termux.sh
nano .env               # أضف GEMINI_API_KEY أو أي مفتاح مزود آخر
dooz                    # تحديث تلقائي من GitHub + تشغيل على http://127.0.0.1:8080/
dooz status             # فحص الحالة واللوج
dooz update             # تحديث + اختبارات + إعادة تشغيل
dooz stop               # إيقاف وفصل البورت
dooz cli                # فتح وكيل سطر الأوامر
```

> **تنبيه إذا كان أمر `dooz` يشغّل نسخة قديمة (مثل v2.0.0):** قد يوجد `alias dooz=` قديم داخل `~/.bashrc` أو `~/.zshrc` يحجب الأمر المحدّث. سكربت `scripts/install_termux.sh` الجديد يكتشفه ويزيله تلقائياً (مع حفظ نسخة احتياطية `.bak_dooz`).

## المسارات الأساسية (API)
- `GET /` : الواجهة.
- `GET /health/mind` : فحص الصحة، النسخة، الوضع (`live`/`demo`)، `verified_lessons`، `pending_lessons`، و`include_thoughts`.
- `GET /api/status` : تشخيص مفصل مع قواطع الدائرة والمزودين.
- `POST /chat` و `POST /chat/stream` : إرسال رسالة (JSON أو بث SSE مع حدث `thinking`).
- `POST /reset` : مسح رسائل المحادثة النشطة.
- `GET /api/chats`, `POST /api/chats/new`, `/switch`, `/rename`, `/delete`, `GET /api/chats/export`.
- `GET/POST /api/models` : عرض، تبديل (`auto` أو نموذج محدد)، وإضافة النماذج وقائمة الاحتياطي.
- `GET/POST/DELETE /api/memory` : عرض/بحث (يدعم `?status=verified|candidate&kind=...&tag=...`)، حفظ مع `kind` و`tags`، وحذف/رفض الدروس (محمي بـ `is_owner`).
- `POST /api/memory/verify` : اعتماد درس مقترح (`candidate`) وترقيته إلى `verified` (للمالك فقط).
- `POST /api/memory/import` : استيراد دروس JSON وإجبار وضعها في `candidate` للمراجعة بحد ثقة `0.75` (للمالك فقط).
- `GET /api/memory/export` : تصدير الذاكرة كاملة مع التصنيفات والوسوم كملف JSON (للمالك فقط).
- `GET /api/tools`, `POST /api/tools/toggle`, `POST /api/tools/run`.
- `GET/POST /api/settings` : مستوى التفكير، `include_thoughts`، التحويل التلقائي، الصوت، والتوجيه الأساسي.
- `GET /api/github/status`, `GET /api/github/repos`, `GET /api/github/repo`, `GET /api/github/file`, `POST /api/github/link`, `POST /api/github/connect`.
- `POST /api/tts` : توليد صوت عربي عصبي حديث (`audio/wav`) عبر Gemini 3.8 TTS مع بديل متصفح آمن.

## تشغيل الاختبارات
```bash
python3 -W error::ResourceWarning -m unittest discover -s tests -v
```

## ملاحظة صادقة عن التعلم الذاتي والدقة
لا يوجد نظام ذكاء اصطناعي يضمن تعلماً صحيحاً **100%** من تلقاء نفسه بدون مراجعة بشرية؛ قد يخمّن النموذج أحياناً سبباً غير دقيق أو حلاً جزئياً. لذلك يعتمد Dooz Mind Smart **معمارية ذاكرة من مستويين (`candidate` ← `verified`)**: الدروس التي يستخلصها النظام تبقى في قائمة **بانتظار الاعتماد** مع اسم النموذج المصدر ونسبة الثقة والدليل، ولا تدخل أبداً في إجابات النظام إلا بعد مراجعة المالك واعتمادها. كذلك لا يتم اختلاق «خطوات تفكير» في وضع المعاينة المحلي — تظهر بطاقة `🧠 خطوات التفكير` فقط عندما يُرجع نموذج Gemini 3.x أجزاء تفكير فعلية.
