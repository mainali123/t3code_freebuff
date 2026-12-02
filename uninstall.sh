#!/usr/bin/env bash
# Remove the Freebuff agent from T3 Code. Your Freebuff login is left alone.
set -euo pipefail
DEST="${FREEBUFF_ACP_HOME:-$HOME/.local/share/freebuff-acp}"
if [ -x "$DEST/.venv/bin/python" ] && [ -f "$DEST/configure_t3.py" ]; then
  "$DEST/.venv/bin/python" "$DEST/configure_t3.py" uninstall || true
fi
if command -v systemctl >/dev/null; then
  systemctl --user disable --now freebuff-quota.service 2>/dev/null || true
  rm -f "$HOME/.config/systemd/user/freebuff-quota.service"
  systemctl --user daemon-reload 2>/dev/null || true
fi
rm -rf "$DEST"
echo "Removed. Restart T3 Code."
