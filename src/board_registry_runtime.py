# SPDX-License-Identifier: Apache-2.0
"""Runtime loader for the generated board catalog.

The web server can be launched directly from the repository root, through the
VS Code extension runtime, from a copied folder on Windows, or after a local
editable install.  Some of those launch paths do not put the repository root on
``sys.path`` early enough for ``import boards`` to work reliably.  This module
keeps board-catalog loading in one place and falls back to loading the package
from its known filesystem location next to ``src``.
"""

from __future__ import annotations

import importlib
import importlib.util
import sys
from pathlib import Path
from types import ModuleType
from typing import Callable, Dict, Mapping

try:
    from src.runtime_paths import boards_dir, boards_dir_overridden
except ModuleNotFoundError:  # imported as a top-level module with src/ on sys.path
    from runtime_paths import boards_dir, boards_dir_overridden

BoardFactory = Callable[[], object]
BoardMap = Dict[str, BoardFactory]

_REPO_ROOT = Path(__file__).resolve().parents[1]
# PIN_CONFIGURATOR_BOARDS_DIR moves the catalog to a writable folder (installed
# app, Docker); see runtime_paths.
_BOARDS_DIR = boards_dir()
_BOARDS_INIT = _BOARDS_DIR / "__init__.py"
_FALLBACK_PACKAGE_NAME = "_pin_configurator_boards_runtime"


def _boards_from_module(module: ModuleType) -> BoardMap:
    boards = getattr(module, "BOARDS", None)
    if not isinstance(boards, Mapping):
        raise RuntimeError(
            f"Board catalog module {module.__name__!r} does not expose a BOARDS mapping"
        )
    return dict(boards)


def _load_from_regular_import(reload: bool = False) -> BoardMap:
    if str(_REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(_REPO_ROOT))
    importlib.invalidate_caches()
    module = importlib.import_module("boards")
    if reload:
        module = importlib.reload(module)
    return _boards_from_module(module)


def _load_from_filesystem(reload: bool = False) -> BoardMap:
    if not _BOARDS_INIT.is_file():
        raise ModuleNotFoundError(
            "No board catalog found. Expected boards/__init__.py at "
            f"{_BOARDS_INIT}. Re-extract the full pin_configurator archive; "
            "the boards/ directory is required for startup."
        )

    if reload:
        for name in list(sys.modules):
            if name == _FALLBACK_PACKAGE_NAME or name.startswith(f"{_FALLBACK_PACKAGE_NAME}."):
                del sys.modules[name]

    existing = sys.modules.get(_FALLBACK_PACKAGE_NAME)
    if existing is not None and not reload:
        return _boards_from_module(existing)

    spec = importlib.util.spec_from_file_location(
        _FALLBACK_PACKAGE_NAME,
        _BOARDS_INIT,
        submodule_search_locations=[str(_BOARDS_DIR)],
    )
    if spec is None or spec.loader is None:
        raise ModuleNotFoundError(f"Unable to create import spec for {_BOARDS_INIT}")

    module = importlib.util.module_from_spec(spec)
    sys.modules[_FALLBACK_PACKAGE_NAME] = module
    spec.loader.exec_module(module)
    return _boards_from_module(module)


def load_boards(reload: bool = False) -> BoardMap:
    """Return the board factory mapping with a robust filesystem fallback."""

    if boards_dir_overridden():
        return _load_from_filesystem(reload=reload)
    try:
        return _load_from_regular_import(reload=reload)
    except ModuleNotFoundError as exc:
        # Only fall back for the top-level catalog itself.  If a board module has
        # a missing dependency, surfacing that real import error is more useful.
        if exc.name != "boards":
            raise
        return _load_from_filesystem(reload=reload)


def reload_boards() -> BoardMap:
    """Reload the board catalog after generated board files are written."""

    return load_boards(reload=True)
