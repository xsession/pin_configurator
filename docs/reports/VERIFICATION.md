# Pin Configurator Verification Log

| Check | Status | Exit | Command | Working directory | Log | Note |
|---|---:|---:|---|---|---|---|
| Python compileall | PASS | 0 | `/opt/pyvenv/bin/python3 -m compileall -q .` | `/mnt/data/pin_configurator-fixed` | `review_artifacts/logs/python-compileall.log` |  |
| Python editable metadata/install | FAIL | 1 | `/opt/pyvenv/bin/python3 -m pip install --no-deps --no-build-isolation -e .` | `/mnt/data/pin_configurator-fixed` | `review_artifacts/logs/python-editable-metadata-install.log` |  |
| Pytest non-browser suite | FAIL | 2 | `/opt/pyvenv/bin/python3 -m pytest -q -m not browser` | `/mnt/data/pin_configurator-fixed` | `review_artifacts/logs/pytest-non-browser-suite.log` |  |
| Node build: backend_ts | SKIP | — | `npm run build` | `/mnt/data/pin_configurator-fixed/backend_ts` | `` | node_modules is intentionally not bundled; install from the lockfile before running. |
| Node build: vscode-extension | SKIP | — | `npm run build` | `/mnt/data/pin_configurator-fixed/vscode-extension` | `` | node_modules is intentionally not bundled; install from the lockfile before running. |
| Lockfile present: web | FAIL | — | `` | `/mnt/data/pin_configurator-fixed/web` | `` | No JavaScript dependency lockfile found. |
| Node build: web | SKIP | — | `npm run build` | `/mnt/data/pin_configurator-fixed/web` | `` | node_modules is intentionally not bundled; install from the lockfile before running. |

Full stdout/stderr for executed commands is stored under `review_artifacts/logs/` in the repaired repository.
