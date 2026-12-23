#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

PID_FILE=".server.pid"
PORT="${DOOZ_PORT:-8080}"

echo "=== حالة التشغيل ==="
if [ -f "$PID_FILE" ] && kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then
  echo "RUNNING (PID: $(cat "$PID_FILE"))"
else
  echo "STOPPED"
fi

echo "=== فحص الصحة ==="
curl -s --max-time 2 "http://127.0.0.1:${PORT}/health/mind" || echo "no response"
echo ""

echo "=== آخر 20 سطر من اللوج ==="
tail -n 20 data/server.log 2>/dev/null || echo "لا يوجد ملف لوج بعد."
