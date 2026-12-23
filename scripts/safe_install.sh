#!/usr/bin/env bash
# Termux Zero-Hang Package Installer for Zimil Ai (زميل الذكاء الاصطناعي)
# Prevents pip from downloading C/C++/Fortran/Rust .tar.gz sources that freeze ARM64 Android Python 3.14.
set -euo pipefail

if [ $# -lt 1 ]; then
  echo "Usage: bash scripts/safe_install.sh <package1> [package2 ...]"
  echo "Tip (pure-Python safe): bash scripts/safe_install.sh json-repair tenacity httpx feedparser"
  exit 1
fi

BLOCKED="numpy scipy pandas rank-bm25 rapidfuzz lxml pillow cryptography pydantic-core torch tensorflow opencv-python cmake ninja scikit-learn"

for pkg in "$@"; do
  low="$(echo "$pkg" | tr '[:upper:]' '[:lower:]' | sed 's/[<>=!].*//')"
  for bad in $BLOCKED; do
    if [ "$low" = "$bad" ]; then
      echo "⛔ تم منع '$pkg' لأنه بيحاول يبني كود C/C++/Fortran/Rust من المصدر ويجمّد Termux!"
      echo "💡 البديل: استخدم الميزات المدمجة في Zimil (Okapi BM25 + FTS5 + difflib)، أو نزّل الأداة الأصلية عبر: pkg install"
      exit 2
    fi
  done
done

echo "⚡ تثبيت آمن بالنسخ الجاهزة فقط (--only-binary=:all:)..."
pip install --only-binary=:all: "$@"
echo "✅ اكتمل التثبيت بسرعة بدون تجميد!"
