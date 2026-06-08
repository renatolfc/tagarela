#!/usr/bin/env bash
set -euo pipefail

# ---------------------------------------------------------------------------
# tagarela install script
# Installs system dependencies, then uses uv to create the environment and
# install the package. Optionally runs warmup and configures the systemd unit.
#
# Usage:
#   ./scripts/install.sh [OPTIONS]
#
# Options:
#   --client-only   Install base package only (no [server] extra, no torch,
#                   no warmup). Use when you only need the tagarela client.
#   --no-warmup     Skip the `tagarela warmup` step even for server installs.
#   --systemd       Install & print enable command for the systemd user unit.
#   --speech-dispatcher  Install & register the Speech Dispatcher (sd_generic) module.
#   --help          Show this help message.
# ---------------------------------------------------------------------------

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
VENV_DIR="${REPO_ROOT}/.venv"
LOCAL_BIN="${HOME}/.local/bin"
SYSTEMD_SERVICE_SRC="${REPO_ROOT}/integrations/systemd/tagarela-server.service"
SYSTEMD_USER_DIR="${HOME}/.config/systemd/user"

CLIENT_ONLY=false
NO_WARMUP=false
INSTALL_SYSTEMD=false
INSTALL_SPEECHD=false

# ---------------------------------------------------------------------------
# Argument parsing
# ---------------------------------------------------------------------------
while [[ $# -gt 0 ]]; do
  case "$1" in
    --client-only)
      CLIENT_ONLY=true
      shift
      ;;
    --no-warmup)
      NO_WARMUP=true
      shift
      ;;
    --systemd)
      INSTALL_SYSTEMD=true
      shift
      ;;
    --speech-dispatcher)
      INSTALL_SPEECHD=true
      shift
      ;;
    --help|-h)
      sed -n '/^# Usage:/,/^# --$/p' "$0" | sed 's/^# \?//'
      grep -A1 '^#   --' "$0" | sed 's/^# \?//' | head -20
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      echo "Run with --help for usage." >&2
      exit 1
      ;;
  esac
done

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
info()    { echo "[tagarela-install] $*"; }
success() { echo "[tagarela-install] ✓ $*"; }
warn()    { echo "[tagarela-install] WARNING: $*" >&2; }

# ---------------------------------------------------------------------------
# Detect package manager
# ---------------------------------------------------------------------------
detect_pm() {
  if command -v pacman &>/dev/null; then
    echo "pacman"
  elif command -v apt-get &>/dev/null; then
    echo "apt-get"
  else
    echo "unknown"
  fi
}

PM="$(detect_pm)"

# ---------------------------------------------------------------------------
# Build the list of system packages to install
# ---------------------------------------------------------------------------
# espeak-ng: TTS phonemizer (server-side; also useful for client)
# mpv:       audio playback (client-side)
# xclip:     X11 clipboard backend (client-side)
# wl-clipboard: Wayland clipboard backend (client-side)
# pandoc:    optional document conversion

PKGS_COMMON=("espeak-ng" "mpv" "xclip" "wl-clipboard" "pandoc")

# ---------------------------------------------------------------------------
# Install system dependencies
# ---------------------------------------------------------------------------
install_system_deps() {
  info "Installing system dependencies..."

  case "${PM}" in
    pacman)
      local cmd="sudo pacman -S --needed --noconfirm ${PKGS_COMMON[*]}"
      info "Running: ${cmd}"
      ${cmd}
      ;;
    apt-get)
      local cmd="sudo apt-get install -y ${PKGS_COMMON[*]}"
      info "Running: ${cmd}"
      ${cmd}
      ;;
    unknown)
      warn "No recognised package manager found (pacman / apt-get)."
      warn "Please install the following packages manually, then re-run:"
      warn "  ${PKGS_COMMON[*]}"
      warn "Continuing without system package installation."
      ;;
  esac
}

install_system_deps

# ---------------------------------------------------------------------------
# Install Python environment with uv
# ---------------------------------------------------------------------------
if ! command -v uv &>/dev/null; then
  warn "uv is required but was not found on PATH."
  warn "Install it, then re-run this script:"
  warn "  curl -LsSf https://astral.sh/uv/install.sh | sh"
  warn "  (docs: https://docs.astral.sh/uv/getting-started/installation/)"
  exit 1
fi

if [[ "${CLIENT_ONLY}" == "true" ]]; then
  info "Syncing environment (client-only, no torch) with uv ..."
  ( cd "${REPO_ROOT}" && uv sync )
else
  info "Syncing environment (server + CUDA torch) with uv ..."
  ( cd "${REPO_ROOT}" && uv sync --extra server )
fi

success "uv sync complete."

# ---------------------------------------------------------------------------
# Symlink the CLI onto the user's PATH (~/.local/bin)
# ---------------------------------------------------------------------------
mkdir -p "${LOCAL_BIN}"
CLI_LINK="${LOCAL_BIN}/tagarela"
ln -sf "${VENV_DIR}/bin/tagarela" "${CLI_LINK}"
success "Symlinked CLI: ${CLI_LINK} -> ${VENV_DIR}/bin/tagarela"

case ":${PATH}:" in
  *":${LOCAL_BIN}:"*)
    ON_PATH=true
    info "${LOCAL_BIN} is on your PATH — you can run 'tagarela' from anywhere."
    ;;
  *)
    ON_PATH=false
    warn "${LOCAL_BIN} is NOT on your PATH, so 'tagarela' won't be found directly."
    warn "Add it to your shell profile, e.g.:"
    warn "  echo 'export PATH=\"\$HOME/.local/bin:\$PATH\"' >> ~/.bashrc && exec \$SHELL"
    warn "Until then, invoke ${CLI_LINK} or ${VENV_DIR}/bin/tagarela directly."
    ;;
