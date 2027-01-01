# خريطة مشروع ZiMiL / Dooz Mind Smart

هذه خريطة تشغيلية تربط المجلدات بمسؤولياتها ومسارات البيانات. هي دليل تنقّل ومراجعة، وليست ادعاءً بأن كل سطر في كل ملف خضع بعد لمراجعة بشرية يدوية.

## 1) نقاط الدخول

| نقطة الدخول | الدور |
|---|---|
| `web_app.py` | خادم HTTP الرئيسي: الجلسات، المستخدمون، API، الواجهة، وإدارة حالة التطبيق. |
| `scripts/dooz.sh` | واجهة أوامر Termux: start/stop/status/update، فحوصات، نسخ محلية، وأوامر المالك. |
| `scripts/owner_reset_cli.py` | أوامر محلية حساسة لإعادة ضبط كلمة مرور المالك أو وضعه أو كلمة التعرف. |
| `zimil/brain/agent.py` | نقطة تشغيل CLI لعقل ZiMiL، مع تنفيذ الأوامر المحمية. |
| `android/` | قوالب Capacitor وJava والخدمات الأصلية لأندرويد؛ APK يُنشأ عبر GitHub Actions. |
| `system_directive.txt` | قواعد سلوك الوكيل وحدود الصلاحيات وإجراءات إصلاح السبب الجذري. |

## 2) أوامر Termux الأساسية

المصدر الحاسم لتعريف الأوامر هو `scripts/dooz.sh`؛ وهذه خلاصة الأوامر الأكثر استخداماً:

| الأمر | الوظيفة |
|---|---|
| `dooz start` / `stop` / `restart` | تشغيل الخادم أو إيقافه أو إعادة تشغيله. |
| `dooz status` / `logs` | حالة التشغيل والسجلات. |
| `dooz update` | تحديث فرع التشغيل ثم تنفيذ فحوصات التحديث؛ لا يرفع نسخة مشروع plaintext. |
| `dooz no-pull` | تشغيل المسار دون سحب تحديث Git. |
| `dooz test` / `check` | اختبارات أو فحص ذاتي بحسب الأمر. |
| `dooz owner ...` | أوامر المالك المحلية؛ إعادة ضبط بيانات المالك لا تتم عبر الويب. |
| `dooz backup` | لقطة ذاكرة محلية، ورفعها اختياري عبر rclone crypt remote فقط. |
| `dooz backup-encrypted --init-key` | إنشاء مفتاح استعادة age منفصل. |
| `dooz backup-encrypted --create` | إنشاء نسخة مشروع مشفّرة بعد تفعيل opt-in صريح. |
| `dooz backup-encrypted --restore-test FILE` | فك نسخة إلى مساحة مؤقتة والتحقق من manifest والملفات وSQLite دون استبدال بيانات التشغيل. |
| `dooz backup-drive` | مسار النسخ الكامل القديم غير المشفّر؛ متوقف ويعيد خطأ توجيه إلى المسار المشفّر. |
| `dooz security` | تشغيل/عرض فحوصات الأمان. |
| `dooz tools` | عرض الأدوات المتاحة وحالتها. |
| `dooz tg-hook` / `tg-link` / `tg-poll` | إعداد أو ربط أو تشغيل تكامل Telegram. |
| `dooz build` / `architect` / `apk` | مساعدات بناء المشاريع والمعمارية ومعلومات APK. |
| `dooz digest` / `study` / `music` / `goals` / `rules` | واجهات أوامر لمجالات المعرفة والدراسة والإبداع والأهداف والقواعد. |

الأوامر الإضافية موثقة مباشرة في `scripts/dooz.sh`، ولا ينبغي استنتاج صلاحية أمر حساس من اسمه فقط؛ راجع فرع التنفيذ والصلاحيات قبل تشغيله.

## 3) مسار الطلب من الواجهة إلى النموذج

1. صفحات `ui/` ترسل طلبات إلى `web_app.py`.
2. الخادم يحل هوية المستخدم من جلسة موثقة أو وضع محلي محدود، ويتحقق من صلاحيات المسار.
3. `DoozAppState` يربط الذاكرة والمحادثات والإعدادات والأدوات ومزود النموذج.
4. مسار المحادثة يمر عبر `zimil/memory/router_memory.py` وطبقات العقل في `zimil/brain/`.
5. `zimil/providers/router_providers.py` يختار وينفذ طلبات مزودي النماذج، مع فحص الخصوصية وحالة المزود.
6. عند طلب أداة، يمر الاستدعاء عبر `tools/registry.py` ثم handler مسجل في `tools/builtin.py` / `tools/builtin_register.py`.
7. تُنقّى النتيجة قبل إرجاعها، ثم تحفظ الرسائل والبيانات الوصفية في مخزن المحادثة.

