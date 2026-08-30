#include "pin_config.h"

static const pin_config_entry_t board_pin_config[] = {
  { "GP0", 0, PIN_MODE_OUTPUT },
  { "GP1", 1, PIN_MODE_INPUT },
  { "GP4", 4, PIN_MODE_INPUT },
  { "GP5", 5, PIN_MODE_INPUT },
};

void pin_config_apply(void) {
  /* uart0 owned by core0 */
  /* uart0.tx -> console_tx (GP0) */
  /* uart0 owned by core0 */
  /* uart0.rx -> GP1 (GP1) */
  /* i2c0 owned by core0 */
  /* i2c0.sda -> GP4 (GP4) */
  /* i2c0 owned by core0 */
  /* i2c0.scl -> GP5 (GP5) */

  (void)board_pin_config;
  /* Add MCU-specific register writes for rpi_pico here. */
}