esac

if [[ "${ON_PATH}" == "true" ]]; then
  TAGARELA_CMD="tagarela"
else
  TAGARELA_CMD="${VENV_DIR}/bin/tagarela"
fi

# ---------------------------------------------------------------------------
# Warmup (server install only)
# ---------------------------------------------------------------------------
if [[ "${CLIENT_ONLY}" == "false" && "${NO_WARMUP}" == "false" ]]; then
  info "Running tagarela warmup (downloads Kokoro model/voices) ..."
  "${VENV_DIR}/bin/tagarela" warmup
  success "Warmup complete."
else
  info "Skipping warmup."
fi

# ---------------------------------------------------------------------------
# systemd user unit (optional, requires --systemd flag)
# ---------------------------------------------------------------------------
if [[ "${INSTALL_SYSTEMD}" == "true" ]]; then
  if [[ ! -f "${SYSTEMD_SERVICE_SRC}" ]]; then
    warn "systemd service file not found: ${SYSTEMD_SERVICE_SRC}"
    warn "Skipping systemd unit installation."
  else
    mkdir -p "${SYSTEMD_USER_DIR}"
    DEST="${SYSTEMD_USER_DIR}/tagarela-server.service"
    if [[ -f "${DEST}" ]]; then
      info "systemd unit already present at ${DEST} — overwriting."
    fi
    sed "s#^ExecStart=.*#ExecStart=${VENV_DIR}/bin/tagarela serve#" \
      "${SYSTEMD_SERVICE_SRC}" >"${DEST}"
    success "Copied unit to ${DEST} (ExecStart=${VENV_DIR}/bin/tagarela serve)"
    info "To enable and start the service, run:"
    info "  systemctl --user daemon-reload"
    info "  systemctl --user enable --now tagarela-server"
  fi
fi

# ---------------------------------------------------------------------------
# Speech Dispatcher module (optional, requires --speech-dispatcher flag)
# ---------------------------------------------------------------------------
install_speech_dispatcher() {
  local conf_src="${REPO_ROOT}/integrations/speech-dispatcher/tagarela-generic.conf"
  local sd_dir="${HOME}/.config/speech-dispatcher"
  local mod_dir="${sd_dir}/modules"
  local speechd_conf="${sd_dir}/speechd.conf"
  local system_conf="/etc/speech-dispatcher/speechd.conf"
  local add_line='AddModule "tagarela" "sd_generic" "tagarela-generic.conf"'

  if [[ ! -f "${conf_src}" ]]; then
    warn "Speech Dispatcher module config not found: ${conf_src}"
    warn "Skipping Speech Dispatcher setup."
    return
  fi

  mkdir -p "${mod_dir}"
  cp "${conf_src}" "${mod_dir}/tagarela-generic.conf"
  success "Installed module config: ${mod_dir}/tagarela-generic.conf"

  # Seed a user speechd.conf from the system file so we never replace the
  # distro defaults with a minimal stub (a user file fully shadows the system).
  if [[ ! -f "${speechd_conf}" ]]; then
    if [[ -f "${system_conf}" ]]; then
      cp "${system_conf}" "${speechd_conf}"
      info "Seeded ${speechd_conf} from ${system_conf}."
    else
      warn "No user or system speechd.conf found — add this line manually:"
      warn "  ${add_line}"
      return
    fi
  fi

  if grep -qE '^[[:space:]]*AddModule[[:space:]]+"tagarela"' "${speechd_conf}"; then
    info "tagarela module already registered in ${speechd_conf}."
  else
    printf '\n# tagarela TTS (added by scripts/install.sh)\n%s\n' "${add_line}" \
      >>"${speechd_conf}"
    success "Registered tagarela module in ${speechd_conf}."
  fi

  info "Speech Dispatcher ready. Restart it (pkill speech-dispatch) then test:"
  info "  spd-say -o tagarela \"Hello from tagarela\""
  info "Tip: set 'DefaultModule tagarela' in ${speechd_conf} to make it the default."
}

if [[ "${INSTALL_SPEECHD}" == "true" ]]; then
  install_speech_dispatcher
fi

# ---------------------------------------------------------------------------
# Final summary
# ---------------------------------------------------------------------------
echo ""
echo "========================================"
echo " tagarela installation complete!"
echo "========================================"
if [[ "${CLIENT_ONLY}" == "true" ]]; then
  echo " Mode:    client-only (no server extra)"
else
  echo " Mode:    server + client"
fi
echo " Venv:    ${VENV_DIR}"
echo " CLI:     ${CLI_LINK} -> ${VENV_DIR}/bin/tagarela"
if [[ "${ON_PATH}" != "true" ]]; then
  echo " PATH:    ${LOCAL_BIN} is NOT on PATH (add it to use 'tagarela' directly)"
fi
echo ""
echo " Next steps:"
if [[ "${CLIENT_ONLY}" == "false" ]]; then
  echo "   Start the server:  ${TAGARELA_CMD} serve"
fi
echo "   Speak some text:   echo 'Hello!' | ${TAGARELA_CMD} speak"
if [[ "${INSTALL_SYSTEMD}" == "true" ]]; then
  echo "   Systemd unit:      systemctl --user enable --now tagarela-server"
fi
if [[ "${INSTALL_SPEECHD}" == "true" ]]; then
  echo "   Speech Dispatcher: spd-say -o tagarela \"Hello from tagarela\""
fi
echo "========================================"