## 4) طبقات `zimil/`

| المجلد | المسؤولية |
|---|---|
| `brain/` | وكلاء التفكير، التوجيه، البحث، الأهداف، الدراسة، التقييم، التحقق المتقاطع، ودورات التعلم. |
| `core/` | الإعدادات، جدار الخصوصية، فلاتر النص، قواعد الأسلوب، ومكونات أساسية مشتركة. |
| `knowledge/` | المعرفة المنظمة، تحليل المستخدم، الكتب، المدربون، وبطاقات الدراسة. |
| `memory/` | SQLite، المحادثات، الذاكرة الدلالية/FTS، الربط، التخزين المحلي، التذكيرات، وأدوات المعرفة. |
| `ops/` | المصادقة، النسخ الاحتياطي، الأمن، فحص المشروع، المهام، الأجهزة، التيرمنال، التدريب، الصيانة، والتقارير. |
| `providers/` | صحة مزودي النماذج، تدوير المفاتيح، واجهات API، والبث. |
| `studio/` | بناء المشاريع والوكلاء، أدوات الاستوديو، الإعلانات، الموسيقى، ورصد الأدوات والاتجاهات. |
| `voice/` | STT/TTS، التصحيحات، بصمة الصوت والوجه، بوابة التعديل الذاتي، ونيات الاستيقاظ. |
| `web/` | أوامر الويب الموحدة، المسارات، Telegram، قواعد الحماية، التحقق الصوتي، والتقارير. |

## 5) الأدوات والإضافات

- `tools/registry.py`: سجل مركزي يعرّف الأداة ووصفها وصلاحيتها وجمهورها وحالتها.
- `tools/builtin.py`: تنفيذ الأدوات الأساسية، مثل الحساب الآمن، GitHub، sandbox، وعمليات المساعدة.
- `tools/builtin_register.py`: تسجيل الأدوات ووصف المعاملات.
- `ToolContext`: يمرر مصدر الطلب وهوية المستخدم ودوره وموافقة الكتابة وواجهات الذاكرة.
- `read_only`: قراءة فقط.
- `workspace_write`: كتابة بموافقة سياق المالك.
- `shell_confirm`: CLI فقط، ويظل الأمر خاضعاً لتأكيد محلي.
- الإضافات الخارجية متوقفة افتراضياً. يتطلب تشغيلها `DOOZ_ENABLE_PLUGINS=1` وقائمة SHA256 يراجعها المالك في `DOOZ_PLUGIN_TRUSTED_SHA256`. لا ينفذ المحمّل ملفاً غير مطابق للبصمة.

## 6) الواجهة

- `ui/index.html` + `ui/app.js` + `ui/app.css`: واجهة المحادثة الرئيسية.
- `ui/hq.html` + `ui/hq-immersive.js` + `ui/hq-immersive.css`: مركز المالك والواجهة الغامرة.
- `ui/v250-hub.html` + `ui/v250-hub.js`: مركز الخدمات والاختصارات.
- `ui/analyze-me.html`, `ui/coaches.html`, `ui/logic-lab.html`, `ui/terms.html`: صفحات متخصصة.
- `ui/zimil-design-v4.css`, `ui/zimil-pages.css`, `ui/zimil-aurora-*.css`: أنظمة التنسيق المشتركة.
- `ui/three.module.min.js`: مكتبة Three.js محلية؛ ترخيصها في `ui/THREE-LICENSE.txt`.

## 7) المصادقة والأمان

- `zimil/ops/auth.py`: تخزين المستخدمين، كلمات المرور، رموز الجلسات، التحقق بالبريد، وإبطال الجلسات.
- `web_app.py`: يربط الجلسة بالكوكي `dooz_session` ويطبق صلاحيات API.
- `scripts/owner_reset_cli.py`: إعادة ضبط بيانات المالك محلياً فقط من Termux؛ لا يوجد مسار ويب لإعادة ضبط أسرار المالك.
- `zimil/core/privacy_firewall.py` و`privacy_shield.py`: فحص الأسرار وتنقية المدخلات والنتائج.
- `zimil/ops/security_sentinel.py`, `secret_scan.py`, `inspect_security.py`: فحوصات أمنية وتقارير.
- `allowed_external/`: مساحة محلية غير متتبعة للمحتوى الخارجي الحساس، ولا تدخل في Docker أو النسخ الاحتياطي المشفر.

## 8) البيانات والنسخ الاحتياطي

