#!/usr/bin/env bash
# Launch Zephyr Pin Configurator in the Electron desktop shell from this
# checkout (Linux / macOS).
#
#   ./start_electron.sh            run the backend from source (.venv)
#   ./start_electron.sh --frozen   run the frozen backend in electron/backend
#                                  (build it with: python scripts/build_backend.py)
#
# Needs Node.js 18+ and npm. The Python environment is prepared the same way
# as ./start.sh does.
set -euo pipefail
cd "$(dirname "$0")"
here="$(pwd -P)"
electron_dir="$here/electron"

frozen=0
for a in "$@"; do
  case "$a" in
    --frozen) frozen=1 ;;
    -h|--help) sed -n '2,10p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "unknown option: $a (see --help)" >&2; exit 2 ;;
  esac
done

command -v npm >/dev/null 2>&1 || { echo "Node.js and npm are required (https://nodejs.org)." >&2; exit 1; }
[ -f "$electron_dir/package.json" ] || { echo "Electron shell not found at $electron_dir" >&2; exit 1; }

if [ "$frozen" = 1 ]; then
  [ -x "$electron_dir/backend/pin-configurator-backend" ] || {
    echo "No frozen backend in electron/backend. Build it: python scripts/build_backend.py" >&2; exit 1; }
else
  # Prepare .venv and dependencies without starting the browser server.
  if [ ! -x "$here/.venv/bin/python" ]; then
    echo "[1/3] Creating virtual environment..."
    python3 -m venv "$here/.venv"
  fi
  echo "[1/3] Installing Python dependencies..."
  "$here/.venv/bin/python" -m pip install -q -r "$here/requirements.txt"
  export PIN_CONFIGURATOR_USE_SOURCE=1
  # shellcheck disable=SC1091
  [ -f "$here/.pin_configurator_zephyr_env.sh" ] && . "$here/.pin_configurator_zephyr_env.sh"
fi

if [ ! -f "$electron_dir/node_modules/electron/package.json" ]; then
  echo "[2/3] Installing Electron desktop shell dependencies..."
  (cd "$electron_dir" && npm install --no-audit --no-fund)
fi

echo "[3/3] Starting Electron desktop shell..."
cd "$electron_dir"
exec npm start
