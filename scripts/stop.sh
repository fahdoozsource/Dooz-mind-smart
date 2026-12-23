#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

PID_FILE=".server.pid"
if [ -f "$PID_FILE" ]; then
  PID="$(cat "$PID_FILE")"
  if kill -0 "$PID" 2>/dev/null; then
    kill "$PID" 2>/dev/null || true
    sleep 1
    kill -9 "$PID" 2>/dev/null || true
    echo "🛑 تم إيقاف السيرفر (PID: $PID)"
  fi
  rm -f "$PID_FILE"
fi

# تنظيف أي نسخة قديمة شغّالة بدون ملف PID
pkill -f "python3.*web_app.py" 2>/dev/null || true
command -v termux-wake-unlock >/dev/null 2>&1 && termux-wake-unlock || true
echo "✅ تم فصل البورت وتحرير الموارد."
