"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.withDefaults = withDefaults;
exports.checkClocks = checkClocks;
exports.clockNodes = clockNodes;
const mhz = (hz) => `${Number((hz / 1e6).toPrecision(6))} MHz`;
const engineOf = (tree) => tree.engine || tree.id;
function withDefaults(tree, values) {
    const out = {};
    for (const node of tree.nodes)
        for (const prop of node.props ?? [])
            out[prop.key] = prop.default;
    return { ...out, ...values };
}
function checkClocks(tree, values, freqs) {
    const limits = tree.limits ?? {};
    const v = withDefaults(tree, values);
    const out = [];
    const between = (name, value, key, frequency = true) => {
        const range = limits[key];
        if (!Array.isArray(range))
            return;
        const text = frequency ? mhz : String;
        if (value < range[0] || value > range[1])
            out.push(`${name} is ${text(value)}; allowed: ${text(range[0])} to ${text(range[1])}.`);
    };
    const engine = engineOf(tree);
    if (tree.sketch) {
        out.push('This tree is a sketch for no chip in particular: it has no limits and writes no devicetree. Choose the tree of your chip.');
    }
    if (engine === 'stm32') {
        const pll = v['sysclk-source'] === 'PLL';
        if ((v['sysclk-source'] === 'HSE' || (pll && v['pll-source'] === 'HSE')) && !v['hse-enable'])
            out.push('HSE is selected as a source but not enabled.');
        if (v['hse-enable'])
            between('HSE', Number(v['hse-freq']), 'hse');
        if (pll && !v['pll-enable'])
            out.push('The PLL is selected as SYSCLK source but not enabled.');
        if (v['pll-enable']) {
            const m = Number(v['pll-m']);
            between('PLL M', m, 'pll-m', false);
            between('PLL N', Number(v['pll-n']), 'pll-n', false);
            between('PLL Q', Number(v['pll-q']), 'pll-q', false);
            const source = v['pll-source'] === 'HSE' ? freqs.hse : freqs.hsi;
            if (source && m > 0) {
                between('PLL input (source / M)', source / m, 'pll-in');
                between('PLL VCO (input x N)', (source / m) * Number(v['pll-n']), 'vco');
            }
        }
        between('SYSCLK', freqs.sysclk_mux, 'sysclk');
        between('PCLK1', freqs.pclk1, 'pclk1');
        between('PCLK2', freqs.pclk2, 'pclk2');
    }
    if (engine === 'mspm0g3507') {
        if (v['syspll-enable']) {
            if (!(v['syspll-input'] === 'HFXT' ? freqs.hfxt : freqs.sysosc))
                out.push('SYSPLL takes HFXT, which is not enabled.');
            between('SYSPLL VCO', freqs.syspll, 'vco');
            between('SYSPLL Q', Number(v['syspll-qdiv']), 'syspll-qdiv', false);
        }
        else if (String(v['mclk-source']).startsWith('SYSPLL'))
            out.push('MCLK takes the SYSPLL, which is not enabled.');
        if (v['hfxt-enable'])
            between('HFXT', Number(v['hfxt-freq']), 'hfxt');
        else if (v['mclk-source'] === 'HFXT')
            out.push('MCLK takes HFXT, which is not enabled.');
        between('MCLK', freqs.mclk_out, 'mclk');
        between('ULPCLK', freqs.ulpclk_out, 'ulpclk');
    }
    return out;
}
const node = (ref, ...lines) => [`${ref} {`, ...lines.map((line) => `\t${line}`), '};', ''];
const int = (value) => Math.trunc(Number(value));
function clockNodes(tree, values, freqs) {
    const v = withDefaults(tree, values);
    const okay = 'status = "okay";';
    const out = [];
    const engine = engineOf(tree);
    if (tree.sketch)
        return { overlay: [], kconfig: [] };
    if (engine === 'stm32') {
        if (v['sysclk-source'] === 'HSI' || (v['pll-enable'] && v['pll-source'] === 'HSI'))
            out.push(...node('&clk_hsi', okay));
        if (v['hse-enable'])
            out.push(...node('&clk_hse', `clock-frequency = <${int(v['hse-freq'])}>;`, okay));
        if (v['lse-enable'])
            out.push(...node('&clk_lse', okay));
        if (v['pll-enable']) {
            const div = String(tree.limits['pll-div']); // the output that feeds SYSCLK: P on F4, R on L4
            out.push(...node('&pll', `div-m = <${int(v['pll-m'])}>;`, `mul-n = <${int(v['pll-n'])}>;`, `div-${div} = <${int(v[`pll-${div}`])}>;`, `div-q = <${int(v['pll-q'])}>;`, `clocks = <&clk_${String(v['pll-source']).toLowerCase()}>;`, okay));
        }
        const source = v['sysclk-source'] === 'PLL' ? '&pll' : `&clk_${String(v['sysclk-source']).toLowerCase()}`;
        out.push(...node('&rcc', `clocks = <${source}>;`, `clock-frequency = <${int(freqs.hclk)}>;`, ...['ahb', 'apb1', 'apb2'].map((bus) => `${bus}-prescaler = <${int(v[`${bus}-prescaler`])}>;`)));
        return { overlay: out, kconfig: [] };
    }
    if (engine === 'mspm0g3507') {
        if (v['sysosc-freq'] !== 32_000_000)
            out.push(...node('&sysosc', `clock-frequency = <${int(v['sysosc-freq'])}>;`));
        if (v['hfxt-enable'])
            out.push(...node('&hfxt', `clock-frequency = <${int(v['hfxt-freq'])}>;`, okay));
        if (v['lfxt-enable'])
            out.push(...node('&lfxt', 'clock-frequency = <32768>;', okay));
        if (v['lfclk-source'] === 'LFXT')
            out.push(...node('&lfclk', 'clocks = <&lfxt>;'));
        const sources = { SYSOSC: '&sysosc', HFXT: '&hfclk' };
        const source = sources[String(v['mclk-source'])] ?? '&syspll';
        if (v['syspll-enable']) {
            // CLK0 and CLK2X cannot both be on; the binding counts CLK0 in steps of two
            const output = v['mclk-source'] === 'SYSPLL_CLK2X'
                ? [`clk2x-div = <${int(v['syspll-clk2x-div'])}>;`]
                : ['/delete-property/ clk2x-div;', `clk0-div = <${Math.trunc(int(v['syspll-clk0-div']) / 2)}>;`];
            out.push(...node('&syspll', `clocks = <&${String(v['syspll-input']).toLowerCase()}>;`, `p-div = <${int(v['syspll-pdiv'])}>;`, `q-div = <${int(v['syspll-qdiv'])}>;`, ...output, okay));
        }
        if (source === '&hfclk')
            out.push(...node('&hfclk', 'clocks = <&hfxt>;', `clock-frequency = <${int(v['hfxt-freq'])}>;`, okay));
        const divided = (key) => (int(v[key]) > 1 ? [`clk-div = <${int(v[key])}>;`] : []);
        out.push(...node('&mclk', `clocks = <${source}>;`, `clock-frequency = <${int(freqs.mclk_out)}>;`, ...divided('mclk-divider')));
        out.push(...node('&ulpclk', `clock-frequency = <${int(freqs.ulpclk_out)}>;`, ...divided('ulpclk-divider')));
        return { overlay: out, kconfig: [] };
    }
    if (engine === 'nrf52') {
        const names = { LFXO: 'XTAL', LFSYNTH: 'SYNTH' };
        return { overlay: [], kconfig: [`CONFIG_CLOCK_CONTROL_NRF_K32SRC_${names[String(v['lfclk-source'])] ?? 'RC'}=y`] };
    }
    return { overlay: [], kconfig: [] };
}
