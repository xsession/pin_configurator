"""Filesystem helpers used by project persistence endpoints."""
from __future__ import annotations

import os
import pathlib
import tempfile


def atomic_write_text(path: pathlib.Path, content: str, *, encoding: str = "utf-8") -> None:
    """Atomically replace *path* with text from the same filesystem.

    The temporary file is flushed and fsynced before ``os.replace`` so a crash
    cannot leave a half-written project/configuration file.
    """
    path = pathlib.Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    temp_path = pathlib.Path(temp_name)
    try:
        with os.fdopen(fd, "w", encoding=encoding, newline="\n") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_path, path)
    except Exception:
        temp_path.unlink(missing_ok=True)
        raise
