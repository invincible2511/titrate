#!/bin/sh
# Install Titrate on macOS, Linux or WSL, then start the guided setup.
#   curl -LsSf https://raw.githubusercontent.com/invincible2511/titrate/main/install.sh | sh
# Uses uv (https://docs.astral.sh/uv/), installing it first with Astral's official installer if it is missing.
set -eu

original_path="$PATH"
new_uv="" new_terminal=""
if ! command -v uv >/dev/null 2>&1; then
    echo "Installing uv, the Python tool manager Titrate uses..."
    curl -LsSf https://astral.sh/uv/install.sh | UV_PRINT_QUIET=1 sh
    # The uv installer puts uv in one of these, depending on settings, and adds that folder to PATH for new terminals.
    PATH="${UV_INSTALL_DIR:-${XDG_BIN_HOME:-$HOME/.local/bin}}:$HOME/.local/bin:$HOME/.cargo/bin:$PATH"
    command -v uv >/dev/null 2>&1 || { echo "uv was installed but cannot be found; open a new terminal and run this again."; exit 1; }
    new_uv="$(dirname "$(command -v uv)")"
fi

echo "Installing Titrate. This can take a minute..."
# TITRATE_FROM names another package to install, such as a wheel; the tests of a clean computer use it.
uv tool install --quiet --upgrade "${TITRATE_FROM:-titrate-ai}"

bin="$(uv tool dir --bin)"
case ":$original_path:" in
    *":$bin:"*) ;;
    *)
        # The installer of uv already added this folder, unless it put uv elsewhere. uv says "up-to-date" when an earlier
        # run added it and this is still the same terminal.
        if [ -z "${UV_NO_MODIFY_PATH:-}${UV_UNMANAGED_INSTALL:-}" ] && { [ "$new_uv" = "$bin" ] ||
            said="$(uv="$(command -v uv)"; PATH="$original_path" "$uv" tool update-shell 2>&1)" ||
            case "$said" in *up-to-date*) true ;; *) false ;; esac; }; then
            new_terminal=1
        else
            echo "Add $bin to your PATH, so that the titrate command is found."
        fi
        ;;
esac
PATH="$bin:$PATH"

# Ask questions only when a terminal can really be opened (not in CI, docker without -t, or ssh without a tty).
if [ -t 1 ] && (: </dev/tty) 2>/dev/null; then
    "$bin/titrate" setup </dev/tty || true
else
    echo "Installed. Run 'titrate setup' to choose skills and connect your AI tools."
fi
[ -z "$new_terminal" ] || echo "Open a new terminal first: this one does not know the titrate command yet."
