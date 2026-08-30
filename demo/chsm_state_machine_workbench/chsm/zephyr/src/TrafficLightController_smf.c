#include "TrafficLightController_smf.h"

#include <stddef.h>
#include <zephyr/sys/util.h>

enum TrafficLightController_zephyr_state_id {
    TrafficLightController_ZEPHYR_STATE_IDLE,
    TrafficLightController_ZEPHYR_STATE_ACTIVE,
    TrafficLightController_ZEPHYR_STATE_GREEN,
    TrafficLightController_ZEPHYR_STATE_YELLOW,
    TrafficLightController_ZEPHYR_STATE_RED,
};

static const struct smf_state TrafficLightController_states[];

static void TrafficLightController_idle_entry(void *obj)
{
        ARG_UNUSED(obj);
        on_idle_entry();
}

static void TrafficLightController_idle_exit(void *obj)
{
        ARG_UNUSED(obj);
        on_idle_exit();
}

static enum smf_state_result TrafficLightController_idle_run(void *obj)
{
    TrafficLightController_zephyr_t *machine = (TrafficLightController_zephyr_t *)obj;
    switch (machine->event) {
    case TrafficLightController_ZEPHYR_EVT_START:
        start_timer();
        smf_set_state(SMF_CTX(machine), &TrafficLightController_states[TrafficLightController_ZEPHYR_STATE_GREEN]);
        return SMF_EVENT_HANDLED;
    default:
        break;
    }
    return SMF_EVENT_HANDLED;
}

static void TrafficLightController_active_entry(void *obj)
{
        ARG_UNUSED(obj);
        on_active_entry();
}

static void TrafficLightController_active_exit(void *obj)
{
        ARG_UNUSED(obj);
        on_active_exit();
}

static enum smf_state_result TrafficLightController_active_run(void *obj)
{
    TrafficLightController_zephyr_t *machine = (TrafficLightController_zephyr_t *)obj;
    switch (machine->event) {
    case TrafficLightController_ZEPHYR_EVT_STOP:
        stop_timer();
        smf_set_state(SMF_CTX(machine), &TrafficLightController_states[TrafficLightController_ZEPHYR_STATE_IDLE]);
        return SMF_EVENT_HANDLED;
    default:
        break;
    }
    return SMF_EVENT_HANDLED;
}

static void TrafficLightController_green_entry(void *obj)
{
        ARG_UNUSED(obj);
        on_green_entry();
}

static void TrafficLightController_green_exit(void *obj)
{
        ARG_UNUSED(obj);
}

static enum smf_state_result TrafficLightController_green_run(void *obj)
{
    TrafficLightController_zephyr_t *machine = (TrafficLightController_zephyr_t *)obj;
    switch (machine->event) {
    case TrafficLightController_ZEPHYR_EVT_TIMER:
        if (!timer_elapsed()) {
            return SMF_EVENT_HANDLED;
        }
        set_yellow();
        smf_set_state(SMF_CTX(machine), &TrafficLightController_states[TrafficLightController_ZEPHYR_STATE_YELLOW]);
        return SMF_EVENT_HANDLED;
    default:
        break;
    }
    return SMF_EVENT_PROPAGATE;
}

static void TrafficLightController_yellow_entry(void *obj)
{
        ARG_UNUSED(obj);
        on_yellow_entry();
}

static void TrafficLightController_yellow_exit(void *obj)
{
        ARG_UNUSED(obj);
}

static enum smf_state_result TrafficLightController_yellow_run(void *obj)
{
    TrafficLightController_zephyr_t *machine = (TrafficLightController_zephyr_t *)obj;
    switch (machine->event) {
    case TrafficLightController_ZEPHYR_EVT_TIMER:
        if (!timer_elapsed()) {
            return SMF_EVENT_HANDLED;
        }
        set_red();
        smf_set_state(SMF_CTX(machine), &TrafficLightController_states[TrafficLightController_ZEPHYR_STATE_RED]);
        return SMF_EVENT_HANDLED;
    default:
        break;
    }
    return SMF_EVENT_PROPAGATE;
}

