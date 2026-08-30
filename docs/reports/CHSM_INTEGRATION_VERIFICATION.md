# CHSM Integration Verification

## Executed checks

| Check | Result |
|---|---|
| `python3 -m compileall -q .` | PASS |
| `find web -maxdepth 1 -name '*.js' -print0 \| xargs -0 -n1 node --check` | PASS |
| CHSM unit/static/API tests | 6 passed, 2 skipped |
| `python3 scripts/validate_chsm_codegen.py` | PASS |
| Generated C smoke compile with `gcc -std=c99 -Wall -Wextra -Werror` | PASS |
| `python3 scripts/sync_vscode_runtime.py` | PASS |
| Full non-browser pytest suite | 250 passed, 90 skipped, 1 deselected |

## Skipped or unavailable in this container

| Check | Reason |
|---|---|
| Flask-backed CHSM API runtime tests | Flask is not installed in this container, so tests use `pytest.importorskip`. |
| Web TypeScript package check | `web/node_modules` is not installed. |
| Backend TypeScript build | `backend_ts/node_modules` is not installed. |
| Live browser visual smoke test | Browser execution was not available for this final pass. |
| External CHSM git clone/ls-remote | Container DNS could not resolve `github.com`; public repository inspection was done through web search/open. |
