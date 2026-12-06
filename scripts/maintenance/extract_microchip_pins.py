# SPDX-License-Identifier: Apache-2.0
"""Extract Microchip PIC / dsPIC pin data from MPLAB X device packs.

    python scripts/maintenance/extract_microchip_pins.py <packs dir> [pack name glob ...]

    e.g. ... "C:/Program Files/Microchip/MPLABX/v6.10/packs/Microchip" "dsPIC30F_DFP" "dsPIC33*_DFP"
         ... <packs dir> "PIC10-12Fxxx_DFP" "PIC1[26]*F*_DFP" "PIC18F*_DFP"

Only PIC12F, PIC16F, PIC18F, PIC24 and dsPIC parts are kept (no PIC10F, no
low-voltage "LF" twins, which share the code of their F part).

Every device pack (``<pack>/<version>/edc/*.PIC``) describes each part: its
pins and the functions on them, the remappable-pin (PPS) tables, the special
function registers and the configuration bits. This script keeps what the
pin configurator and the bare-metal (MPLAB) code generator need and writes
``src/data/microchip_pic.json.gz``:

    {"devices": {"DSPIC33EP512GM710": {
        "family": "dsPIC33E", "pack": "dsPIC33E-GM-GP-MC-GU-MU_DFP/1.4.139",
        "flash": <bytes>, "ram": <bytes>,
        "pins": [["RG15", "RP127", "AN23"], ["VDD"], ...],   # in package order
        "pps": {"flavor": "complex", "in": ["INT1", ...], "out": {"U1TX": 1, ...}},
        # 8-bit parts also: "inreg": {"RX1": "RX1PPS"}, "inports"/"outports": {"RX1": "BC"}
        "regs": {"U1MODE": ["STSEL", ...], "RPOR0": ["RP20R", "RP35R"], ...},
        "config": {"FWDTEN": ["ON", "OFF"], "FNOSC": [...], ...}}}}

Packs of the newest version found are used. Re-run after installing packs.
"""

from __future__ import annotations

import fnmatch
import gzip
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "src" / "data" / "microchip_pic.json.gz"
EDC = "{http://crownking/edc}"

# Registers the code generator reads; everything else is left out to keep the file small.
REGS = re.compile(
    r"(U\d+(MODE|MODEH|STA|STAH|BRG|BRGH)|U(MODE|STA|BRG)"
    r"|SPI\d*(CON|CON1|CON2|CON1L|CON1H|STAT|STATL|BRGL)"
    r"|I2C\d*(CON|CON1|CONL|BRG|STAT)"
    r"|ANSEL[A-K]?|ANSEL[HL]?|AD\dPCFG[LH]?|ADPCFG"
    r"|CNPU[A-K\d]|CNPD[A-K\d]|CNPU[A-K]?|ODC[A-K]|RPOR\d+|RPINR\d+|TRIS[A-K]|LAT[A-K]"
    r"|OSCCON|OSCCONL|CLKDIV)$"
)
# 8-bit PIC12/16/18 registers.
REGS8 = re.compile(
    r"(ANSEL[A-K]?|ANSELH|ANCON\d|ADCON[01]|WPU[A-K]?|ODCON[A-K]|TRIS[A-K]|TRISIO|TRISGPIO|LAT[A-K]|GPIO|PORT[A-K]"
    r"|OPTION_REG|INTCON2|PPSLOCK|PPSCON|R[A-K]\dPPS|RPINR\d+|RPOR\d+"
    r"|RC\d?STA\d?|TX\d?STA\d?|BAUD\d?CON\d?|BAUDCTL\d?|SP\d?BRG[LH]?\d?|U\dCON[0-2]|U\dBRG[LH]"
    r"|SSP\d?CON[1-3]?\d?|SSP\d?STAT\d?|SSP\d?ADD\d?|SPI\dCON[0-2]|SPI\dBAUD|SPI\dCLK|I2C\dCON[0-2]|I2C\dCLK|I2C\dBAUD"
    r"|TX\d?REG\d?|RC\d?REG\d?|PIR\d+|U\dFIFO|U\dTXB|U\dRXB|U\dERRIR|SPI\dSTATUS|SPI\dTXB|SPI\dRXB|SSP\d?BUF\d?"
    r"|OSCCON[1-3]?|OSCFRQ|OSCTUNE|OSCEN|CMCON\d?|CM\dCON0)$"
)
CONFIG = re.compile(r"(FNOSC|FOSFPR|FPR|FOS|FWDTEN|WDT|JTAGEN|ALTI2C\d*|IOL1WAY|POSCMD|OSCIOFNC|FCKSM|ICS|PLLKEN"
                    r"|FOSC|OSC|RSTOSC|FEXTOSC|WDTE|WDTEN|XINST|PBADEN|LVP|MCLRE|PPS1WAY|CPUDIV|PLLDIV|BOREN|DEBUG|IOSCFS)$")


