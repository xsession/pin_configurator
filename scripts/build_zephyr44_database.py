#!/usr/bin/env python3
"""Build the Pin Configurator Zephyr 4.4 MCU/sensor database.

Examples:
  python3 scripts/build_zephyr44_database.py --seed-only
  python3 scripts/build_zephyr44_database.py --zephyr-root ~/zephyrproject/zephyr --datasheet-dir ~/datasheets
"""

from __future__ import annotations

import argparse
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.zephyr44_database import (  # noqa: E402
    PACKAGED_DATABASE,
    build_database_from_zephyr_tree,
    build_packaged_seed_database,
    write_database,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build Zephyr 4.4 MCU/sensor database for Pin Configurator")
    parser.add_argument("--zephyr-root", help="Path to a local Zephyr 4.4 checkout")
    parser.add_argument("--datasheet-dir", help="Optional local datasheet PDF cache to index")
    parser.add_argument("--seed-only", action="store_true", help="Write the packaged redistributable seed snapshot")
    parser.add_argument(
        "--output",
        default=str(ROOT / "src" / "data" / PACKAGED_DATABASE),
        help="Output JSON path",
    )
    parser.add_argument("--summary", action="store_true", help="Print JSON summary only")
    args = parser.parse_args(argv)

    if args.seed_only or not args.zephyr_root:
        database = build_packaged_seed_database()
    else:
        database = build_database_from_zephyr_tree(args.zephyr_root, datasheet_dir=args.datasheet_dir)

    output = write_database(database, args.output)
    if args.summary:
        print(json.dumps(database["summary"], indent=2, sort_keys=True))
    else:
        print(f"Wrote {output}")
        print(json.dumps(database["summary"], indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
