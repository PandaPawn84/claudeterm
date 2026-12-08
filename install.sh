#!/usr/bin/env bash
# Installs claudeterm into its own virtualenv and links `claudeterm` + `ct` into ~/.local/bin.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
VENV="${CLAUDETERM_VENV:-$HOME/.claudeterm/venv}"
BIN="$HOME/.local/bin"
# A git checkout installs editable (code changes apply on the next launch); a release zip installs a copy,
# so the unzipped folder can be deleted afterwards.
EDITABLE=()
[ -d "$HERE/.git" ] && EDITABLE=(--editable)

if command -v uv >/dev/null; then
  # uv brings its own Python, so this works even with macOS's older system python.
  uv tool install --force --python 3.12 ${EDITABLE[@]+"${EDITABLE[@]}"} "$HERE"
  echo "✻ claudeterm installed with uv. Run it from any project folder:  claudeterm   (or: ct)"
  command -v claude >/dev/null || echo "  Note: install Claude Code first: npm install -g @anthropic-ai/claude-code, then run 'claude' once to log in."
  exit 0
fi

PY="$(command -v python3 || true)"
if [ -z "$PY" ]; then echo "python3 not found. Install uv (brew install uv) or Python (brew install python)" >&2; exit 1; fi
"$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)' || { echo "Python 3.10+ needed: brew install uv (recommended) or brew install python" >&2; exit 1; }

mkdir -p "$(dirname "$VENV")" "$BIN"
"$PY" -m venv "$VENV"
"$VENV/bin/pip" install -q --upgrade pip
"$VENV/bin/pip" install -q ${EDITABLE[@]+"${EDITABLE[@]}"} "$HERE"
ln -sf "$VENV/bin/claudeterm" "$BIN/claudeterm"
ln -sf "$VENV/bin/claudeterm" "$BIN/ct"

echo "✻ claudeterm installed."
command -v claude >/dev/null || echo "  Note: Claude Code CLI not found. Install it: npm install -g @anthropic-ai/claude-code  (then run 'claude' once to log in)"
case ":$PATH:" in *":$BIN:"*) ;; *) echo "  Add to your shell: export PATH=\"$BIN:\$PATH\"";; esac
echo "  Run it from any project folder:  claudeterm   (or: ct)"
