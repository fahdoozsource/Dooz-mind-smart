# 📱 خارطة تطبيق الأندرويد المستقل (APK) — `ZiMiL → «زميلك»`

> خارطة طريق محدثة: يوجد الآن Capacitor scaffold وقوالب Java أصلية تُجمع عبر GitHub Actions. الملاحظات التالية تفرّق بين الموجود فعلاً والأهداف التي ما زالت تحتاج تنفيذًا واختبارًا على جهاز حقيقي.

## الحالة الحالية — قبل قراءة الخطة

- مجلد `android/` يحتوي Capacitor config وقوالب Java؛ مشروع Gradle يُنشأ داخل GitHub Actions ولا يُحفظ في المستودع.
- `.github/workflows/build-apk.yml` يبني APK تجريبياً عند التشغيل اليدوي أو عند دفع tag من نمط `v*-apk`. التوقيع بإصدار release اختياري ويتطلب أسرار keystore؛ من دونها الناتج debug-signed وليس إصدار متجر.
- الخدمات الحالية هي `ZimilWakeService` و`ZimilLiveOverlay` و`ZimilBootReceiver` و`ZimilBubbleService` و`ZimilShareActivity` و`ZimilAccessibilityService`.
- خدمتا الصوت تستخدمان Android `SpeechRecognizer` مع طلب تفضيل التعرف دون اتصال. هذا **ليس** محرك wake-word محلياً مستقلاً، و`EXTRA_PREFER_OFFLINE` لا يضمن أن مزوّد التعرف في Android لن يستخدم الشبكة.
- سير عمل APK الحالي يشغّل خدمتي الصوت من `MainActivity` عند توفر الصلاحيات. تشغيل recognizer اثنين قد يسبب تنافساً على الميكروفون واستهلاك بطارية؛ لم يُختبر هذا السلوك على جهاز Android فعلي.
- مشاركة الشاشة تطلب موافقة MediaProjection من النظام، ومشاركة الملفات تستخدم منتقي الملفات وترسل إلى خادم loopback. لم يُثبت بعد اختبار كل المسارات على أجهزة Android مختلفة.

## 1) ليه محتاجين APK خفيف فوق الويب؟
| الميزة | متصفح Chrome / PWA | تطبيق Android مستقل (APK) |
|---|---|---|
| محادثة نصية وصوتية والشاشة مفتوحة | ✅ شغّالة | ✅ شغّالة |
| كلمة النداء **«يا زميل»** والشاشة مقفولة | ❌ يوقفها Android | 🧪 خدمة foreground تجريبية؛ تعتمد على Android SpeechRecognizer وتحتاج اختباراً فعلياً |
| تنفيذ مهام صوتية بدون فتح الشاشة | ⚠️ عبر Telegram/Termux:API فقط | 🧪 مسار أصلي موجود، لكن استقرار الخلفية والبطارية لم يُتحققا على جهاز فعلي |
| تغيير اسم وأيقونة التطبيق لـ **«زميلك»** على جهاز المستخدم فقط | ⚠️ العنوان داخل الصفحة فقط | ✅ `<activity-alias>` في `AndroidManifest.xml` |

---

## 2) المعمارية المستهدفة (بنود مخططة وليست كلها منفذة)
1. **الطبقة الخارجية (Wrapper خفيف):** **Kotlin** (أو Capacitor خفيف جداً <15MB) يعرض واجهة Zimil السريعة (`/`, `/logic-lab`, `/coaches`, `/analyze-me`).
2. **خدمة الخلفية الصوتية (`ZimilVoiceService`):**
   - `android:foregroundServiceType="microphone"` + إشعار دائم هادئ يمكن إيقافه بلمسة واحدة (`Eco Mode`).
   - استبدال Android `SpeechRecognizer` بمحرك wake-word محلي أوفلاين (مثل **openWakeWord** / نموذج TFLite صغير لكلمة **«يا زميل»**). حالياً لم يُنفذ هذا المحرك؛ كما أن مزوّد Android الحالي قد يستخدم الشبكة رغم تفضيل offline.
   - بعد سماع كلمة النداء → يسجّل الأمر → يفرّغه (Groq Whisper أو Gemini) → يرسله لـ Zimil API → ينطق الرد (TTS).
3. **الاسم الشخصي الاختياري على موبايل المستخدم فقط («زميلك»):**
   - يبقى الاسم الرسمي للمشروع **`ZiMiL`**.
   - عند أول فتح للتطبيق يظهر خيار اختياري: **«تحب يظهر التطبيق على موبايلك باسم `زميلك` ولا `ZiMiL`؟»**.
   - التنفيذ الرسمي الآمن على أندرويد باستخدام **`<activity-alias>`** مزدوج في `AndroidManifest.xml`:
     - `MainAliasDefault` → `android:label="ZiMiL"`
     - `MainAliasZamilek` → `android:label="زميلك"`
     - التبديل عبر `PackageManager.setComponentEnabledSetting(...)` — **يغيّر الاسم عند هذا المستخدم فقط بدون المساس بأي جهاز آخر!**
4. **البناء والتوزيع المجاني ($0):**
   - البناء عبر **GitHub Actions** يخرج APK تجريبياً. إصدار release موقّع يتطلب أسرار keystore؛ من دونها يكون الناتج debug-signed وليس إصداراً صالحاً للنشر على Google Play.
   - النشر عبر **GitHub Releases** (رابط تحميل مباشر للمستخدمين بدون رسوم متجر Google Play).

---

## 3) قائمة الجاهزية من الآن (`v2.4.3`)
- ✅ مسارات API مستقلة ومفصولة (`web_routes_hub.py`, `logic_brain.py`, `coaches_hub.py`, `telegram_bot.py`).
- ✅ واجهة خفيفة مقسمة ومخزّنة أوفلاين (`ui/app.css`, `ui/app.js`, `ui/zimil-v2.js`, `ui/sw.js`).
- ✅ مجسم تفاعلي متزامن مع حالات الذكاء الاصطناعي والصوت (`ui/zimil-avatar.js`).
- ✅ خيار التسمية الشخصية `زميلك` محفوظ محلياً على الجهاز (`localStorage.zimil_brand_alias`).
- ✅ أوامر توفير البطارية (`dooz eco` / `dooz turbo` / `dooz stop`).
