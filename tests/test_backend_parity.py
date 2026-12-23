# SPDX-License-Identifier: Apache-2.0
"""The TypeScript backend of the VS Code extension writes the same overlays and clock settings as the Python server."""

from __future__ import annotations

import json
import pathlib
import shutil
import subprocess
from dataclasses import asdict

import pytest

from src.clock_registry import generate_clock_config, get_all_clock_trees, get_clock_tree
from src.dts_generator import generate
from tests.test_zephyr_devicetree import NRF, PARTS, STM32, on, part, pin

ROOT = pathlib.Path(__file__).resolve().parents[1]
DIST = ROOT / "vscode-extension" / "runtime" / "backend_ts" / "dist"
GENERATED = ROOT / "backend_ts" / "src" / "generated" / "clock_trees.json"

PINS = [
    ("lp_stm32l476", "", STM32), ("mine", "STM32F429ZI", STM32), ("lp_nrf52840", "", NRF),
    ("mine", "PIC18F47Q43", STM32), ("mine", "STM32F103", STM32),
    ("lp_stm32l476", "", ([pin("PA8", 10, "lcd", "com0"), pin("PC0", 0, "adc1", "in1", "analog"), pin("PA11", 9, "can1", "rx", "in")],
                          on("lcd", "adc1", "can1"))),
    ("lp_mspm0g3507", "", ([pin("PA10", 2, "uart0", "tx", "out", pincm=21)], on("uart0"))),
]
CLOCKS = [("stm32l476", {}), ("stm32l476", {"pll-n": 400}), ("stm32f411", {"hse-enable": True, "pll-source": "HSE", "pll-m": 4}),
          ("stm32f429", {"apb1-prescaler": 2}), ("stm32_generic", {"pll-n": 400}), ("nrf52", {"lfxo-enable": True, "lfclk-source": "LFXO"}),
          ("mspm0g3507", {"syspll-enable": True, "mclk-source": "SYSPLL_CLK0", "ulpclk-divider": 2}),
          ("mspm0g3507", {"hfxt-enable": True, "mclk-source": "HFXT", "mclk-divider": 2, "ulpclk-divider": 2})]

DEVICES = [part(p) for p in PARTS]


def test_the_driver_table_is_the_same():
    assert (ROOT / "backend_ts/src/generated/device_drivers.json").read_text() == (ROOT / "src/data/device_drivers.json").read_text()


def test_the_clock_snapshot_is_current():
    snapshot = json.loads(GENERATED.read_text(encoding="utf-8"))
    assert snapshot["byId"] == {t["id"]: json.loads(json.dumps(get_clock_tree(t["id"]))) for t in get_all_clock_trees()}


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_both_backends_write_the_same():
    script = """
      const [dist, cases] = [process.argv[1], JSON.parse(require('fs').readFileSync(0, 'utf8'))];
      const pins = require(dist + '/dts_generator.js'), clocks = require(dist + '/clock_registry.js');
      process.stdout.write(JSON.stringify({
        pins: cases.pins.map((c) => { const r = pins.generateOverlay(c.a, c.p, c.board, ['zephyr'], c.d, c.soc ? {zephyr: {soc: c.soc}} : {});
          return [r.overlay, r.prj_conf, r.target_meta.zephyr]; }),
        clocks: cases.clocks.map((c) => { const r = clocks.generateClockConfig(c.tree, c.values); return [r.overlay, r.warnings, r.frequencies]; }),
      }));"""
    cases = {"pins": [{"board": b, "soc": s, "a": [asdict(x) for x in a], "p": [asdict(x) for x in p],
                       "d": [asdict(d) for d in DEVICES]} for b, s, (a, p) in PINS],
             "clocks": [{"tree": get_clock_tree(t), "values": v} for t, v in CLOCKS]}
    run = subprocess.run(["node", "-e", script, str(DIST)], input=json.dumps(cases), capture_output=True, text=True)
    assert run.returncode == 0, run.stderr
    ts = json.loads(run.stdout)
    for (board, soc, (a, p)), other in zip(PINS, ts["pins"]):
        out = generate(a, p, board, targets=["zephyr"], external_devices=DEVICES, target_options={"zephyr": {"soc": soc}} if soc else None)
        assert other == [out.overlay, out.prj_conf, out.target_meta["zephyr"]], (board, soc)
    for (tree, values), other in zip(CLOCKS, ts["clocks"]):
        out = generate_clock_config(tree, values)
        assert other[1:] == [out["warnings"], out["frequencies"]], (tree, values)
        assert other[0] == out["overlay"], (tree, values)
