# وثيقة الاستمرار — Zimil DooZ / زميل دوز (`HANDOFF.md`)

> آخر تحديث: 2026-12-22 — الإصدار **v2.0.0** على الفرع `arena/eefe7072-dooz-mind-smart` (غير مدموج في `main`).

## 1) الحالة الحالية
- **الإصدار الحالي:** `Zimil DooZ (زميل دوز) v2.0.0` (`config.APP_VERSION = "2.0.0"`).
- **اسم مستودع GitHub والمجلد:** محفوظ كما هو (`Dooz-mind-smart`) حتى لا تنكسر مسارات Termux أو `dooz update`.
- **الفرع العامل:** `arena/eefe7072-dooz-mind-smart` (ممنوع الدمج في `main` إلا بإذن صريح «أدمج»).
- **الاختبارات:** `50/50` اختبار ناجح مع `-W error::ResourceWarning` + `py_compile` + `bash -n` + `node --check` + `SECRETS_CLEAN`.
- **عدد الأدوات المدمجة:** `16` أداة (`web_search`, `open_phone_url`, `plugin_inspect_github`, `sessions_search`, وأدوات GitHub والقراءة المحلية الآمنة).
- **الملفات الجديدة في v2.0.0:** `agents.py`, `providers_extra.py`, `tests/test_zimil_v2.py`.
- **التسلسل السابق:** `db9b0fc` (v1.5.1) ← `3fa9ddc` (v1.5.0) ← `0abf698` (v2.4.1) ← `f99bbdd` (v2.4.0) ← `851b4b9` (v2.3.0) ← `5d07b73` (v2.2.0) ← `0f46ad4` (v2.1.0) ← `75288f9` (v2.0.0).
- **وثيقة Google Drive الحية:** `1Z4Lpb2SQrhFJY2W2aKkdKy07eHo2ZJgUcZn71diNs0Q`.
- **المرحلة الأخيرة المؤجلة (`v2.1+`):** غلاف تطبيق أندرويد/APK والوضع الكامل أوفلاين (بعد استقرار الموقع).

## 2) ما أُنجز في Zimil DooZ v2.0.0
- إعادة العلامة التجارية الكاملة إلى **`Zimil DooZ` (`زميل دوز`)** في `config.py`, `system_directive.txt`, `web_app.py`, `manifest.json`, `ui/icon.svg`, `ui/index.html`, `scripts/*.sh`, الوثائق، والاختبارات.
- فريق 8 وكلاء (`agents.py`) مع مسار سريع يتخطى `مدققكو` للتحيات والحساب، + فحص ذاتي للكود Python/JS + شارة ثقة `🟢/🟡/🔴` + كشف `confirm_needed`.
- مزودات مجانية جديدة (`providers_extra.py`): Cloudflare Workers AI (نص + صور `FLUX.1 [schnell]`)، Mistral، Cohere، Gemini Vision/Video/YouTube (`gemini-4-hydrogen`, `gemini-3.1-flash-lite`)، بحث ويب `safe_web_search`، ورادار النماذج المجانية `scan_free_models_radar`.
- ترقية `router_memory.py`: جداول `decision_log` (تراجع 5د + عرض 24س)، `user_profiles` (تعلّم تلقائي معزول لكل مستخدم مع فلتر أسرار)، `mistake_patterns` (`👎` ← `مدققكو`)، `discovered_models`، `user_connections`، ضغط السياق الذكي `>24` رسالة، محلل الدرس من خانة واحدة `parse_natural_lesson()`, ومقارنة الأداء `provider_benchmark()`.
- ترقية `tools/builtin.py`: `web_search`, `open_phone_url` (`https://` فقط)، `plugin_inspect_github` (فحص أمان للقراءة فقط)، و`create_github_pr_safe` (مالك فقط على فرع `zimil-edit-*`، يمنع `main`/`master`).
- ترقية `web_app.py` بجميع مسارات v2.0.0 مع الحفاظ على توافق v1.5.x بالكامل وإصلاح تطابق توقيعات `providers_extra` و`agents` و`DEFAULT_MODEL_CATALOG`.
- ترقية `ui/index.html`: أيقونات SVG حديثة، تفاعلات ضغط/نبض، زر `نسخ الكل`، إعادة تسمية `حفظ نسخة على الجهاز`، لافتة `ذكرياتو`، خانة الدرس الذكية، سجل القرارات 24س، زر `👎 بلّغ مدققكو بخطأ`، نافذة تحليل الوسائط، نافذة توليد صور `FLUX.1`، و**مركز زميل دوز** ذي الـ6 تبويبات.

