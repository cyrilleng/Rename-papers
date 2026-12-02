#!/usr/bin/env bash
set -euo pipefail

INSTALL_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/rename-papers"
BIN_PATH="${HOME}/.local/bin/rename-papers"

removed=false

if [[ -L "$BIN_PATH" || -e "$BIN_PATH" ]]; then
    rm -f "$BIN_PATH"
    echo "Removed $BIN_PATH"
    removed=true
fi

if [[ -d "$INSTALL_DIR" ]]; then
    rm -rf "$INSTALL_DIR"
    echo "Removed $INSTALL_DIR"
    removed=true
fi

if [[ "$removed" == false ]]; then
    echo "rename-papers does not appear to be installed."
else
    echo "rename-papers has been uninstalled."
fi
