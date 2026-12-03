#!/usr/bin/env python3
"""
Launch helper for the Zephyr Pin Configurator.

Usage
-----
  python run.py                    # http://127.0.0.1:5100
  python run.py --port 8080        # custom port
  python run.py --debug            # Flask debug / hot-reload
  python run.py --open             # auto-open browser
"""

from __future__ import annotations

import argparse
import os
import pathlib
import sys
import webbrowser

__version__ = "0.1.0"


# Make sure package modules are importable
_HERE = pathlib.Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))


def _print_banner(url: str, ui_path: str) -> None:
    banner_lines = [
        "+-----------------------------------------+",
        "|  Zephyr Pin Configurator                |",
        f"|  {url:<38s}|",
        f"|  UI {ui_path:<35s}|",
        "|                                         |",
        "|  Ctrl+C to stop                         |",
        "+-----------------------------------------+",
    ]
    print()
    for line in banner_lines:
        print(f"  {line}")
    print()


_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


def _serve(app, host: str, port: int, debug: bool) -> None:
    """Serve with waitress when it is installed (installed app, server, Docker),
    and with Flask's development server otherwise or with --debug."""
    if not debug:
        try:
            from waitress import serve
        except ImportError:
            pass
        else:
            serve(app, host=host, port=port, threads=8)
            return
    app.run(host=host, port=port, debug=debug)


def main() -> None:
    from src.runtime_paths import app_version

    parser = argparse.ArgumentParser(description="Zephyr Pin Configurator")
    parser.add_argument("--version", action="version", version=f"%(prog)s {app_version()}")
    parser.add_argument("--port", type=int, default=int(os.environ.get("PIN_CONFIGURATOR_PORT", "5100")))
    parser.add_argument("--host", default=os.environ.get("PIN_CONFIGURATOR_HOST", "127.0.0.1"))
    parser.add_argument("--debug", action="store_true")
    parser.add_argument(
        "--open",
        action="store_true",
        help="Open browser automatically",
    )
    parser.add_argument(
        "--ui-path",
        default=os.environ.get("PIN_CONFIGURATOR_UI_PATH", "/"),
        help="UI path to open in the browser (default: /)",
    )
    parser.add_argument(
        "--allow-unauthenticated",
        action="store_true",
        default=os.environ.get("PIN_CONFIGURATOR_ALLOW_UNAUTHENTICATED", "") == "1",
        help="Listen on a network interface without PIN_CONFIGURATOR_API_TOKEN "
             "(anyone who can reach the port can read and write files as this user)",
    )
    args = parser.parse_args()

    token = os.environ.get("PIN_CONFIGURATOR_API_TOKEN", "").strip()
    if args.host not in _LOOPBACK_HOSTS and not token and not args.allow_unauthenticated:
        parser.exit(
            2,
            f"Refusing to listen on {args.host} without an access token.\n"
            "Set PIN_CONFIGURATOR_API_TOKEN (for example: openssl rand -hex 24), "
            "or pass --allow-unauthenticated on a trusted network.\n",
        )

    url = f"http://{args.host}:{args.port}"
    ui_path = args.ui_path if str(args.ui_path).startswith("/") else f"/{args.ui_path}"
    open_url = f"{url}{ui_path}"

    _print_banner(url, ui_path)

    if args.open:
        webbrowser.open(open_url)

    from server import app

    _serve(app, args.host, args.port, args.debug)


if __name__ == "__main__":
    main()
