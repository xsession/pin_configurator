# HDL state-machine export

This bundle contains flattened synthesizable HDL views of `TrafficLightController`.

- `systemverilog/TrafficLightController_fsm.sv`: SystemVerilog package + FSM module.
- `verilog/TrafficLightController_fsm.v`: Verilog-2001 FSM module.
- `vhdl/TrafficLightController_fsm.vhd`: VHDL FSM entity/architecture.

## Mapping

- CHSM states become encoded FSM states.
- CHSM events become encoded `event` values sampled when `event_valid` is high.
- Guard hooks become input pins: guard_timer_elapsed.
- Entry, exit, do, and action hooks become one-cycle pulse outputs: pulse_on_active_entry, pulse_on_active_exit, pulse_on_green_entry, pulse_on_idle_entry, pulse_on_idle_exit, pulse_on_red_entry, pulse_on_yellow_entry, pulse_set_green, pulse_set_red, pulse_set_yellow, pulse_start_timer, pulse_stop_timer.
- Composite-state transitions are expanded to descendant states for synthesizable HDL.

Review the generated comments before connecting the HDL to safety-critical logic.
