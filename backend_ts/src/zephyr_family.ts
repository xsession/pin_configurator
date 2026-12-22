// SPDX-License-Identifier: Apache-2.0
// Zephyr pin control for STM32 and nRF; the twin of src/zephyr_family.py (tests/test_backend_parity.py compares them).
import type { PeripheralConfig, PinAssignment } from './dts_generator';

export type FamilyOutput = { nodes: string[]; blocks: string[]; kconfig: string[]; notes: string[] };

const STM32_OTHER = /^stm32(f1|n6|mp)/;
const clean = (value: string | undefined): string => (value ?? '').toLowerCase().replace(/[^a-z0-9]+/g, '');

export function zephyrFamily(
  boardName: string,
  soc: string,
  assignments: PinAssignment[],
  peripherals: PeripheralConfig[],
): { family: string; reason: string } {
  const is = (family: string) => ({ family, reason: '' });
  const no = (reason: string) => ({ family: '', reason });
  for (const text of [clean(soc), clean(boardName).replace(/^lp/, '')]) {
    if (/^(rp2040|rpipico)/.test(text)) return is('rp2040');
    if (text.startsWith('mspm0')) return is('mspm0');
    if (STM32_OTHER.test(text)) return no(`No Zephyr pin control generator for ${soc || boardName}: its pin control differs from the other STM32 families`);
    if (text.startsWith('stm32')) return is('stm32');
    if (/^nrf(51|52|53|54l|91)/.test(text)) return is('nrf');
  }
  const compatibles = peripherals.map((p) => p.compatible).filter(Boolean);
  for (const [prefix, family] of [['ti,mspm0', 'mspm0'], ['raspberrypi,', 'rp2040'], ['st,stm32', 'stm32'], ['nordic,', 'nrf']]) {
    if (compatibles.some((c) => c.startsWith(prefix))) return is(family);
  }
  const muxes = assignments.map((a) => (a.zephyr_pinmux ?? '').trim()).filter(Boolean);
  for (const [prefix, family] of [['MSP_PINMUX', 'mspm0'], ['STM32_PINMUX', 'stm32'], ['NRF_PSEL', 'nrf']]) {
    if (muxes.some((m) => m.startsWith(prefix))) return is(family);
  }
  if (muxes.some((m) => /^(UART|I2C|SPI|PWM|ADC|PIO)/.test(m))) return is('rp2040');
  if (!assignments.length) return is('mspm0'); // nothing to write for any family
  return no(`No Zephyr pin control generator for ${soc || boardName}: supported are STM32, nRF, MSPM0 and RP2040`);
}

const label = (...parts: string[]): string =>
  parts.filter(Boolean).join('_').toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '');

function block(ref: string, lines: string[], core = ''): string {
  const body = [...(core ? [`/* assigned-core: ${core} */`] : []), ...lines];
  return `${ref} {\n${body.map((line) => (line ? `\t${line}\n` : '\n')).join('')}};\n`;
}

const nameComment = (a: PinAssignment, indent: string): string =>
  ((a.custom_name ?? '').trim() ? `${indent}/* ${a.custom_name!.trim()} -> ${a.pin_name} */\n` : '');

const less = (a: string, b: string): number => (a < b ? -1 : a > b ? 1 : 0);
const ordered = (assignments: PinAssignment[]): PinAssignment[] =>
  assignments
    .filter((a) => !a.peripheral.startsWith('gpio'))
    .sort((a, b) => less(a.peripheral, b.peripheral) || less(a.signal, b.signal) || less(a.pin_name, b.pin_name));

type Stm32Target = { ref: string; kind: string; extra: string; kconfig: string };

function stm32Target(name: string): Stm32Target | null {
  const kinds: Array<[RegExp, string, string, string]> = [
    [/^(?:lp)?us?art\d+$/, 'uart', 'current-speed = <115200>;', 'CONFIG_SERIAL=y'],
    [/^i2c\d+$/, 'i2c', 'clock-frequency = <I2C_BITRATE_STANDARD>;', 'CONFIG_I2C=y'],
    [/^spi\d+$/, 'spi', '', 'CONFIG_SPI=y'],
    [/^(?:fd)?can\d+$/, 'can', '', 'CONFIG_CAN=y'],
    [/^adc\d+$/, 'adc', '', 'CONFIG_ADC=y'],
  ];
  for (const [pattern, kind, extra, kconfig] of kinds) if (pattern.test(name)) return { ref: `&${name}`, kind, extra, kconfig };
  const timer = name.match(/^tim(\d+)$/);
  if (timer) return { ref: `&timers${timer[1]}`, kind: 'pwm', extra: '', kconfig: 'CONFIG_PWM=y' };
  if (name === 'otg' || name === 'usb') return { ref: '&usbotg_fs', kind: 'usb', extra: '', kconfig: '' };
  return null;
}

