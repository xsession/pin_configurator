#!/usr/bin/env bash
# Launch Zephyr Pin Configurator from this checkout (Linux / macOS).
#
#   ./start.sh                   http://127.0.0.1:4124, opens the browser
#   ./start.sh --port 5200       any run.py option (see ./start.sh --help-run)
#   ./start.sh --no-open         do not open a browser
#   ./start.sh --reset-zephyr    ask for the Zephyr paths again
#
# Creates .venv on first run, installs requirements.txt, and asks once for the
# Zephyr paths (type skip/offline to work without Zephyr builds). The answers
# are kept in .pin_configurator_zephyr_env.sh.
set -euo pipefail
cd "$(dirname "$0")"
here="$(pwd -P)"

DEFAULT_PORT=4124
venv="$here/.venv"
py="$venv/bin/python"
env_cache="$here/.pin_configurator_zephyr_env.sh"
open_flag="--open"
port_given=0
args=()
for a in "$@"; do
  case "$a" in
    --no-open) open_flag="" ;;
    --reset-zephyr) rm -f "$env_cache" ;;
    --help-run) exec python3 "$here/run.py" --help ;;
    -h|--help) sed -n '2,12p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    --port|--port=*) port_given=1; args+=("$a") ;;
    *) args+=("$a") ;;
  esac
done

have() { command -v "$1" >/dev/null 2>&1; }

if [ ! -x "$py" ]; then
  echo "[1/4] Creating virtual environment..."
  base=""
  for c in python3.13 python3.12 python3.11 python3.10 python3; do
    if have "$c" && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null; then base="$c"; break; fi
  done
  [ -n "$base" ] || { echo "Python 3.10 or newer is required." >&2; exit 1; }
  "$base" -m venv "$venv" || {
    echo "Could not create .venv. On Debian/Ubuntu: sudo apt install python3-venv" >&2; exit 1; }
fi

echo "[2/4] Installing dependencies..."
"$py" -m pip install -q --upgrade pip >/dev/null 2>&1 || true
"$py" -m pip install -q -r "$here/requirements.txt"

echo "[3/4] Checking Zephyr environment..."
# shellcheck disable=SC1090
[ -f "$env_cache" ] && . "$env_cache"
need=0
if [ "${PIN_CONFIGURATOR_ZEPHYR_ENV_STATUS:-}" != "offline" ]; then
  [ -n "${ZEPHYR_BASE:-}" ] || need=1
  [ -n "${ZEPHYR_TOOLCHAIN_VARIANT:-}" ] || need=1
  if [ "${ZEPHYR_TOOLCHAIN_VARIANT:-}" = "zephyr" ] && [ -z "${ZEPHYR_SDK_INSTALL_DIR:-}" ]; then need=1; fi
fi
if [ "$need" = 1 ] && [ ! -f "$env_cache" ]; then
  echo "Some Zephyr environment variables are missing."
  echo "The assistant asks for each missing path. Type skip/offline to continue without Zephyr build support."
  "$py" "$here/scripts/setup_zephyr_env.py" --shell-out "$env_cache" \
    || echo "Zephyr environment assistant failed; continuing in offline/catalog mode."
  # shellcheck disable=SC1090
  [ -f "$env_cache" ] && . "$env_cache"
fi
if [ "${PIN_CONFIGURATOR_ZEPHYR_ENV_STATUS:-}" = "offline" ]; then
  echo "Zephyr environment: offline/catalog mode. Run ./start.sh --reset-zephyr to configure it later."
else
  echo "Zephyr base: ${ZEPHYR_BASE:-not configured}"
  echo "Zephyr SDK path: ${ZEPHYR_SDK_INSTALL_DIR:-not configured}"
  echo "Zephyr toolchain variant: ${ZEPHYR_TOOLCHAIN_VARIANT:-not configured}"
fi

export PYTHONPATH="$here:$here/src${PYTHONPATH:+:$PYTHONPATH}"
echo "[4/4] Starting Zephyr Pin Configurator..."
if [ "$port_given" = 0 ]; then
  echo "Launching on http://127.0.0.1:$DEFAULT_PORT ..."
  args=(--port "$DEFAULT_PORT" ${args[@]+"${args[@]}"})
fi
# ${args[@]+...}: an empty array is an error under set -u in bash 3 (macOS).
exec "$py" "$here/run.py" $open_flag ${args[@]+"${args[@]}"}
