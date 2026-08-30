#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Validate the integrated CHSM/state-machine generator fixture."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.chsm_unified import generate_artifacts, sample_machine

REQUIRED = {
    "chsm/model.chsm.json",
    "chsm/TrafficLightController.h",
    "chsm/TrafficLightController.c",
    "chsm/TrafficLightController_hooks.template.c",
    "chsm/TrafficLightController.ino",
    "chsm/zephyr/src/TrafficLightController_smf.h",
    "chsm/zephyr/src/TrafficLightController_smf.c",
    "chsm/zephyr/src/TrafficLightController_hooks.c",
    "chsm/zephyr/src/main.c",
    "chsm/zephyr/prj.conf",
    "chsm/zephyr/CMakeLists.txt",
    "chsm/hdl/systemverilog/TrafficLightController_fsm.sv",
    "chsm/hdl/verilog/TrafficLightController_fsm.v",
    "chsm/hdl/vhdl/TrafficLightController_fsm.vhd",
    "chsm/hdl/README.md",
    "chsm/TrafficLightController.py",
    "chsm/TrafficLightController.js",
    "chsm/TrafficLightController.java",
    "chsm/state_machine.puml",
    "chsm/state_machine.mmd",
    "chsm/state_machine.dot",
    "chsm/validation_report.md",
}


def main() -> int:
    result = generate_artifacts(sample_machine())
    artifacts = result["artifacts"]
    missing = sorted(REQUIRED - set(artifacts))
    if missing:
        print("Missing CHSM artifacts:", ", ".join(missing))
        return 1
    if result["findings"]:
        print("Unexpected CHSM validation findings:", result["findings"])
        return 1

    with tempfile.TemporaryDirectory(prefix="chsm_codegen_") as tmp:
        root = Path(tmp)
        for rel, content in artifacts.items():
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        gcc = shutil.which("gcc")
        if gcc:
            subprocess.run(
                [gcc, "-std=c99", "-Wall", "-Wextra", "-Werror", "-c", str(root / "chsm" / "TrafficLightController.c"), "-o", str(root / "TrafficLightController.o")],
                check=True,
            )
            print("CHSM C syntax check: PASS")
            fake_zephyr = root / "fake_zephyr"
            (fake_zephyr / "zephyr" / "sys").mkdir(parents=True)
            (fake_zephyr / "zephyr" / "sys" / "util.h").write_text("#define ARG_UNUSED(x) (void)(x)\n", encoding="utf-8")
            (fake_zephyr / "zephyr" / "smf.h").write_text(
                """
#ifndef FAKE_ZEPHYR_SMF_H
#define FAKE_ZEPHYR_SMF_H
#include <stdint.h>
enum smf_state_result { SMF_EVENT_HANDLED, SMF_EVENT_PROPAGATE };
typedef void (*state_method)(void *obj);
typedef enum smf_state_result (*state_execution)(void *obj);
struct smf_state {
    state_method entry;
    state_execution run;
    state_method exit;
    const struct smf_state *parent;
    const struct smf_state *initial;
};
struct smf_ctx { const struct smf_state *current; };
#define SMF_CREATE_STATE(_entry, _run, _exit, _parent, _initial) { .entry = _entry, .run = _run, .exit = _exit, .parent = _parent, .initial = _initial }
#define SMF_CTX(o) ((struct smf_ctx *)(o))
static inline void smf_set_initial(struct smf_ctx *ctx, const struct smf_state *init_state) { ctx->current = init_state; }
static inline void smf_set_state(struct smf_ctx *ctx, const struct smf_state *new_state) { ctx->current = new_state; }
static inline int32_t smf_run_state(struct smf_ctx *ctx) { return (ctx && ctx->current && ctx->current->run) ? ctx->current->run(ctx) : 0; }
static inline const struct smf_state *smf_get_current_leaf_state(const struct smf_ctx *ctx) { return ctx ? ctx->current : 0; }
#endif
""".strip()
                + "\n",
                encoding="utf-8",
            )
            subprocess.run(
                [
                    gcc,
                    "-std=c99",
                    "-Wall",
                    "-Wextra",
                    "-Werror",
                    "-I",
                    str(fake_zephyr),
                    "-c",
                    str(root / "chsm" / "zephyr" / "src" / "TrafficLightController_smf.c"),
                    "-o",
                    str(root / "TrafficLightController_smf.o"),
                ],
                check=True,
            )
            print("CHSM Zephyr SMF C syntax check with stub headers: PASS")
        else:
            print("CHSM C syntax check: SKIP (gcc not installed)")
        sv = (root / "chsm" / "hdl" / "systemverilog" / "TrafficLightController_fsm.sv").read_text(encoding="utf-8")
        verilog = (root / "chsm" / "hdl" / "verilog" / "TrafficLightController_fsm.v").read_text(encoding="utf-8")
        vhdl = (root / "chsm" / "hdl" / "vhdl" / "TrafficLightController_fsm.vhd").read_text(encoding="utf-8")
        zephyr = (root / "chsm" / "zephyr" / "src" / "TrafficLightController_smf.c").read_text(encoding="utf-8")
        static_checks = {
            "SystemVerilog package": "package TrafficLightController_fsm_pkg" in sv,
            "Verilog module": "module TrafficLightController_fsm" in verilog,
            "VHDL entity": "entity TrafficLightController_fsm is" in vhdl,
            "Zephyr SMF": "smf_set_initial" in zephyr and "smf_run_state" in zephyr,
        }
        failed = [name for name, ok in static_checks.items() if not ok]
        if failed:
            print("CHSM static target checks failed:", ", ".join(failed))
            return 1
        print("CHSM Zephyr/HDL static checks: PASS")
    print(f"CHSM generator validation: PASS ({len(artifacts)} files)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
