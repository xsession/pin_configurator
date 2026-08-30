#include <zephyr/kernel.h>
#include <zephyr/logging/log.h>

#include "TrafficLightController_smf.h"

LOG_MODULE_REGISTER(TrafficLightController_demo, LOG_LEVEL_INF);

int main(void)
{
    static TrafficLightController_zephyr_t machine;

    TrafficLightController_zephyr_init(&machine);
    LOG_INF("initial state: %s", TrafficLightController_zephyr_state_name(&machine));

    while (true) {
        (void)TrafficLightController_zephyr_dispatch(&machine, TrafficLightController_ZEPHYR_EVT_START);
        LOG_INF("state: %s", TrafficLightController_zephyr_state_name(&machine));
        k_sleep(K_MSEC(1000));
    }

    return 0;
}
