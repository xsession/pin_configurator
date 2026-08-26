# SPDX-License-Identifier: Apache-2.0
"""Utilities for parsing and merging Zephyr ``prj.conf`` content."""

from __future__ import annotations

from collections.abc import Iterable
import re

_CONFIG_RE = re.compile(r"^(CONFIG_[A-Za-z0-9_]+)\s*=")
_NOT_SET_RE = re.compile(r"^#\s*(CONFIG_[A-Za-z0-9_]+)\s+is\s+not\s+set\s*$")


def config_key(line: str) -> str | None:
    """Return the Kconfig symbol represented by *line*, if any."""
    stripped = line.strip()
    match = _CONFIG_RE.match(stripped) or _NOT_SET_RE.match(stripped)
    return match.group(1) if match else None


def merge_prj_conf(existing: str, generated: str) -> str:
    """Merge generated Kconfig settings into existing content.

    Existing comments and ordering are preserved. Generated values replace
    settings for the same exact symbol and are appended when the symbol is new.
    Duplicate generated symbols use the last generated value.
    """
    existing_lines = existing.splitlines()
    generated_by_key: dict[str, str] = {}
    generated_order: list[str] = []

    for raw_line in generated.splitlines():
        line = raw_line.strip()
        key = config_key(line)
        if key is None:
            continue
        if key not in generated_by_key:
            generated_order.append(key)
        generated_by_key[key] = line

    emitted: set[str] = set()
    merged: list[str] = []
    for line in existing_lines:
        key = config_key(line)
        if key is not None and key in generated_by_key:
            if key not in emitted:
                merged.append(generated_by_key[key])
                emitted.add(key)
            continue
        merged.append(line.rstrip())

    missing = [key for key in generated_order if key not in emitted]
    if missing and merged and merged[-1] != "":
        merged.append("")
    merged.extend(generated_by_key[key] for key in missing)

    while merged and merged[-1] == "":
        merged.pop()
    return "\n".join(merged) + "\n"
