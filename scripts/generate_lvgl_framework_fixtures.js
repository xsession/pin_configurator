#!/usr/bin/env node
/* SPDX-License-Identifier: Apache-2.0 */
'use strict';

const fs = require('fs');
const path = require('path');

const root = process.cwd();
const outputRoot = path.join(root, 'demo', 'lvgl_gui_framework_exports');

global.window = {
  LvglModel: {
    normalizeState(state) {
      return state;
    },
  },
  LvglBuild: {
    buildHeader() {
      return [
        '// Generated fixture LVGL header',
        '#pragma once',
        '#include <lvgl.h>',
        'void ui_layout_init(void);',
      ].join('\n');
    },
    buildCode() {
      return [
        '// Generated fixture LVGL source',
        '#include "ui_layout.h"',
        'void ui_layout_init(void) {',
        '    /* fixture: initialize generated screens here */',
        '}',
      ].join('\n');
    },
    buildHooksHeader() {
      return '#pragma once\n#include <lvgl.h>\n';
    },
    buildHooksSource() {
      return '// fixture hook file\n';
    },
  },
};

require(path.join(root, 'web', 'lvgl-framework-export.js'));

const state = {
  projectSettings: { name: 'demo_gui', exportTarget: 'arduino-gfx', lvglVersion: '9' },
  assets: [{ id: 'asset_logo', type: 'image', name: 'Logo', symbol: 'img_logo', source: 'assets/logo.c' }],
  variables: [{ id: 'var_temperature', name: 'temperature', type: 'int32', initial: '23' }],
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
      { id: 'title', type: 'label', name: 'title_label', text: 'Controller', x: 12, y: 12, w: 180, h: 30, bg: '#0f172a', color: '#ffffff', radius: 0 },
      { id: 'start', type: 'button', name: 'start_button', text: 'Start', x: 16, y: 56, w: 100, h: 40, bg: '#2563eb', color: '#ffffff', radius: 10 },
      { id: 'enable', type: 'switch', name: 'enable_switch', text: 'Enable', checked: true, x: 132, y: 56, w: 120, h: 40, bg: '#334155', color: '#ffffff', radius: 16 },
      { id: 'temperature', type: 'bar', name: 'temperature_bar', text: 'Temp', value: 42, min: 0, max: 100, x: 16, y: 116, w: 220, h: 26, bg: '#1e293b', color: '#f8fafc', radius: 8, bind: 'state.temperature' },
      { id: 'mode', type: 'dropdown', name: 'mode_select', text: 'Mode', options: 'Auto\nManual\nService', value: 0, x: 16, y: 158, w: 150, h: 36, bg: '#312e81', color: '#ffffff', radius: 8 },
    ],
  }],
};

if (fs.existsSync(outputRoot)) {
  fs.rmSync(outputRoot, { recursive: true, force: true });
}
fs.mkdirSync(outputRoot, { recursive: true });

const files = window.LvglFrameworkExport.buildFrameworkExports(state, {});
for (const [relative, content] of Object.entries(files)) {
  const destination = path.join(outputRoot, relative.replace(/^frameworks\//, ''));
  fs.mkdirSync(path.dirname(destination), { recursive: true });
  fs.writeFileSync(destination, content, 'utf8');
}

console.log(`Wrote ${Object.keys(files).length} GUI framework fixture files to ${outputRoot}`);