const STM32_SIGNALS: Record<string, RegExp> = {
  uart: /^(tx|rx|rts(_de)?|cts|ck|de)$/, i2c: /^(scl|sda|smba)$/, spi: /^(sck|miso|mosi|nss)$/, can: /^(tx|rx)$/,
  adc: /^.*$/, pwm: /^ch\d+n?$/, usb: /^(fs_d[mp]|fs_id|fs_sof)$/,
};

export function stm32Overlay(assignments: PinAssignment[], enabled: Map<string, PeripheralConfig>): FamilyOutput {
  const nodes = new Map<string, string>();
  const out: FamilyOutput = { nodes: [], blocks: [], kconfig: [], notes: [] };
  const byPeriph = new Map<string, PinAssignment[]>();
  for (const a of ordered(assignments)) byPeriph.set(a.peripheral, [...(byPeriph.get(a.peripheral) ?? []), a]);

  for (const [name, pins] of byPeriph) {
    const target = stm32Target(name);
    if (!target) {
      out.notes.push(`${name}: no devicetree node is written for this peripheral (${pins.map((a) => a.pin_name).join(', ')})`);
      continue;
    }
    const { ref, kind, extra, kconfig } = target;
    const labels: string[] = [];
    for (const a of pins) {
      const port = a.pin_name.toUpperCase().match(/^P([A-KZ])(\d{1,2})$/);
      const analog = a.direction === 'analog' || kind === 'adc';
      if (!STM32_SIGNALS[kind].test(a.signal.toLowerCase())) {
        out.notes.push(`${a.af_name || name} on ${a.pin_name}: signal not used by the ${kind} driver`);
        continue;
      }
      if (!port || !(analog || (a.function_id >= 0 && a.function_id <= 15))) {
        out.notes.push(`${a.af_name || name} on ${a.pin_name}: no alternate function number in the board data`);
        continue;
      }
      const id = label(name, a.signal, a.pin_name);
      let text = `\t${id}: ${id} {\n${nameComment(a, '\t\t')}`;
      text += `\t\tpinmux = <STM32_PINMUX('${port[1]}', ${Number(port[2])}, ${analog ? 'ANALOG' : `AF${a.function_id}`})>;\n`;
      if (a.bias_pull_up || (kind === 'i2c' && !a.bias_pull_down)) text += '\t\tbias-pull-up;\n';
      if (a.bias_pull_down) text += '\t\tbias-pull-down;\n';
      if (a.drive_open_drain || kind === 'i2c') text += '\t\tdrive-open-drain;\n';
      nodes.set(id, `${text}\t};\n`);
      labels.push(`&${id}`);
    }
    const periph = enabled.get(name);
    if (!periph || !labels.length) continue;
    const control = [`pinctrl-0 = <${labels.join(' ')}>;`, 'pinctrl-names = "default";', 'status = "okay";'];
    const lines = kind === 'pwm'
      ? ['status = "okay";', '', 'pwm {', ...control.map((line) => `\t${line}`), '};']
      : [...control, ...(extra ? [extra] : [])];
    if (kind === 'adc') out.notes.push(`${name}: some STM32 families also need st,adc-clock-source and st,adc-prescaler`);
    out.blocks.push(block(ref, lines, periph.core_id ?? ''));
    if (kconfig) out.kconfig.push(kconfig);
  }
  if ([...enabled.keys()].some((name) => name.startsWith('gpio'))) out.kconfig.push('CONFIG_GPIO=y');
  out.nodes = [...nodes.values()];
  return out;
}

