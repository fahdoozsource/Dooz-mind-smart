#!/usr/bin/env bash
set -e
cd ~/dooz_mind_smart

RULE='عند طلب برومبت أو ملف أو كود، افصل كل عنصر في كتلة كود مستقلة بعنوان واضح وبدون حشو لسهولة النسخ المباشر، وتحدث باللهجة المصرية الواضحة.'
touch system_directive.txt
grep -qxF "$RULE" system_directive.txt || printf '\n%s\n' "$RULE" >> system_directive.txt

cat << 'PROMPT_EOF' > READY_PROMPT_FOR_AGENT.txt
نفّذ التعديلات التالية على مشروع ~/dooz_mind_smart بدون شرح طويل وبدون حذف المسارات الحالية (/health/mind, /api/chats, /api/models, /api/github/status):
1. اجعل صندوق الكتابة textarea يتمدد تلقائياً مع الأوامر الطويلة مع زر نسخ سريع على كل كود أو برومبت.
2. عند الضغط على "محادثة جديدة" احفظ المحادثة القديمة في chats_history.json وافتح جلسة جديدة.
3. فعّل النطق المصري (ar-EG) والمايك عند الطلب.
4. التزم باللهجة المصرية الواضحة وافصل أي برومبت أو ملف أو كود في كتلة كود مستقلة بعنوان واضح لسهولة النسخ.
PROMPT_EOF

python3 -m py_compile web_app.py router_memory.py
pkill -f "web_app.py" 2>/dev/null || true
nohup python3 web_app.py > server.log 2>&1 &
sleep 2
curl -s http://127.0.0.1:8080/health/mind || true
echo ""
echo "DONE_ALL_OK"
