# إضافات وأدوات ZiMiL (زميل) (Plugins)

ضع ملف بايثون تمت مراجعته واعتماده من المالك داخل هذا المجلد. لا يتم تحميل الإضافات افتراضياً؛ يجب تفعيل `DOOZ_ENABLE_PLUGINS=1` محلياً، وإضافة بصمة SHA-256 الدقيقة لكل ملف تمت مراجعته إلى `DOOZ_PLUGIN_TRUSTED_SHA256` بصيغة JSON (اسم الملف إلى 64 خانة hex). أي ملف غير موجود في القائمة أو تغيّر بعد الموافقة يُحجب قبل تنفيذ أي سطر منه. استيراد الإضافة يشغّل كود Python داخل عملية زميل، لذلك لا تضع ملفات مجهولة أو غير موثوقة هنا.

- `TOOL_MANIFEST`: قاموس يحدد الاسم، الوصف، مستوى الصلاحية، والمعاملات.
- `handler(args, ctx)`: دالة تستقبل قاموس المعاملات وسياق التنفيذ وتُرجع قاموس نتيجة JSON.

مستويات الصلاحية المتاحة:
- `read_only`: مسموح بتشغيلها تلقائياً داخل واجهة الويب والوكيل.
- `workspace_write`: تتطلب صلاحية كتابة صريحة.
- `shell_confirm`: محصورة في سطر الأوامر (`agent.py`) وتتطلب تأكيداً يدوياً.

مثال جاهز (`tools/plugins/word_count.py`):

```python
TOOL_MANIFEST = {
    "name": "word_count",
    "description": "حساب عدد الكلمات والحروف في أي نص.",
    "permission": "read_only",
    "parameters": {"text": "النص المراد تحليله"},
    "enabled_default": True,
    "audience": "owner",
}

def handler(args, ctx):
    text = str(args.get("text") or "").strip()
    words = text.split() if text else []
    return {"ok": True, "words": len(words), "chars": len(text)}
```

ملاحظة أمنية: لا تضع أي مفاتيح API داخل ملفات الإضافات؛ اقرأها دائماً من متغيرات البيئة (`.env`).
