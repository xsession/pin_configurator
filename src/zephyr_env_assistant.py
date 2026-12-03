# SPDX-License-Identifier: Apache-2.0
"""Interactive Zephyr environment setup helper for the Windows launcher.

The helper cannot directly mutate the parent ``cmd.exe`` process, so it writes a
small batch file that ``start.bat`` can ``call``.  It also optionally persists
selected variables with ``setx`` on Windows when the user asks for that.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, Mapping, MutableMapping, Sequence

DEFAULT_TOOLCHAIN_VARIANT = "zephyr"
OFFLINE_STATUS = "offline"
CONFIGURED_STATUS = "configured"

WINDOWS_ZEPHYR_WORKSPACE = r"%USERPROFILE%\zephyrproject"
WINDOWS_ZEPHYR_BASE = r"%USERPROFILE%\zephyrproject\zephyr"
WINDOWS_ZEPHYR_SDK = r"%USERPROFILE%\zephyr-sdk"

TOOLCHAIN_PATH_ENV_BY_VARIANT = {
    "gnuarmemb": "GNUARMEMB_TOOLCHAIN_PATH",
    "llvm": "LLVM_TOOLCHAIN_PATH",
    "host": "HOST_TOOLS_HOME",
    "arcmwdt": "ARCMWDT_TOOLCHAIN_PATH",
    "xcc": "XCC_TOOLCHAIN_PATH",
    "xt-clang": "XTCLANG_TOOLCHAIN_PATH",
    "iar": "IAR_TOOLCHAIN_PATH",
    "iararm": "IAR_TOOLCHAIN_PATH",
    "armclang": "ARMCLANG_TOOLCHAIN_PATH",
    "xcc32": "XC32_TOOLCHAIN_PATH",
    "xc32": "XC32_TOOLCHAIN_PATH",
}

_CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]")


@dataclass(frozen=True)
class ZephyrEnvPlan:
    """Resolved launcher environment values."""

    values: dict[str, str]
    missing: list[str]
    install_hints: list[str]
    cache_status: str = CONFIGURED_STATUS


def _expand(path: str, env: Mapping[str, str] | None = None) -> Path:
    merged = dict(os.environ)
    if env:
        merged.update(env)
    expanded = os.path.expandvars(path)
    for name, value in merged.items():
        expanded = expanded.replace(f"%{name}%", value)
    return Path(expanded).expanduser()


def _clean_path_text(value: str) -> str:
    return value.strip().strip('"').strip("'")


def _is_safe_env_value(value: str) -> bool:
    return bool(value) and not _CONTROL_CHARS_RE.search(value)


def _path_exists(value: str) -> bool:
    return Path(value).expanduser().exists()


def is_zephyr_base(path: str | Path) -> bool:
    p = Path(path).expanduser()
    if not p.is_dir():
        return False
    return (
        (p / "CMakeLists.txt").is_file()
        and (p / "west.yml").is_file()
        and ((p / "include" / "zephyr").is_dir() or (p / "scripts").is_dir())
    )


def is_zephyr_sdk(path: str | Path) -> bool:
    p = Path(path).expanduser()
    if not p.is_dir():
        return False
    markers = [
        p / "sdk_version",
        p / "cmake" / "zephyr-sdk",
        p / "arm-zephyr-eabi",
        p / "sysroots",
    ]
    return any(marker.exists() for marker in markers)


def default_workspace_path(env: Mapping[str, str] | None = None) -> Path:
    home = Path((env or os.environ).get("USERPROFILE") or Path.home())
    return home / "zephyrproject"


def default_zephyr_base_path(env: Mapping[str, str] | None = None) -> Path:
    return default_workspace_path(env) / "zephyr"


def default_zephyr_sdk_path(env: Mapping[str, str] | None = None) -> Path:
    home = Path((env or os.environ).get("USERPROFILE") or Path.home())
    return home / "zephyr-sdk"


def candidate_zephyr_bases(env: Mapping[str, str] | None = None) -> list[Path]:
    env = env or os.environ
    candidates: list[Path] = []
    if env.get("ZEPHYR_BASE"):
        candidates.append(_expand(env["ZEPHYR_BASE"], env))
    workspace = Path(env.get("PIN_CONFIGURATOR_ZEPHYR_WORKSPACE", "")) if env.get("PIN_CONFIGURATOR_ZEPHYR_WORKSPACE") else None
    if workspace:
        candidates.append(workspace / "zephyr")
    candidates.extend([
        default_zephyr_base_path(env),
        Path.cwd() / "zephyr",
        Path.cwd().parent / "zephyr",
    ])
    return _dedupe_paths(candidates)


def candidate_zephyr_sdks(env: Mapping[str, str] | None = None) -> list[Path]:
    env = env or os.environ
    candidates: list[Path] = []
    if env.get("ZEPHYR_SDK_INSTALL_DIR"):
        candidates.append(_expand(env["ZEPHYR_SDK_INSTALL_DIR"], env))
    home = Path(env.get("USERPROFILE") or Path.home())
    candidates.extend([
        default_zephyr_sdk_path(env),
        home / "zephyr-sdk-0.17.4",
        home / "zephyr-sdk-0.17.0",
        Path("C:/zephyr-sdk"),
        Path("C:/zephyr-sdk-0.17.4"),
        Path("C:/zephyr-sdk-0.17.0"),
        default_workspace_path(env) / "zephyr-sdk",
    ])
    for parent in [home, Path("C:/"), default_workspace_path(env)]:
        try:
            candidates.extend(sorted(parent.glob("zephyr-sdk-*"), reverse=True))
        except OSError:
            pass
    return _dedupe_paths(candidates)


def _dedupe_paths(paths: Iterable[Path]) -> list[Path]:
    seen: set[str] = set()
    result: list[Path] = []
    for path in paths:
        try:
            key = str(path.expanduser().resolve())
        except OSError:
            key = str(path.expanduser())
        if key not in seen:
            seen.add(key)
            result.append(path.expanduser())
    return result


def find_first(candidates: Iterable[Path], validator: Callable[[Path], bool]) -> Path | None:
    for path in candidates:
        if validator(path):
            return path
    return None


def resolve_noninteractive(env: Mapping[str, str] | None = None) -> ZephyrEnvPlan:
    """Best-effort discovery that never prompts."""

    env = env or os.environ
    values: dict[str, str] = {}
    missing: list[str] = []
    hints: list[str] = []

    base = find_first(candidate_zephyr_bases(env), is_zephyr_base)
    if base:
        values["ZEPHYR_BASE"] = str(base)
        values["PIN_CONFIGURATOR_ZEPHYR_WORKSPACE"] = str(base.parent)
    else:
        missing.append("ZEPHYR_BASE")
        hints.append(
            f"Install or clone Zephyr at {default_zephyr_base_path(env)} "
            "(workspace root is usually %USERPROFILE%\\zephyrproject)."
        )

    variant = env.get("ZEPHYR_TOOLCHAIN_VARIANT") or DEFAULT_TOOLCHAIN_VARIANT
    values["ZEPHYR_TOOLCHAIN_VARIANT"] = variant

    if variant.lower() == "zephyr":
        sdk = find_first(candidate_zephyr_sdks(env), is_zephyr_sdk)
        if sdk:
            values["ZEPHYR_SDK_INSTALL_DIR"] = str(sdk)
        else:
            missing.append("ZEPHYR_SDK_INSTALL_DIR")
            hints.append(
                f"Install Zephyr SDK at {default_zephyr_sdk_path(env)}, or run `west sdk install` "
                "inside the Zephyr repository and point ZEPHYR_SDK_INSTALL_DIR to the installed SDK."
            )
    else:
        path_var = TOOLCHAIN_PATH_ENV_BY_VARIANT.get(variant.lower())
        if path_var and env.get(path_var) and Path(env[path_var]).expanduser().exists():
            values[path_var] = env[path_var]
        elif path_var:
            missing.append(path_var)
            hints.append(f"Set {path_var} to the installation directory for toolchain variant `{variant}`.")

    west = shutil.which("west") or shutil.which("west.exe")
    if west:
        values["PIN_CONFIGURATOR_WEST_EXE"] = west
    else:
        hints.append("Install west with `python -m pip install west`, or use this project's virtual environment.")

    if missing and not values.get("ZEPHYR_BASE") and not values.get("ZEPHYR_SDK_INSTALL_DIR"):
        return ZephyrEnvPlan(values, missing, hints, OFFLINE_STATUS)
    return ZephyrEnvPlan(values, missing, hints, CONFIGURED_STATUS)


def bat_quote_value(value: str) -> str:
    return value.replace("^", "^^").replace("&", "^&").replace("|", "^|").replace("<", "^<").replace(">", "^>")


def write_batch_env(path: str | Path, values: Mapping[str, str], status: str = CONFIGURED_STATUS, hints: Sequence[str] | None = None) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "@echo off",
        "REM Generated by scripts\\setup_zephyr_env.py. Edit or delete this file to re-run setup.",
        f'set "PIN_CONFIGURATOR_ZEPHYR_ENV_STATUS={bat_quote_value(status)}"',
    ]
    for name in sorted(values):
        value = values[name]
        if _is_safe_env_value(value):
            lines.append(f'set "{name}={bat_quote_value(value)}"')
    if hints:
        lines.append("REM Installation hints:")
        for hint in hints:
            lines.append(f"REM - {hint}")
    target.write_text("\r\n".join(lines) + "\r\n", encoding="utf-8")


def write_shell_env(path: str | Path, values: Mapping[str, str], status: str = CONFIGURED_STATUS, hints: Sequence[str] | None = None) -> None:
    """POSIX-shell counterpart of :func:`write_batch_env`, sourced by start.sh."""
    import shlex

    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Generated by scripts/setup_zephyr_env.py. Edit or delete this file to re-run setup.",
        f"export PIN_CONFIGURATOR_ZEPHYR_ENV_STATUS={shlex.quote(status)}",
    ]
    for name in sorted(values):
        value = values[name]
        if _is_safe_env_value(value):
            lines.append(f"export {name}={shlex.quote(value)}")
    if hints:
        lines.append("# Installation hints:")
        for hint in hints:
            lines.append(f"# - {hint}")
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")


def persist_user_env(values: Mapping[str, str], runner: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> list[str]:
    """Persist values using setx on Windows. Returns warning strings."""

    warnings: list[str] = []
    if os.name != "nt":
        return ["Permanent user environment persistence with setx is Windows-only; wrote launcher env file instead."]
    for name, value in values.items():
        if name.startswith("PIN_CONFIGURATOR_"):
            continue
        if not _is_safe_env_value(value):
            warnings.append(f"Skipped unsafe value for {name}.")
            continue
        result = runner(["setx", name, value], check=False, capture_output=True, text=True)
        if result.returncode != 0:
            warnings.append(f"setx failed for {name}: {result.stderr.strip() or result.stdout.strip()}")
    return warnings


def _ask(prompt: str, default: str | None = None) -> str:
    suffix = f" [{default}]" if default else ""
    try:
        return input(f"{prompt}{suffix}: ").strip()
    except EOFError:
        return ""


def _ask_yes_no(prompt: str, default: bool = False) -> bool:
    default_text = "Y/n" if default else "y/N"
    answer = _ask(prompt, default_text).lower()
    if not answer:
        return default
    return answer in {"y", "yes", "igen", "i"}


def _prompt_path(
    name: str,
    description: str,
    current: str | None,
    default: Path,
    validator: Callable[[Path], bool],
    install_hint: str,
) -> tuple[str | None, str | None]:
    print()
    print(f"{name}: {description}")
    if current:
        print(f"  Current value: {current}")
        if validator(Path(current)):
            print("  Status: found and valid")
            return current, None
        print("  Status: set but not found/valid")
    print(f"  Default install path: {default}")
    if default.exists() and validator(default):
        print("  Default path exists and looks valid.")
    else:
        print(f"  If it is not installed yet, install it here: {default}")
        print(f"  Suggested setup: {install_hint}")
    raw = _ask(f"Where is {name}? Enter path, press Enter for default, or type skip", str(default))
    if raw.lower() in {"skip", "s", "offline", "none"}:
        return None, f"Skipped {name}. {install_hint}"
    chosen = Path(_clean_path_text(raw) if raw else str(default)).expanduser()
    if validator(chosen):
        return str(chosen), None
    print(f"  Path does not look valid: {chosen}")
    if _ask_yes_no("Use this path anyway so you can install into it later", default=False):
        return str(chosen), f"{name} was set to a planned install path that does not exist yet: {chosen}"
    return None, f"Missing {name}. {install_hint}"


def interactive_plan(env: MutableMapping[str, str] | None = None) -> ZephyrEnvPlan:
    env = env or os.environ
    values: dict[str, str] = {}
    hints: list[str] = []
    missing: list[str] = []

    base_value, base_hint = _prompt_path(
        "ZEPHYR_BASE",
        "path to the Zephyr source tree, usually the `zephyr` folder inside a west workspace",
        env.get("ZEPHYR_BASE"),
        default_zephyr_base_path(env),
        is_zephyr_base,
        "Recommended Windows workspace: `%USERPROFILE%\\zephyrproject`; run `west init zephyrproject`, `cd zephyrproject`, `west update`.",
    )
    if base_value:
        values["ZEPHYR_BASE"] = base_value
        values["PIN_CONFIGURATOR_ZEPHYR_WORKSPACE"] = str(Path(base_value).parent)
    else:
        missing.append("ZEPHYR_BASE")
        if base_hint:
            hints.append(base_hint)

    variant_current = env.get("ZEPHYR_TOOLCHAIN_VARIANT") or DEFAULT_TOOLCHAIN_VARIANT
    print()
    print("ZEPHYR_TOOLCHAIN_VARIANT: Zephyr build toolchain selector")
    print("  Default for Zephyr SDK: zephyr")
    variant_answer = _ask("Which toolchain variant should be used", variant_current) or variant_current
    if not _is_safe_env_value(variant_answer):
        variant_answer = DEFAULT_TOOLCHAIN_VARIANT
    values["ZEPHYR_TOOLCHAIN_VARIANT"] = variant_answer

    if variant_answer.lower() == "zephyr":
        sdk_value, sdk_hint = _prompt_path(
            "ZEPHYR_SDK_INSTALL_DIR",
            "path to the Zephyr SDK installation directory",
            env.get("ZEPHYR_SDK_INSTALL_DIR"),
            default_zephyr_sdk_path(env),
            is_zephyr_sdk,
            "From the Zephyr repo, run `west sdk install`, or install/extract the SDK into the default path above.",
        )
        if sdk_value:
            values["ZEPHYR_SDK_INSTALL_DIR"] = sdk_value
        else:
            missing.append("ZEPHYR_SDK_INSTALL_DIR")
            if sdk_hint:
                hints.append(sdk_hint)
    else:
        path_var = TOOLCHAIN_PATH_ENV_BY_VARIANT.get(variant_answer.lower())
        if path_var:
            current = env.get(path_var)
            default = Path(current).expanduser() if current else Path("C:/") / variant_answer
            toolchain_value, toolchain_hint = _prompt_path(
                path_var,
                f"path to the `{variant_answer}` toolchain installation directory",
                current,
                default,
                lambda p: p.exists(),
                f"Install the `{variant_answer}` toolchain, then set {path_var} to its install directory.",
            )
            if toolchain_value:
                values[path_var] = toolchain_value
            else:
                missing.append(path_var)
                if toolchain_hint:
                    hints.append(toolchain_hint)
        else:
            hints.append(f"No known path variable mapping for custom toolchain variant `{variant_answer}`.")

    west = shutil.which("west") or shutil.which("west.exe")
    if west:
        values["PIN_CONFIGURATOR_WEST_EXE"] = west
    else:
        venv_scripts = Path.cwd() / ".venv" / "Scripts" / "west.exe"
        print()
        print("west.exe: Zephyr workspace/build command")
        print(f"  Default expected path in this project venv: {venv_scripts}")
        if venv_scripts.exists():
            values["PIN_CONFIGURATOR_WEST_EXE"] = str(venv_scripts)
        else:
            hints.append("west.exe was not found. Install it with `python -m pip install west`; the launcher requirements now include west.")

    status = CONFIGURED_STATUS
    if missing:
        print()
        print("Some Zephyr pieces are still missing. Pin Configurator can continue in offline/catalog mode.")
        if _ask_yes_no("Remember offline/catalog mode and do not ask again until the env cache file is deleted", default=True):
            status = OFFLINE_STATUS
    return ZephyrEnvPlan(values=values, missing=missing, install_hints=hints, cache_status=status)


def print_summary(plan: ZephyrEnvPlan) -> None:
    print()
    print("Zephyr environment assistant summary")
    print("-----------------------------------")
    for name in sorted(plan.values):
        if name.startswith("PIN_CONFIGURATOR_") and name != "PIN_CONFIGURATOR_ZEPHYR_WORKSPACE":
            continue
        print(f"  {name}={plan.values[name]}")
    if plan.missing:
        print("  Missing: " + ", ".join(plan.missing))
    if plan.install_hints:
        print("  Install hints:")
        for hint in plan.install_hints:
            print(f"   - {hint}")


def main(argv: Sequence[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Configure Zephyr environment variables for Pin Configurator startup.")
    parser.add_argument("--batch-out", default=".pin_configurator_zephyr_env.bat", help="batch file to write and call from start.bat")
    parser.add_argument("--shell-out", default=None, help="write a POSIX shell file for start.sh instead of a batch file")
    parser.add_argument("--non-interactive", action="store_true", help="detect only; never prompt")
    parser.add_argument("--persist-user", action="store_true", help="persist configured variables with setx on Windows")
    parser.add_argument("--force", action="store_true", help="ask even if a cache file already exists")
    args = parser.parse_args(argv)

    if os.environ.get("PIN_CONFIGURATOR_SKIP_ZEPHYR_ENV_PROMPT"):
        plan = resolve_noninteractive(os.environ)
    elif args.non_interactive or not sys.stdin.isatty():
        plan = resolve_noninteractive(os.environ)
    else:
        plan = interactive_plan(os.environ)

    out_path = args.shell_out or args.batch_out
    if args.shell_out:
        write_shell_env(args.shell_out, plan.values, plan.cache_status, plan.install_hints)
    else:
        write_batch_env(args.batch_out, plan.values, plan.cache_status, plan.install_hints)
    print_summary(plan)

    persist = args.persist_user
    if not persist and os.name == "nt" and plan.values and not args.non_interactive and sys.stdin.isatty():
        persist = _ask_yes_no("Save these environment variables permanently for future terminals using setx", default=False)
    if persist:
        warnings = persist_user_env(plan.values)
        for warning in warnings:
            print(f"Warning: {warning}")
        if os.name == "nt":
            print("Permanent variables written. Open a new terminal for setx changes to appear globally.")

    print(f"Wrote launcher environment file: {Path(out_path).resolve()}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
