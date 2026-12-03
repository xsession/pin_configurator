#!/bin/sh
# Install the Pin Configurator server as a systemd *user* service.
#
#   ./install-linux-service.sh                 install + start (127.0.0.1:5100)
#   ./install-linux-service.sh --port 5200     custom port
#   ./install-linux-service.sh --remote        listen on 0.0.0.0 with a generated token
#   ./install-linux-service.sh --uninstall
#
# Run it from an extracted pin-configurator-server-<version> archive (it runs
# the bundled backend, no Python needed) or from a checkout (it runs run.py
# with the checkout's .venv, created when missing).
# Logs: journalctl --user -u pin-configurator
set -eu
app_dir="$(cd "$(dirname "$0")/../.." && pwd -P)"
unit_dir="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
conf_dir="${XDG_CONFIG_HOME:-$HOME/.config}/pin-configurator"
env_file="$conf_dir/server.env"
data_dir="${XDG_DATA_HOME:-$HOME/.local/share}/pin-configurator"
service=pin-configurator
port=5100
host=127.0.0.1

while [ "$#" -gt 0 ]; do
  case "$1" in
    --port) port="${2:?--port needs a number}"; shift 2 ;;
    --remote) host=0.0.0.0; shift ;;
    --uninstall)
      systemctl --user disable --now "$service.service" 2>/dev/null || true
      rm -f "$unit_dir/$service.service"
      systemctl --user daemon-reload 2>/dev/null || true
      echo "Pin Configurator service removed (settings kept in $env_file, data in $data_dir)."
      exit 0 ;;
    -h|--help) sed -n '2,13p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "unknown option: $1 (see --help)" >&2; exit 2 ;;
  esac
done

command -v systemctl >/dev/null 2>&1 || { echo "systemd is required (systemctl not found)" >&2; exit 1; }

if [ -x "$app_dir/backend/pin-configurator-backend" ]; then
  exec_start="$app_dir/backend/pin-configurator-backend"
elif [ -f "$app_dir/run.py" ]; then
  python="$app_dir/.venv/bin/python"
  if [ ! -x "$python" ]; then
    command -v python3 >/dev/null 2>&1 || { echo "python3 (3.10+) is required" >&2; exit 1; }
    echo "Creating $app_dir/.venv ..."
    python3 -m venv "$app_dir/.venv"
  fi
  "$python" -m pip install -q -r "$app_dir/requirements.txt"
  exec_start="$python $app_dir/packaging/backend/backend_main.py"
else
  echo "no backend found in $app_dir (expected backend/pin-configurator-backend or run.py)" >&2
  exit 1
fi

mkdir -p "$unit_dir" "$conf_dir" "$data_dir"
if [ ! -f "$env_file" ]; then
  token=""
  if [ "$host" != "127.0.0.1" ]; then
    token="$(od -An -N24 -tx1 /dev/urandom | tr -d ' \n')"
  fi
  (
    umask 077
    cat > "$env_file" <<ENV
PIN_CONFIGURATOR_HOST=$host
PIN_CONFIGURATOR_PORT=$port
PIN_CONFIGURATOR_API_TOKEN=$token
PIN_CONFIGURATOR_DATA_DIR=$data_dir
ENV
  )
fi

cat > "$unit_dir/$service.service" <<UNIT
[Unit]
Description=Zephyr Pin Configurator server
After=network.target

[Service]
Type=simple
WorkingDirectory=$app_dir
EnvironmentFile=$env_file
ExecStart=$exec_start
Restart=on-failure
RestartSec=3
NoNewPrivileges=true

[Install]
WantedBy=default.target
UNIT

systemctl --user daemon-reload
systemctl --user enable --now "$service.service"
listen_host="$(sed -n 's/^PIN_CONFIGURATOR_HOST=//p' "$env_file")"
listen_port="$(sed -n 's/^PIN_CONFIGURATOR_PORT=//p' "$env_file")"
if [ "$listen_host" = 0.0.0.0 ]; then shown="<this-host>"; else shown="$listen_host"; fi
echo "Pin Configurator is running: http://$shown:$listen_port"
if grep -q '^PIN_CONFIGURATOR_API_TOKEN=.\+' "$env_file"; then
  echo "Access token: stored in $env_file (PIN_CONFIGURATOR_API_TOKEN)"
fi
echo "Keep it running after logout: loginctl enable-linger $(id -un)"