- المسار الافتراضي للبيانات يحدده `zimil/core/config.py` عبر `DATA_DIR`.
- قاعدة SQLite تخزن الذاكرة والمحادثات وبيانات المصادقة بحسب مخطط التطبيق.
- المرفقات والإعدادات وملفات التشغيل موجودة تحت مجلد البيانات.
- `scripts/daily_backup_rclone.sh`: لقطة ذاكرة محلية؛ لا يرفع إلا عبر rclone remote من النوع `crypt`.
- `scripts/encrypted_project_backup.py`: نسخة مشروع كاملة مشفّرة بـ age، تشمل ملفات المشروع والبيانات وتلتقط SQLite بصورة متسقة، وتتحقق من manifest وSHA256 وSQLite عند اختبار الاستعادة.
- النسخ الكامل المشفّر غير مفعّل افتراضياً. لا يوجد رفع أو جدولة تلقائية دون opt-in صريح. مفتاح الاستعادة منفصل ويُحفظ خارج المشروع.
- رفع النسخ القديمة غير المشفّرة إلى Google Drive محجوب افتراضياً؛ استعادة النسخ القديمة لا تعني السماح بإنشاء نسخ plaintext جديدة.

## 9) Android

- `android/ZimilNative.template.java`: جسر JavaScript إلى وظائف Android.
- `android/ZimilWakeService.template.java`: خدمة استماع on-device لكلمة النداء؛ لا fallback شبكياً.
- `android/ZimilLiveOverlay.template.java`: جلسة Live ومشاركة الشاشة؛ تستخدم foreground-service type المناسب وMediaProjection callback.
- `android/ZimilShareActivity.template.java`: طلب موافقة مشاركة الشاشة ومنتقي المرفقات.
- `android/ZimilBootReceiver.template.java`: يسجل علامة استئناف فقط؛ لا يشغّل الميكروفون تلقائياً بعد الإقلاع.
- `scripts/configure_android_build.py`: يتحقق من عنوان الخادم ويضبط العملاء الأصليين ويضيف MainActivity hooks بطريقة قابلة للاختبار.
- عنوان بعيد يجب أن يكون HTTPS. بيانات التطبيق لا تدخل Android Auto Backup لأن `allowBackup=false`.

## 10) الخدمات الخارجية

| الخدمة | موضع التكامل | ملاحظة |
|---|---|---|
| مزودو نماذج الذكاء الاصطناعي | `zimil/providers/` | مفاتيح التشغيل تبقى خارج Git وفي إعدادات البيئة. |
| Telegram | `zimil/web/telegram_bot.py`, `telegram_webhook.py` | يحتاج إعداد token/webhook فعلياً. |
| Google Drive | `zimil/ops/backup.py` | رفع النسخ القديمة غير المشفّرة معطل افتراضياً. |
| rclone | `scripts/daily_backup_rclone.sh`, encrypted backup CLI | الرفع مشروط بremote من النوع crypt. |
| Cloudflare | `cloudflare/`, بعض أدوات providers | يعتمد على إعدادات ومفاتيح خارجية. |
| Tailscale | `docs/TAILSCALE_PRIVATE_SERVER.md` | شبكة خاصة اختيارية للوصول إلى الخادم. |
| Android SpeechRecognizer/MediaProjection | `android/` | النداء on-device؛ تفريغ Live قد يستخدم خدمة نظام شبكية؛ مشاركة الشاشة تتطلب موافقة Android. |

## 11) الاختبارات وCI

- `tests/`: اختبارات الوحدات والتكامل والأمان والواجهة والنسخ الاحتياطي وAndroid scaffolding.
- `.github/workflows/ci.yml`: Python compile/Ruff، Shell/JS، اختبارات، تدقيق التصميم، وبناء Docker.
- `.github/workflows/ui-shots.yml`: تصوير الواجهة العامة ولوحة المالك على مقاسات موبايل.
- `.github/workflows/android-build.yml`: تحقق تلقائي من بناء APK عند تغيّر ملفات Android أو أداة إعداد البناء.
- `.github/workflows/build-apk.yml`: بناء APK يدوي أو إصدار موقّع عند توافر أسرار التوقيع.

## 12) حدود التحقق الحالي

- نجاح CI يثبت الاختبارات التي نُفذت فقط؛ لا يثبت خلو كل خدمة خارجية من الأعطال.
- لا يمكن تأكيد SMTP أو Telegram أو مفاتيح مزودي النماذج دون إعدادها فعلياً، ولا ينبغي إرسال الأسرار داخل المحادثة.
- لا يُعد نجاح بناء APK بديلاً عن اختبار على أجهزة Android فعلية وإصدارات مختلفة.
- فحص الكود الميت يعطي مرشحين؛ لا يُحذف كود ديناميكي قبل تتبع التسجيل والاستيراد والـ routes والـ callbacks.
