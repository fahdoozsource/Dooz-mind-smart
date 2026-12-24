#!/usr/bin/env bash
set -euo pipefail
REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO_DIR"

echo "🔧 تجهيز ZiMiL (زميل) في: ${REPO_DIR}"
if command -v pkg >/dev/null 2>&1; then
  pkg update -y
  pkg install -y python git curl
fi

chmod +x scripts/*.sh
mkdir -p data

if [ ! -f .env ] && [ -f .env.example ]; then
  cp .env.example .env
  echo "📄 تم إنشاء ملف .env من .env.example — أضف مفتاح GEMINI_API_KEY بداخله."
fi

# Install global `dooz` command wrapper (works on Termux and standard Linux).
if [ -n "${PREFIX:-}" ] && [ -d "${PREFIX}/bin" ]; then
  BIN_DIR="${PREFIX}/bin"
else
  BIN_DIR="${HOME}/.local/bin"
  mkdir -p "$BIN_DIR"
fi

DOOZ_BIN="${BIN_DIR}/dooz"
cat << EOF > "$DOOZ_BIN"
#!/usr/bin/env bash
export DOOZ_HOME="${REPO_DIR}"
exec bash "${REPO_DIR}/scripts/dooz.sh" "\$@"
EOF
chmod +x "$DOOZ_BIN"
ln -sf "$DOOZ_BIN" "${BIN_DIR}/zimil"
echo "✅ تم تثبيت الأمرين المختصرين: ${DOOZ_BIN} و ${BIN_DIR}/zimil"

# Remove legacy shell aliases for `dooz` that can shadow the auto-updating wrapper.
for rc in "${HOME}/.bashrc" "${HOME}/.zshrc"; do
  if [ -f "$rc" ] && grep -Eq '^[[:space:]]*alias[[:space:]]+dooz=' "$rc"; then
    cp "$rc" "${rc}.bak_dooz"
    grep -Ev '^[[:space:]]*alias[[:space:]]+dooz=' "${rc}.bak_dooz" > "$rc" || true
    echo "🧹 تم إزالة اختصار dooz القديم من ${rc} (حُفظت نسخة احتياطية في ${rc}.bak_dooz)."
  fi
done

# Ensure BIN_DIR is on PATH for future shells when using ~/.local/bin.
if [ "$BIN_DIR" = "${HOME}/.local/bin" ]; then
  for rc in "${HOME}/.bashrc" "${HOME}/.zshrc"; do
    if [ -f "$rc" ] && ! grep -q '.local/bin' "$rc"; then
      printf '\nexport PATH="$HOME/.local/bin:$PATH"\n' >> "$rc"
    fi
  done
fi

echo "[TEST] Running unit tests..."
python3 -m unittest discover -s tests -q

echo ""
echo "[OK] Setup complete!"
echo "From anywhere in Termux run:"
echo "   zimil   (or: dooz)"
echo "It auto-updates from GitHub and starts on http://127.0.0.1:8080/"
echo "Use 'zimil panel' for the full Arabic RTL Web UI, or 'zimil stop' to stop."
echo "(Optional pure-Python pkgs: pip install --only-binary=:all: json-repair tenacity httpx feedparser markdownify)"
echo "(Optional Termux tools: pkg install -y ffmpeg ripgrep jq termux-api gh sqlite fd fzf bat nodejs-lts)"
