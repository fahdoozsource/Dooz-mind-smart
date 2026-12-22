# إضافات وأدوات Zimil DooZ (زميل دوز) (Plugins)

ضع أي ملف بايثون جديد داخل هذا المجلد ليتم تحميله تلقائياً عند تشغيل السيرفر أو الوكيل، بشرط الالتزام بالعقد التالي:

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
}

def handler(args, ctx):
    text = str(args.get("text") or "").strip()
    words = text.split() if text else []
    return {"ok": True, "words": len(words), "chars": len(text)}
```

ملاحظة أمنية: لا تضع أي مفاتيح API داخل ملفات الإضافات؛ اقرأها دائماً من متغيرات البيئة (`.env`).
