# Zimil Ai — زميل دوز (`v2.5.0`)

مساعد ذكاء اصطناعي عربي شخصي **محلي أولاً ومجاني 100%** يعمل على **Termux (Android)** والويب وتيليجرام، بتصميم معماري مقسّم ونظيف.

## إيه اللي بيميز Zimil Ai؟
- **خصوصية كاملة:** بياناتك ومفاتيحك محلية على موبايلك (`.env` بصلاحية `600`).
- **مقسّم ومعزول معمارياً:** كل ميزة في ملف مستقل (`decision_lab.py`، `sync_reminders.py`، `knowledge_tools.py`، `provider_health.py`، `telegram_bot.py`، `logic_brain.py`، `v250_routes.py`) — تعديل أي ميزة مش بيكسر غيرها.
- **عقل متعدد المزودين مجاني + ذكاء أوفلاين:** `Gemini`، `Groq`، `OpenRouter`، `Mistral`، `Cohere`، `Cloudflare`.
- **توفير البطارية:** أوضاع `dooz eco` / `dooz turbo` / `dooz stop` + `Termux:Boot`.

## الجديد في `v2.5.0` (المركز الذكي `/hub`)
- **⚖️ مصفوفة القرارات بالأوزان (`decision_lab.py`)** + **🎯 سجل الفرضيات ومعايرة الدقة الحقيقية** (سقف صادق `<= 99%`).
- **🔔 تذكيرات متزامنة عبر كل القنوات (`sync_reminders.py`):** ويب + PWA + تيليجرام (`/remind`) + تغذية تقويم حية `.ics` بنسخة `version` تمنع التعارض والتكرار.
- **🗂️ مساحات عمل منفصلة + 🃏 بطاقات مراجعة ذكية (`1 ← 3 ← 7 ← 14 ← 30 يوم`) + 🎙️ صوت → خطة عمل + 📄 ملخّص رابط/نص آمن (`knowledge_tools.py`).**
- **📊 لوحة صحة المزودين والكوتا (`provider_health.py`)** بدون استهلاك طلبات إضافية.
- **🤖 بوت تيليجرام محسّن + إصلاح `dooz tg-hook`:** طباعة واضحة لرابط `https://t.me/<bot>` (`dooz tg-link` + QR)، تشخيص حقيقي لخطأ `setWebhook`، أوامر (`/start` `/help` `/voice` `/plan` `/reset` `/remind`)، ومفتاح تلقائي بين `trycloudflare.com` المجاني (مع تحديث webhook في الـ watchdog) وبين `PUBLIC_BASE_URL` الثابت (Named Tunnel بدون تضارب!).
- **✨ مجسم «زميل» (`ui/zimil-avatar.js`):** مزامنة صوت حية `Web Audio Analyser` + ألوان محلية.
- **📱 هيكل Android APK المعزول (`android/` + `.github/workflows/build-apk.yml`)** لبناء مجاني عبر GitHub Actions.

## أوامر Termux السريعة
| الأمر | الوظيفة |
|---|---|
| `dooz update` | تحديث سريع من GitHub وإعادة التشغيل |
| `dooz turbo` / `dooz eco` / `dooz stop` | تشغيل النفق المجاني / توفير البطارية / إيقاف كامل |
| `dooz tg-hook` / `dooz tg-link` | ربط بوت تيليجرام / عرض رابط البوت + QR فوراً |
| `dooz key` | إدارة المفاتيح السرية بأمان |
| `dooz map` | خريطة ملونة ومقسمة لكل ملفات المشروع |
| `dooz boot-install` | تشغيل تلقائي + watchdog يحدث رابط البوت أوتوماتيك |