function nrfFunction(name: string, signal: string): [string, string] | null {
  const s = signal.toLowerCase();
  const m = name.match(/^(uarte?|i2c|twim?|spim?|pwm|qspi|pdm)(\d*)$/);
  if (!m) return null;
  const kind = m[1] === 'uarte' ? 'uart' : m[1];
  const index = m[2];
  if (kind === 'uart' && /^(tx|rx|rts|cts)$/.test(s)) return [`&uart${index}`, `UART_${s.toUpperCase()}`];
  if (/^(i2c|twim?)$/.test(kind) && /^(scl|sda)$/.test(s)) return [`&i2c${index}`, `TWIM_${s.toUpperCase()}`];
  if (/^spim?$/.test(kind) && /^(sck|mosi|miso)$/.test(s)) return [`&spi${index}`, `SPIM_${s.toUpperCase()}`];
  const channel = s.match(/^(?:out|ch)?([0-3])$/);
  if (kind === 'pwm' && channel) return [`&pwm${index}`, `PWM_OUT${channel[1]}`];
  if (kind === 'qspi' && /^(sck|csn|io[0-3])$/.test(s)) return ['&qspi', `QSPI_${s.toUpperCase()}`];
  if (kind === 'pdm' && /^(clk|din)$/.test(s)) return [`&pdm${index}`, `PDM_${s.toUpperCase()}`];
  return null;
}

const NRF_KCONFIG: Record<string, string> = { uart: 'CONFIG_SERIAL=y', i2c: 'CONFIG_I2C=y', spi: 'CONFIG_SPI=y', pwm: 'CONFIG_PWM=y' };

export function nrfOverlay(assignments: PinAssignment[], enabled: Map<string, PeripheralConfig>): FamilyOutput {
  const out: FamilyOutput = { nodes: [], blocks: [], kconfig: [], notes: [] };
  const groups = new Map<string, Array<[PinAssignment, string]>>();
  const cores = new Map<string, string>();
  for (const a of ordered(assignments)) {
    const fn = nrfFunction(a.peripheral, a.signal);
    const port = a.pin_name.toUpperCase().split('/')[0].match(/^P(\d)[._]?(\d{2})$/);
    if (!fn || !port) {
      out.notes.push(`${a.af_name || a.peripheral} on ${a.pin_name}: no pin control function for it`);
      continue;
    }
    groups.set(fn[0], [...(groups.get(fn[0]) ?? []), [a, `NRF_PSEL(${fn[1]}, ${Number(port[1])}, ${Number(port[2])})`]]);
    const periph = enabled.get(a.peripheral);
    if (periph) cores.set(fn[0], periph.core_id ?? '');
  }
  for (const [ref, pins] of [...groups].sort(([a], [b]) => less(a, b))) {
    const base = `pcfg_${ref.slice(1)}`;
    for (const state of ['default', 'sleep']) {
      let text = `\t${base}_${state}: ${base}_${state} {\n`;
      pins.forEach(([a, psel], i) => {
        text += `\t\tgroup${i + 1} {\n${nameComment(a, '\t\t\t')}\t\t\tpsels = <${psel}>;\n`;
        if (a.bias_pull_up) text += '\t\t\tbias-pull-up;\n';
        if (a.bias_pull_down) text += '\t\t\tbias-pull-down;\n';
        if (state === 'sleep') text += '\t\t\tlow-power-enable;\n';
        text += '\t\t};\n';
      });
      out.nodes.push(`${text}\t};\n`);
    }
    if (!cores.has(ref)) continue;
    const kind = ref.slice(1).replace(/\d+$/, '');
    const lines = [`pinctrl-0 = <&${base}_default>;`, `pinctrl-1 = <&${base}_sleep>;`, 'pinctrl-names = "default", "sleep";', 'status = "okay";'];
    if (kind === 'uart') lines.push('current-speed = <115200>;');
    if (kind === 'i2c') lines.push('clock-frequency = <I2C_BITRATE_STANDARD>;');
    out.blocks.push(block(ref, lines, cores.get(ref)));
    if (NRF_KCONFIG[kind]) out.kconfig.push(NRF_KCONFIG[kind]);
  }
  for (const index of ['0', '1']) {
    if (cores.has(`&i2c${index}`) && cores.has(`&spi${index}`)) {
      out.notes.push(`i2c${index} and spi${index} are one hardware block on nRF52: only one of them can be on`);
    }
  }
  if ([...enabled.keys()].some((name) => name.startsWith('gpio'))) out.kconfig.push('CONFIG_GPIO=y');
  return out;
}

export const RENDERERS: Record<string, { render: typeof stm32Overlay; header: string }> = {
  stm32: { render: stm32Overlay, header: 'stm32-pinctrl.h' },
  nrf: { render: nrfOverlay, header: 'nrf-pinctrl.h' },
};
