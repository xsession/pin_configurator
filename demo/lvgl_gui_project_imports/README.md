# LVGL GUI project import fixtures

These small projects exercise the editor's **Existing GUI Project** import mode.
Use **LVGL Layout -> Import -> Existing GUI Project** and point the source field at one of these folders, or choose the source files with the browser file picker.

Supported practical import sources include:

- Pin Configurator / EEZ-style JSON project models (`ui_model.gui.json`, `.lvgl.json`, `.zpinproj`, `.eez-project`)
- LVGL C/C++/Arduino source that calls `lv_*_create`, `lv_obj_set_pos`, `lv_obj_set_size`, and common value/text/style setters
- Slint `.slint` starter UIs
- Qt Quick / Qt for MCUs `.qml` starter UIs
- Arduino_GFX / TFT_eSPI / U8g2 / emWin draw-code sketches
- TouchGFX View skeletons, as a lower-fidelity screen/control reference import
