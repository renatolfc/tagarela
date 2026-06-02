#!/usr/bin/env bash
# tagarela-resume.sh — Thin wrapper: resumes tagarela playback.
#
# Install: cp tagarela-resume.sh ~/.local/bin/tagarela-resume && chmod +x ~/.local/bin/tagarela-resume
set -euo pipefail

exec tagarela resume "$@"
