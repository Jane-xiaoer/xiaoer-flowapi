#!/bin/sh
# Installs the pinned gflow-cli (request formats + parsers) and links `flowapi` into ~/.local/bin.
set -e
DIR=$(cd "$(dirname "$0")" && pwd)
command -v uv >/dev/null || { echo "need uv: https://docs.astral.sh/uv/" >&2; exit 1; }
command -v ego-browser >/dev/null || echo "warning: ego-browser (ego lite) not on PATH; flowapi needs it" >&2
uv tool install "gflow-cli==0.117.0"
mkdir -p "$HOME/.local/bin" "$HOME/.config/flowapi"
ln -sf "$DIR/bin/flowapi" "$HOME/.local/bin/flowapi"
[ -f "$HOME/.config/flowapi/config.json" ] || cp "$DIR/config.example.json" "$HOME/.config/flowapi/config.json"
echo "installed. Log in to https://flow.google.com in ego lite, then: flowapi new-project \"agent\""
