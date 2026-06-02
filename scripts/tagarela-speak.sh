#!/usr/bin/env bash
# tagarela-speak.sh — Thin wrapper: reads the X PRIMARY selection and speaks it via tagarela.
#
# Install: place this file (or a symlink) on your PATH, e.g.:
#   cp tagarela-speak.sh ~/.local/bin/tagarela-speak
#   chmod +x ~/.local/bin/tagarela-speak
#
# Usage: tagarela-speak [extra tagarela-speak flags...]
#   Any extra arguments are forwarded verbatim to `tagarela speak`.
set -euo pipefail

exec tagarela speak --source primary "$@"
