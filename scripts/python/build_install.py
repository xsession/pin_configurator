from __future__ import annotations

from pathlib import Path
import subprocess
import sys


def _data_sep() -> str:
    return ";" if sys.platform.startswith("win") else ":"


def _build_command(app_root: Path) -> list[str]:
    app_name = "Zephyr Pin Configurator"
    build_dir = app_root / "build" / "pyinstaller"
    dist_dir = app_root / "dist"
    spec_dir = app_root / "build"
    sep = _data_sep()
    data_dirs = ["web", "boards", "testbench", "demo"]

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--name",
        app_name,
        "--distpath",
        str(dist_dir),
        "--workpath",
        str(build_dir),
        "--specpath",
        str(spec_dir),
    ]

    for data_dir in data_dirs:
        src = app_root / data_dir
        cmd.extend(["--add-data", f"{src}{sep}{data_dir}"])

    cmd.append(str(app_root / "run.py"))
    return cmd


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[2]
    command = _build_command(root)
    print("Running:", " ".join(command))
    raise SystemExit(subprocess.call(command))
