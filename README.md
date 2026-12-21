# Dooz Mind Smart ⚡

مساعد ذكاء اصطناعي ووكيل برمجي خفيف، منظم، ومتعدد النماذج — مصمم ليعمل مباشرة على **أندرويد (Termux)** بدون اعتماديات ثقيلة، وجاهز للربط لاحقاً بموقع سحابي أو واجهة **Cloudflare** وتطبيق موبايل.

## المميزات الأساسية
- **توجيه متعدد النماذج مع Failover و Circuit Breaker:** يدعم نماذج Google Gemini الحالية (`gemini-3.5-flash-lite`، `gemini-3.6-flash`، `gemini-3.8-flash`)، ومزودي OpenAI-Compatible (OpenAI / Groq / OpenRouter / Ollama)، وAnthropic Claude، مع وضع معاينة محلي واضح (`demo-local`) عند عدم وجود مفاتيح.
- **استغناء عن الاعتماديات الثقيلة:** يعمل بمكتبة بايثون القياسية مباشرة (`ThreadingHTTPServer` + `urllib`)، مع دعم اختياري لحزمة `google-genai`.
- **ذاكرة دائمة من 3 طبقات:**
  1. `system_directive.txt` (مصدر وحيد للهوية والقواعد اللغوية وبوابة التحقق قبل الرد).
  2. جلسات محادثات متعددة محفوظة ذرياً في `data/chats_history.json` (إنشاء، تبديل، تسمية، حذف، بحث، تصدير Markdown، ونافذة سياق محدودة).
  3. دروس وقرارات دائمة في SQLite (`WAL`) مع بحث بالصلة، وكاش مركّب بمدة انتهاء (TTL)، وسجل Markdown في `data/decisions_log.md`.
- **نظام أدوات وإضافات قابل للتوسعة (`tools/`):** بصلاحيات واضحة (`read_only` / `workspace_write` / `shell_confirm`)، يشمل حاسبة AST آمنة (`calc_eval` تدعم `2**3**2 = 512` ودوال `sin/cos/tan/sqrt/log`)، وحالة Git، وصحة النظام، والبحث في الذاكرة، وقراءة ملفات المشروع ضمن Sandbox آمن، ومجلد `tools/plugins/` لإضافة أدوات جديدة تلقائياً.
- **واجهة موبايل RTL حديثة:** بث مباشر للردود (SSE)، عرض Markdown آمن مع كتل كود مستقلة وزر نسخ لكل كود ورسالة، `textarea` يتمدد تلقائياً، نطق مصري (`ar-EG`) ومايك، وملف PWA قابل للتثبيت.
- **جاهز للسحابة والأمان:** ربط افتراضي آمن على `127.0.0.1` في Termux، رمز دخول اختياري (`DOOZ_ACCESS_TOKEN`)، تحكم بـ CORS (`DOOZ_ALLOWED_ORIGINS`)، `Dockerfile` جاهز للنشر، وحد أقصى لحجم الطلبات.

## هيكلة المشروع
```text
Dooz-mind-smart/
├── config.py                 # الإعدادات وتحميل .env وفهرس النماذج
├── router_memory.py          # الذاكرة، المحادثات، قاطع الدائرة، وتوجيه النماذج
├── web_app.py                # سيرفر HTTP/SSE وكل المسارات البرمجية
├── agent.py                  # وكيل سطر الأوامر مع حماية وتأكيد لأوامر الشيل
├── system_directive.txt      # الهوية والقواعد الصارمة (عربي/إنجليزي)
├── tools/
│   ├── registry.py           # سجل الأدوات ومحمل الإضافات
│   ├── builtin.py            # الأدوات الآمنة المدمجة
│   └── plugins/              # ضع إضافاتك المستقبلية هنا
├── ui/
│   ├── index.html            # الواجهة الكاملة المتوافقة مع الموبايل
│   └── icon.svg              # أيقونة PWA
├── scripts/                  # سكربتات Termux (install, start, stop, status)
├── tests/                    # اختبارات الوحدة والتكامل (unittest)
├── Dockerfile                # حاوية جاهزة للنشر السحابي
├── .env.example              # قالب المتغيرات السرية
└── requirements.txt          # اختياري: google-genai
```

## التشغيل على Termux بأمر واحد (`dooz`)
```bash
bash scripts/install_termux.sh
nano .env               # أضف GEMINI_API_KEY أو أي مفتاح مزود آخر
dooz                    # تحديث تلقائي من GitHub + تشغيل على http://127.0.0.1:8080/
dooz status             # فحص الحالة واللوج
dooz update             # تحديث + اختبارات + إعادة تشغيل
dooz stop               # إيقاف وفصل البورت
dooz cli                # فتح وكيل سطر الأوامر
```

*(بديل مباشر: `bash scripts/start.sh`، `bash scripts/status.sh`، `bash scripts/stop.sh`.)*

## تشغيل الوكيل من سطر الأوامر
```bash
python3 agent.py
```

## النفق المؤقت للوصول عن بُعد (اختياري)
اضبط `DOOZ_ACCESS_TOKEN` داخل `.env` أولاً، ثم:
```bash
pkg install cloudflared
cloudflared tunnel --url http://127.0.0.1:8080
```
أوقف النفق فوراً بالضغط على `Ctrl+C` بعد الانتهاء.

## المسارات الأساسية (API)
- `GET /` : الواجهة.
- `GET /health/mind` : فحص الصحة والوضع (`live`/`demo`) والذاكرة.
- `GET /api/status` : تشخيص مفصل مع قواطع الدائرة والمزودين.
- `POST /chat` و `POST /chat/stream` : إرسال رسالة (JSON أو بث SSE).
- `POST /reset` : مسح رسائل المحادثة النشطة.
- `GET /api/chats`, `POST /api/chats/new`, `/switch`, `/rename`, `/delete`, `GET /api/chats/export`.
- `GET/POST /api/models` : عرض، تبديل، وإضافة النماذج وقائمة الاحتياطي.
- `GET/POST/DELETE /api/memory` : البحث وحفظ وحذف الدروس الدائمة.
- `GET /api/tools`, `POST /api/tools/toggle`, `POST /api/tools/run`.
- `GET/POST /api/settings` : مستوى التفكير، التحويل التلقائي، والتوجيه الأساسي.
- `GET /api/github/status` : قراءة حالة Git الحالية فقط.

## تشغيل الاختبارات
```bash
python3 -m unittest discover -s tests -v
```

## ملاحظة صادقة عن الدقة والأمان
لا يوجد نظام ذكاء اصطناعي يضمن دقة 100% في كل الحالات؛ يرفع المشروع الدقة عبر بوابة مراجعة في التوجيه الأساسي، وذاكرة دروس، وأدوات حتمية (مثل الحاسبة الآمنة وفحص Git)، وتحويل تلقائي بين النماذج، واختبارات آلية. عند ربط المشروع بموقع عام يجب تفعيل `DOOZ_ACCESS_TOKEN` وعدم رفع ملف `.env` إلى Git أبداً.
