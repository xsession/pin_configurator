#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Interactive Zephyr environment setup wrapper."""
from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from src.zephyr_env_assistant import main

if __name__ == "__main__":
    raise SystemExit(main())