def family_of(name: str) -> str:
    n = name.upper()
    for prefix, family in (
        ("DSPIC30F", "dsPIC30F"), ("DSPIC33FJ", "dsPIC33F"), ("DSPIC33CK", "dsPIC33C"),
        ("DSPIC33CH", "dsPIC33C"), ("DSPIC33CD", "dsPIC33C"), ("DSPIC33EDV", "dsPIC33E"),
        ("DSPIC33EP", "dsPIC33E"), ("DSPIC33EV", "dsPIC33E"),
        ("PIC24F", "PIC24F"), ("PIC24H", "PIC24H"), ("PIC24E", "PIC24E"),
        ("PIC18F", "PIC18F"), ("PIC16F", "PIC16F"), ("PIC12F", "PIC12F"),
    ):
        if n.startswith(prefix):
            return family
    return "PIC"


def _fields(sfr, all_modes: bool = False) -> list[str]:
    """Bit-field names of an SFR: its first mode (the datasheet view), or, for
    8-bit parts whose XC8 headers merge them, the fields of every mode."""
    modes = sfr.findall(f"{EDC}SFRModeList/{EDC}SFRMode")
    if not all_modes:
        modes = modes[:1]
    names: list[str] = []
    for mode in modes:
        for f in mode.iter(f"{EDC}SFRFieldDef"):
            if f.get(f"{EDC}cname") not in names:
                names.append(f.get(f"{EDC}cname"))
    return names


def _width(sfr, field: str) -> int:
    """Widest definition of a bit field (``IRCF`` or ``IRCF0..3``) in any mode."""
    widths = [int(f.get(f"{EDC}nzwidth", "1"), 0) for f in sfr.iter(f"{EDC}SFRFieldDef") if f.get(f"{EDC}cname") == field]
    split = {f.get(f"{EDC}cname") for f in sfr.iter(f"{EDC}SFRFieldDef") if re.fullmatch(field + r"\d", f.get(f"{EDC}cname"))}
    return max(widths + [len(split)])


def _xc8_config(path: Path) -> tuple[dict[str, list[str]], dict[str, str]]:
    """Configuration settings as XC8 knows them (the pack's ``xc8/pic/dat/cfgdata``):
    the values of each setting, and its erased-state value. XC8 warns (1311) about any
    word whose settings are not all given, so the generator writes the defaults too."""
    choices: dict[str, list[str]] = {}
    defaults: dict[str, str] = {}
    if not path.is_file():
        return choices, defaults
    word_default, setting, mask = 0, None, 0
    for line in path.read_text(errors="replace").splitlines():
        parts = line.split(":")
        if parts[0] == "CWORD":
            word_default = int(parts[3], 16)
        elif parts[0] == "CSETTING":
            setting, mask = parts[2].split(",")[0], int(parts[1], 16)
            choices[setting] = []
        elif parts[0] == "CVALUE" and setting:
            value = parts[2].split(",")[0]
            choices[setting].append(value)
            if int(parts[1], 16) == word_default & mask:
                defaults.setdefault(setting, value)
    return choices, defaults


def _input_names(name: str) -> list[str]:
    """PPS input names as the generator uses them: ``RX2/DT2`` is two, ``SCK2IN`` is SCK2."""
    names = []
    for part in name.split("/"):
        m = re.fullmatch(r"(SCK\d*|SS\d*)IN", part)
        names.append(m[1] if m else part)
    return names