---

## الأرشيف السابق (v1.5.1)
- **الإصدار الحالي:** `v1.5.1` (`config.APP_VERSION = "1.5.1"`).
- **الفرع العامل:** `arena/eefe7072-dooz-mind-smart` (ممنوع الدمج في `main` إلا بإذن صريح من المالك).
- **التسلسل السابق:** `3fa9ddc` (v1.5.0) ← `0abf698` (v2.4.1 إصلاح صدى الصوت) ← `f99bbdd` (v2.4.0) ← `851b4b9` (v2.3.0) ← `5d07b73` (v2.2.0) ← `0f46ad4` (v2.1.0) ← `75288f9` (v2.0.0).
- **وثيقة Google Drive الحية:** `1Z4Lpb2SQrhFJY2W2aKkdKy07eHo2ZJgUcZn71diNs0Q`.
- **عدد الأدوات المدمجة:** `13` أداة (قراءة فقط بالكامل، تشمل `sessions_search`).

## 2) ما أُنجز في v1.5.1 (إصلاحات من لقطات شاشة Termux/Chrome الفعلية)
1. **توجيه ذكي أسرع وأدق (`router_memory.py`):** تمرير `session_repo` إلى `classify_prompt()`؛ أسئلة فحص المشروع المرتبط ترقى إلى `deep` (`medium`) بدلاً من `gemini-3.5-flash-lite`، وأسئلة الصلاحيات والوصول تُجاب عبر `balanced` (`low`) لتقليص زمن الرد من `21s`، مع تقليص خطوات متابعة الأدوات من `high` إلى `medium`.
2. **حارس منع تكرار أخطاء الأدوات + التعافي من الرد الفارغ (`router_memory.py`):** منع تكرار نفس استدعاء الأداة (`seen_tool_calls`) أو فشلها أكثر من مرتين (`failed_tool_counts`)، وإضافة `maxOutputTokens: 4096` لمنع نفاد ميزانية النص بسبب التفكير، والتنبيه مرة واحدة عند رجوع رد نصي فارغ بدلاً من إعادة تشغيل الحلقة من الصفر.
3. **مرونة `github_read_file` و`github_list_repo` (`tools/builtin.py`):** قبول الأسماء البديلة لمعامل `path` (`file_path`, `filepath`, `file`, `filename`, `target_path`) وإرجاع مثال JSON واضح عند غيابه.
4. **بروتوكول المراجعة الثلاثية (`system_directive.txt`):** مراجعة الذاكرة والأدوات والتفكير المتأني، و3 جولات مراجعة داخلية لأي كود أو تعديل (المنطق والحدود، الأمان والأداء، التنظيف من الكود الميت)، مع الصدق التام عند عدم تشغيل الاختبارات فعلياً.
5. **تحسينات عرض الواجهة (`ui/index.html`):** ضبط `dir="auto"` وإزالة علامات `**` الخام داخل `thinking-body`، وتحويل `.inline-code` إلى `display: inline` لمنع انكسار السطر وظهور النقطة وحدها.

## 3) ما أُنجز في v1.5.0
1. **ربط مستودع GitHub مستقل لكل جلسة/صفحة (قراءة فقط):**
   - `ChatStore` يحفظ `github_repo` و`github_branch` و`owner_id` داخل كل جلسة، مع ترحيل تلقائي آمن (`migrate_legacy_repo_once`).
   - فتح محادثة جديدة يبدأ فارغاً (`0` رسائل، `github_repo=""`)؛ `tools/builtin.py` يقرأ `ctx.session_repo` فقط بدلاً من مستودع عام مشترك.
   - شريط الأدوات يعرض زر `📁 ربط مستودع` / `📁 owner/repo` للجلسة الحالية، وقائمة المحادثات تعرض شارة المستودع المرتبط بكل جلسة.
2. **وعي عابر للجلسات مع عزل خصوصية المستخدمين:**
   - ملخص مدمج للجلسات الأخرى (`other_sessions_context`) + أداة `sessions_search` + أمر `/sessions`.
   - معزول حسب `owner_id` للمستخدم المسجّل (لا يرى المستخدم العادي محادثات المالك).
3. **بث حي للتفكير وخطوات التنفيذ (`step` SSE + `.steps-box`):**
   - `ModelRouter.generate(..., event_cb=...)` يبث كل مرحلة (تصنيف، استدعاء نموذج، قراءة أداة ونتيجتها، زمن التنفيذ) حياً عبر SSE ويحفظها داخل `msg.meta.steps` و`msg.meta.thinking`.
