#!/usr/bin/env bash
# tagarela-stop.sh — Thin wrapper: stops tagarela playback.
#
# Install: cp tagarela-stop.sh ~/.local/bin/tagarela-stop && chmod +x ~/.local/bin/tagarela-stop
set -euo pipefail

exec tagarela stop "$@"
