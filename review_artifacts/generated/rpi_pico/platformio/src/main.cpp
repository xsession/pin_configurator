#include "pin_config.h"
#include <Wire.h>

// Auto-generated Arduino pin map for rpi_pico
void setup() {
  // uart0 owned by core0
  // console_tx uses physical pin GP0
  pinMode(PIN_UART0_TX, OUTPUT);
  // uart0 owned by core0
  pinMode(PIN_UART0_RX, INPUT);
  // i2c0 owned by core0
  pinMode(PIN_I2C0_SDA, INPUT);
  // i2c0 owned by core0
  pinMode(PIN_I2C0_SCL, INPUT);
  // i2c0 for external devices
  Wire.begin();
  // Device: Bosch BME280 on i2c0 (0x76)
  // Generated validation device.
  // Example: Adafruit_BME280 bme280;
  // bme280.begin(0x76);
}

void loop() {
}
