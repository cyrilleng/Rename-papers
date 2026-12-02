#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INSTALL_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/rename-papers"
VENV_DIR="$INSTALL_DIR/venv"
BIN_DIR="${HOME}/.local/bin"
BIN_PATH="$BIN_DIR/rename-papers"

EDITABLE=false

usage() {
    cat <<EOF
Usage: ./install.sh [OPTIONS]

Install the rename-papers CLI tool into an isolated virtual environment
($VENV_DIR) and link the command to $BIN_PATH.

Options:
  -e, --editable   Install in editable mode (edits to this repo take effect immediately)
  -h, --help       Show this help message
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        -e|--editable)
            EDITABLE=true
            shift
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            echo "Error: Unknown option '$1'" >&2
            usage >&2
            exit 1
            ;;
    esac
done

# 1. Verify python3 >= 3.9
if ! command -v python3 >/dev/null 2>&1; then
    echo "Error: python3 is required but was not found in PATH." >&2
    exit 1
fi

if ! python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)'; then
    PY_VER="$(python3 -c 'import sys; print(".".join(map(str, sys.version_info[:3])))')"
    echo "Error: Python 3.9 or higher is required (found $PY_VER)." >&2
    exit 1
fi

# 2. Create isolated virtual environment
echo "Setting up virtual environment in $VENV_DIR..."
mkdir -p "$INSTALL_DIR"

if ! python3 -m venv "$VENV_DIR"; then
    echo "" >&2
    echo "Error: Failed to create a Python virtual environment." >&2
    echo "On Debian/Ubuntu, install the venv package and re-run:" >&2
    echo "  sudo apt update && sudo apt install -y python3-venv" >&2
    exit 1
fi

# 3. Install package into the virtual environment
echo "Installing rename-papers..."
if [[ "$EDITABLE" == true ]]; then
    "$VENV_DIR/bin/python" -m pip install --no-input -e "$SCRIPT_DIR"
else
    "$VENV_DIR/bin/python" -m pip install --no-input "$SCRIPT_DIR"
fi

# 4. Link executable into ~/.local/bin
mkdir -p "$BIN_DIR"
ln -sf "$VENV_DIR/bin/rename-papers" "$BIN_PATH"

echo ""
echo "Success! Installed rename-papers to: $BIN_PATH"

# 5. Warn if ~/.local/bin is not on PATH
case ":$PATH:" in
    *":$BIN_DIR:"*)
        ;;
    *)
        echo ""
        echo "Note: $BIN_DIR is not currently in your PATH."
        echo "Add the following line to your ~/.bashrc or ~/.zshrc and restart your terminal:"
        echo "  export PATH=\"\$HOME/.local/bin:\$PATH\""
        ;;
esac

echo ""
echo "Try it out:"
echo "  rename-papers --help"
echo "  rename-papers --dry-run /path/to/papers"
