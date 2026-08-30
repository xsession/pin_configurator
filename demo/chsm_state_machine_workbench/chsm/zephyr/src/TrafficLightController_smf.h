#ifndef TRAFFICLIGHTCONTROLLER_ZEPHYR_SMF_H
#define TRAFFICLIGHTCONTROLLER_ZEPHYR_SMF_H

#include <stdbool.h>
#include <stdint.h>
#include <zephyr/smf.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef enum {
    TrafficLightController_ZEPHYR_EVT_START,
    TrafficLightController_ZEPHYR_EVT_STOP,
    TrafficLightController_ZEPHYR_EVT_TIMER,
} TrafficLightController_zephyr_event_t;

typedef struct {
    struct smf_ctx ctx;
    TrafficLightController_zephyr_event_t event;
} TrafficLightController_zephyr_t;

void TrafficLightController_zephyr_init(TrafficLightController_zephyr_t *obj);
int32_t TrafficLightController_zephyr_dispatch(TrafficLightController_zephyr_t *obj, TrafficLightController_zephyr_event_t event);
const char *TrafficLightController_zephyr_state_name(const TrafficLightController_zephyr_t *obj);

/* Application hook declarations generated from entry/exit/do/guard/action fields. */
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

#ifdef __cplusplus
}
#endif

#endif /* TRAFFICLIGHTCONTROLLER_ZEPHYR_SMF_H */
