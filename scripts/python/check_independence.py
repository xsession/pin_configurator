#!/usr/bin/env python3
"""CI check preventing reintroduction of legacy ownership references."""
from __future__ import annotations
import re
import sys
from pathlib import Path

PATTERN = re.compile(r"pyon[ -]?trust", re.IGNORECASE)
SKIP = {".git", ".venv", "venv", "node_modules", "dist", "build", ".pytest_cache", "__pycache__"}
SUFFIXES = {".md", ".rst", ".txt", ".toml", ".yaml", ".yml", ".json", ".py", ".ts", ".tsx", ".js", ".html", ".bat", ".ps1", ".sh", ".ini", ".cfg", ".conf"}

failures = []
for path in Path(".").rglob("*"):
    if not path.is_file() or any(part in SKIP for part in path.parts):
        continue
    if path.suffix.lower() not in SUFFIXES and path.name not in {"Dockerfile"}:
        continue
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except UnicodeDecodeError:
        continue
    for index, line in enumerate(lines, 1):
        if PATTERN.search(line):
            failures.append(f"{path}:{index}: {line.strip()[:200]}")

if failures:
    print("Legacy parent-project references are prohibited:", file=sys.stderr)
    print("\n".join(failures), file=sys.stderr)
    raise SystemExit(1)
print("Ownership/reference check passed.")
