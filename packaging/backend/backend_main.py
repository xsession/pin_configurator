# SPDX-License-Identifier: Apache-2.0
"""Entry point of the frozen (PyInstaller) backend.

Used by the desktop installers and the headless server tarball.  It points
the writable folders at the user's data directory, refreshes the writable
board catalog, then starts ``run.py``'s launcher unchanged.

Environment, all optional:

- ``PIN_CONFIGURATOR_DATA_DIR``: writable folder (the desktop app passes its
  own user-data folder).  Default: the platform's per-user data folder.
- ``PIN_CONFIGURATOR_HOST`` / ``PIN_CONFIGURATOR_PORT`` /
  ``PIN_CONFIGURATOR_API_TOKEN``: see run.py and src/api_auth.py.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path


def _default_data_dir() -> Path:
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local"
        return Path(base) / "PinConfigurator"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Pin Configurator"
    base = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share"
    return Path(base) / "pin-configurator"


def main() -> None:
    bundle = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))
    if str(bundle) not in sys.path:
        sys.path.insert(0, str(bundle))

    data = Path(os.environ.get("PIN_CONFIGURATOR_DATA_DIR") or _default_data_dir()).expanduser()
    data.mkdir(parents=True, exist_ok=True)
    os.environ["PIN_CONFIGURATOR_DATA_DIR"] = str(data)

    if not os.environ.get("PIN_CONFIGURATOR_BOARDS_DIR"):
        from src.board_sync import sync_boards
        from src.runtime_paths import app_version

        boards = data / "boards"
        sync_boards(bundle / "boards", boards, app_version())
        os.environ["PIN_CONFIGURATOR_BOARDS_DIR"] = str(boards)

    import run

    run.main()


if __name__ == "__main__":
    main()
