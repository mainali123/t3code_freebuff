#!/usr/bin/env bash
# Install the Freebuff agent for T3 Code. Safe to re-run (it updates in place).
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEST="${FREEBUFF_ACP_HOME:-$HOME/.local/share/freebuff-acp}"
PORT="${FREEBUFF_QUOTA_PORT:-47831}"

say()  { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m!!\033[0m %s\n' "$*"; }
die()  { printf '\033[1;31mxx\033[0m %s\n' "$*" >&2; exit 1; }

# 1. Find Freebuff. Prefer a real binary over version-manager shims (mise/asdf), which can
#    try to (re)install it every time T3 Code starts the agent.
find_freebuff() {
  if [ -n "${FREEBUFF_BIN:-}" ]; then echo "$FREEBUFF_BIN"; return; fi
  for c in /usr/bin/freebuff /usr/local/bin/freebuff /opt/homebrew/bin/freebuff "$HOME/.local/bin/freebuff"; do
    [ -x "$c" ] && { echo "$c"; return; }
  done
  command -v freebuff 2>/dev/null || true
}
FB="$(find_freebuff)"
[ -n "$FB" ] || die "Freebuff is not installed. Install it first (see README), then re-run ./install.sh"
FB="$(readlink -f "$FB" 2>/dev/null || echo "$FB")"
say "Using Freebuff at $FB ($("$FB" --version 2>/dev/null || echo 'version unknown'))"

# 2. Python environment with the two libraries the adapter needs.
command -v python3 >/dev/null || die "python3 is required"
mkdir -p "$DEST"
cp "$REPO_DIR/src/adapter.py" "$REPO_DIR/src/quota_server.py" "$REPO_DIR/src/configure_t3.py" "$DEST/"
if [ ! -x "$DEST/.venv/bin/python" ]; then
  say "Creating Python environment in $DEST/.venv"
  if command -v uv >/dev/null; then uv venv -q "$DEST/.venv"; else python3 -m venv "$DEST/.venv"; fi
fi
say "Installing pyte + ptyprocess"
if command -v uv >/dev/null; then
  uv pip install -q --python "$DEST/.venv/bin/python" pyte ptyprocess
else
  "$DEST/.venv/bin/python" -m pip install -q --upgrade pyte ptyprocess
fi

# 3. Launcher that T3 Code runs.
cat > "$DEST/freebuff-acp" <<LAUNCH
#!/usr/bin/env bash
export FREEBUFF_BIN="$FB"
export FREEBUFF_ACP_HOME="$DEST"
exec "$DEST/.venv/bin/python" "$DEST/adapter.py" "\$@"
LAUNCH
chmod +x "$DEST/freebuff-acp"

# 4. Local usage endpoint for T3 Code's Usage → Limits page.
if command -v systemctl >/dev/null && systemctl --user show-environment >/dev/null 2>&1; then
  mkdir -p "$HOME/.config/systemd/user"
  cat > "$HOME/.config/systemd/user/freebuff-quota.service" <<UNIT
[Unit]
Description=Freebuff usage endpoint for T3 Code
[Service]
Environment=FREEBUFF_ACP_HOME=$DEST
Environment=PORT=$PORT
ExecStart=$DEST/.venv/bin/python $DEST/quota_server.py
Restart=on-failure
[Install]
WantedBy=default.target
UNIT
  systemctl --user daemon-reload
  systemctl --user enable --now freebuff-quota.service >/dev/null
  systemctl --user restart freebuff-quota.service
  say "Usage endpoint running on http://127.0.0.1:$PORT (systemd user service freebuff-quota)"
else
  warn "systemd user services not available; start the usage endpoint yourself:"
  warn "  PORT=$PORT $DEST/.venv/bin/python $DEST/quota_server.py &"
fi

# 5. Register the agent + usage source in T3 Code.
"$DEST/.venv/bin/python" "$DEST/configure_t3.py" install "$DEST/freebuff-acp" "$PORT"

# 6. Make sure you're signed in to Freebuff.
CREDS="${XDG_CONFIG_HOME:-$HOME/.config}/manicode/credentials.json"
if [ ! -s "$CREDS" ]; then
  say "You're not signed in to Freebuff yet. Starting: freebuff login"
  "$FB" login || warn "Login didn't finish. Run '$FB login' yourself before using it in T3 Code."
else
  say "Freebuff sign-in found"
fi

echo
say "Done. Restart T3 Code, start a new thread and pick 'Freebuff'."
