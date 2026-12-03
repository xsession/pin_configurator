# SPDX-License-Identifier: Apache-2.0
"""Keep every version number in the repository the same.

    python scripts/sync_version.py              print the version (from VERSION)
    python scripts/sync_version.py 0.2.0        set it everywhere
    python scripts/sync_version.py --check v0.2.0
                                                fail unless the tag and every
                                                file match (used by release.yml)

Files: VERSION, pyproject.toml, run.py, electron/package.json,
vscode-extension/package.json (and its package-lock.json).
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SEMVER = re.compile(r"^\d+\.\d+\.\d+(?:-[0-9A-Za-z.]+)?$")


def _sub(path: Path, pattern: str, replacement: str) -> None:
    text = path.read_text(encoding="utf-8")
    new, n = re.subn(pattern, replacement, text, count=1, flags=re.M)
    if n != 1:
        raise SystemExit(f"{path.relative_to(ROOT)}: version field not found")
    path.write_text(new, encoding="utf-8", newline="\n")


def _set_json(path: Path, version: str) -> None:
    if not path.is_file():
        return
    data = json.loads(path.read_text(encoding="utf-8"))
    data["version"] = version
    if isinstance(data.get("packages", {}).get(""), dict):  # package-lock.json
        data["packages"][""]["version"] = version
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


def current_versions() -> dict[str, str]:
    def find(path: Path, pattern: str) -> str:
        m = re.search(pattern, path.read_text(encoding="utf-8"), re.M)
        return m.group(1) if m else "?"

    return {
        "VERSION": (ROOT / "VERSION").read_text(encoding="utf-8").strip(),
        "pyproject.toml": find(ROOT / "pyproject.toml", r'^version = "([^"]+)"'),
        "run.py": find(ROOT / "run.py", r'^__version__ = "([^"]+)"'),
        "electron/package.json": json.loads((ROOT / "electron/package.json").read_text(encoding="utf-8"))["version"],
        "vscode-extension/package.json":
            json.loads((ROOT / "vscode-extension/package.json").read_text(encoding="utf-8"))["version"],
    }


def set_version(version: str) -> None:
    if not SEMVER.match(version):
        raise SystemExit(f"not a semantic version: {version}")
    (ROOT / "VERSION").write_text(version + "\n", encoding="utf-8", newline="\n")
    _sub(ROOT / "pyproject.toml", r'^version = "[^"]+"', f'version = "{version}"')
    _sub(ROOT / "run.py", r'^__version__ = "[^"]+"', f'__version__ = "{version}"')
    for rel in ("electron/package.json", "electron/package-lock.json",
                "vscode-extension/package.json", "vscode-extension/package-lock.json"):
        _set_json(ROOT / rel, version)


def main(argv: list[str]) -> None:
    if not argv:
        print(current_versions()["VERSION"])
        return
    if argv[0] == "--check":
        tag = argv[1] if len(argv) > 1 else ""
        expected = tag[1:] if tag.startswith("v") else tag
        found = current_versions()
        wrong = {k: v for k, v in found.items() if v != (expected or found["VERSION"])}
        if wrong:
            for name, value in wrong.items():
                print(f"::error::{name} has version {value}, expected {expected or found['VERSION']}", file=sys.stderr)
            raise SystemExit(1)
        print(f"all versions are {expected or found['VERSION']}")
        return
    set_version(argv[0].lstrip("v"))
    print(f"version set to {argv[0].lstrip('v')}")


if __name__ == "__main__":
    main(sys.argv[1:])
