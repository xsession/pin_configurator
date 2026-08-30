-- Auto-generated VHDL FSM from Pin Configurator CHSM.
-- Hierarchical transitions are flattened for synthesis.

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

entity TrafficLightController_fsm is
    port (
        clk : in std_logic;
        rst_n : in std_logic;
        event_valid : in std_logic;
        event : in std_logic_vector(1 downto 0);
        state_out : out std_logic_vector(2 downto 0);
        guard_timer_elapsed : in std_logic;
        pulse_on_active_entry : out std_logic;
        pulse_on_active_exit : out std_logic;
        pulse_on_green_entry : out std_logic;
        pulse_on_idle_entry : out std_logic;
        pulse_on_idle_exit : out std_logic;
        pulse_on_red_entry : out std_logic;
        pulse_on_yellow_entry : out std_logic;
        pulse_set_green : out std_logic;
        pulse_set_red : out std_logic;
        pulse_set_yellow : out std_logic;
        pulse_start_timer : out std_logic;
        pulse_stop_timer : out std_logic
    );
end entity;

architecture rtl of TrafficLightController_fsm is
    constant VHDL_STATE_IDLE : std_logic_vector(2 downto 0) := "000";
    constant VHDL_STATE_ACTIVE : std_logic_vector(2 downto 0) := "001";
    constant VHDL_STATE_GREEN : std_logic_vector(2 downto 0) := "010";
    constant VHDL_STATE_YELLOW : std_logic_vector(2 downto 0) := "011";
    constant VHDL_STATE_RED : std_logic_vector(2 downto 0) := "100";
    constant VHDL_EVT_START : std_logic_vector(1 downto 0) := "00";
    constant VHDL_EVT_STOP : std_logic_vector(1 downto 0) := "01";
    constant VHDL_EVT_TIMER : std_logic_vector(1 downto 0) := "10";
    signal state_reg : std_logic_vector(2 downto 0) := VHDL_STATE_IDLE;
    signal next_state : std_logic_vector(2 downto 0);
begin
    state_out <= state_reg;

    process(all)
    begin
        next_state <= state_reg;
        pulse_on_active_entry <= '0';
        pulse_on_active_exit <= '0';
        pulse_on_green_entry <= '0';
        pulse_on_idle_entry <= '0';
        pulse_on_idle_exit <= '0';
        pulse_on_red_entry <= '0';
        pulse_on_yellow_entry <= '0';
        pulse_set_green <= '0';
        pulse_set_red <= '0';
        pulse_set_yellow <= '0';
        pulse_start_timer <= '0';
        pulse_stop_timer <= '0';
        if event_valid = '1' then
            case state_reg is
            when VHDL_STATE_IDLE =>
                if event = VHDL_EVT_START then
                    pulse_start_timer <= '1';
                    pulse_on_idle_exit <= '1';
                    pulse_on_green_entry <= '1';
                    next_state <= VHDL_STATE_GREEN;
                end if;
            when VHDL_STATE_ACTIVE =>
                if event = VHDL_EVT_STOP then
                    pulse_stop_timer <= '1';
                    pulse_on_active_exit <= '1';
                    pulse_on_idle_entry <= '1';
                    next_state <= VHDL_STATE_IDLE;
                end if;
            when VHDL_STATE_GREEN =>
                if event = VHDL_EVT_TIMER and guard_timer_elapsed = '1' then
                    pulse_set_yellow <= '1';
                    pulse_on_yellow_entry <= '1';
                    next_state <= VHDL_STATE_YELLOW;
                end if;
                if event = VHDL_EVT_STOP then
                    pulse_stop_timer <= '1';
                    pulse_on_idle_entry <= '1';
                    next_state <= VHDL_STATE_IDLE;
                end if;
            when VHDL_STATE_YELLOW =>
                if event = VHDL_EVT_TIMER and guard_timer_elapsed = '1' then
                    pulse_set_red <= '1';
                    pulse_on_red_entry <= '1';
                    next_state <= VHDL_STATE_RED;
                end if;
                if event = VHDL_EVT_STOP then
                    pulse_stop_timer <= '1';
                    pulse_on_idle_entry <= '1';
                    next_state <= VHDL_STATE_IDLE;
                end if;
            when VHDL_STATE_RED =>
                if event = VHDL_EVT_TIMER and guard_timer_elapsed = '1' then
                    pulse_set_green <= '1';
                    pulse_on_green_entry <= '1';
                    next_state <= VHDL_STATE_GREEN;
                end if;
                if event = VHDL_EVT_STOP then
                    pulse_stop_timer <= '1';
                    pulse_on_idle_entry <= '1';
                    next_state <= VHDL_STATE_IDLE;
                end if;
            when others => null;
            end case;
        end if;
    end process;

    process(clk, rst_n)
    begin
        if rst_n = '0' then
            state_reg <= VHDL_STATE_IDLE;
        elsif rising_edge(clk) then
            state_reg <= next_state;
        end if;
    end process;
end architecture;
