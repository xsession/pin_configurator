# SPDX-License-Identifier: Apache-2.0
"""Regression tests for the integrated CHSM/state-machine workbench."""

from src.chsm_unified import generate_artifacts, normalize_machine, sample_machine, safe_identifier, validate_machine


def test_chsm_sample_generates_unified_multilanguage_bundle():
    result = generate_artifacts(sample_machine())
    files = result["artifacts"]

    assert result["model"]["initial"] == "idle"
    assert result["findings"] == []
    assert "chsm/TrafficLightController.h" in files
    assert "chsm/TrafficLightController.c" in files
    assert "chsm/TrafficLightController.ino" in files
    assert "chsm/TrafficLightController.py" in files
    assert "chsm/TrafficLightController.js" in files
    assert "chsm/TrafficLightController.java" in files
    assert "chsm/zephyr/src/TrafficLightController_smf.h" in files
    assert "chsm/zephyr/src/TrafficLightController_smf.c" in files
    assert "chsm/zephyr/prj.conf" in files
    assert "chsm/zephyr/CMakeLists.txt" in files
    assert "chsm/hdl/systemverilog/TrafficLightController_fsm.sv" in files
    assert "chsm/hdl/verilog/TrafficLightController_fsm.v" in files
    assert "chsm/hdl/vhdl/TrafficLightController_fsm.vhd" in files
    assert "chsm/state_machine.puml" in files
    assert "chsm/state_machine.mmd" in files
    assert "chsm/state_machine.dot" in files
    assert "bool TrafficLightController_dispatch" in files["chsm/TrafficLightController.c"]
    assert "class TrafficLightController" in files["chsm/TrafficLightController.py"]
    assert "export class TrafficLightController" in files["chsm/TrafficLightController.js"]
    assert "void setup()" in files["chsm/TrafficLightController.ino"]
    assert "#include <zephyr/smf.h>" in files["chsm/zephyr/src/TrafficLightController_smf.h"]
    assert "CONFIG_SMF=y" in files["chsm/zephyr/prj.conf"]
    assert "CONFIG_SMF_ANCESTOR_SUPPORT=y" in files["chsm/zephyr/prj.conf"]
    assert "package TrafficLightController_fsm_pkg" in files["chsm/hdl/systemverilog/TrafficLightController_fsm.sv"]
    assert "module TrafficLightController_fsm" in files["chsm/hdl/verilog/TrafficLightController_fsm.v"]
    assert "entity TrafficLightController_fsm is" in files["chsm/hdl/vhdl/TrafficLightController_fsm.vhd"]


def test_chsm_validation_finds_structural_issues():
    machine = normalize_machine(
        {
            "name": "Broken",
            "initial": "missing",
            "states": [
                {"id": "a", "name": "A"},
                {"id": "b", "name": "B", "parent": "nope"},
                {"id": "c", "name": "C"},
            ],
            "transitions": [
                {"id": "t1", "source": "a", "target": "z", "event": "GO"},
                {"id": "t2", "source": "a", "target": "b", "event": "GO"},
            ],
        }
    )
    findings = validate_machine(machine)
    codes = {finding["code"] for finding in findings}
    assert "BAD_PARENT" in codes
    assert "BAD_TRANSITION_TARGET" in codes
    assert "TRANSITION_CONFLICT" in codes
    assert "UNREACHABLE_STATE" in codes


def test_chsm_identifier_sanitizer_handles_reserved_and_numeric_names():
    assert safe_identifier("switch", "state") == "switch_state"
    assert safe_identifier("123 idle", "state") == "state_123_idle"
    assert safe_identifier("door-open?", "event") == "door_open"

def test_chsm_guard_hooks_are_bool_and_hierarchy_is_emitted_in_reference_targets():
    result = generate_artifacts(
        {
            "name": "DoorMachine",
            "initial": "locked",
            "states": [
                {"id": "locked", "name": "Locked"},
                {"id": "openable", "name": "Openable", "type": "composite"},
                {"id": "closed", "name": "Closed", "parent": "openable"},
                {"id": "open", "name": "Open", "parent": "openable"},
            ],
            "transitions": [
                {"id": "unlock", "source": "locked", "target": "closed", "event": "UNLOCK"},
                {"id": "open", "source": "closed", "target": "open", "event": "OPEN"},
                {"id": "lock", "source": "openable", "target": "locked", "event": "LOCK", "guard": "door_closed", "action": "lock_motor"},
            ],
        }
    )
    files = result["artifacts"]
    assert "bool door_closed(void);" in files["chsm/DoorMachine.h"]
    assert "void lock_motor(void);" in files["chsm/DoorMachine.h"]
    assert '"sources": [' in files["chsm/DoorMachine.py"]
    assert "self.state not in transition.get('sources'" in files["chsm/DoorMachine.py"]
    assert "const sources = transition.sources || [transition.source];" in files["chsm/DoorMachine.js"]
    assert "State.STATE_CLOSED" in files["chsm/DoorMachine.java"]
    assert "State.STATE_OPEN" in files["chsm/DoorMachine.java"]


def test_chsm_zephyr_smf_and_hdl_map_guards_actions_and_hierarchy():
    result = generate_artifacts(
        {
            "name": "MotorMode",
            "initial": "off",
            "states": [
                {"id": "off", "name": "Off", "entry": "power_down"},
                {"id": "running", "name": "Running", "type": "composite", "entry": "enable_drive", "exit": "disable_drive"},
                {"id": "slow", "name": "Slow", "parent": "running"},
                {"id": "fast", "name": "Fast", "parent": "running", "entry": "fast_entry"},
            ],
            "transitions": [
                {"id": "start", "source": "off", "target": "slow", "event": "START", "guard": "supply_ok", "action": "start_pwm"},
                {"id": "speed", "source": "slow", "target": "fast", "event": "SPEED_UP", "action": "boost_pwm"},
                {"id": "stop", "source": "running", "target": "off", "event": "STOP", "action": "stop_pwm"},
            ],
        }
    )
    files = result["artifacts"]
    zephyr_c = files["chsm/zephyr/src/MotorMode_smf.c"]
    zephyr_h = files["chsm/zephyr/src/MotorMode_smf.h"]
    sv = files["chsm/hdl/systemverilog/MotorMode_fsm.sv"]
    verilog = files["chsm/hdl/verilog/MotorMode_fsm.v"]
    vhdl = files["chsm/hdl/vhdl/MotorMode_fsm.vhd"]

    assert "smf_set_state(SMF_CTX(machine), &MotorMode_states[MotorMode_ZEPHYR_STATE_SLOW])" in zephyr_c
    assert "SMF_CREATE_STATE(MotorMode_running_entry" in zephyr_c
    assert "bool supply_ok(void);" in zephyr_h
    assert "void start_pwm(void);" in zephyr_h
    assert "input  logic guard_supply_ok" in sv
    assert "output logic pulse_start_pwm" in sv
    assert "SV_STATE_SLOW" in sv and "SV_STATE_FAST" in sv
    assert "input wire guard_supply_ok" in verilog
    assert "output reg pulse_stop_pwm" in verilog
    assert "guard_supply_ok : in std_logic" in vhdl
    assert "pulse_boost_pwm : out std_logic" in vhdl
