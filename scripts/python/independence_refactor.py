#!/usr/bin/env python3
"""Remove legacy parent-project branding and paths from pin_configurator.

Run from the repository root. The script is intentionally conservative: it updates
known metadata exactly, replaces legacy path/name fragments in text files, and
fails when any remaining case-insensitive references are found.
"""
from __future__ import annotations

import argparse
import re
import shutil
from pathlib import Path

TEXT_SUFFIXES = {
    ".md", ".rst", ".txt", ".toml", ".yaml", ".yml", ".json", ".jsonc",
    ".py", ".ts", ".tsx", ".js", ".mjs", ".cjs", ".html", ".css", ".scss",
    ".bat", ".cmd", ".ps1", ".sh", ".xml", ".ini", ".cfg", ".conf",
}
TEXT_NAMES = {"Dockerfile", "LICENSE", "VERSION", ".gitignore", ".dockerignore"}
SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "dist", "build", "coverage", ".pytest_cache", "__pycache__"}
LEGACY_RE = re.compile(r"pyon[ -]?trust", re.IGNORECASE)

REPLACEMENTS = (
    ("pyontrust-pin-configurator", "zephyr-pin-configurator"),
    ("Pyontrust Pin Configurator", "Zephyr Pin Configurator"),
    ("Pyontrust pin configurator", "Zephyr Pin Configurator"),
    ("Pyontrust Contributors", "Zephyr Pin Configurator Contributors"),
    ("https://github.com/pyontrust/pin-configurator", "https://github.com/xsession/pin_configurator"),
    ("pyontrust/gui_app/pin_configurator", "pin_configurator"),
    ("deps/pyontrust/externals/pin_configurator", "pin_configurator"),
    ("deps\\pyontrust\\externals\\pin_configurator", "pin_configurator"),
    ("%LOCALAPPDATA%/Pyontrust/", "%LOCALAPPDATA%/ZephyrPinConfigurator/"),
    ("%LOCALAPPDATA%\\Pyontrust\\", "%LOCALAPPDATA%\\ZephyrPinConfigurator\\"),
    ("~/.config/pyontrust/", "~/.config/zephyr-pin-configurator/"),
)


def is_text_file(path: Path) -> bool:
    return path.name in TEXT_NAMES or path.suffix.lower() in TEXT_SUFFIXES


def iter_text_files(root: Path):
    for path in root.rglob("*"):
        if not path.is_file() or any(part in SKIP_DIRS for part in path.parts):
            continue
        if is_text_file(path):
            yield path


def update_pyproject(path: Path) -> bool:
    if not path.exists():
        raise SystemExit("pyproject.toml was not found; run this script from the repository root")
    text = path.read_text(encoding="utf-8")
    original = text
    text = re.sub(r'(?m)^name\s*=\s*"pyontrust-pin-configurator"\s*$', 'name = "zephyr-pin-configurator"', text)
    text = re.sub(r'(?m)^\s*\{name\s*=\s*"Pyontrust Contributors"\},?\s*$', '  {name = "Zephyr Pin Configurator Contributors"},', text)
    text = re.sub(r'(?m)^pyontrust\s*=\s*"run:main"\s*$', 'pin-configurator = "run:main"', text)
    text = text.replace("https://github.com/pyontrust/pin-configurator", "https://github.com/xsession/pin_configurator")
    if text != original:
        path.write_text(text, encoding="utf-8", newline="\n")
        return True
    return False


def replace_known_references(root: Path) -> list[Path]:
    changed: list[Path] = []
    for path in iter_text_files(root):
        if path.name == "pyproject.toml":
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        original = text
        for old, new in REPLACEMENTS:
            text = text.replace(old, new)
        text = re.sub(r"\bpyontrust\b", "pin-configurator", text, flags=re.IGNORECASE)
        if text != original:
            path.write_text(text, encoding="utf-8", newline="\n")
            changed.append(path)
    return changed


def find_remaining(root: Path) -> list[tuple[Path, int, str]]:
    results = []
    for path in iter_text_files(root):
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except UnicodeDecodeError:
            continue
        for number, line in enumerate(lines, 1):
            if LEGACY_RE.search(line):
                results.append((path, number, line.strip()[:240]))
    return results


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--readme", type=Path, help="replacement README.md")
    args = parser.parse_args()
    root = args.root.resolve()

    changed = []
    if args.readme:
        shutil.copyfile(args.readme.resolve(), root / "README.md")
        changed.append(root / "README.md")
    if update_pyproject(root / "pyproject.toml"):
        changed.append(root / "pyproject.toml")
    changed.extend(replace_known_references(root))

    remaining = find_remaining(root)
    print(f"Updated {len(set(changed))} text file(s).")
    if remaining:
        print("Legacy references still remain:")
        for path, line, content in remaining:
            print(f"  {path.relative_to(root)}:{line}: {content}")
        return 2
    print("No legacy parent-project references remain in scanned text files.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