def _input_register(name: str, sfrs: set[str], rpinr: dict[str, str]) -> str | None:
    """The register that selects the pin of a PPS input on an 8-bit part."""
    m = re.fullmatch(r"([A-Z]+?)(\d*)", name)
    if not m:
        return None
    fn, n = m.groups()
    candidates = [name + "PPS"]
    candidates += {
        "RX": [f"RX{n}DTPPS", f"U{n or 1}RXPPS", f"RX{n}PPS"], "DT": [f"RX{n}DTPPS", f"RX{n}PPS"],
        "CK": [f"CK{n}PPS"], "CTS": [f"U{n}CTSPPS"],
        "SCK": [f"SSP{n}CLKPPS", f"SPI{n or 1}SCKPPS"], "SCL": [f"SSP{n}CLKPPS", f"I2C{n or 1}SCLPPS"],
        "SDI": [f"SSP{n}DATPPS", f"SPI{n or 1}SDIPPS"], "SDA": [f"SSP{n}DATPPS", f"I2C{n or 1}SDAPPS"],
        "SS": [f"SSP{n}SSPPS", f"SPI{n or 1}SSPPS"], "INT": ["INTPPS", "INT0PPS"],
    }.get(fn, [])
    for reg in candidates:
        if reg in sfrs:
            return reg
    # PIC18 J parts: RPINRk has a field named after the input (RX2DT2, SCK2, INT1, ...).
    for field, reg in rpinr.items():
        if field == name or (fn in ("RX", "DT") and name in field):
            return reg
    return None


