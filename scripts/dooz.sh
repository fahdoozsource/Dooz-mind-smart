#!/usr/bin/env bash
set -euo pipefail

# Resolve repository directory safely even when invoked through a symlink/wrapper.
SOURCE_PATH="${BASH_SOURCE[0]}"
while [ -L "$SOURCE_PATH" ]; do
  LINK_DIR="$(cd -P "$(dirname "$SOURCE_PATH")" && pwd)"
  SOURCE_PATH="$(readlink "$SOURCE_PATH")"
  [[ "$SOURCE_PATH" != /* ]] && SOURCE_PATH="$LINK_DIR/$SOURCE_PATH"
done
REPO_DIR="${DOOZ_HOME:-$(cd -P "$(dirname "$SOURCE_PATH")/.." && pwd)}"
cd "$REPO_DIR"

CMD="${1:-start}"
HOST="${DOOZ_HOST:-127.0.0.1}"
PORT="${DOOZ_PORT:-8080}"
URL="http://${HOST}:${PORT}/"

auto_update() {
  if [ "${DOOZ_NO_PULL:-0}" = "1" ]; then
    return 0
  fi
  if ! command -v git >/dev/null 2>&1 || [ ! -d .git ]; then
    return 0
  fi
  local branch
  branch="$(git rev-parse --abbrev-ref HEAD 2>/dev/null || true)"
  if [ -z "$branch" ] || [ "$branch" = "HEAD" ]; then
    return 0
  fi
  # Skip auto-pull if user has local tracked modifications so nothing gets overwritten.
  if [ -n "$(git status --porcelain --untracked-files=no 2>/dev/null || true)" ]; then
    echo "ℹ️ توجد تعديلات محلية غير محفوظة — تم تخطي التحديث التلقائي للحفاظ عليها."
    return 0
  fi
  echo "🔄 جاري فحص آخر تحديثات GitHub للفرع: ${branch} ..."
  local before after
  before="$(git rev-parse HEAD 2>/dev/null || true)"
  if git pull --ff-only origin "$branch" >/dev/null 2>&1; then
    after="$(git rev-parse HEAD 2>/dev/null || true)"
    if [ -n "$before" ] && [ "$before" != "$after" ]; then
      echo "✅ تم تحميل تحديث جديد من GitHub (${after:0:7})."
      # Re-apply executable bit on scripts after updates.
      chmod +x scripts/*.sh 2>/dev/null || true
      # Restart cleanly if already running so changes appear immediately.
      if [ -f .server.pid ] && kill -0 "$(cat .server.pid)" 2>/dev/null; then
        bash scripts/stop.sh >/dev/null 2>&1 || true
      fi
    else
      echo "✅ أنت على أحدث نسخة بالفعل."
    fi
  else
    echo "⚠️ تعذر الاتصال بـ GitHub حالياً — سيتم التشغيل بالنسخة المحلية."
  fi
}

open_browser_hint() {
  echo "🌐 افتح المتصفح على: ${URL}"
  if command -v termux-open-url >/dev/null 2>&1; then
    echo "💡 لفتح الرابط تلقائياً يمكنك إضافة DOOZ_OPEN_BROWSER=1 قبل dooz"
    if [ "${DOOZ_OPEN_BROWSER:-0}" = "1" ]; then
      termux-open-url "$URL" || true
    fi
  fi
}

case "$CMD" in
  start)
    auto_update
    DOOZ_HOST="$HOST" DOOZ_PORT="$PORT" bash scripts/start.sh
    open_browser_hint
    ;;
  no-pull)
    DOOZ_HOST="$HOST" DOOZ_PORT="$PORT" bash scripts/start.sh
    open_browser_hint
    ;;
  restart)
    auto_update
    bash scripts/stop.sh
    DOOZ_HOST="$HOST" DOOZ_PORT="$PORT" bash scripts/start.sh
    open_browser_hint
    ;;
  update)
    DOOZ_NO_PULL=0 auto_update
    python3 -m unittest discover -s tests -q
    bash scripts/stop.sh
    DOOZ_HOST="$HOST" DOOZ_PORT="$PORT" bash scripts/start.sh
    open_browser_hint
    ;;
  stop)
    bash scripts/stop.sh
    ;;
  status)
    bash scripts/status.sh
    ;;
  logs)
    tail -n 50 -f data/server.log
    ;;
  cli)
    python3 agent.py
    ;;
  help|-h|--help)
    cat << 'EOF'
أوامر dooz:
  dooz          تحديث تلقائي من GitHub ثم تشغيل السيرفر على http://127.0.0.1:8080/
  dooz no-pull  تشغيل فوري بدون تحديث من GitHub
  dooz update   تحديث + اختبارات + إعادة تشغيل السيرفر
  dooz restart  إعادة تشغيل السيرفر مع فحص التحديثات
  dooz status   عرض حالة السيرفر وآخر سطور اللوج
  dooz stop     إيقاف السيرفر وفصل البورت
  dooz logs     متابعة سجل السيرفر مباشرة
  dooz cli      تشغيل وكيل سطر الأوامر (agent.py)
EOF
    ;;
  *)
    echo "أمر غير معروف: ${CMD}"
    echo "اكتب: dooz help"
    exit 1
    ;;
esac
