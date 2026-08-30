#!/usr/bin/env node
/* SPDX-License-Identifier: Apache-2.0 */
'use strict';

const path = require('path');

function assert(condition, message) {
  if (!condition) {
    throw new Error(message);
  }
}

global.window = {
  LvglModel: {
    normalizeState(state) {
      return state;
    },
  },
  LvglBuild: {
    buildHeader() {
      return '#pragma once\nvoid ui_layout_init(void);\n';
    },
    buildCode() {
      return '#include "ui_layout.h"\nvoid ui_layout_init(void) {}\n';
    },
    buildHooksHeader() {
      return '#pragma once\n';
    },
    buildHooksSource() {
      return '// user hooks\n';
    },
    buildArtifacts() {
      return {
        header: '#pragma once\nvoid ui_layout_init(void);\n',
        code: '#include "ui_layout.h"\nvoid ui_layout_init(void) {}\n',
        hooksHeader: '#pragma once\n',
        hooks: '// user hooks\n',
      };
    },
  },
};

require(path.join(process.cwd(), 'web', 'lvgl-framework-export.js'));

const state = {
  projectSettings: {
    name: 'demo_gui',
    exportTarget: 'arduino-gfx',
    lvglVersion: '9',
  },
  assets: [],
  variables: [],
  animations: [],
  screens: [{
    id: 'screen_root',
    name: 'screen_main',
    w: 320,
    h: 240,
    bg: '#0f172a',
    color: '#f8fafc',
    radius: 0,
    nodes: [
      { id: 'btn_start', type: 'button', name: 'start_button', text: 'Start', x: 12, y: 20, w: 96, h: 36, bg: '#2563eb', color: '#ffffff', radius: 8 },
      { id: 'lbl_status', type: 'label', name: 'status_label', text: 'Ready', x: 12, y: 70, w: 140, h: 28, bg: '#1e293b', color: '#f8fafc', radius: 4 },
      { id: 'slider_value', type: 'slider', name: 'value_slider', text: 'Value', value: 42, min: 0, max: 100, x: 12, y: 108, w: 180, h: 24, bg: '#334155', color: '#f8fafc', radius: 4 },
      { id: 'sw_enable', type: 'switch', name: 'enable_switch', text: 'Enable', checked: true, x: 12, y: 144, w: 120, h: 36, bg: '#334155', color: '#ffffff', radius: 16 },
    ],
  }],
};

const files = window.LvglFrameworkExport.buildFrameworkExports(state, {});
const required = [
  'frameworks/README_GUI_EXPORTS.md',
  'frameworks/common/ui_model.gui.json',
  'frameworks/arduino-lvgl/arduino_lvgl/arduino_lvgl.ino',
  'frameworks/platformio-lvgl/platformio.ini',
  'frameworks/platformio-lvgl/src/main.cpp',
  'frameworks/arduino-gfx/arduino_gfx_ui/arduino_gfx_ui.ino',
  'frameworks/tft-espi/tft_espi_ui/tft_espi_ui.ino',
  'frameworks/u8g2/u8g2_ui/u8g2_ui.ino',
  'frameworks/slint/ui.slint',
  'frameworks/slint/CMakeLists.txt',
  'frameworks/qt-for-mcus/Main.qml',
  'frameworks/touchgfx/screen_mainView.hpp',
  'frameworks/emwin/ui_layout_emwin.c',
  'frameworks/embedded-wizard/ui_model.embedded_wizard.json',
];

for (const file of required) {
  assert(files[file], `missing generated file ${file}`);
}

assert(files['frameworks/arduino-gfx/arduino_gfx_ui/arduino_gfx_ui.ino'].includes('#include <Arduino_GFX_Library.h>'), 'Arduino_GFX include missing');
assert(files['frameworks/tft-espi/tft_espi_ui/tft_espi_ui.ino'].includes('#include <TFT_eSPI.h>'), 'TFT_eSPI include missing');
assert(files['frameworks/u8g2/u8g2_ui/u8g2_ui.ino'].includes('#include <U8g2lib.h>'), 'U8g2 include missing');
assert(files['frameworks/slint/ui.slint'].includes('export component PinConfiguratorUi inherits Window'), 'Slint component missing');
assert(files['frameworks/qt-for-mcus/Main.qml'].includes('import QtQuick'), 'Qt QML import missing');
assert(files['frameworks/platformio-lvgl/platformio.ini'].includes('lvgl/lvgl@^9.0.0'), 'PlatformIO LVGL dependency missing');
assert(files['frameworks/emwin/ui_layout_emwin.c'].includes('GUI_FillRoundedRect'), 'emWin draw code missing');
assert(JSON.parse(files['frameworks/common/ui_model.gui.json']).screens[0].nodes.length === 4, 'common GUI model incomplete');

console.log(`Generated ${Object.keys(files).length} GUI framework export files.`);