4. **الاقتراحات الخمسة كاملة:**
   - **حساب المالك والمستخدم (`auth.py`):** PBKDF2-HMAC-SHA256 (200k)، جلسات SHA-256، `/api/auth/{status,setup,login,logout,users}`، إخفاء وحماية لوحات المالك بـ `401`/`403`.
   - **كاشف التعارض والتكرار قبل الاعتماد:** `detect_conflicts()` يصنّف (`conflict`/`duplicate`/`similar`/`clean`)، و`verify_lesson()` يدعم `merge_into_id`/`replace_id`/`force`/`require_clean`.
   - **النسخ الاحتياطي المحلي وGoogle Drive (`backup.py`):** لقطات JSON محلية في `data/backups/` + عميل Google Drive API v3 REST (يُفعّل عند ضبط `.env` فقط). كل استعادة تدخل `candidate` أولاً.
   - **تقييم الدروس ومراجعة القديم:** أزرار `👍`/`👎`، تبويب `تحتاج مراجعة` (`status=stale`)، عدّاد أيام `DOOZ_STALE_DAYS=90`، زر `تأكيد صلاحيته ✓`، وتأثير التقييم على ترتيب البحث.
   - **لوحة الاستهلاك والتكلفة اليومية:** جدول `usage_log` في SQLite، التقاط التوكنز عبر `_USAGE_TLS.last` دون كسر توافق 2-tuple، درج `drawer-usage` للمالك، وأسعار Gemini ديسمبر 2026 (`غير متاح` للنماذج غير المسعّرة).
5. **إعادة الترقيم إلى `v1.5.0`** عبر `config.py` و`tools/builtin.py` و`web_app.py` والواجهة والاختبارات والوثائق.

## 3) القرارات الثابتة وقيود المالك
- ربط GitHub يبقى **قراءة فقط** حتى يأذن المالك بغير ذلك.
- حقول الإدخال (placeholders) تبقى مختصرة ونظيفة (`اكتب رسالتك`, `بحث...`, `العنوان`, `السبب`, `الحل`, `وسوم...`).
- ممنوع ادّعاء أن التعلّم التلقائي صحيح 100%؛ كل درس مقترح أو مستورد أو مستعاد يدخل `candidate` أولاً.
- ممنوع دمج الفرع في `main` أو نشر نهائي بدون إذن صريح من المالك.
- الحفاظ على إصلاح منع صدى الصوت في Chrome أندرويد (`oldAudio.onerror = null` قبل `removeAttribute('src')`).

## 4) الدروس المستفادة (الخطأ ← السبب الجذري ← الحل)
- **رفض أداة bash للأمر الواحد الطويل (`84,931` حرف > `64,000`)** ← محاولة حقن تعديل كامل داخل أمر واحد ← تقسيم الترقيعات إلى أجزاء صغيرة وواضحة.
- **فشل الهروب النصي داخل سلاسل Python غير الخام (`SyntaxError`)** ← استخدام `"""` بدلاً من `r"""` عند حقن `\n` و`\u0600-\u06FF` ← استخدام `r"""` أو `edit_file`، ثم `py_compile` فوراً.
- **تعديل توقيع دالة داخلية (`_build_system_prompt` أصبحت تُرجع 3-tuple)** ← كسر اختبار قديم توقع نصاً فقط ← مراجعة جميع المستدعين عبر `grep` وتحديث الاختبار فوراً.
- **تكرار الصوت القديم في Chrome أندرويد** ← `activeAudio.src = ''` قبل مسح `onerror` ← فصل المعالجات أولاً ثم `removeAttribute('src')` + `ttsSeq`.
- **`TimeoutError` في Termux أثناء الاختبارات** ← تحميل `.env` الحقيقي داخل `unittest` ← إبقاء `load_env=False` وعزل البيئة في `setUp()`.

## 5) الخطوة الجاية
1. اختبار المستخدم لـ **`v1.5.0`** على Termux (`dooz update`) وتأكيد انتهاء صدى الصوت في Chrome أندرويد.
2. اختيار تفعيل حساب المالك من الإعدادات، وإعداد `GOOGLE_DRIVE_*` في `.env` إذا رغب بالنسخ السحابي التلقائي.
3. انتظار قرار المالك الصريح بدمج الفرع في `main` («أدمج») أو متابعة التحسينات في `v1.5.1`.
