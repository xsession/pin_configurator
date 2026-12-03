# SPDX-License-Identifier: Apache-2.0
"""Print the ``pins`` table of an MSPM0 board definition from TI data.

    python scripts/maintenance/generate_mspm0_board_pins.py <mspm0_sdk> <sysconfig> MSPM0G350X "LQFP-64(PM)" [labels.json]

- package pinout and analog functions: SysConfig device data;
- digital function numbers: ``IOMUX_PINCMx_PF_*`` in the SDK device header
  (the numbers Zephyr's ``MSP_PINMUX(pincm, function)`` takes).

The optional labels file maps pin names to the text shown for an unassigned
pin (``{"PA0": "LED1 red"}``), for parts wired on a board. Paste the output
into ``pins: list[Pin] = [ ... ]`` of the board file; it uses that file's
``_io``/``_pwr``/``_gnd``/``_spec``/``_AF``/``_GPIO``/``_ANA`` helpers.
"""
import collections
import json
import re
import sys
from pathlib import Path

SDK, SYSCONFIG, FAMILY, PACKAGE = sys.argv[1:5]
LABELS = json.loads(Path(sys.argv[5]).read_text()) if len(sys.argv) > 5 else {}
HDR = Path(SDK) / "source/ti/devices/msp/m0p" / f"{FAMILY.lower()}.h"
DEV = Path(SYSCONFIG) / "dist/deviceData" / FAMILY / f"{FAMILY}.json"
FACTS = json.loads((Path(__file__).resolve().parents[2] / "src/data/mspm0_pinmux.json").read_text())["families"][FAMILY]

pf = collections.defaultdict(list)
for m in re.finditer(r"#define IOMUX_PINCM(\d+)_PF_(\w+)\s+\(\(uint32_t\)0X([0-9A-F]+)\)", open(HDR).read()):
    pf[int(m[1])].append((int(m[3], 16), m[2]))

CS = {"CS0": "cs0", "CS1_POCI1": "cs1", "CS2_POCI2": "cs2", "CS3_CD_POCI3": "cs3"}
def digital(name):
    if m := re.fullmatch(r"UART(\d)_(TX|RX|RTS|CTS)", name):
        return f"uart{m[1]}", m[2].lower(), {"TX": "out", "RX": "in", "RTS": "out", "CTS": "in"}[m[2]]
    if m := re.fullmatch(r"SPI(\d)_(SCLK|PICO|POCI|CS0|CS1_POCI1|CS2_POCI2|CS3_CD_POCI3)", name):
        sig = CS.get(m[2], m[2].lower())
        return f"spi{m[1]}", sig, "in" if sig == "poci" else "out"
    if m := re.fullmatch(r"I2C(\d)_(SCL|SDA)", name):
        return f"i2c{m[1]}", m[2].lower(), "io"
    if m := re.fullmatch(r"CANFD(\d)_CAN(TX|RX)", name):
        return f"can{m[1]}", m[2].lower(), "out" if m[2] == "TX" else "in"
    if m := re.fullmatch(r"TIM([AG]\d+)_CCP(\d)(_CMPL)?", name):
        return f"tim{m[1].lower()}", f"ccp{m[2]}" + ("_cmpl" if m[3] else ""), "out"
    if m := re.fullmatch(r"TIM(G\d+)_IDX", name):
        return f"tim{m[1].lower()}", "idx", "in"
    if m := re.fullmatch(r"COMP(\d)_OUT", name):
        return f"comp{m[1]}", "out", "out"
    return None

d = json.load(open(DEV)); dp = d["devicePins"]
pkg = next(p for p in d["packages"].values() if p["name"] == PACKAGE)
balls = sorted((int(e["ball"]), dp[e["devicePinID"]]["name"]) for e in pkg["packagePin"])
per_side = len(balls) // 4
side = lambda n: "LBRT"[(n - 1) // per_side]
SIDES = ["LEFT SIDE (pins {}–{}, top to bottom)", "BOTTOM SIDE (pins {}–{}, left to right)",
         "RIGHT SIDE (pins {}–{}, bottom to top)", "TOP SIDE (pins {}–{}, right to left)"]
used = collections.Counter()
out = []
for n, name in balls:
    if (n - 1) % per_side == 0:
        first = n
        out.append("        # ═══ " + SIDES[(n - 1) // per_side].format(first, first + per_side - 1) + " ═══")
    s = side(n)
    if name == "VDD": out.append(f'        _pwr({n}, "VDD", {s}),'); continue
    if name == "VSS": out.append(f'        _gnd({n}, "VSS", {s}),'); continue
    gpio = re.match(r"P([A-C])(\d+)$", name)
    if not gpio:
        out.append(f'        _spec({n}, "{name}", {s}, "{LABELS.get(name, name)}"),'); continue
    port, bit = gpio[1], int(gpio[2])
    facts = FACTS["pins"][name]; pincm = facts["pincm"]
    alts = [f'            _GPIO("{port}", {bit}),']
    for fn in facts["functions"]:
        if m := re.fullmatch(r"ADC(\d)\.(\d+)", fn):
            alts.append(f'            _ANA("ADC{m[1]}_CH{m[2]}", "adc{m[1]}", "ch{m[2]}"),'); used[f"adc{m[1]}"] += 1
        elif fn == "DAC0.OUT":
            alts.append('            _ANA("DAC0_OUT", "dac0", "out"),'); used["dac0"] += 1
    for fid, pname in sorted(pf[pincm]):
        r = digital(pname)
        if r:
            per, sig, dr = r
            alts.append(f'            _AF({fid}, "{pname}", "{per}", "{sig}", "{dr}"),'); used[per] += 1
    label = f', default="{LABELS[name]}"' if name in LABELS else ""
    out.append(f'        _io({n}, "{name}", "{port}", {bit}, {s}, {pincm}, [')
    out += alts
    out.append(f"        ]{label}),")
print("\n".join(out))
print("# peripherals used:", sorted(used), file=sys.stderr)
