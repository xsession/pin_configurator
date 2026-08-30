# LVGL existing GUI project import support

## Scope

The LVGL editor now has an **Existing GUI Project** import mode. It can seed or reconstruct the editor model from already-existing project folders, ZIP archives, individual source files, or pasted source.

The importer is intentionally tiered:

| Source family | Fidelity | Notes |
|---|---:|---|
| Pin Configurator / EEZ-style JSON (`ui_model.gui.json`, `.lvgl.json`, `.zpinproj`, `.eez-project`) | High | Preserves screens and known model metadata when present. |
| LVGL C/C++/Arduino source | Medium/High | Recovers screens, widget construction, position, size, text, basic styles, checked state, ranges, and values from common `lv_*` calls. |
| Slint `.slint` | Medium | Recovers common widgets and absolute geometry from starter UI files. |
| Qt Quick / Qt for MCUs QML | Medium | Recovers common controls from simple absolute-positioned QML screens. |
| Arduino_GFX / TFT_eSPI / U8g2 / emWin draw code | Medium/Low | Reconstructs approximate widgets from drawing commands. |
| TouchGFX View skeletons | Low | Recovers screen/control references when Designer source is not directly available. |

## User flow

1. Open **LVGL Layout**.
2. Press **Import**.
3. Select **Existing GUI Project**.
4. Choose one of:
   - a local project folder through the desktop path dialog,
   - a project ZIP or source files through the browser file picker,
   - pasted LVGL C, Slint, QML, Arduino/TFT draw code, or JSON.
5. Review the preview fields: detected format, scanned file count, screen count, widget count, and import notes.
6. Press **Import GUI** to replace the active editor model with the imported layout.

## Backend additions

`POST /api/lvgl/import` now accepts:

```json
{
  "source_kind": "gui-project",
  "file_path": "C:/path/to/existing/gui/project"
}
```

or browser-selected files:

```json
{
  "source_kind": "gui-project",
  "files": [
    {
      "name": "ui_layout.c",
      "relative": "src/ui_layout.c",
      "content": "..."
    }
  ]
}
```

or a ZIP payload:

```json
{
  "source_kind": "gui-project",
  "files": [
    {
      "name": "project.zip",
      "relative": "project.zip",
      "binary_base64": "..."
    }
  ]
}
```

## Safety limits

- Scans skip dependency/build/cache folders such as `.git`, `node_modules`, `build`, `dist`, `.pio`, `.pytest_cache`, and generated CMake internals.
- Text files are capped at 2 MB each.
- Project scans are capped at 240 files.
- ZIP entries are scanned in-memory and are not extracted to disk.

## Known limitations

- Importing source code is reconstruction, not full semantic reverse engineering.
- Complex dynamic LVGL layouts, generated arrays, loops, conditional UI creation, and proprietary Designer metadata may require manual cleanup after import.
- TouchGFX, Qt for MCUs, Embedded Wizard, and emWin projects may contain binary/proprietary metadata that cannot be recovered from source skeletons alone.
- The canonical lossless round-trip format remains the Pin Configurator JSON/GUI model export.
