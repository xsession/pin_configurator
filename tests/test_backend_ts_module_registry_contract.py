# SPDX-License-Identifier: Apache-2.0
"""Node/TypeScript runtime parity checks for the module configurator."""

from __future__ import annotations

import shutil
import subprocess
import textwrap

from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    not (Path(__file__).resolve().parents[1] / "backend_ts" / "dist" / "server.js").is_file(),
    reason="backend_ts is not built here (cd backend_ts && npm ci && npm run build; CI builds it in the extension job)",
)


def test_backend_ts_module_config_handles_boolean_strings_and_kconfig_strings():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is required for backend_ts parity check")

    script = textwrap.dedent(
        r'''
        const { generateModuleConfig } = require('./backend_ts/dist/module_registry.js');
        generateModuleConfig(process.cwd(), {
          bluetooth: {
            CONFIG_BT: 'false',
            CONFIG_BT_DEVICE_NAME: 'My BLE "Node"'
          }
        }).then((result) => {
          const text = result.overlay_conf;
          if (!text.includes('CONFIG_BT=n')) {
            throw new Error('CONFIG_BT string false was not coerced to n');
          }
          if (!text.includes('CONFIG_BT_DEVICE_NAME="My BLE \\"Node\\""')) {
            throw new Error('CONFIG_BT_DEVICE_NAME was not emitted as a quoted Kconfig string');
          }
        });
        '''
    )
    subprocess.run([node, "-e", script], check=True, text=True, capture_output=True)
