#!/usr/bin/env bash
# tagarela-pause.sh — Thin wrapper: pauses tagarela playback.
#
# Install: cp tagarela-pause.sh ~/.local/bin/tagarela-pause && chmod +x ~/.local/bin/tagarela-pause
set -euo pipefail

exec tagarela pause "$@"
