#!/bin/sh
# Install Titrate on macOS, Linux or WSL, then start the guided setup.
#   curl -LsSf https://raw.githubusercontent.com/invincible2511/titrate/main/install.sh | sh
# Uses uv (https://docs.astral.sh/uv/), installing it first with Astral's official installer if it is missing.
set -eu

original_path="$PATH"
if ! command -v uv >/dev/null 2>&1; then
    echo "Installing uv, the Python tool manager Titrate uses..."
    curl -LsSf https://astral.sh/uv/install.sh | sh
    # The uv installer puts uv in one of these, depending on settings.
    PATH="${UV_INSTALL_DIR:-${XDG_BIN_HOME:-$HOME/.local/bin}}:$HOME/.local/bin:$HOME/.cargo/bin:$PATH"
    command -v uv >/dev/null 2>&1 || { echo "uv was installed but cannot be found; open a new terminal and run this again."; exit 1; }
fi

echo "Installing Titrate..."
uv tool install --upgrade "titrate-ai[mcp]"

bin="$(uv tool dir --bin)"
case ":$original_path:" in
    *":$bin:"*) ;;
    *) echo "Tip: run 'uv tool update-shell' and open a new terminal so the titrate command is found." ;;
esac

# Ask questions only when a terminal can really be opened (not in CI, docker without -t, or ssh without a tty).
if [ -t 1 ] && (: </dev/tty) 2>/dev/null; then
    "$bin/titrate" setup </dev/tty || true
else
    echo "Done. Run 'titrate setup' to choose skills and connect your AI tools."
fi
