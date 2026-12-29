#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p data
# Record 38: an explicit manual start cancels any previous manual stop, so
# the 60s watchdog protects the server again (dooz stop sets data/.stopped).
rm -f data/.stopped

PID_FILE=".server.pid"
LOG_FILE="data/server.log"
HOST="${DOOZ_HOST:-127.0.0.1}"
PORT="${DOOZ_PORT:-8080}"

if [ -f "$PID_FILE" ] && kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then
  echo "✅ السيرفر شغال بالفعل (PID: $(cat "$PID_FILE")) على http://${HOST}:${PORT}"
  exit 0
fi

command -v termux-wake-lock >/dev/null 2>&1 && termux-wake-lock || true

DOOZ_HOST="$HOST" DOOZ_PORT="$PORT" nohup python3 web_app.py > "$LOG_FILE" 2>&1 < /dev/null &
echo $! > "$PID_FILE"
sleep 2

if kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then
  echo "✅ تم تشغيل ZiMiL (زميل) (PID: $(cat "$PID_FILE"))"
  echo "🌐 الرابط: http://${HOST}:${PORT}"
  curl -s --max-time 3 "http://127.0.0.1:${PORT}/health/mind" || true
  echo ""
else
  echo "❌ فشل تشغيل السيرفر. آخر سطور اللوج:"
  tail -n 30 "$LOG_FILE" || true
  rm -f "$PID_FILE"
  exit 1
fi