static void TrafficLightController_red_entry(void *obj)
{
        ARG_UNUSED(obj);
        on_red_entry();
}

static void TrafficLightController_red_exit(void *obj)
{
        ARG_UNUSED(obj);
}

static enum smf_state_result TrafficLightController_red_run(void *obj)
{
    TrafficLightController_zephyr_t *machine = (TrafficLightController_zephyr_t *)obj;
    switch (machine->event) {
    case TrafficLightController_ZEPHYR_EVT_TIMER:
        if (!timer_elapsed()) {
            return SMF_EVENT_HANDLED;
        }
        set_green();
        smf_set_state(SMF_CTX(machine), &TrafficLightController_states[TrafficLightController_ZEPHYR_STATE_GREEN]);
        return SMF_EVENT_HANDLED;
    default:
        break;
    }
    return SMF_EVENT_PROPAGATE;
}

static const struct smf_state TrafficLightController_states[] = {
    [TrafficLightController_ZEPHYR_STATE_IDLE] = SMF_CREATE_STATE(TrafficLightController_idle_entry, TrafficLightController_idle_run, TrafficLightController_idle_exit, NULL, NULL),
    [TrafficLightController_ZEPHYR_STATE_ACTIVE] = SMF_CREATE_STATE(TrafficLightController_active_entry, TrafficLightController_active_run, TrafficLightController_active_exit, NULL, &TrafficLightController_states[TrafficLightController_ZEPHYR_STATE_GREEN]),
    [TrafficLightController_ZEPHYR_STATE_GREEN] = SMF_CREATE_STATE(TrafficLightController_green_entry, TrafficLightController_green_run, TrafficLightController_green_exit, &TrafficLightController_states[TrafficLightController_ZEPHYR_STATE_ACTIVE], NULL),
    [TrafficLightController_ZEPHYR_STATE_YELLOW] = SMF_CREATE_STATE(TrafficLightController_yellow_entry, TrafficLightController_yellow_run, TrafficLightController_yellow_exit, &TrafficLightController_states[TrafficLightController_ZEPHYR_STATE_ACTIVE], NULL),
    [TrafficLightController_ZEPHYR_STATE_RED] = SMF_CREATE_STATE(TrafficLightController_red_entry, TrafficLightController_red_run, TrafficLightController_red_exit, &TrafficLightController_states[TrafficLightController_ZEPHYR_STATE_ACTIVE], NULL),
};

void TrafficLightController_zephyr_init(TrafficLightController_zephyr_t *obj)
{
    if (obj == NULL) {
        return;
    }
    obj->event = 0;
    smf_set_initial(SMF_CTX(obj), &TrafficLightController_states[TrafficLightController_ZEPHYR_STATE_IDLE]);
}

int32_t TrafficLightController_zephyr_dispatch(TrafficLightController_zephyr_t *obj, TrafficLightController_zephyr_event_t event)
{
    if (obj == NULL) {
        return -1;
    }
    obj->event = event;
    return smf_run_state(SMF_CTX(obj));
}

const char *TrafficLightController_zephyr_state_name(const TrafficLightController_zephyr_t *obj)
{
    if (obj == NULL) {
        return "unknown";
    }
    const struct smf_state *current = smf_get_current_leaf_state(SMF_CTX((void *)obj));
    if (current == &TrafficLightController_states[TrafficLightController_ZEPHYR_STATE_IDLE]) return "idle";
    if (current == &TrafficLightController_states[TrafficLightController_ZEPHYR_STATE_ACTIVE]) return "active";
    if (current == &TrafficLightController_states[TrafficLightController_ZEPHYR_STATE_GREEN]) return "green";
    if (current == &TrafficLightController_states[TrafficLightController_ZEPHYR_STATE_YELLOW]) return "yellow";
    if (current == &TrafficLightController_states[TrafficLightController_ZEPHYR_STATE_RED]) return "red";
    return "unknown";
}
