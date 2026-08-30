# LVGL Layout Integration Guide

## Generated Files

- `ui_layout.h`: generated public layout API and object accessors. Safe to overwrite.
- `ui_layout.c`: generated screen builders, loaders, and internal event routing. Safe to overwrite.
- `ui_layout_hooks.h`: generated hook declarations for user-owned handlers. Safe to overwrite.
- `ui_layout_hooks.template.c`: copy this once into an application-owned `.c` file and rename it before customizing. Regeneration may overwrite the template output.
- `ui_layout_validation.md`: generated validation report for layout consistency and style-schema readiness.

## Build Integration

```cmake
target_sources(app PRIVATE
  src/ui/ui_layout.c
  src/ui/ui_layout_hooks_user.c
)
```

## Startup

The current startup screen is `screen_main`. Call `ui_layout_init()` after LVGL and the display pipeline are initialized.

## Shared Style Schema

- Shared styles configured: 0
- Style schema version: 1
- Current schema models LVGL parts, states, and property mappings separately from widgets.
- Shared styles attached in generated code are initialized in `ui_init_shared_styles()` and applied with `lv_obj_add_style()`.

## Validation Summary

- No validation issues detected.

## Current Layout Inventory

- `screen_main` (480x272) [startup] with 5 widgets.
  Generated ID: `UI_ID_SCREEN_MAIN`
  Accessors: `ui_build_screen_main()`, `ui_load_screen_main()`, `ui_get_screen_main()`

## Generated Widget Accessors

- `screen_main.checkbox_enable`: `UI_ID_SCREEN_MAIN_CHECKBOX_ENABLE`, accessor `ui_get_screen_main_checkbox_enable()`.
- `screen_main.switch_power`: `UI_ID_SCREEN_MAIN_SWITCH_POWER`, accessor `ui_get_screen_main_switch_power()`.
- `screen_main.dropdown_mode`: `UI_ID_SCREEN_MAIN_DROPDOWN_MODE`, accessor `ui_get_screen_main_dropdown_mode()`.
- `screen_main.textarea_notes`: `UI_ID_SCREEN_MAIN_TEXTAREA_NOTES`, accessor `ui_get_screen_main_textarea_notes()`.
- `screen_main.arc_gauge`: `UI_ID_SCREEN_MAIN_ARC_GAUGE`, accessor `ui_get_screen_main_arc_gauge()`.

## Generated Hook Signatures

- `screen_main_checkbox_enable_event(lv_event_t * e)` for `screen_main.checkbox_enable` on `LV_EVENT_VALUE_CHANGED`.
- `screen_main_switch_power_event(lv_event_t * e)` for `screen_main.switch_power` on `LV_EVENT_VALUE_CHANGED`.
- `screen_main_dropdown_mode_event(lv_event_t * e)` for `screen_main.dropdown_mode` on `LV_EVENT_VALUE_CHANGED`.
- `screen_main_textarea_notes_event(lv_event_t * e)` for `screen_main.textarea_notes` on `LV_EVENT_VALUE_CHANGED`.
- `screen_main_arc_gauge_event(lv_event_t * e)` for `screen_main.arc_gauge` on `LV_EVENT_VALUE_CHANGED`.