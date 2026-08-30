// Generated TFT_eSPI sketch from Pin Configurator LVGL Studio layout.
// Support tier: starter draw-code export. Replace display constructor with your hardware wiring.
#include <Arduino.h>
#include <TFT_eSPI.h>

TFT_eSPI tft;

void draw_screen_main() {
  tft.fillScreen(0x08A5);
  tft.fillRoundRect(12, 12, 180, 30, 0, 0x08A5);
  tft.drawRoundRect(12, 12, 180, 30, 0, 0xFFFF);
  tft.setTextColor(0xFFFF, 0x08A5);
  tft.drawString("Controller", 18, 19);
  tft.fillRoundRect(16, 56, 100, 40, 10, 0x231D);
  tft.drawRoundRect(16, 56, 100, 40, 10, 0xFFFF);
  tft.setTextColor(0xFFFF, 0x231D);
  tft.drawString("Start", 22, 68);
  tft.fillRoundRect(132, 56, 120, 40, 16, 0x320A);
  tft.drawRoundRect(132, 56, 120, 40, 16, 0xFFFF);
  tft.setTextColor(0xFFFF, 0x320A);
  tft.drawString("Enable: ON", 138, 68);
  tft.fillRoundRect(16, 116, 220, 26, 8, 0x1947);
  tft.drawRoundRect(16, 116, 220, 26, 8, 0xFFDF);
  tft.setTextColor(0xFFDF, 0x1947);
  tft.drawString("Temp: 42", 22, 121);
  tft.fillRoundRect(16, 158, 150, 36, 8, 0x3170);
  tft.drawRoundRect(16, 158, 150, 36, 8, 0xFFFF);
  tft.setTextColor(0xFFFF, 0x3170);
  tft.drawString("Mode", 22, 168);
}

void setup() {
  Serial.begin(115200);
  tft.init();
  tft.setRotation(1);
  draw_screen_main();
}

void loop() {}