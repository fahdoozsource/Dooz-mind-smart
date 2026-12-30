# shims/ — compatibilidad histórica (Record 45: تنظيم الجذر)

هنا سكنت ملفات الـ compat shim اللي كانت في جذر المستودع (٦٣ ملفًا).
الكود الرسمي كله بيستورد من المسارات القانونية `zimil.*` مباشرة —
المجلد ده أرشيف منظم للتوافق التاريخي فقط، ولا يُستورد منه في الكود
الحالي. الجذر بقى نظيف: `web_app.py` هو مدخل السيرفر.

Canonical imports live in `zimil/…`; this folder is kept only so any
very old external one-liner (`import config` with this folder on
PYTHONPATH) keeps working. New code must use `zimil.*` paths.
