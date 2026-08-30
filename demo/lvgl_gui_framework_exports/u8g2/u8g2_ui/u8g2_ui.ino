// Generated U8g2 sketch from Pin Configurator LVGL Studio layout.
// Support tier: starter draw-code export. Replace display constructor with your hardware wiring.
#include <Arduino.h>
#include <U8g2lib.h>

U8G2_SSD1306_128X64_NONAME_F_HW_I2C u8g2(U8G2_R0);

void draw_screen_main() {
  u8g2.clearBuffer();
  u8g2.setFont(u8g2_font_6x10_tf);
  u8g2.drawRFrame(12, 12, 180, 30, 0);
  u8g2.drawStr(18, 27, "Controller");
  u8g2.drawRFrame(16, 56, 100, 40, 8);
  u8g2.drawStr(22, 76, "Start");
  u8g2.drawRFrame(132, 56, 120, 40, 8);
  u8g2.drawStr(138, 76, "Enable: ON");
  u8g2.drawRFrame(16, 116, 220, 26, 8);
  u8g2.drawStr(22, 129, "Temp: 42");
  u8g2.drawRFrame(16, 158, 150, 36, 8);
  u8g2.drawStr(22, 176, "Mode");
  u8g2.sendBuffer();
}

void setup() {
  u8g2.begin();
  draw_screen_main();
}

void loop() {}