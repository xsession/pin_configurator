# SPDX-License-Identifier: Apache-2.0
"""Clock settings: what a chip cannot run, and the devicetree nodes Zephyr reads.

The limits stand in the clock trees (``tree["limits"]``), so that the page, this module and its twin
``backend_ts/src/clock_zephyr.ts`` use the same numbers. Settings outside of them give warnings and no overlay.
"""

from __future__ import annotations


def _mhz(hz: float) -> str:
    return f"{hz / 1e6:g} MHz"


def stm32_values(tree: dict, values: dict) -> dict:
    """The settings with the defaults of the tree filled in."""
    return {**{p["key"]: p["default"] for n in tree["nodes"] for p in n.get("props", [])}, **values}


def check(tree: dict, values: dict, freqs: dict) -> list[str]:
    limits = tree.get("limits") or {}
    v = stm32_values(tree, values)
    out: list[str] = []

    def between(label: str, value: float, key: str, frequency: bool = True) -> None:
        low, high = limits.get(key) or (value, value)
        if not low <= value <= high:
            text = _mhz if frequency else str
            out.append(f"{label} is {text(value)}; allowed: {text(low)} to {text(high)}.")

    engine = tree.get("engine", tree["id"])
    if tree.get("sketch"):
        out.append("This tree is a sketch for no chip in particular: it has no limits and writes no devicetree. "
                   "Choose the tree of your chip.")
    if engine == "stm32":
        source, pll = v["sysclk-source"], v["sysclk-source"] == "PLL"
        if source == "HSE" or (pll and v["pll-source"] == "HSE"):
            if not v["hse-enable"]:
                out.append("HSE is selected as a source but not enabled.")
        if v["hse-enable"]:
            between("HSE", v["hse-freq"], "hse")
        if pll and not v["pll-enable"]:
            out.append("The PLL is selected as SYSCLK source but not enabled.")
        if v["pll-enable"]:
            between("PLL M", v["pll-m"], "pll-m", False)
            between("PLL N", v["pll-n"], "pll-n", False)
            between("PLL Q", v["pll-q"], "pll-q", False)
            source_hz = freqs["hse"] if v["pll-source"] == "HSE" else freqs["hsi"]
            if source_hz and v["pll-m"] > 0:
                between("PLL input (source / M)", source_hz / v["pll-m"], "pll-in")
                between("PLL VCO (input x N)", source_hz / v["pll-m"] * v["pll-n"], "vco")
        for label, node, key in (("SYSCLK", "sysclk_mux", "sysclk"), ("PCLK1", "pclk1", "pclk1"), ("PCLK2", "pclk2", "pclk2")):
            between(label, freqs[node], key)
    if engine == "mspm0g3507":
        if v["syspll-enable"]:
            source_hz = freqs["hfxt"] if v["syspll-input"] == "HFXT" else freqs["sysosc"]
            if not source_hz:
                out.append("SYSPLL takes HFXT, which is not enabled.")
            between("SYSPLL VCO", freqs["syspll"], "vco")
            between("SYSPLL Q", v["syspll-qdiv"], "syspll-qdiv", False)
        elif str(v["mclk-source"]).startswith("SYSPLL"):
            out.append("MCLK takes the SYSPLL, which is not enabled.")
        if v["hfxt-enable"]:
            between("HFXT", v["hfxt-freq"], "hfxt")
        elif v["mclk-source"] == "HFXT":
            out.append("MCLK takes HFXT, which is not enabled.")
        between("MCLK", freqs["mclk_out"], "mclk")
        between("ULPCLK", freqs["ulpclk_out"], "ulpclk")
    return out


def _node(ref: str, *lines: str) -> list[str]:
    return [f"{ref} {{", *(f"\t{line}" for line in lines), "};", ""]


