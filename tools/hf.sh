#!/usr/bin/env bash
# `npx hyperframes`, using Chrome's headless shell when this machine has one (renders ~40% faster).
# Usage from the repo root: tools/hf.sh render edits/<name>/video --quality draft
HS=$(ls /opt/pw-browsers/chromium_headless_shell-*/chrome-*/chrome-headless-shell 2>/dev/null | head -1)
if [ -n "$HS" ] && [ -z "$PRODUCER_HEADLESS_SHELL_PATH" ]; then
  export PRODUCER_HEADLESS_SHELL_PATH="$HS"
fi
exec npx -y hyperframes "$@"
