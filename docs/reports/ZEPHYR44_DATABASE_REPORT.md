# Zephyr 4.4 MCU/Sensor Database Integration Report

Date: 2026-08-28

## Goal

Add a large Zephyr 4.4-focused MCU and sensor database to Pin Configurator and make it reproducible from upstream Zephyr metadata plus optional local datasheet caches.

## Important practical decision

The repository does **not** vendor manufacturer PDF datasheets. Datasheets are often copyrighted, redistributed under vendor-specific terms, and updated independently from Zephyr. Instead, the project now stores redistributable metadata and reproducible ingestion code:

- Zephyr board/SoC metadata from `boards/**/board.yml` and `soc/**/soc.yml`.
- Zephyr devicetree sensor/display bindings from `dts/bindings/sensor/**/*.yaml` and `dts/bindings/display/**/*.yaml`.
- Binding properties, buses, compatible strings, source paths, and display dimensions when available.
- Datasheet provenance/query fields and an optional local PDF-cache index with SHA-256 hashes.
- Hooks to enrich the database from locally supplied datasheet PDFs using the existing parser stack.

This avoids misleading the user into thinking every vendor PDF is embedded while still enabling exact regeneration on a lab/workstation with a Zephyr 4.4 checkout.

## Added files

- `src/zephyr44_database.py`
  - Packaged Zephyr 4.4 database loader.
  - Redistributable seed database builder.
  - Local Zephyr tree parser.
  - SoC metadata parser.
  - Optional local datasheet PDF-cache indexer.
- `src/data/zephyr44_mcu_sensor_database.json`
  - Packaged database snapshot used by the app when no Zephyr checkout is configured.
- `scripts/build_zephyr44_database.py`
  - Reproducible CLI builder.
- `tests/test_zephyr44_database.py`
  - Database and local-tree ingestion regression tests.
- API additions:
  - `GET /api/zephyr/catalog` now falls back to the packaged database when no explicit root is supplied.
  - `GET /api/zephyr/database` returns the packaged Zephyr 4.4 snapshot directly.

## Packaged snapshot counts

The current packaged snapshot contains:

```text
63 MCU/board records
59 SoC records
169 sensor binding records
8 display binding records
299 total device records
```

It is intentionally a seed snapshot. The exact full database should be regenerated from a mounted Zephyr 4.4 checkout:

```bash
python3 scripts/build_zephyr44_database.py \
  --zephyr-root /path/to/zephyr-4.4/zephyr \
  --datasheet-dir /path/to/local/datasheet-cache \
  --output src/data/zephyr44_mcu_sensor_database.json
```

For an offline redistributable seed-only refresh:

```bash
python3 scripts/build_zephyr44_database.py --seed-only --summary
```

## Why Zephyr metadata is the correct primary source

Zephyr's official board catalog lists the boards and shields supported by the current documentation set, and Zephyr 4.4 adds new boards and shields. Zephyr's binding index is the canonical source for compatible strings and bus-specific binding variants. Sensor configuration is also documented as devicetree-driven: devices specify bindings, and board devicetrees use those bindings for initial configuration.

## Zephyr 4.4 migration relevance

The database builder is version-tagged for 4.4 because the release includes binding and hardware-model changes that affect generated devicetree correctness. In particular, Zephyr 4.4 disallows defaults for `status`, `#address-cells`, and `#size-cells` in bindings, and the migration guide documents renamed display compatibles and STM32 clock-binding changes. Keeping the database versioned prevents older generated metadata from silently leaking into 4.4 output.

## UI changes

The existing Zephyr Catalog tab now works immediately after unpacking the repo:

- Blank root path: load packaged Zephyr 4.4 database.
- Explicit root path: parse the local Zephyr tree.
- Explicit root + datasheet directory via API: parse Zephyr tree and index local datasheet PDFs.

The summary now includes MCU boards, SoCs, sensors, displays, and local datasheet enrichments.

## Limitations

Not executed in this environment:

- Full upstream Zephyr 4.4 checkout parse.
- Manufacturer PDF download/fetch.
- Full datasheet register-map extraction for every supported device.
- Real `west build` validation against every generated board/device combination.

These are now automated workflows rather than manual repo edits, so they can be run on the workstation/CI runner that has the required Zephyr tree, datasheet cache, and toolchains.

## Verification

Passed locally:

```text
python3 scripts/build_zephyr44_database.py --seed-only --summary
python3 -m compileall -q .
node --check web/main.js
node --check web/main-live.js
pytest -q tests/test_zephyr44_database.py tests/test_api.py::TestZephyrCatalog
```

Broad non-browser regression result: `293 passed, 95 skipped, 1 deselected`.
