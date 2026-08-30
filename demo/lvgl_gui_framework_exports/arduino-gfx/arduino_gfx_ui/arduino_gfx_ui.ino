// Generated Arduino_GFX sketch from Pin Configurator LVGL Studio layout.
// Support tier: starter draw-code export. Replace display constructor with your hardware wiring.
#include <Arduino.h>
#include <Arduino_GFX_Library.h>

Arduino_GFX *gfx = nullptr; // TODO: create Arduino_DataBus and display instance for your board.

void draw_screen_main() {
  if (!gfx) return;
  gfx->fillScreen(0x08A5);
  gfx->fillRoundRect(12, 12, 180, 30, 0, 0x08A5);
  gfx->drawRoundRect(12, 12, 180, 30, 0, 0xFFFF);
  gfx->setTextColor(0xFFFF, 0x08A5);
  gfx->setCursor(18, 27);
  gfx->print("Controller");
  gfx->fillRoundRect(16, 56, 100, 40, 10, 0x231D);
  gfx->drawRoundRect(16, 56, 100, 40, 10, 0xFFFF);
  gfx->setTextColor(0xFFFF, 0x231D);
  gfx->setCursor(22, 76);
  gfx->print("Start");
  gfx->fillRoundRect(132, 56, 120, 40, 16, 0x320A);
  gfx->drawRoundRect(132, 56, 120, 40, 16, 0xFFFF);
  gfx->setTextColor(0xFFFF, 0x320A);
  gfx->setCursor(138, 76);
  gfx->print("Enable: ON");
  gfx->fillRoundRect(16, 116, 220, 26, 8, 0x1947);
  gfx->drawRoundRect(16, 116, 220, 26, 8, 0xFFDF);
  gfx->setTextColor(0xFFDF, 0x1947);
  gfx->setCursor(22, 129);
  gfx->print("Temp: 42");
  gfx->fillRoundRect(16, 158, 150, 36, 8, 0x3170);
  gfx->drawRoundRect(16, 158, 150, 36, 8, 0xFFFF);
  gfx->setTextColor(0xFFFF, 0x3170);
  gfx->setCursor(22, 176);
  gfx->print("Mode");
}

void setup() {
  Serial.begin(115200);
  // TODO: gfx = new Arduino_ST7789(...); gfx->begin();
  draw_screen_main();
}

void loop() {}