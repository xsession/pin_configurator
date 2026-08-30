// Auto-generated Verilog-2001 FSM from Pin Configurator CHSM.
// Hierarchical transitions are flattened for synthesis.

module TrafficLightController_fsm(
    input wire clk,
    input wire rst_n,
    input wire event_valid,
    input wire [1:0] event,
    output reg [2:0] state,
    input wire guard_timer_elapsed,
    output reg pulse_on_active_entry,
    output reg pulse_on_active_exit,
    output reg pulse_on_green_entry,
    output reg pulse_on_idle_entry,
    output reg pulse_on_idle_exit,
    output reg pulse_on_red_entry,
    output reg pulse_on_yellow_entry,
    output reg pulse_set_green,
    output reg pulse_set_red,
    output reg pulse_set_yellow,
    output reg pulse_start_timer,
    output reg pulse_stop_timer
);

localparam [2:0] V_STATE_IDLE = 3'd0;
localparam [2:0] V_STATE_ACTIVE = 3'd1;
localparam [2:0] V_STATE_GREEN = 3'd2;
localparam [2:0] V_STATE_YELLOW = 3'd3;
localparam [2:0] V_STATE_RED = 3'd4;
localparam [1:0] V_EVT_START = 2'd0;
localparam [1:0] V_EVT_STOP = 2'd1;
localparam [1:0] V_EVT_TIMER = 2'd2;

reg [2:0] next_state;

always @* begin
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
        case (state)
            V_STATE_IDLE: begin
                if (event == V_EVT_START) begin
                    pulse_start_timer = 1'b1;
                    pulse_on_idle_exit = 1'b1;
                    pulse_on_green_entry = 1'b1;
                    next_state = V_STATE_GREEN;
                end
            end
            V_STATE_ACTIVE: begin
                if (event == V_EVT_STOP) begin
                    pulse_stop_timer = 1'b1;
                    pulse_on_active_exit = 1'b1;
                    pulse_on_idle_entry = 1'b1;
                    next_state = V_STATE_IDLE;
                end
            end
            V_STATE_GREEN: begin
                if (event == V_EVT_TIMER && guard_timer_elapsed) begin
                    pulse_set_yellow = 1'b1;
                    pulse_on_yellow_entry = 1'b1;
                    next_state = V_STATE_YELLOW;
                end
                if (event == V_EVT_STOP) begin
                    pulse_stop_timer = 1'b1;
                    pulse_on_idle_entry = 1'b1;
                    next_state = V_STATE_IDLE;
                end
            end
            V_STATE_YELLOW: begin
                if (event == V_EVT_TIMER && guard_timer_elapsed) begin
                    pulse_set_red = 1'b1;
                    pulse_on_red_entry = 1'b1;
                    next_state = V_STATE_RED;
                end
                if (event == V_EVT_STOP) begin
                    pulse_stop_timer = 1'b1;
                    pulse_on_idle_entry = 1'b1;
                    next_state = V_STATE_IDLE;
                end
            end
            V_STATE_RED: begin
                if (event == V_EVT_TIMER && guard_timer_elapsed) begin
                    pulse_set_green = 1'b1;
                    pulse_on_green_entry = 1'b1;
                    next_state = V_STATE_GREEN;
                end
                if (event == V_EVT_STOP) begin
                    pulse_stop_timer = 1'b1;
                    pulse_on_idle_entry = 1'b1;
                    next_state = V_STATE_IDLE;
                end
            end
            default: begin end
        endcase
    end
end

always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
        state <= V_STATE_IDLE;
    end else begin
        state <= next_state;
    end
end

endmodule
