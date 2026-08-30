// Generated PlatformIO Arduino LVGL entry point.
#include <Arduino.h>
#include <lvgl.h>
#include "ui_layout.h"

void setup() {
  Serial.begin(115200);
  lv_init();
  // TODO: initialize display driver, draw buffers, input device, and tick source.
  // TODO: call lv_display_set_resolution(...) for your panel.
  ui_layout_init();
}

void loop() {
  lv_timer_handler();
  delay(5);
}

// Project: demo_gui