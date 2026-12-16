#!/usr/bin/env bash
# Puts back what a fresh cloud container is missing. Safe to run any number of times.
# The Whisper model (about 1.6 GB) downloads on the first transcription, not here.
set -e
cd "$(dirname "$0")/.."
[ -x .venv/bin/python ] || python3 -m venv .venv
.venv/bin/python -c "import faster_whisper" 2>/dev/null || .venv/bin/pip install -q faster-whisper
command -v playwright-cli >/dev/null || npm install -g @playwright/cli@latest
if command -v claude >/dev/null && ! claude plugin list 2>/dev/null | grep -q "hyperframes@hyperframes"; then
  claude plugin marketplace add heygen-com/hyperframes && claude plugin install hyperframes@hyperframes
fi
echo "setup ok: node $(node -v), $(ffmpeg -version | head -1 | cut -d' ' -f1-3), playwright-cli $(playwright-cli --version)"
