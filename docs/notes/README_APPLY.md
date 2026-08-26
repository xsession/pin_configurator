# Documentation and ownership refactor

This bundle makes `xsession/pin_configurator` a standalone project in documentation and Python package metadata.

## Changes

- Replaces the corrupted root README with a concise standalone project guide.
- Renames the Python distribution from `pyontrust-pin-configurator` to `zephyr-pin-configurator`.
- Renames the installed console command to `pin-configurator`.
- Changes author metadata to `Zephyr Pin Configurator Contributors`.
- Changes homepage, documentation, and issue URLs to `xsession/pin_configurator`.
- Rewrites known legacy parent-repository paths and local cache paths.
- Adds a repository-wide verification script suitable for CI.

## Apply

From the repository root:

```bash
python scripts/python/independence_refactor.py \
  --root . \
  --readme /path/to/README.md
python scripts/python/check_independence.py
```

Review the result:

```bash
git diff -- README.md pyproject.toml docs scripts .github
python -m pip install -e '.[dev]'
pin-configurator --help
pytest
```

The migration intentionally removes the old console command. If downstream automation still invokes it, update that automation to `pin-configurator`.