def extract_device(path: Path, pack: str) -> tuple[str, dict]:
    root = ET.parse(path).getroot()
    name = root.get(f"{EDC}name")
    eight_bit = family_of(name) in ("PIC12F", "PIC16F", "PIC18F")

    pin_list = root.find(f"{EDC}PinList")
    pins = [[v.get(f"{EDC}name") for v in pin.iter(f"{EDC}VirtualPin")] for pin in pin_list.findall(f"{EDC}Pin")]
    flavor = pin_list.get(f"{EDC}ppsflavor", "none")
    pps_in, pps_out, in_ports, out_ports = [], {}, {}, {}
    # complex-grouped (PIC18 J94) PPS has per-group input values; it is not mapped.
    remaps = [] if flavor == "complex-grouped" else pin_list.findall(f"{EDC}RemappablePin")
    for remap in remaps:
        ports = remap.get(f"{EDC}ppsports", "").replace(" ", "")
        for vpin in remap.iter(f"{EDC}VirtualPin"):
            vname = vpin.get(f"{EDC}name")
            if remap.get(f"{EDC}direction") == "in":
                for n in (_input_names(vname) if eight_bit else [vname]):
                    if n not in pps_in:
                        pps_in.append(n)
                    if ports:
                        in_ports[n] = ports
            elif vpin.get(f"{EDC}ppsval") is not None:
                for n in (vname.split("/") if eight_bit else [vname]):   # TX2/CK2: one value, two names
                    pps_out[n] = int(vpin.get(f"{EDC}ppsval"), 0)
                    if ports:
                        out_ports[n] = ports

    regs, sfrs, rpinr, ircf = {}, set(), {}, 0
    pattern = REGS8 if eight_bit else REGS
    for sfr in root.iter(f"{EDC}SFRDef"):
        cname = sfr.get(f"{EDC}cname", "")
        sfrs.add(cname)
        if pattern.match(cname):
            regs[cname] = _fields(sfr, all_modes=eight_bit)
        if eight_bit and re.fullmatch(r"RPINR\d+", cname):
            for field in _fields(sfr):
                rpinr[field] = cname
        if eight_bit and cname == "OSCCON":
            ircf = _width(sfr, "IRCF")

    pps = {"flavor": flavor, "in": pps_in, "out": pps_out}
    if eight_bit:
        inreg = {n: _input_register(n, sfrs, rpinr) for n in pps_in}
        # An input whose register cannot be found is left out rather than generated wrong.
        pps["in"] = [n for n in pps_in if inreg[n]]
        pps["inreg"] = {n: r for n, r in inreg.items() if r}
        pps["inports"] = {n: p for n, p in in_ports.items() if n in pps["inreg"]}
        pps["outports"] = out_ports

    config = {}
    for field in root.iter(f"{EDC}DCRFieldDef"):
        cname = field.get(f"{EDC}cname", "")
        # Fields and values hidden from the language tools cannot be set with #pragma config.
        if field.get(f"{EDC}islanghidden") == "true":
            continue
        if CONFIG.match(cname) and cname not in config:
            config[cname] = [s.get(f"{EDC}cname") for s in field.iter(f"{EDC}DCRFieldSemantic")
                             if s.get(f"{EDC}islanghidden") != "true"]

    config_default: dict[str, str] = {}
    if eight_bit:
        # XC8 takes its #pragma config names from cfgdata, which differ from the EDC in places.
        cfgdata = path.parent.parent / "xc8" / "pic" / "dat" / "cfgdata" / f"{name.lower().removeprefix('pic')}.cfgdata"
        choices, config_default = _xc8_config(cfgdata)
        if choices:
            config = {k: v for k, v in choices.items() if CONFIG.match(k)}

    flash = sum(int(s.get(f"{EDC}endaddr"), 16) - int(s.get(f"{EDC}beginaddr"), 16)
                for s in root.iter(f"{EDC}CodeSector"))
    ram = sum(int(s.get(f"{EDC}endaddr"), 16) - int(s.get(f"{EDC}beginaddr"), 16)
              for s in root.iter(f"{EDC}GPRDataSector"))
    # 16-bit parts address program memory in 2-byte words of which 3 bytes are used;
    # PIC12/16 in 12- or 14-bit words (counted here as 14 bits), PIC18 in bytes.
    if family_of(name).startswith(("dsPIC", "PIC24")):
        flash = flash * 3 // 2
    elif family_of(name) in ("PIC12F", "PIC16F"):
        flash = flash * 14 // 8

    data = {
        "family": family_of(name), "pack": pack, "flash": flash, "ram": ram,
        "pins": pins, "pps": pps, "regs": regs, "config": config,
    }
    if eight_bit:
        data["arch"] = root.get(f"{EDC}arch", "")
        data["config_default"] = config_default
        data["ircf"] = ircf
    return name, data


def _newest(pack_dir: Path) -> Path | None:
    versions = [p for p in pack_dir.iterdir() if (p / "edc").is_dir()]
    key = lambda p: [int(x) if x.isdigit() else 0 for x in p.name.split(".")]
    return max(versions, key=key) if versions else None


def main(argv: list[str]) -> None:
    if not argv:
        raise SystemExit(__doc__)
    packs_dir, globs = Path(argv[0]), argv[1:] or ["*_DFP"]
    devices: dict[str, dict] = {}
    if OUT.exists():
        devices = json.loads(gzip.decompress(OUT.read_bytes()))["devices"]
    for pack_dir in sorted(packs_dir.iterdir()):
        if not any(fnmatch.fnmatch(pack_dir.name, g) for g in globs):
            continue
        version = _newest(pack_dir)
        if version is None:
            continue
        for path in sorted((version / "edc").glob("*.PIC")):
            if family_of(path.stem) == "PIC":
                continue
            name, data = extract_device(path, f"{pack_dir.name}/{version.name}")
            if data["pins"]:
                devices[name] = data
        print(f"{pack_dir.name}/{version.name}")
    payload = {
        "_source": "Pin and register facts of Microchip PIC/dsPIC devices, extracted from MPLAB X device packs "
                   "by scripts/maintenance/extract_microchip_pins.py",
        "devices": dict(sorted(devices.items())),
    }
    OUT.write_bytes(gzip.compress(json.dumps(payload, separators=(",", ":")).encode(), mtime=0))
    print(f"wrote {OUT.relative_to(ROOT)}: {len(devices)} devices, {OUT.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main(sys.argv[1:])