def nodes(tree: dict, values: dict, freqs: dict) -> tuple[list[str], list[str]]:
    """Overlay lines and prj.conf lines."""
    v = stm32_values(tree, values)
    engine = tree.get("engine", tree["id"])
    okay = 'status = "okay";'
    if tree.get("sketch"):
        return [], []
    if engine == "stm32":
        out = _node("&clk_hsi", okay) if "HSI" in (v["sysclk-source"], v["pll-source"] if v["pll-enable"] else "") else []
        if v["hse-enable"]:
            out += _node("&clk_hse", f"clock-frequency = <{int(v['hse-freq'])}>;", okay)
        if v["lse-enable"]:
            out += _node("&clk_lse", okay)
        if v["pll-enable"]:
            div = tree["limits"]["pll-div"]                     # the output that feeds SYSCLK: P on F4, R on L4
            out += _node("&pll", f"div-m = <{int(v['pll-m'])}>;", f"mul-n = <{int(v['pll-n'])}>;",
                         f"div-{div} = <{int(v['pll-' + div])}>;", f"div-q = <{int(v['pll-q'])}>;",
                         f"clocks = <&clk_{v['pll-source'].lower()}>;", okay)
        source = "&pll" if v["sysclk-source"] == "PLL" else f"&clk_{v['sysclk-source'].lower()}"
        out += _node("&rcc", f"clocks = <{source}>;", f"clock-frequency = <{int(freqs['hclk'])}>;",
                     *(f"{bus}-prescaler = <{int(v[bus + '-prescaler'])}>;" for bus in ("ahb", "apb1", "apb2")))
        return out, []
    if engine == "mspm0g3507":
        out = []
        if v["sysosc-freq"] != 32_000_000:
            out += _node("&sysosc", f"clock-frequency = <{int(v['sysosc-freq'])}>;")
        if v["hfxt-enable"]:
            out += _node("&hfxt", f"clock-frequency = <{int(v['hfxt-freq'])}>;", okay)
        if v["lfxt-enable"]:
            out += _node("&lfxt", "clock-frequency = <32768>;", okay)
        if v["lfclk-source"] == "LFXT":
            out += _node("&lfclk", "clocks = <&lfxt>;")
        source = {"SYSOSC": "&sysosc", "HFXT": "&hfclk"}.get(v["mclk-source"], "&syspll")
        if v["syspll-enable"]:
            # CLK0 and CLK2X cannot both be on; the binding counts CLK0 in steps of two
            clk2x = v["mclk-source"] == "SYSPLL_CLK2X"
            output = [f"clk2x-div = <{int(v['syspll-clk2x-div'])}>;"] if clk2x else \
                ["/delete-property/ clk2x-div;", f"clk0-div = <{int(v['syspll-clk0-div']) // 2}>;"]
            out += _node("&syspll", f"clocks = <&{v['syspll-input'].lower()}>;", f"p-div = <{int(v['syspll-pdiv'])}>;",
                         f"q-div = <{int(v['syspll-qdiv'])}>;", *output, okay)
        if source == "&hfclk":
            out += _node("&hfclk", "clocks = <&hfxt>;", f"clock-frequency = <{int(v['hfxt-freq'])}>;", okay)
        mclk = [f"clocks = <{source}>;", f"clock-frequency = <{int(freqs['mclk_out'])}>;"]
        if int(v["mclk-divider"]) > 1:
            mclk.append(f"clk-div = <{int(v['mclk-divider'])}>;")
        out += _node("&mclk", *mclk)
        ulp = [f"clock-frequency = <{int(freqs['ulpclk_out'])}>;"]
        if int(v["ulpclk-divider"]) > 1:
            ulp.append(f"clk-div = <{int(v['ulpclk-divider'])}>;")
        return out + _node("&ulpclk", *ulp), []
    if engine == "nrf52":
        # the low-frequency source of nRF is a Kconfig choice, the 64 MHz clock needs no setting
        source = {"LFXO": "XTAL", "LFSYNTH": "SYNTH"}.get(v["lfclk-source"], "RC")
        return [], [f"CONFIG_CLOCK_CONTROL_NRF_K32SRC_{source}=y"]
    return [], []
