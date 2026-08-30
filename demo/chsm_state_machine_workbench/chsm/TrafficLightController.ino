#include <Arduino.h>
#include "TrafficLightController.h"

TrafficLightController_t machine;

void setup() {
  Serial.begin(115200);
  TrafficLightController_init(&machine);
  Serial.println(TrafficLightController_state_name(machine.state));
}

void loop() {
  if (Serial.available()) {
    char c = (char)Serial.read();
    if (c == 'n') {
      TrafficLightController_dispatch(&machine, TrafficLightController_EVT_START);
      Serial.println(TrafficLightController_state_name(machine.state));
    }
  }
}
