#ifndef TRAFFICLIGHTCONTROLLER_H
#define TRAFFICLIGHTCONTROLLER_H

#include <stdbool.h>
#include <stdint.h>

typedef enum {
    TrafficLightController_STATE_IDLE,
    TrafficLightController_STATE_ACTIVE,
    TrafficLightController_STATE_GREEN,
    TrafficLightController_STATE_YELLOW,
    TrafficLightController_STATE_RED,
} TrafficLightController_state_t;

typedef enum {
    TrafficLightController_EVT_START,
    TrafficLightController_EVT_STOP,
    TrafficLightController_EVT_TIMER,
} TrafficLightController_event_t;

typedef struct {
    TrafficLightController_state_t state;
} TrafficLightController_t;

void TrafficLightController_init(TrafficLightController_t *ctx);
bool TrafficLightController_dispatch(TrafficLightController_t *ctx, TrafficLightController_event_t event);
const char *TrafficLightController_state_name(TrafficLightController_state_t state);

/* Application hook declarations generated from entry/exit/guard/action fields. */
void on_active_entry(void);
void on_active_exit(void);
void on_green_entry(void);
void on_idle_entry(void);
void on_idle_exit(void);
void on_red_entry(void);
void on_yellow_entry(void);
void set_green(void);
void set_red(void);
void set_yellow(void);
void start_timer(void);
void stop_timer(void);
bool timer_elapsed(void);

#endif /* TRAFFICLIGHTCONTROLLER_H */
