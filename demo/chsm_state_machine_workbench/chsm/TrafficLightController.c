#include "TrafficLightController.h"

static void TrafficLightController_enter_state(TrafficLightController_state_t state)
{
    switch (state) {
    case TrafficLightController_STATE_IDLE:
        on_idle_entry();
        break;
    case TrafficLightController_STATE_ACTIVE:
        on_active_entry();
        break;
    case TrafficLightController_STATE_GREEN:
        on_green_entry();
        break;
    case TrafficLightController_STATE_YELLOW:
        on_yellow_entry();
        break;
    case TrafficLightController_STATE_RED:
        on_red_entry();
        break;
    default: break;
    }
}

static void TrafficLightController_exit_state(TrafficLightController_state_t state)
{
    switch (state) {
    case TrafficLightController_STATE_IDLE:
        on_idle_exit();
        break;
    case TrafficLightController_STATE_ACTIVE:
        on_active_exit();
        break;
    case TrafficLightController_STATE_GREEN:
        break;
    case TrafficLightController_STATE_YELLOW:
        break;
    case TrafficLightController_STATE_RED:
        break;
    default: break;
    }
}

void TrafficLightController_init(TrafficLightController_t *ctx)
{
    if (!ctx) return;
    ctx->state = TrafficLightController_STATE_IDLE;
    TrafficLightController_enter_state(ctx->state);
}

bool TrafficLightController_dispatch(TrafficLightController_t *ctx, TrafficLightController_event_t event)
{
    if (!ctx) return false;
    switch (ctx->state) {
    case TrafficLightController_STATE_IDLE:
        if (event == TrafficLightController_EVT_START && true) {
            TrafficLightController_exit_state(ctx->state);
            start_timer();
            ctx->state = TrafficLightController_STATE_GREEN;
            TrafficLightController_enter_state(ctx->state);
            return true;
        }
        break;
    case TrafficLightController_STATE_ACTIVE:
        if (event == TrafficLightController_EVT_STOP && true) {
            TrafficLightController_exit_state(ctx->state);
            stop_timer();
            ctx->state = TrafficLightController_STATE_IDLE;
            TrafficLightController_enter_state(ctx->state);
            return true;
        }
        break;
    case TrafficLightController_STATE_GREEN:
        if (event == TrafficLightController_EVT_TIMER && timer_elapsed()) {
            TrafficLightController_exit_state(ctx->state);
            set_yellow();
            ctx->state = TrafficLightController_STATE_YELLOW;
            TrafficLightController_enter_state(ctx->state);
            return true;
        }
        if (event == TrafficLightController_EVT_STOP && true) {
            TrafficLightController_exit_state(ctx->state);
            stop_timer();
            ctx->state = TrafficLightController_STATE_IDLE;
            TrafficLightController_enter_state(ctx->state);
            return true;
        }
        break;
    case TrafficLightController_STATE_YELLOW:
        if (event == TrafficLightController_EVT_TIMER && timer_elapsed()) {
            TrafficLightController_exit_state(ctx->state);
            set_red();
            ctx->state = TrafficLightController_STATE_RED;
            TrafficLightController_enter_state(ctx->state);
            return true;
        }
        if (event == TrafficLightController_EVT_STOP && true) {
            TrafficLightController_exit_state(ctx->state);
            stop_timer();
            ctx->state = TrafficLightController_STATE_IDLE;
            TrafficLightController_enter_state(ctx->state);
            return true;
        }
        break;
    case TrafficLightController_STATE_RED:
        if (event == TrafficLightController_EVT_TIMER && timer_elapsed()) {
            TrafficLightController_exit_state(ctx->state);
            set_green();
            ctx->state = TrafficLightController_STATE_GREEN;
            TrafficLightController_enter_state(ctx->state);
            return true;
        }
        if (event == TrafficLightController_EVT_STOP && true) {
            TrafficLightController_exit_state(ctx->state);
            stop_timer();
            ctx->state = TrafficLightController_STATE_IDLE;
            TrafficLightController_enter_state(ctx->state);
            return true;
        }
        break;
    default: break;
    }
    return false;
}

const char *TrafficLightController_state_name(TrafficLightController_state_t state)
{
    switch (state) {
    case TrafficLightController_STATE_IDLE: return "idle";
    case TrafficLightController_STATE_ACTIVE: return "active";
    case TrafficLightController_STATE_GREEN: return "green";
    case TrafficLightController_STATE_YELLOW: return "yellow";
    case TrafficLightController_STATE_RED: return "red";
    default: return "unknown";
    }
}
