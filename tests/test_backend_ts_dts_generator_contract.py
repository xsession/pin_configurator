# SPDX-License-Identifier: Apache-2.0
"""Node/TypeScript runtime parity checks for DTS/multi-target generation."""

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


def test_backend_ts_rp2040_zephyr_suppresses_unsupported_open_drain_property():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is required for backend_ts DTS parity check")

    script = textwrap.dedent(
        r'''
        const { generateOverlay } = require('./backend_ts/dist/dts_generator.js');
        const result = generateOverlay([
          {
            pin_name: 'GP4', pincm: 5, function_id: 3, af_name: 'I2C0_SDA',
            peripheral: 'i2c0', signal: 'sda', direction: 'io',
            zephyr_pinmux: 'I2C0_SDA_GP4', input_enable: true, drive_open_drain: true
          },
          {
            pin_name: 'GP5', pincm: 6, function_id: 3, af_name: 'I2C0_SCL',
            peripheral: 'i2c0', signal: 'scl', direction: 'io',
            zephyr_pinmux: 'I2C0_SCL_GP5', input_enable: true, drive_open_drain: true
          }
        ], [
          { name: 'i2c0', dts_node: '&i2c0', compatible: 'raspberrypi,pico-i2c', enabled: true }
        ], 'rpi_pico', ['zephyr']);
        if (!result.overlay.includes('I2C0_SDA_P4') || !result.overlay.includes('I2C0_SCL_P5')) {
          throw new Error('RP2040 GP pinmux macros were not converted to Zephyr P macros');
        }
        if (result.overlay.includes('drive-open-drain;')) {
          throw new Error('Unsupported RP2040 drive-open-drain property was emitted');
        }
        '''
    )
    subprocess.run([node, "-e", script], check=True, text=True, capture_output=True)


def test_backend_ts_external_devices_use_comments_not_deprecated_label_property():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is required for backend_ts DTS parity check")

    script = textwrap.dedent(
        r'''
        const { generateOverlay } = require('./backend_ts/dist/dts_generator.js');
        const result = generateOverlay([], [
          { name: 'i2c0', dts_node: '&i2c0', compatible: 'raspberrypi,pico-i2c', enabled: true }
        ], 'rpi_pico', ['zephyr'], [
          {
            id: 'bme280', display: 'Bosch BME280', category: 'sensor', bus: 'i2c0',
            compatible: 'bosch,bme280', address: '0x76', frameworks: ['zephyr'],
            notes: 'Generated validation device.'
          }
        ]);
        if (result.overlay.includes('label = "Bosch BME280";')) {
          throw new Error('Deprecated external-device label property was emitted');
        }
        if (!result.overlay.includes('/* display: Bosch BME280 */')) {
          throw new Error('External-device display comment is missing');
        }
        '''
    )
    subprocess.run([node, "-e", script], check=True, text=True, capture_output=True)
