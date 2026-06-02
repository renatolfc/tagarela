#!/usr/bin/env bash
# tagarela-speed.sh — Thin wrapper: sets tagarela playback speed.
#
# Install: cp tagarela-speed.sh ~/.local/bin/tagarela-speed && chmod +x ~/.local/bin/tagarela-speed
# Usage: tagarela-speed <multiplier>  (e.g. tagarela-speed 1.5)
set -euo pipefail

exec tagarela speed "${1:?usage: tagarela-speed <multiplier>}"
