// Auto-generated SystemVerilog FSM from Pin Configurator CHSM.
// Hierarchical transitions are flattened for synthesis.

package TrafficLightController_fsm_pkg;
  typedef enum logic [2:0] {
    SV_STATE_IDLE = 3'd0,
    SV_STATE_ACTIVE = 3'd1,
    SV_STATE_GREEN = 3'd2,
    SV_STATE_YELLOW = 3'd3,
    SV_STATE_RED = 3'd4
  } state_t;

  typedef enum logic [1:0] {
    SV_EVT_START = 2'd0,
    SV_EVT_STOP = 2'd1,
    SV_EVT_TIMER = 2'd2
  } event_t;
endpackage

module TrafficLightController_fsm import TrafficLightController_fsm_pkg::*; (
    input  logic clk,
    input  logic rst_n,
    input  logic event_valid,
    input  event_t event,
    input  logic guard_timer_elapsed,
    output logic pulse_on_active_entry,
    output logic pulse_on_active_exit,
    output logic pulse_on_green_entry,
    output logic pulse_on_idle_entry,
    output logic pulse_on_idle_exit,
    output logic pulse_on_red_entry,
    output logic pulse_on_yellow_entry,
    output logic pulse_set_green,
    output logic pulse_set_red,
    output logic pulse_set_yellow,
    output logic pulse_start_timer,
    output logic pulse_stop_timer,
    output state_t state
);

    state_t next_state;

    always_comb begin
        next_state = state;
        pulse_on_active_entry = 1'b0;
        pulse_on_active_exit = 1'b0;
        pulse_on_green_entry = 1'b0;
        pulse_on_idle_entry = 1'b0;
        pulse_on_idle_exit = 1'b0;
        pulse_on_red_entry = 1'b0;
        pulse_on_yellow_entry = 1'b0;
        pulse_set_green = 1'b0;
        pulse_set_red = 1'b0;
        pulse_set_yellow = 1'b0;
        pulse_start_timer = 1'b0;
        pulse_stop_timer = 1'b0;
        if (event_valid) begin
            unique case (state)
            SV_STATE_IDLE: begin
                if (event == SV_EVT_START) begin
                    pulse_start_timer = 1'b1;
                    pulse_on_idle_exit = 1'b1;
                    pulse_on_green_entry = 1'b1;
                    next_state = SV_STATE_GREEN;
                end
            end
            SV_STATE_ACTIVE: begin
                if (event == SV_EVT_STOP) begin
                    pulse_stop_timer = 1'b1;
                    pulse_on_active_exit = 1'b1;
                    pulse_on_idle_entry = 1'b1;
                    next_state = SV_STATE_IDLE;
                end
            end
            SV_STATE_GREEN: begin
                if (event == SV_EVT_TIMER && guard_timer_elapsed) begin
                    pulse_set_yellow = 1'b1;
                    pulse_on_yellow_entry = 1'b1;
                    next_state = SV_STATE_YELLOW;
                end
                if (event == SV_EVT_STOP) begin
                    pulse_stop_timer = 1'b1;
                    pulse_on_idle_entry = 1'b1;
                    next_state = SV_STATE_IDLE;
                end
            end
            SV_STATE_YELLOW: begin
                if (event == SV_EVT_TIMER && guard_timer_elapsed) begin
                    pulse_set_red = 1'b1;
                    pulse_on_red_entry = 1'b1;
                    next_state = SV_STATE_RED;
                end
                if (event == SV_EVT_STOP) begin
                    pulse_stop_timer = 1'b1;
                    pulse_on_idle_entry = 1'b1;
                    next_state = SV_STATE_IDLE;
                end
            end
            SV_STATE_RED: begin
                if (event == SV_EVT_TIMER && guard_timer_elapsed) begin
                    pulse_set_green = 1'b1;
                    pulse_on_green_entry = 1'b1;
                    next_state = SV_STATE_GREEN;
                end
                if (event == SV_EVT_STOP) begin
                    pulse_stop_timer = 1'b1;
                    pulse_on_idle_entry = 1'b1;
                    next_state = SV_STATE_IDLE;
                end
            end
            default: begin end
            endcase
        end
    end

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            state <= SV_STATE_IDLE;
        end else begin
            state <= next_state;
        end
    end

endmodule
