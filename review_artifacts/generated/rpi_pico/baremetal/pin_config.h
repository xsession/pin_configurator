#pragma once

typedef enum {
  PIN_MODE_INPUT,
  PIN_MODE_OUTPUT,
  PIN_MODE_ANALOG,
} pin_mode_t;

typedef struct {
  const char *name;
  unsigned int pin;
  pin_mode_t mode;
} pin_config_entry_t;

void pin_config_apply(void);
