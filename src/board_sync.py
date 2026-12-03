# SPDX-License-Identifier: Apache-2.0
"""Keep a writable copy of the board catalog for installed builds.

An installed app's files are read-only (``/opt``, an AppImage, Program Files),
but generating a board package from a datasheet writes new modules into the
catalog and registers them in ``boards/__init__.py``.  Installed builds
therefore run from a copy in the user's data folder.

:func:`sync_boards` refreshes that copy from the bundle whenever the app
version changes: bundled modules are replaced with the new versions, boards
the user generated are kept, and their registrations are carried over into the
new ``__init__.py``.
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path

_MARKER = ".bundled-version"
_IMPORT_RE = re.compile(r"^from \.(\w+) import (build_\w+)\s*$")
_ENTRY_RE = re.compile(r'^\s*"([^"]+)":\s*(build_\w+),\s*$')


def _registrations(init_text: str) -> tuple[dict[str, str], dict[str, str]]:
    """Map builder -> import line, and builder -> BOARDS entry line."""
    imports: dict[str, str] = {}
    entries: dict[str, str] = {}
    for line in init_text.splitlines():
        if m := _IMPORT_RE.match(line):
            imports[m.group(2)] = line
        elif m := _ENTRY_RE.match(line):
            entries[m.group(2)] = line
    return imports, entries


def _merge_init(bundled: str, previous: str, target: Path) -> str:
    """Bundled ``__init__.py`` plus the user's own registrations."""
    have_imports, _ = _registrations(bundled)
    old_imports, old_entries = _registrations(previous)
    extra_imports: list[str] = []
    extra_entries: list[str] = []
    for builder, line in old_imports.items():
        module = _IMPORT_RE.match(line).group(1)
        if builder in have_imports or not (target / f"{module}.py").is_file():
            continue
        extra_imports.append(line)
        if builder in old_entries:
            extra_entries.append(old_entries[builder])
    if not extra_imports:
        return bundled

    lines = bundled.split("\n")
    out: list[str] = []
    in_boards = False
    for line in lines:
        if re.match(r"^BOARDS\s*=\s*\{", line) and not in_boards:
            out.extend(extra_imports)
            out.append("")
            in_boards = True
        elif in_boards and line.strip() == "}":
            out.extend(extra_entries)
            in_boards = False
        out.append(line)
    return "\n".join(out)


def sync_boards(bundle: Path, target: Path, version: str) -> bool:
    """Refresh ``target`` from ``bundle`` if it was made by another version.

    Returns True when files were copied.
    """
    marker = target / _MARKER
    if marker.is_file() and marker.read_text(encoding="utf-8").strip() == version:
        return False

    target.mkdir(parents=True, exist_ok=True)
    init = target / "__init__.py"
    previous_init = init.read_text(encoding="utf-8") if init.is_file() else ""

    for source in bundle.rglob("*"):
        if "__pycache__" in source.parts:
            continue
        dest = target / source.relative_to(bundle)
        if source.is_dir():
            dest.mkdir(parents=True, exist_ok=True)
        elif source.name != "__init__.py" or source.parent != bundle:
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, dest)

    bundled_init = (bundle / "__init__.py").read_text(encoding="utf-8")
    init.write_text(_merge_init(bundled_init, previous_init, target), encoding="utf-8", newline="\n")
    # Stale bytecode from the previous version must not shadow the new sources.
    shutil.rmtree(target / "__pycache__", ignore_errors=True)
    marker.write_text(version, encoding="utf-8")
    return True
