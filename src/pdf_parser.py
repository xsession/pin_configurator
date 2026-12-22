"""
MCU Datasheet PDF Parser  –  multi-vendor, speed-optimised.

Extracts **pin-mux / alternate-function tables**, **package pin-outs**,
and a **device summary** (SOC name, flash, SRAM, clock) from the PDF
datasheets of all major MCU manufacturers.

Supported vendor families (auto-detected)
-----------------------------------------
  TI          MSPM0, MSP430, TMS320, CC13xx/CC26xx, AM243x, AM335x
  ST          STM32 (F0/F1/F2/F3/F4/F7/G0/G4/H5/H7/L0/L1/L4/L5/U0/U5/WB/WL/C0)
  NXP         LPC, i.MX RT, Kinetis (MKxx), S32K
  Microchip   PIC16/PIC18/PIC24/dsPIC33, SAM (SAMD/SAML/SAME/SAMV), AVR
  Nordic      nRF52, nRF53, nRF54, nRF91
  Infineon    PSoC4/PSoC6, CY8C, XMC1000/XMC4000, TRAVEO
  Renesas     RA (R7FA), RX, RL78, R5F
  Espressif   ESP32, ESP32-S2/S3/C2/C3/C6/H2
  Silicon Labs EFM32, EFR32, BGM/MGM
  GigaDevice  GD32 (F/E/L/W/C/H/VF series)
  WCH         CH32V, CH32X, CH57x, CH58x
  Nuvoton     M031/M051/M261/M480, NUC series
  Bouffalo Lab BL602, BL616, BL702, BL808
  HPMicro     HPM5300, HPM6200, HPM6700
  Puya        PY32F0, PY32F4
  Artery      AT32F403, AT32F413, AT32F415, AT32F435
  MindMotion  MM32F, MM32L
  Air/Luat    Air001, Air32F103, Air105

Usage
-----
    from .pdf_parser import parse_datasheet
    info = parse_datasheet("MSPM0G3507.pdf")
    info = parse_datasheet("stm32l476rg.pdf")
    info = parse_datasheet("nrf52840.pdf")
"""

from __future__ import annotations

import re
import logging
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Optional

from typing import TYPE_CHECKING

if TYPE_CHECKING:  # loaded on first use: importing it takes long, and only PDF parsing needs it
    import pdfplumber

log = logging.getLogger(__name__)

# ─────────────────────────── data model ──────────────────────────────

@dataclass
class PinMuxEntry:
    """One alternate-function slot for a pin."""
    pin_name: str          # e.g. "PA0"
    pincm: int             # TI PINCM index, or AF number for STM32, or -1
    function_id: int       # function code / AF number
    function_name: str     # e.g. "TIMA0_CCP0", "TIM2_CH1", "GPIO"
    peripheral: str        # e.g. "tima0", "uart0", "gpioa"
    signal: str            # e.g. "ccp0", "tx", "0"
    direction: str = "io"  # "in" / "out" / "io" / "analog"


@dataclass
class PackagePin:
    """One pin in a specific package."""
    number: int            # physical pin number (BGA encoded as row*100+col)
    name: str              # e.g. "PA0", "VDD", "GND", "NRST"
    port: str = ""         # port letter (empty for power/special)
    gpio_num: int = -1     # GPIO bit number (-1 for non-GPIO)
    kind: str = "io"       # "io" / "power" / "ground" / "special"


@dataclass
class PackageInfo:
    """Describes one physical package variant."""
    name: str              # e.g. "QFP-48", "LQFP64"
    pin_count: int
    pins: list[PackagePin] = field(default_factory=list)


@dataclass
class DeviceSummary:
    """Top-level device info extracted from the datasheet."""
    soc: str = ""
    vendor: str = ""
    flash_size_kb: int = 0
    sram_size_kb: int = 0
    clock_hz: int = 0


@dataclass
class DatasheetInfo:
    """Everything extracted from one datasheet PDF."""
    device: DeviceSummary = field(default_factory=DeviceSummary)
    packages: list[PackageInfo] = field(default_factory=list)
    pin_mux: dict[str, list[PinMuxEntry]] = field(default_factory=dict)


# ────────────────────── compiled regex cache ─────────────────────────

_RE_GPIO_PIN = re.compile(r'^P([A-K])(\d{1,2})$')
_RE_NORDIC_GPIO_PIN = re.compile(r'^P([01])\.(\d{1,2})$')
_RE_TI_PIN   = re.compile(r'^P([AB])(\d+)$')
_RE_STM32_SOC = re.compile(r'STM32[A-Z]\d{3}[A-Z0-9]*', re.I)
_RE_TI_SOC    = re.compile(r'MSPM0[A-Z]\d{4}', re.I)
_RE_PKG_NxPIN = re.compile(r'(\d+)[\s-]*[Pp]in\s+([A-Z]{2,8})', re.I)
_RE_PKG_TYPE  = re.compile(
    r'(LQFP|UFBGA|WLCSP|BGA|TFBGA|TSSOP|UFQFPN|QFN|QFP|TQFP|VFQFPN|HVQFN|'
    r'MAPBGA|EWLCSP|SO|SOIC|SSOP|CSP|MLF|TFLGA|FBGA)\s*[-]?\s*(\d+)', re.I)
_RE_FUNC_SPLIT = re.compile(r'([A-Za-z][A-Za-z0-9]*)(?:_(.+))?')
_RE_BGA_COORD  = re.compile(r'^([A-Z]{1,2})(\d+)$')

# ── broad SOC-detection patterns (most specific first) ──
_VENDOR_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("ti",         re.compile(r'MSPM0[A-Z]\d|MSP430|TMS320(?:F28[A-Z]?\d{2,4}[A-Z]?\d?)?|CC[12][36]\d{2}|AM[23]\d{2}', re.I)),
    ("st",         re.compile(r'STM32[A-Z]\d{3}|STM8[SLA]', re.I)),
    ("nxp",        re.compile(r'LPC\d{3,4}|MIMXRT\d|MK[LEVW]\d|S32K|MCX[A-Z]\d', re.I)),
    ("microchip",  re.compile(r'PIC\d{2}|dsPIC|SAM[DLEVC]\d|AT(?:mega|tiny|SAM)|AVR\d', re.I)),
    ("nordic",     re.compile(r'nRF\d{4,5}', re.I)),
    ("infineon",   re.compile(r'PSoC\s*[46]|CY8C|XMC[14]\d{3}|TRAVEO', re.I)),
    ("renesas",    re.compile(r'R[57]F\w{5,}|RA\d[A-Z]\d|RX\d{3}|RL78', re.I)),
    ("espressif",  re.compile(r'ESP32[-]?[A-Z0-9]*', re.I)),
    ("silabs",     re.compile(r'EF[MR]32[A-Z]{2}\d|BGM\d|MGM\d', re.I)),
    ("gigadevice", re.compile(r'GD32[A-Z]\d{3}', re.I)),
    ("wch",        re.compile(r'CH32[VX]\d{3}|CH5[78]\d', re.I)),
    ("nuvoton",    re.compile(r'M\d{3}[A-Z]|NUC\d{3}', re.I)),
    ("bouffalo",   re.compile(r'BL[6-8]\d{2}', re.I)),
    ("hpmicro",    re.compile(r'HPM\d{4}', re.I)),
    ("puya",       re.compile(r'PY32[A-Z]\d', re.I)),
    ("artery",     re.compile(r'AT32[A-Z]\d{3}', re.I)),
    ("mindmotion", re.compile(r'MM32[A-Z]', re.I)),
    ("luat",       re.compile(r'Air\d{3}', re.I)),
]

# power / ground / special keywords (union across vendors)
_PWR = frozenset({
    'VDD', 'AVDD', 'DVDD', 'VCORE', 'VDDA', 'VDDIO2', 'VDDIO',
    'VDDUSB', 'VDD12', 'VBAT', 'VREF+', 'VREF-', 'VCAP1', 'VCAP2',
    'VLCD', 'VDDSMPS', 'VDD_SMPS', 'SMPS', 'VBUS', 'VDDQ', 'V33',
    'VCC', 'AVCC', 'VDDANA', 'VDD_IO', 'VDDIOP', 'VDDIOA', 'VDDIOB',
    'DECOUPLE', 'DEC1', 'DEC4', 'DEC6',
})
_GND = frozenset({
    'GND', 'VSS', 'AVSS', 'DVSS', 'VSSA', 'VSSSMPS', 'VSS_SMPS',
    'AGND', 'DGND', 'EPAD', 'EP', 'EXPOSED',
})
_SPEC = frozenset({
    'NRST', 'RESET', 'RSTN', '/RESET', 'XIN', 'XOUT', 'XIN32', 'XOUT32',
    'SWDIO', 'SWCLK', 'SWDCLK', 'SWO', 'JTMS', 'JTCK', 'JTDI', 'JTDO',
    'NJTRST', 'BOOT0', 'PDR_ON', 'BYPASS_REG', 'TEST', 'TCK', 'TMS',
    'TDI', 'TDO', 'OSC_IN', 'OSC_OUT', 'OSC32_IN', 'OSC32_OUT',
    'NC', 'DNC', 'N/C', 'RFU',
})

# STM32-like vendors (GD32, AT32, PY32, MM32 share STM32 table format)
_STM32_LIKE = frozenset({"st", "gigadevice", "artery", "puya", "mindmotion"})

# Package-name decode (handles reversed text from rotated PDF columns)
_PKG_DECODE = {
    "LQFP": "LQFP",    "PFQL": "LQFP",
    "UFBGA": "UFBGA",  "AGBFU": "UFBGA",
    "TFBGA": "TFBGA",  "AGBFT": "TFBGA",
    "WLCSP": "WLCSP",  "PSCLW": "WLCSP",
    "QFN": "QFN",       "NFQ": "QFN",
    "TSSOP": "TSSOP",   "POSST": "TSSOP",
    "UFQFPN": "UFQFPN", "NPFQFU": "UFQFPN",
    "TQFP": "TQFP",     "PFQT": "TQFP",
    "VFQFPN": "VFQFPN", "NPFQFV": "VFQFPN",
    "HVQFN": "HVQFN",   "NFQVH": "HVQFN",
    "BGA": "BGA",        "AGB": "BGA",
}


# ──────────────────────── tiny helpers ───────────────────────────────

def _classify(name: str) -> str:
    u = name.upper().strip().replace("/", "")
    if u in _PWR or any(k in u for k in ("VDD", "VCC", "VREF", "VBAT", "VBUS", "DECOUPLE")):
        return "power"
    if u in _GND or any(k in u for k in ("VSS", "GND", "AGND", "EPAD")):
        return "ground"
    if u in _SPEC:
        return "special"
    if _RE_GPIO_PIN.match(u) or _RE_NORDIC_GPIO_PIN.match(u):
        return "io"
    return "special"


def _port_gpio(name: str) -> tuple[str, int]:
    normalized = name.upper().strip()
    m = _RE_NORDIC_GPIO_PIN.match(normalized)
    if m:
        return (m.group(1), int(m.group(2)))
    m = _RE_GPIO_PIN.match(normalized)
    return (m.group(1), int(m.group(2))) if m else ("", -1)


def _extract_gpio_pin_name(value: str) -> str:
    m = re.search(r'\b(P[01]\.\d{1,2}|P[A-K]\d{1,2}|GPIO_?\d+|IO\d+)\b', value or '', re.I)
    return m.group(1).upper() if m else ""


def _norm_periph(func_name: str) -> tuple[str, str]:
    fn = func_name.strip()
    if not fn:
        return "", ""
    m = _RE_FUNC_SPLIT.match(fn)
    if not m:
        return fn.lower(), ""
    return m.group(1).lower(), (m.group(2) or "").lower()


def _guess_dir(fn: str, sig: str) -> str:
    f, s = fn.upper(), sig.upper()
    if any(k in s for k in ("RX", "POCI", "CTS", "IDX", "MISO")):
        return "in"
    if any(k in f for k in ("_RX", "_POCI", "_CTS", "_IDX", "_MISO")):
        return "in"
    if any(k in s for k in ("TX", "PICO", "RTS", "OUT", "MOSI")):
        return "out"
    if any(k in f for k in ("_TX", "_PICO", "_RTS", "_MOSI", "COMP")):
        return "out"
    if "CCP" in f or "PWM" in f or "OC" in s:
        return "out"
    if any(k in s for k in ("SCL", "SDA", "SCK", "CLK")):
        return "io"
    if any(k in f for k in ("ADC", "DAC", "COMP", "AIN", "AOUT")):
        return "analog"
    return "io"


def _clean_table_rows(tbl: list[list[object]]) -> list[list[str]]:
    rows = [[str(cell).strip() if cell else "" for cell in row] for row in tbl if row]
    while rows and re.search(r'continued', ' '.join(rows[0]), re.I):
        rows.pop(0)
    return rows


def _combine_table_headers(rows: list[list[str]], header_rows: int) -> list[str]:
    width = max((len(row) for row in rows[:header_rows]), default=0)
    headers: list[str] = []
    for ci in range(width):
        parts: list[str] = []
        for row in rows[:header_rows]:
            cell = row[ci].replace("\n", " ").strip() if ci < len(row) else ""
            if cell and cell not in parts:
                parts.append(cell)
        headers.append(" ".join(parts).strip())
    return headers


def _looks_like_pin_name(value: str) -> bool:
    return bool(_extract_gpio_pin_name(value))


def _looks_like_pin_number(value: str) -> bool:
    text = (value or '').strip().upper()
    return bool(_RE_BGA_COORD.match(text) or re.fullmatch(r'[\d\s/,-]+', text))


def _bga_coord_number(row_letters: str, col: str) -> int:
    row_num = 0
    for ch in row_letters.upper():
        row_num = row_num * 26 + (ord(ch) - 64)
    return row_num * 100 + int(col)


def _table_data_start(rows: list[list[str]], name_col: int) -> int:
    for idx, row in enumerate(rows):
        if name_col < len(row) and _looks_like_pin_name(row[name_col]):
            return idx
    return len(rows)


def _mux_index_from_header(header: str) -> int:
    am = re.search(r'AF(\d+)|ALT\s*(\d+)', header, re.I)
    if am:
        return int(am.group(1) or am.group(2))
    lm = re.match(r'\s*([A-I])(?:\b|\()', header, re.I)
    if lm:
        return ord(lm.group(1).upper()) - ord('A')
    return -1


def _generic_parse_pinmux_table(tbl: list[list[object]]) -> dict[str, list[PinMuxEntry]]:
    result: dict[str, list[PinMuxEntry]] = {}
    rows = _clean_table_rows(tbl)
    if len(rows) < 2:
        return result

    probe_headers = _combine_table_headers(rows, min(3, len(rows)))
    pin_col = -1
    for ci, header in enumerate(probe_headers):
        if re.search(r'PIN\s*NAME|GPIO|PORT\s*PIN|PAD\s*NAME|BALL\s*NAME|IO\s*NAME|I/O\s*PIN', header, re.I):
            pin_col = ci
            break
    if pin_col < 0:
        return result

    data_start = _table_data_start(rows, pin_col)
    if data_start >= len(rows):
        return result

    headers = _combine_table_headers(rows, data_start)
    func_cols: list[tuple[int, str]] = []
    for ci, header in enumerate(headers):
        if ci == pin_col:
            continue
        hu = header.upper()
        if not hu or re.search(r'SUPPLY|VDD|VSS|POWER|PIN\(|^PIN$', hu):
            continue
        if re.search(r'AF\d+|ALT\s*\d|FUNC|MUX|PERIPH|SIGNAL|ALTERNATE|SERCOM|TC\b|TCC|EIC|ADC|DAC|PTC|COM\b|CCL|GCLK|REF|AC\b', hu) or re.match(r'\s*[A-I](?:\b|\()', hu):
            func_cols.append((ci, hu))

    if not func_cols:
        return result

    for row in rows[data_start:]:
        if not row or len(row) <= pin_col:
            continue
        raw_pin = row[pin_col].strip().upper() if row[pin_col] else ""
        if not _looks_like_pin_name(raw_pin):
            continue
        pin_name = _extract_gpio_pin_name(raw_pin)
        if not pin_name:
            continue

        for ci, cname in func_cols:
            if ci >= len(row):
                continue
            cell = str(row[ci]).strip() if row[ci] else ""
            if not cell or cell in ("—", "-", "–", "Reserved"):
                continue
            af = _mux_index_from_header(cname)

            for fn in re.split(r'[,\n;]', cell):
                fn = fn.strip()
                if not fn or fn in ("—", "-", "–"):
                    continue
                fn_norm = fn.upper().replace('.', '_').replace('/', '_')
                p, s = _norm_periph(fn_norm)
                result.setdefault(pin_name, []).append(PinMuxEntry(
                    pin_name, af, af,
                    fn_norm, p, s,
                    _guess_dir(fn_norm, s)))

    return result


def _split_stm32_af_cell(cell: str) -> list[str]:
    tokens: list[str] = []
    compact_cell = re.sub(r'\s+', '', cell)
    for chunk in re.split(r'[,;]+', compact_cell):
        if not chunk or chunk in ("—", "-", "–"):
            continue
        if "/" not in chunk:
            # G0/G4/L4+/U5 data sheets name one USART pin USART1_RTS_DE_CK (or LPUART1_RTS_DE): it is any of
            # RTS, DE and CK, which CubeMX and the reference manual call USART1_RTS, USART1_DE and USART1_CK
            compound = re.match(r'^(\w*?U?S?ART\d*)_RTS_DE(_CK)?$', chunk, re.I)
            if compound:
                tokens.extend(f"{compound.group(1)}_{sig}" for sig in (["RTS", "DE", "CK"] if compound.group(2) else ["RTS", "DE"]))
                continue
            tokens.append(chunk)
            continue

        parts = [part.strip() for part in chunk.split("/") if part.strip()]
        if not parts:
            continue

        expanded = [parts[0]]
        prefix = parts[0].rsplit("_", 1)[0] if "_" in parts[0] else ""
        for part in parts[1:]:
            if "_" in part or not prefix:
                expanded.append(part)
            else:
                expanded.append(f"{prefix}_{part}")
        tokens.extend(expanded)
    return tokens


def _decode_stm32_package_label(header: str) -> str | None:
    normalized = header.upper().replace("_", "").replace("-", "").replace(" ", "")
    if not normalized or normalized.startswith("SPMS"):
        return None

    for key, real in _PKG_DECODE.items():
        if key not in normalized:
            continue
        nums = re.findall(r'\d+', normalized)
        if nums:
            count_text = max(nums, key=len)
            # pdfplumber can return STM32 table headers in visual order
            # (for example ``)2(671AGBFU`` for ``UFBGA176(2)``).  Only
            # reverse the digits when the *package marker* is also reversed;
            # otherwise normal headers such as ``UFBGA176(2)`` would become
            # the bogus package ``UFBGA671``.
            if key != real:
                count_text = count_text[::-1]
            count = int(count_text)
            return f"{real}{count}"
        return real
    return None


def _package_name_from_header(header: str, page_text: str, fallback: str) -> str:
    cleaned = re.sub(r'PIN\s*\(?\d*\)?', '', header, flags=re.I)
    cleaned = re.sub(r'[^A-Za-z0-9]+', '', cleaned).upper()
    if cleaned and re.search(r'[A-Z]', cleaned):
        return cleaned
    pm = _RE_PKG_TYPE.search(page_text)
    if pm:
        return f"{pm.group(1).upper()}{pm.group(2)}"
    return fallback


def _package_pin_count(name: str, pins: list[PackagePin]) -> int:
    if _RE_PKG_TYPE.search(name) or _RE_PKG_NxPIN.search(name):
        m = re.search(r'(\d+)', name)
        if m:
            return int(m.group(1))
    return len(pins)


def _is_reasonable_package_pin(name: str) -> bool:
    cleaned = (name or '').strip().upper()
    if not cleaned or ' ' in cleaned:
        return False
    if _looks_like_pin_name(cleaned):
        return True
    return _classify(cleaned) in {"power", "ground", "special"}


def _rename_fallback_packages(packages: list[PackageInfo]) -> list[PackageInfo]:
    counts: dict[int, int] = {}
    renamed: list[PackageInfo] = []
    for pkg in packages:
        if not pkg.name.startswith("PKG_p"):
            renamed.append(pkg)
            continue

        counts[pkg.pin_count] = counts.get(pkg.pin_count, 0) + 1
        suffix = "" if counts[pkg.pin_count] == 1 else f"_{counts[pkg.pin_count]}"
        renamed.append(PackageInfo(f"PACKAGE{pkg.pin_count}{suffix}", pkg.pin_count, pkg.pins))
    return renamed


def _finalize_packages(raw: dict[str, list[PackagePin]]) -> list[PackageInfo]:
    packages: list[PackageInfo] = []
    for name, pins in raw.items():
        seen: set[int] = set()
        uniq: list[PackagePin] = []
        for pin in pins:
            if pin.number not in seen:
                seen.add(pin.number)
                uniq.append(pin)
        uniq.sort(key=lambda pin: pin.number)
        if not uniq:
            continue

        valid_pin_names = sum(1 for pin in uniq if _is_reasonable_package_pin(pin.name))
        if valid_pin_names < max(4, len(uniq) // 2):
            continue

        packages.append(PackageInfo(name, _package_pin_count(name, uniq), uniq))

    named = [pkg for pkg in packages if not pkg.name.startswith("PKG_p")]
    named_sets = [set(pin.name for pin in pkg.pins) for pkg in named]
    filtered: list[PackageInfo] = []
    for pkg in packages:
        if pkg.name.startswith("PKG_p"):
            pkg_set = set(pin.name for pin in pkg.pins)
            for named_pkg, named_set in zip(named, named_sets):
                if not pkg_set or not named_set:
                    continue
                overlap = len(pkg_set & named_set) / min(len(pkg_set), len(named_set))
                if pkg_set.issubset(named_set) or (
                    overlap >= 0.85 and abs(len(pkg_set) - len(named_set)) <= 8
                ):
                    break
            else:
                filtered.append(pkg)
                continue
            continue
        filtered.append(pkg)

    filtered = _rename_fallback_packages(filtered)
    filtered.sort(key=lambda pkg: (pkg.pin_count, pkg.name))
    return filtered


def _generic_parse_package_table(tbl: list[list[object]], page_text: str, fallback: str) -> dict[str, list[PackagePin]]:
    rows = _clean_table_rows(tbl)
    if len(rows) < 2:
        return {}

    probe_headers = _combine_table_headers(rows, min(3, len(rows)))
    name_col = -1
    for ci, header in enumerate(probe_headers):
        if re.search(r'PIN\s*NAME|SIGNAL|NAME|GPIO|PAD|FUNCTION|I/O\s*PIN', header, re.I):
            name_col = ci
            break
    if name_col < 0:
        return {}

    data_start = _table_data_start(rows, name_col)
    if data_start >= len(rows):
        return {}

    headers = _combine_table_headers(rows, data_start)
    pin_cols = [
        ci for ci in range(name_col)
        if any(ci < len(row) and _looks_like_pin_number(row[ci]) for row in rows[data_start:data_start + 8])
    ]
    if not pin_cols:
        return {}

    packages: dict[str, list[PackagePin]] = {}
    for ci in pin_cols:
        header = headers[ci] if ci < len(headers) else ""
        pkg_name = _package_name_from_header(header, page_text, f"{fallback}_{ci}")
        for row in rows[data_start:]:
            if len(row) <= max(ci, name_col):
                continue
            ns = row[ci].strip() if row[ci] else ""
            nm = row[name_col].strip().upper() if row[name_col] else ""
            pin_name = _extract_gpio_pin_name(nm)
            if not ns or not pin_name:
                continue
            bm = _RE_BGA_COORD.match(ns.upper())
            if bm:
                pnum = _bga_coord_number(bm.group(1), bm.group(2))
            else:
                digits = re.sub(r'[^\d]', '', ns)
                if not digits:
                    continue
                pnum = int(digits)
            port, gn = _port_gpio(pin_name)
            packages.setdefault(pkg_name, []).append(
                PackagePin(pnum, pin_name, port, gn, _classify(pin_name)))

    return packages


# ──────────────────── speed: batch page text ─────────────────────────

def _extract_all_text(
    pdf: pdfplumber.PDF,
    max_workers: int = 1,
    pdf_path: str | None = None,
) -> list[str]:
    """Extract page text with a fast CLI path and a portable fallback.

    ``pdfplumber`` is excellent for the table extraction used later in this
    parser, but extracting text from every page of a 300-500 page reference
    manual can take minutes.  When Poppler's ``pdftotext`` is installed, use
    it only for the page-selection text pass; table extraction still goes
    through pdfplumber.  This keeps the parser portable while making large ST
    manuals practical in desktop/CI environments that provide Poppler.
    """
    n = len(pdf.pages)
    if pdf_path:
        executable = shutil.which("pdftotext")
        if executable:
            try:
                result = subprocess.run(
                    [executable, "-layout", str(pdf_path), "-"],
                    check=True,
                    capture_output=True,
                    text=True,
                    errors="replace",
                    timeout=90,
                )
                pages = result.stdout.split("\f")
                if pages and not pages[-1].strip():
                    pages.pop()
                if len(pages) < n:
                    pages.extend([""] * (n - len(pages)))
                return pages[:n]
            except (OSError, subprocess.SubprocessError) as exc:
                log.warning("pdftotext fast path failed, falling back to pdfplumber: %s", exc)

    # pdfplumber is NOT thread-safe (shared internal state), so use sequential
    # extraction with per-page error handling as the universal fallback.
    texts: list[str] = [""] * n
    for idx in range(n):
        try:
            texts[idx] = pdf.pages[idx].extract_text() or ""
        except Exception as exc:
            log.warning("Page %d text extraction failed: %s", idx + 1, exc)
            texts[idx] = ""
    return texts

def _extract_front_text(pdf: pdfplumber.PDF, pages: int = 12) -> list[str]:
    texts: list[str] = []
    for page in pdf.pages[:min(pages, len(pdf.pages))]:
        try:
            texts.append(page.extract_text() or "")
        except Exception:
            texts.append("")
    return texts


def _extract_nordic_text(pdf: pdfplumber.PDF, front_texts: list[str]) -> list[str]:
    texts = [""] * len(pdf.pages)
    for idx, text in enumerate(front_texts[:len(texts)]):
        texts[idx] = text

    start = max(len(front_texts), int(len(pdf.pages) * 0.90))
    found_pin_assignments = False
    pages_after_pin_assignments = 0

    for idx in range(start, len(pdf.pages)):
        try:
            text = pdf.pages[idx].extract_text() or ""
        except Exception:
            text = ""
        texts[idx] = text

        if re.search(r'\b7\.1\s+Pin\s+assignments\b', text, re.I):
            found_pin_assignments = True
        elif found_pin_assignments:
            pages_after_pin_assignments += 1
            if pages_after_pin_assignments > 40 or re.search(r'\b7\.[23]\s+', text, re.I):
                break

    return texts


def _pages_matching(texts: list[str], pattern: re.Pattern) -> list[int]:
    """Return 0-based page indices whose text matches *pattern*."""
    return [i for i, t in enumerate(texts) if pattern.search(t)]


# ─────────────────── vendor auto-detection ───────────────────────────

def _detect_vendor(texts: list[str]) -> str:
    sample = "\n".join(texts[:6]).upper()
    for vendor, pat in _VENDOR_PATTERNS:
        if pat.search(sample):
            return vendor
    kw = {
        "st": "STMICROELECTRONICS", "nxp": "NXP SEMICONDUCTORS",
        "nordic": "NORDIC SEMICONDUCTOR", "microchip": "MICROCHIP TECHNOLOGY",
        "infineon": "INFINEON TECHNOLOGIES", "renesas": "RENESAS ELECTRONICS",
        "espressif": "ESPRESSIF SYSTEMS", "silabs": "SILICON LABORATORIES",
        "gigadevice": "GIGADEVICE", "wch": "NANJING QINHENG",
        "nuvoton": "NUVOTON", "bouffalo": "BOUFFALO",
        "hpmicro": "HPMICRO", "puya": "PUYA SEMICONDUCTOR",
        "artery": "ARTERY TECHNOLOGY", "mindmotion": "MINDMOTION",
        "luat": "LUAT",
    }
    for v, kword in kw.items():
        if kword in sample:
            return v
    return "unknown"


# ────────────── generic device-summary extraction ────────────────────

def _extract_summary(texts: list[str], vendor: str) -> DeviceSummary:
    """Generic device-summary extractor — works across many vendors."""
    summary = DeviceSummary(vendor=vendor)
    scan = "\n".join(texts[:12])

    # SOC name
    for _, pat in _VENDOR_PATTERNS:
        m = pat.search(scan)
        if m:
            summary.soc = m.group(0).upper()
            break

    # Flash (KB or MB)
    for pat in [
        r'(?:up\s+to\s+)?(\d+)\s*[-]?\s*(?:MB|Mbyte)\s+(?:of\s+)?(?:Flash|program|code)',
        r'(?:up\s+to\s+)?(\d+)\s*[-]?\s*(?:KB|Kbyte|KiB)\s+(?:of\s+)?(?:Flash|program|code)',
        r'Flash\s*(?:Memory|ROM)?[:\s]+(?:up\s+to\s+)?(\d+)\s*[-]?\s*(?:KB|MB)',
        r'(\d+)\s*[-]?\s*(?:KB|Kbyte)\s+Flash',
    ]:
        m = re.search(pat, scan, re.I)
        if m:
            v = int(m.group(1))
            # check if the unit in the matched text is MB
            matched_text = m.group(0).upper()
            if "MB" in matched_text or "MBYTE" in matched_text:
                v *= 1024
            summary.flash_size_kb = v
            break

    # SRAM (KB or MB).  Datasheets commonly mention small retention/backup
    # SRAM before the main SRAM figure (STM32F427 is a representative case:
    # 4 KiB backup SRAM and up to 256 KiB main SRAM).  Picking the first match
    # therefore silently under-reports memory.  Collect every plausible match,
    # prefer non-backup contexts, and select the largest main-memory candidate.
    sram_patterns = [
        r'(\d+)\s*[-]?\s*(KB|Kbytes?|KiB)\s+(?:of\s+)?(?:SRAM|RAM|data\s+memory)',
        r'(?:SRAM|RAM)[:\s]+(?:up\s+to\s+)?(\d+)\s*[-]?\s*(KB|MB|Kbytes?|Mbytes?)',
        r'(\d+)\s*[-]?\s*(MB|Mbytes?)\s+(?:of\s+)?(?:SRAM|RAM)',
        r'(\d+)\s*[-]?\s*(KB|Kbytes?|KiB)\s+(?:of\s+)?backup\s+(?:SRAM|RAM)',
    ]
    main_sram: list[int] = []
    backup_sram: list[int] = []
    for pat in sram_patterns:
        for m in re.finditer(pat, scan, re.I):
            value = int(m.group(1))
            unit = m.group(2).upper()
            if unit.startswith("MB") and value < 32:
                value *= 1024
            context = scan[max(0, m.start() - 48): min(len(scan), m.end() + 48)].lower()
            if "backup" in context or "retention" in context:
                backup_sram.append(value)
            else:
                main_sram.append(value)
    if main_sram:
        summary.sram_size_kb = max(main_sram)
    elif backup_sram:
        # Some low-power MCUs only describe retention SRAM.  Preserve the old
        # best-effort behavior when no main-memory candidate exists.
        summary.sram_size_kb = max(backup_sram)

    # Clock (MHz) — prefer qualified "up to N MHz CPU/system"
    for pat in [
        r'(?:up\s+to\s+)?(\d+)\s*[-]?\s*MHz\s+(?:Arm|CPU|system|core|clock|frequency)',
        r'(?:CPU|System|Core|Arm)\s*(?:Frequency|Speed|Clock)?[:\s]+(?:up\s+to\s+)?(\d+)\s*MHz',
        r'(?:frequency|freq|clock)\s+(?:up\s+to\s+)(\d+)\s*MHz',
    ]:
        m = re.search(pat, scan, re.I)
        if m:
            val = int(m.group(1) if m.group(1) else m.group(2))
            summary.clock_hz = val * 1_000_000
            break
    if not summary.clock_hz:
        for m in re.finditer(r'(\d+)\s*[-]?\s*MHz', scan, re.I):
            v = int(m.group(1))
            if 16 <= v <= 1200:
                summary.clock_hz = v * 1_000_000
                break

    return summary


# ═══════════════════════════════════════════════════════════════════════
#  TI MSPM0 parsing
# ═══════════════════════════════════════════════════════════════════════

def _ti_find_pincm(pdf: pdfplumber.PDF, texts: list[str]) -> list[list[list[str]]]:
    pages = _pages_matching(texts,
        re.compile(r'PINCM|Pin\s*Attributes|Pin\s*Function|Digital\s*I/O\s*Features', re.I))
    tables: list[list[list[str]]] = []
    for idx in pages:
        for tbl in pdf.pages[idx].extract_tables():
            if not tbl or len(tbl) < 2:
                continue
            hdr = " ".join(str(c) for c in tbl[0] if c).upper()
            if "PINCM" in hdr or ("PIN" in hdr and "FUNCTION" in hdr):
                tables.append(tbl)
    return tables


def _ti_iomux_tables(pdf: pdfplumber.PDF, texts: list[str]) -> tuple[list[PackageInfo], dict[str, list[PinMuxEntry]]]:
    """Newer MSPM0 data sheets (MSPM0C110x, 2023 on): "Pin Attributes" with one row per signal.

    Columns: one per package, headed by TI's package code ("RUK PIN", "DGS20 PIN"), then "PIN NAME/IOMUX REG/
    IOMUX ADDR" (``PA0\nPINCM1\n0x40428000``), "SIGNAL NAME", "IOMUX PF" and the types. A pin's first row has its
    package pin numbers and name; the rows below it (empty pin cells) are its other functions. The packages are
    named as SysConfig names them (WQFN-20) from the data sheet's "RUK (WQFN, 20)" list.
    """
    joined = "\n".join(texts)
    kinds = {m.group(1).upper(): (m.group(2).upper(), int(m.group(3)))
             for m in re.finditer(r'\b([A-Z]{2,4}\d{0,2})\s*\(\s*([A-Z]+)\s*,\s*(\d+)\s*\)', joined)}
    pages = _pages_matching(texts, re.compile(r'Pin\s*Attributes|IOMUX', re.I))
    by_code: dict[str, dict[int, PackagePin]] = {}
    mux: dict[str, list[PinMuxEntry]] = {}
    clean = lambda c: re.sub(r'\s+', ' ', str(c or '')).strip()
    for idx in pages:
        for tbl in pdf.pages[idx].extract_tables():
            if not tbl or len(tbl) < 2:
                continue
            head = [clean(c).upper() for c in tbl[0]]
            name_col = next((i for i, h in enumerate(head) if 'PIN NAME' in h and 'IOMUX' in h), -1)
            signal_col = next((i for i, h in enumerate(head) if h.startswith('SIGNAL NAME')), -1)
            pf_col = next((i for i, h in enumerate(head) if 'PF' in h.split()), -1)
            if min(name_col, signal_col, pf_col) < 0:
                continue
            pkg_cols = {m.group(1): i for i, h in enumerate(head) if (m := re.match(r'^([A-Z]{2,4}\d{0,2}) PIN$', h))}
            pin = ''
            pincm = -1
            for row in tbl[1:]:
                cells = list(row) + [None] * (len(head) - len(row))
                first = str(cells[name_col] or '').strip()
                if first:
                    pin = re.sub(r'\s+', '', first.split('\n')[0]).upper()
                    cm = re.search(r'PINCM\s*(\d+)', first, re.I)
                    pincm = int(cm.group(1)) if cm else -1
                    port, gnum = _port_gpio(pin)
                    for code, col in pkg_cols.items():
                        number = clean(cells[col])
                        ball = re.match(r'^([A-Z])(\d+)$', number)
                        if ball:
                            n = (ord(ball.group(1)) - 64) * 100 + int(ball.group(2))
                        elif number.isdigit():
                            n = int(number)
                        else:
                            continue
                        by_code.setdefault(code, {}).setdefault(n, PackagePin(n, pin, port, gnum, _classify(pin)))
                if not pin or not _RE_TI_PIN.match(pin):
                    continue
                signal = clean(cells[signal_col]).upper()
                pf = re.findall(r'\d+', clean(cells[pf_col]))
                if not signal or not pf:
                    continue
                fid = int(pf[-1])
                port, gnum = _port_gpio(pin)
                if signal == pin:
                    entry = PinMuxEntry(pin, pincm, fid, f"GPIO{port}{gnum}", f"gpio{port.lower()}", str(gnum), "io")
                else:
                    # SysConfig's names (what projects and mspm0_pinmux.json use): SWDIO -> DEBUGSS_SWDIO,
                    # TIMA0_C2 -> TIMA0_CCP2, TIMA0_C2N -> TIMA0_CCP2_CMPL
                    signal = re.sub(r'^(SWCLK|SWDIO)$', r'DEBUGSS_\1', signal)
                    signal = re.sub(r'^(TIM[AG]\d+)_C(\d+)(N?)$', lambda m: f"{m.group(1)}_CCP{m.group(2)}{'_CMPL' if m.group(3) else ''}", signal)
                    p, s2 = _norm_periph(signal)
                    analog = 'NON-IOMUX' in clean(cells[pf_col]).upper()
                    entry = PinMuxEntry(pin, pincm, fid, signal.replace('.', '_'), p, s2, 'analog' if analog else _guess_dir(signal, s2))
                if not any(e.function_name == entry.function_name and e.function_id == entry.function_id for e in mux.get(pin, [])):
                    mux.setdefault(pin, []).append(entry)
    packages = []
    for code, pins in by_code.items():
        kind, count = kinds.get(code, (code, len(pins)))
        packages.append(PackageInfo(f"{kind}-{count}", count, sorted(pins.values(), key=lambda x: x.number)))
    return packages, mux


def _ti_parse_pincm(tables: list[list[list[str]]]) -> dict[str, list[PinMuxEntry]]:
    result: dict[str, list[PinMuxEntry]] = {}
    for tbl in tables:
        if len(tbl) < 2:
            continue
        header = [str(c).strip() if c else "" for c in tbl[0]]
        hu = [h.upper() for h in header]
        name_col = pincm_col = -1
        func_cols: list[tuple[int, int]] = []
        for ci, h in enumerate(hu):
            if re.search(r'PIN\s*NAME|SIGNAL\s*NAME|NAME', h) and name_col < 0:
                name_col = ci
            elif "PINCM" in h:
                pincm_col = ci
            else:
                m2 = re.search(r'FUNCTION\s*(\d+)|^F(\d+)$', h.strip())
                if m2:
                    func_cols.append((ci, int(m2.group(1) or m2.group(2))))
        if name_col < 0 or pincm_col < 0:
            continue
        if not func_cols:
            start = max(name_col, pincm_col) + 1
            func_cols = [(ci, ci - start) for ci in range(start, len(header))]

        for row in tbl[1:]:
            if not row or len(row) <= max(name_col, pincm_col):
                continue
            pn = str(row[name_col]).strip().upper() if row[name_col] else ""
            ps = str(row[pincm_col]).strip() if row[pincm_col] else ""
            if not pn or not _RE_TI_PIN.match(pn):
                continue
            try:
                pincm = int(re.sub(r'[^\d]', '', ps))
            except (ValueError, TypeError):
                continue
            port, gnum = _port_gpio(pn)
            gperiph = f"gpio{port.lower()}" if port else "gpio"
            for ci, fid in func_cols:
                if ci >= len(row):
                    continue
                cell = str(row[ci]).strip() if row[ci] else ""
                if not cell or cell in ("—", "-", "–"):
                    continue
                for fn in re.split(r'[,\n/]', cell):
                    fn = fn.strip()
                    if not fn or fn in ("—", "-", "–"):
                        continue
                    if fn.upper().startswith("GPIO"):
                        result.setdefault(pn, []).append(PinMuxEntry(
                            pn, pincm, fid, f"GPIO{port}{gnum}",
                            gperiph, str(gnum), "io"))
                    else:
                        p, s = _norm_periph(fn)
                        result.setdefault(pn, []).append(PinMuxEntry(
                            pn, pincm, fid,
                            fn.upper().replace(".", "_"), p, s,
                            _guess_dir(fn, s)))
    return result


def _ti_find_packages(pdf: pdfplumber.PDF, texts: list[str]) -> dict[str, list[list[str]]]:
    pages = _pages_matching(texts,
        re.compile(r'Signal\s*Descriptions?|Pin\s*Diagram|Pin\s*(Out|Assignment)|'
                   r'Package\s*Pin|Terminal\s*Functions', re.I))
    raw: dict[str, list[list[str]]] = {}
    for idx in pages:
        for tbl in pdf.pages[idx].extract_tables():
            if not tbl or len(tbl) < 2:
                continue
            header = [str(c).strip() if c else "" for c in tbl[0]]
            pkg_cols: dict[str, int] = {}
            name_col = -1
            for ci, h in enumerate(header):
                hup = h.upper().strip()
                m2 = _RE_PKG_NxPIN.search(hup)
                if m2:
                    pkg_cols[f"{m2.group(2).upper()}-{m2.group(1)}"] = ci
                if re.search(r'SIGNAL|PIN\s*NAME|NAME|FUNCTION', hup):
                    name_col = ci
            if not pkg_cols:
                for ci, h in enumerate(header):
                    if h.upper().strip() in ("PIN", "PIN NO", "PIN NO.", "PIN NUMBER", "#"):
                        pm = _RE_PKG_NxPIN.search(texts[idx])
                        if pm:
                            pkg_cols[f"{pm.group(2).upper()}-{pm.group(1)}"] = ci
            if pkg_cols and name_col >= 0:
                for pn, pc in pkg_cols.items():
                    for row in tbl[1:]:
                        if len(row) > max(pc, name_col):
                            ns = str(row[pc]).strip() if row[pc] else ""
                            nm = str(row[name_col]).strip() if row[name_col] else ""
                            if ns and nm:
                                raw.setdefault(pn, []).append([ns, nm])
    return raw


def _ti_build_packages(raw: dict[str, list[list[str]]]) -> list[PackageInfo]:
    pkgs: list[PackageInfo] = []
    for name, rows in raw.items():
        m = re.search(r'(\d+)', name)
        cnt = int(m.group(1)) if m else 0
        pins: list[PackagePin] = []
        for r in rows:
            if len(r) < 2:
                continue
            pname = re.sub(r'\s+', '', r[1]).upper()
            try:
                pnum = int(re.sub(r'[^\d]', '', r[0]))
            except (ValueError, TypeError):
                continue
            port, gn = _port_gpio(pname)
            pins.append(PackagePin(pnum, pname, port, gn, _classify(pname)))
        pins.sort(key=lambda p: p.number)
        pkgs.append(PackageInfo(name, cnt or len(pins), pins))
    return pkgs


def _ti_text_fallback_mux(texts: list[str]) -> dict[str, list[PinMuxEntry]]:
    result: dict[str, list[PinMuxEntry]] = {}
    pat = re.compile(r'(P[AB]\d+)\s+(\d+)\s+(.*)', re.I)
    in_tbl = False
    for txt in texts:
        for line in txt.split('\n'):
            line = line.strip()
            if re.search(r'PINCM|Pin\s*Name.*Function', line, re.I):
                in_tbl = True
                continue
            if not in_tbl:
                continue
            if not line or re.match(r'^(Table|Note|Copyright|\d+\s+of\s+\d+)', line, re.I):
                if result:
                    in_tbl = False
                continue
            m = pat.match(line)
            if not m:
                continue
            pn = m.group(1).upper()
            pincm = int(m.group(2))
            port, gnum = _port_gpio(pn)
            gp = f"gpio{port.lower()}" if port else "gpio"
            for fid, fn in enumerate(re.split(r'\s{2,}|\t', m.group(3))):
                fn = fn.strip()
                if not fn or fn in ("—", "-", "–", "N/A"):
                    continue
                if fn.upper().startswith("GPIO"):
                    result.setdefault(pn, []).append(PinMuxEntry(
                        pn, pincm, fid, f"GPIO{port}{gnum}", gp, str(gnum), "io"))
                elif fn.upper() not in ("ANALOG", "ANA"):
                    p, s = _norm_periph(fn)
                    result.setdefault(pn, []).append(PinMuxEntry(
                        pn, pincm, fid, fn.upper().replace(".", "_"), p, s, _guess_dir(fn, s)))
    return result


# ═══════════════════════════════════════════════════════════════════════
#  STM32 parsing (also works for GD32, AT32, PY32, MM32 clones)
# ═══════════════════════════════════════════════════════════════════════

def _stm32_find_af_tables(pdf: pdfplumber.PDF, texts: list[str]) -> list[list[list[str]]]:
    """Locate AF0-AF15 alternate-function tables (fast pre-filter)."""
    pages = _pages_matching(texts, re.compile(r'\bAF\d+\b'))
    tables: list[list[list[str]]] = []
    for idx in pages:
        for tbl in pdf.pages[idx].extract_tables():
            if not tbl or len(tbl) < 3:
                continue
            hdr = [str(c).strip() if c else "" for c in tbl[0]]
            hdr_up = " ".join(hdr).upper()
            if "PORT" not in hdr_up:
                continue
            af_count = sum(1 for h in hdr if re.match(r'^AF\d+$', h.strip(), re.I))
            if af_count >= 2:
                tables.append(tbl)
    return tables


def _stm32_parse_af(tables: list[list[list[str]]]) -> dict[str, list[PinMuxEntry]]:
    result: dict[str, list[PinMuxEntry]] = {}
    for tbl in tables:
        if len(tbl) < 3:
            continue
        hdr = [str(c).strip() if c else "" for c in tbl[0]]
        af_map: list[tuple[int, int]] = []
        for ci, h in enumerate(hdr):
            m2 = re.match(r'^AF(\d+)$', h.strip(), re.I)
            if m2:
                af_map.append((ci, int(m2.group(1))))
        if not af_map:
            continue
        # The pin name is in the column before AF0: column 1 in F4-style tables (Port | pin | AF0..), column 0 in
        # G0/G4/U5 ones (Port | AF0..). Rows that are no pin (a peripheral sub-header, a repeated header) are skipped.
        first_af = min(ci for ci, _ in af_map)
        pin_cols = [ci for ci in range(first_af - 1, -1, -1)]
        for row in tbl[1:]:
            if not row:
                continue
            raw_pin = ""
            for ci in pin_cols:
                if ci < len(row) and row[ci] and _RE_GPIO_PIN.match(str(row[ci]).strip().upper()):
                    raw_pin = str(row[ci]).strip().upper()
                    break
            if not raw_pin:
                continue
            port, gnum = _port_gpio(raw_pin)
            for ci, af in af_map:
                if ci >= len(row):
                    continue
                cell = str(row[ci]).strip() if row[ci] else ""
                if not cell or cell in ("—", "-", "–"):
                    continue
                for fn in _split_stm32_af_cell(cell):
                    p, s = _norm_periph(fn)
                    result.setdefault(raw_pin, []).append(PinMuxEntry(
                        raw_pin, af, af,
                        fn.upper().replace(".", "_"), p, s, _guess_dir(fn, s)))
            # GPIO always available
            result.setdefault(raw_pin, []).append(PinMuxEntry(
                raw_pin, -1, -1,
                f"GPIO{port}{gnum}",
                f"gpio{port.lower()}", str(gnum), "io"))
    return result


def _stm32_find_pindef(pdf: pdfplumber.PDF, texts: list[str]) -> list[list[list[str]]]:
    """Locate the wide 'pin definitions' table (Table 16 style)."""
    pages = _pages_matching(texts,
        re.compile(r'Pin\s*Number|pin\s+definitions?|Pin\s*name.*function\s*after\s*reset', re.I))
    tables: list[list[list[str]]] = []
    active = False
    for idx in sorted(set(pages)):
        for tbl in pdf.pages[idx].extract_tables():
            if not tbl or len(tbl) < 2:
                continue
            hdr = " ".join(str(c) for c in tbl[0] if c).upper()
            if "PIN NUMBER" in hdr:
                active = True
                tables.append(tbl)
                continue
            if active and len(tbl) > 2:
                sub = " ".join(str(c) for c in tbl[1] if c).upper()
                if any(k in sub for k in ("LQFP", "UFBGA", "WLCSP", "QFP", "BGA",
                                           "PFQL", "AGBFU", "PSCLW", "ALTERNATE")):
                    tables.append(tbl)
                elif "PIN NUMBER" in hdr:
                    tables.append(tbl)
                else:
                    active = False
    return tables


def _stm32_parse_pindef(tables: list[list[list[str]]]) -> tuple[list[PackageInfo], dict[str, list[PinMuxEntry]]]:
    pkg_pins: dict[str, list[PackagePin]] = {}
    extra_mux: dict[str, list[PinMuxEntry]] = {}

    for tbl in tables:
        if len(tbl) < 3:
            continue
        header = [str(c).strip() if c else "" for c in tbl[0]]
        sub = [str(c).strip() if c else "" for c in tbl[1]]

        name_col = alt_col = addl_col = -1
        for ci, h in enumerate(header):
            if h and re.search(r'Pin\s*name', h, re.I):
                name_col = ci
        for ci, s in enumerate(sub):
            su = s.upper() if s else ""
            if "ALTERNATE" in su:
                alt_col = ci
            elif "ADDITIONAL" in su:
                addl_col = ci
        if name_col < 0 and len(header) >= 18:
            name_col, alt_col, addl_col = 12, 16, 17
        if name_col < 0:
            continue

        pkg_col: dict[str, int] = {}
        for ci, s in enumerate(sub):
            if ci >= name_col:
                break
            if not s:
                continue
            label = _decode_stm32_package_label(s)
            if label and label not in pkg_col:
                pkg_col[label] = ci

        for row in tbl[2:]:
            if not row or len(row) <= name_col:
                continue
            raw = str(row[name_col]).strip() if row[name_col] else ""
            if not raw:
                continue
            clean = re.sub(r'\s+', ' ', raw)
            m2 = re.search(r'(P[A-I]\d+)', clean, re.I)
            pin_name = m2.group(1).upper() if m2 else re.sub(r'\(.*?\)', '', clean).split()[0].upper().rstrip("-")
            kind = _classify(pin_name)
            port, gn = _port_gpio(pin_name)

            for pkg, ci in pkg_col.items():
                if ci >= len(row):
                    continue
                cell = str(row[ci]).strip() if row[ci] else ""
                if not cell or cell in ("-", "–"):
                    continue
                bm = _RE_BGA_COORD.match(cell.upper())
                if bm:
                    pnum = _bga_coord_number(bm.group(1), bm.group(2))
                else:
                    try:
                        pnum = int(re.sub(r'[^\d]', '', cell))
                    except (ValueError, TypeError):
                        continue
                if pnum > 0:
                    pkg_pins.setdefault(pkg, []).append(
                        PackagePin(pnum, pin_name, port, gn, kind))

            if alt_col >= 0 and alt_col < len(row):
                at = str(row[alt_col]).strip() if row[alt_col] else ""
                if at and at not in ("-", "–", "—"):
                    # PDF table extraction may wrap a single alternate function
                    # after an underscore, e.g. ``TIM1_\nCH3N`` or
                    # ``RTC_\nREFIN``.  Join those continuations before treating
                    # remaining newlines as separators, then reuse the AF-cell
                    # splitter so slash aliases are expanded consistently.
                    normalized_at = re.sub(r'_\s*\n\s*', '_', at)
                    normalized_at = re.sub(r'\s*\n\s*', ',', normalized_at)
                    for fn in _split_stm32_af_cell(normalized_at):
                        fn = re.sub(r'\s+', '_', fn.strip())
                        if not fn or fn in ("-", "–", "—"):
                            continue
                        p, s = _norm_periph(fn)
                        extra_mux.setdefault(pin_name, []).append(PinMuxEntry(
                            pin_name, -1, -1, fn.upper(), p, s, _guess_dir(fn, s)))

    pkgs: list[PackageInfo] = []
    for name, pins in pkg_pins.items():
        seen: set[int] = set()
        uniq: list[PackagePin] = []
        for p in pins:
            if p.number not in seen:
                seen.add(p.number)
                uniq.append(p)
        uniq.sort(key=lambda p: p.number)
        m2 = re.search(r'(\d+)', name)
        pkgs.append(PackageInfo(name, int(m2.group(1)) if m2 else len(uniq), uniq))
    pkgs.sort(key=lambda p: p.pin_count)
    return pkgs, extra_mux


# ═══════════════════════════════════════════════════════════════════════
#  Generic / NXP / Microchip / Nordic / Renesas / Infineon / Espressif
#  → universal table-scanner heuristic
# ═══════════════════════════════════════════════════════════════════════

def _generic_find_pinmux(pdf: pdfplumber.PDF, texts: list[str]) -> dict[str, list[PinMuxEntry]]:
    """
    Universal heuristic pin-mux extractor.
    Works for NXP (LPC, i.MX RT), Microchip (SAM), Nordic (nRF),
    Infineon, Renesas, Espressif, Silicon Labs, etc.
    """
    result: dict[str, list[PinMuxEntry]] = {}

    pages = _pages_matching(texts, re.compile(
        r'alternate\s+function|pin\s*mux|pin\s*function|signal\s*mux|'
        r'GPIO\s*Mapping|GPIO\s*alternate|'
        r'Pin\s*Name\s.*Function|Port\s*Pin\s*Function|'
        r'IO_MUX|IOMUX|PINMUX|AFR|'
        r'\bAF\d+\b|I/O\s+Multiplex|Pin\s+Multiplexing',
        re.I))

    for idx in pages:
        try:
            page_tables = pdf.pages[idx].extract_tables()
        except Exception:
            continue
        for tbl in page_tables:
            parsed = _generic_parse_pinmux_table(tbl)
            for pin_name, entries in parsed.items():
                result.setdefault(pin_name, []).extend(entries)

    return result


def _generic_find_packages(pdf: pdfplumber.PDF, texts: list[str]) -> list[PackageInfo]:
    """Universal package extractor."""
    pages = _pages_matching(texts, re.compile(
        r'pin\s*(out|diagram|assignment|description|definition)|'
        r'ball\s*map|signal\s*description|package\s*pin|'
        r'terminal\s*function|pin\s*configuration|'
        r'i/o\s+multiplexing|multiplexed\s+signals',
        re.I))

    raw: dict[str, list[PackagePin]] = {}
    for idx in pages:
        text = texts[idx]
        try:
            page_tables = pdf.pages[idx].extract_tables()
        except Exception:
            continue
        for tbl in page_tables:
            parsed = _generic_parse_package_table(tbl, text, f"PKG_p{idx+1}")
            for pkg_name, pins in parsed.items():
                raw.setdefault(pkg_name, []).extend(pins)

    return _finalize_packages(raw)


# ═══════════════════════════════════════════════════════════════════════
#  Vendor-specific parse pipelines
# ═══════════════════════════════════════════════════════════════════════

def _nordic_package_from_heading(text: str, current: str | None) -> str | None:
    if re.search(r'\bLeft\s+side\s+of\s+the\s+chip\b', text, re.I):
        return "QFN48"
    m = re.search(r'\b(aQFN\s*73|QFN\s*48|WLCSP)\s+(?:ball|pin)\s+assignments', text, re.I)
    if m:
        return re.sub(r'\s+', '', m.group(1)).upper()
    return current


def _nordic_pin_number(pin_cell: str) -> int:
    text = pin_cell.strip()
    bm = _RE_BGA_COORD.match(text.upper())
    if bm:
        return _bga_coord_number(bm.group(1), bm.group(2))
    if re.fullmatch(r'\d+', text):
        return int(text)
    if re.search(r'die\s+pad', text, re.I):
        return 0
    return -1


def _nordic_pin_name(name_cell: str) -> str:
    gpio = _extract_gpio_pin_name(name_cell)
    if gpio:
        return gpio
    return re.sub(r'\s+', '_', name_cell.strip().upper())


def _nordic_extra_functions(name_cell: str, description: str, recommended: str) -> list[str]:
    source = f"{name_cell} {description} {recommended}".upper()
    source = source.replace("NRESET", "RESET")
    funcs: list[str] = []

    for token in re.findall(r'\b(?:AIN\d+|NFC\d+|XL\d+|XC\d+|TRACECLK|TRACEDATA\d+|SWO|RESET)\b', source):
        funcs.append("nRESET" if token == "RESET" else token)

    for qspi in re.findall(r'\bQSPI(?:[/_\s-]*(CSN|SCK|IO[0-3]))?\b', source):
        funcs.append(f"QSPI_{qspi}" if qspi else "QSPI")

    seen: set[str] = set()
    unique: list[str] = []
    for fn in funcs:
        key = fn.upper()
        if key not in seen:
            seen.add(key)
            unique.append(fn)
    return unique


def _nordic_rows_from_text(text: str) -> list[list[str]]:
    rows: list[list[str]] = []
    row_re = re.compile(
        r'^(Die pad|[A-Z]{1,2}\d+|\d+)\s+'
        r'([A-Z0-9+/\-.]+(?:\s+(?:AIN\d+|NFC\d+|XL\d+|XC\d+|TRACECLK|TRACEDATA\d+|nRESET))?)\s+'
        r'(Digital I/O|Power|Analog input|USB|RF|Debug)\b\s*(.*)$',
        re.I)
    for raw_line in text.splitlines():
        line = re.sub(r'\s+', ' ', raw_line).strip()
        m = row_re.match(line)
        if not m:
            continue
        rows.append([m.group(1), m.group(2), m.group(3), m.group(4), m.group(4)])
    return rows


def _nordic_record_assignment_row(
    current_pkg: str,
    row: list[str],
    raw: dict[str, list[PackagePin]],
    mux: dict[str, list[PinMuxEntry]],
) -> None:
    if len(row) < 5:
        return
    if re.match(r'^Pin$', row[0], re.I) and re.match(r'^Name$', row[1], re.I):
        return

    pin_number = _nordic_pin_number(row[0])
    if pin_number < 0:
        return

    pin_name = _nordic_pin_name(row[1])
    if not pin_name:
        return

    port, gpio_num = _port_gpio(pin_name)
    kind = _classify(pin_name)
    if "POWER" in row[2].upper():
        kind = "ground" if "GROUND" in row[3].upper() or pin_name.startswith("VSS") else "power"

    raw.setdefault(current_pkg, []).append(PackagePin(pin_number, pin_name, port, gpio_num, kind))

    if not _RE_NORDIC_GPIO_PIN.match(pin_name):
        return

    gpio_periph = f"gpio{port}" if port else "gpio"
    gpio_func = f"GPIO{port}_{gpio_num:02d}" if port else "GPIO"
    mux.setdefault(pin_name, []).append(PinMuxEntry(
        pin_name, -1, -1, gpio_func, gpio_periph, str(gpio_num), "io"))

    for fn in _nordic_extra_functions(row[1], row[3], row[4]):
        fn_norm = fn.upper().replace("/", "_")
        periph, signal = _norm_periph(fn_norm)
        mux.setdefault(pin_name, []).append(PinMuxEntry(
            pin_name, -1, -1, fn_norm, periph, signal, _guess_dir(fn_norm, signal)))


def _nordic_find_pin_assignments(pdf: pdfplumber.PDF, texts: list[str]) -> tuple[list[PackageInfo], dict[str, list[PinMuxEntry]]]:
    pages = [idx for idx, text in enumerate(texts) if text]
    if not pages:
        return [], {}

    raw: dict[str, list[PackagePin]] = {}
    mux: dict[str, list[PinMuxEntry]] = {}
    current_pkg: str | None = None
    in_pin_assignments = False

    for idx in sorted(set(pages)):
        text = texts[idx]
        if not in_pin_assignments:
            if re.search(r'\b7\.1\s+Pin\s+assignments\b', text, re.I):
                in_pin_assignments = True
            else:
                continue
        if current_pkg and re.search(r'\b7\.[23]\s+', text, re.I):
            break
        current_pkg = _nordic_package_from_heading(text, current_pkg)
        if not current_pkg:
            continue

        try:
            page_tables = pdf.pages[idx].extract_tables()
        except Exception:
            continue

        for tbl in page_tables:
            for row in _clean_table_rows(tbl):
                _nordic_record_assignment_row(current_pkg, row, raw, mux)

        for row in _nordic_rows_from_text(text):
            _nordic_record_assignment_row(current_pkg, row, raw, mux)

    packages: list[PackageInfo] = []
    for name, pins in raw.items():
        seen: set[int] = set()
        uniq: list[PackagePin] = []
        for pin in pins:
            if pin.number in seen:
                continue
            seen.add(pin.number)
            uniq.append(pin)
        uniq.sort(key=lambda pin: pin.number)
        m = re.search(r'(\d+)', name)
        packages.append(PackageInfo(name, int(m.group(1)) if m else len(uniq), uniq))

    packages.sort(key=lambda pkg: (pkg.pin_count, pkg.name))

    for pin_name, entries in list(mux.items()):
        seen_entries: set[tuple[int, str]] = set()
        unique_entries: list[PinMuxEntry] = []
        for entry in entries:
            key = (entry.function_id, entry.function_name)
            if key in seen_entries:
                continue
            seen_entries.add(key)
            unique_entries.append(entry)
        mux[pin_name] = unique_entries

    return packages, mux


# ─────────────── TI C2000 (TMS320F28xxx) signal tables ────────────────
#
# C2000 data sheets list the pins in a "Signal Descriptions" / "Pin Attributes" table: one row per pin with the
# names stacked in GPIO mux order (GPIO0 / EPWM1A / Reserved / Reserved), one column of pin numbers per package
# (PZ/PZP, PN/PFP, ...) and, on newer parts (F2837x, F28004x), a MUX POSITION column.

_C2000_PACKAGES = {
    "PZ": "LQFP", "PZP": "HTQFP", "PN": "LQFP", "PFP": "HTQFP", "PTP": "HLQFP", "PGF": "LQFP", "ZWT": "NFBGA",
    "ZJZ": "BGA", "PM": "LQFP", "PT": "LQFP", "RSH": "VQFN", "RHB": "VQFN", "DA": "TSSOP", "PAG": "TQFP",
    "PHP": "HTQFP", "RGZ": "VQFN", "PMP": "LQFP", "PEU": "LQFP",
}

_C2000_FUNCTIONS = [
    (re.compile(r'^GPIO(\d+)$'), lambda m: ("gpioa" if int(m.group(1)) < 32 else "gpiob", m.group(1), "io")),
    (re.compile(r'^EPWM(\d+)([AB])$'), lambda m: (f"epwm{m.group(1)}", m.group(2).lower(), "out")),
    (re.compile(r'^EPWMSYNC([IO])$'), lambda m: ("epwm", f"sync{m.group(1).lower()}", "in" if m.group(1) == "I" else "out")),
    (re.compile(r'^SPI(SIMO|SOMI|PICO|POCI|CLK|STE|PTE)([A-D])$'), lambda m: (f"spi{m.group(2).lower()}", m.group(1).lower(), "io")),
    (re.compile(r'^SCI(RXD|TXD)([A-D])$'), lambda m: (f"sci{m.group(2).lower()}", m.group(1)[:2].lower(), "in" if m.group(1) == "RXD" else "out")),
    (re.compile(r'^CAN(RX|TX)([A-D])$'), lambda m: (f"can{m.group(2).lower()}", m.group(1).lower(), "in" if m.group(1) == "RX" else "out")),
    (re.compile(r'^(SDA|SCL)([A-D])$'), lambda m: (f"i2c{m.group(2).lower()}", m.group(1).lower(), "io")),
    (re.compile(r'^LIN(RX|TX)([A-D])?$'), lambda m: (f"lin{(m.group(2) or 'a').lower()}", m.group(1).lower(), "io")),
    (re.compile(r'^(MCLK[RX]|MFS[RX]|MD[RX])([A-D])$'), lambda m: (f"mcbsp{m.group(2).lower()}", m.group(1).lower(), "io")),
    (re.compile(r'^EQEP(\d+)([ABSI])$'), lambda m: (f"eqep{m.group(1)}", m.group(2).lower(), "io")),
    (re.compile(r'^ECAP(\d+)$'), lambda m: (f"ecap{m.group(1)}", "cap", "io")),
    (re.compile(r'^HRCAP(\d+)$'), lambda m: (f"hrcap{m.group(1)}", "cap", "in")),
    (re.compile(r'^TZ(\d+)$'), lambda m: ("epwm", f"tz{m.group(1)}", "in")),
    (re.compile(r'^ADCIN([A-D])(\d+)$'), lambda m: (f"adc{m.group(1).lower()}", f"in{m.group(2)}", "analog")),
    (re.compile(r'^ADCSOC([AB])O$'), lambda m: ("adc", f"soc{m.group(1).lower()}o", "out")),
    (re.compile(r'^COMP(\d+)(A|B|OUT)$'), lambda m: (f"comp{m.group(1)}", m.group(2).lower(), "out" if m.group(2) == "OUT" else "analog")),
    (re.compile(r'^AIO(\d+)$'), lambda m: ("aio", m.group(1), "io")),
    (re.compile(r'^USB0(DP|DM|VBUS|ID)$'), lambda m: ("usb0", m.group(1).lower(), "io")),
    (re.compile(r'^(TCK|TMS|TDI|TDO|TRST)$'), lambda m: ("jtag", m.group(1).lower(), "io")),
    (re.compile(r'^XCLK(IN|OUT)$'), lambda m: ("clock", f"xclk{m.group(1).lower()}", "in" if m.group(1) == "IN" else "out")),
]


def _c2000_function(name: str, io: str) -> tuple[str, str, str]:
    for pattern, build in _C2000_FUNCTIONS:
        m = pattern.match(name)
        if m:
            return build(m)
    io = io.strip().upper()
    direction = "in" if io == "I" else "out" if io in ("O", "O/Z", "OD") else "io"
    return name.lower(), "", direction


def _c2000_numbers(cell: object) -> list[int]:
    text = str(cell or "")
    if re.search(r'see\s', text, re.I):
        return []
    return [int(n) for n in re.findall(r'(?<![A-Za-z0-9.])(\d{1,3})(?![0-9.])', text)]


def _c2000_balls(cell: object) -> list[int]:
    out = []
    for m in re.finditer(r'\b([A-HJ-NPR-Z]{1,2})(\d{1,2})\b', str(cell or "")):
        out.append(_bga_coord_number(m.group(1), m.group(2)))
    return out


def _ti_c2000_signal_tables(pdf: pdfplumber.PDF, texts: list[str]) -> tuple[list[PackageInfo], dict[str, list[PinMuxEntry]]]:
    pages = [i for i, text in enumerate(texts)
             if re.search(r'\b(PIN|SIGNAL)\s+NAME\b', text) and re.search(r'\b(GPIO\d+|ADCIN[A-D]?\d+|VDDIO|VSS)\b', text)]
    return _c2000_parse_tables([table for index in pages for table in pdf.pages[index].extract_tables()])


def _c2000_parse_tables(tables: list[list[list[object]]]) -> tuple[list[PackageInfo], dict[str, list[PinMuxEntry]]]:
    raw: dict[str, dict] = {}          # package column label -> {"codes": [...], "pins": {name: [numbers]}}
    mux: dict[str, list[PinMuxEntry]] = {}
    if True:
        for table in tables:
            rows = _clean_table_rows(table)
            header_at = next((r for r, row in enumerate(rows[:4]) if any(re.search(r'\b(PIN|SIGNAL)\s+NAME\b', c) for c in row)), None)
            if header_at is None:
                continue
            header = rows[header_at]
            name_col = next(c for c, cell in enumerate(header) if re.search(r'NAME', cell))
            mux_col = next((c for c, cell in enumerate(header) if re.search(r'MUX', cell, re.I)), None)
            io_col = next((c for c, cell in enumerate(header) if re.search(r'I/O|TYPE', cell)), None)
            package_cols: dict[int, list[str]] = {}
            for c, cell in enumerate(header):
                if c in (name_col, mux_col, io_col) or re.search(r'DESCRIPTION|NAME', cell, re.I):
                    continue
                codes = [w for w in re.findall(r'\b([A-Z]{1,4})\b', cell.upper()) if w not in ("PIN", "NO", "BALL")]
                if codes:
                    package_cols[c] = codes
            if not package_cols:
                continue
            previous = ""
            for row in rows[header_at + 1:]:
                if len(row) <= name_col:
                    continue
                names = [n.strip() for n in row[name_col].split("\n") if n.strip()]
                # subscripts come out as their own line: V / DD -> VDD, V / REFHI -> VREFHI
                if len(names) == 2 and names[0] == "V" and re.match(r'^[A-Z0-9]+$', names[1]):
                    names = ["V" + names[1]]
                if not names and previous:
                    # one more pin of the supply named in the row above (VDD on 3, 14, 37, ...)
                    for c, codes in package_cols.items():
                        numbers = _c2000_numbers(row[c] if c < len(row) else "")
                        entry = raw.get("/".join(codes))
                        if numbers and entry and previous in entry["pins"]:
                            entry["pins"][previous].extend(n for n in numbers if n not in entry["pins"][previous])
                    continue
                if not names or (all(not (row[c] if c < len(row) else "") for c in package_cols) and len(names) == 1 and names[0].isupper() and " " in names[0]):
                    continue                     # a section title row (JTAG, GPIO AND PERIPHERAL SIGNALS)
                names = [re.sub(r'\s*\(\d+\)$', '', n) for n in names]
                ios = (row[io_col].split("\n") if io_col is not None and io_col < len(row) else [])
                positions = [p.strip() for p in (row[mux_col].split("\n") if mux_col is not None and mux_col < len(row) else [])]
                real = [n for n in names if not re.match(r'^(Reserved|[-–—])$', n, re.I)]
                if not real or not re.match(r'^[A-Z][A-Z0-9_]*$', real[0]):
                    continue
                gpio = next((n for n in real if re.match(r'^GPIO\d+$', n)), None)
                pin_name = gpio or "/".join(real)
                found = False
                for c, codes in package_cols.items():
                    cell = row[c] if c < len(row) else ""
                    numbers = _c2000_balls(cell) if any(code.startswith("Z") for code in codes) else _c2000_numbers(cell)
                    if numbers:
                        found = True
                        entry = raw.setdefault("/".join(codes), {"codes": codes, "pins": {}})
                        entry["pins"].setdefault(pin_name, [])
                        entry["pins"][pin_name].extend(n for n in numbers if n not in entry["pins"][pin_name])
                if found:
                    previous = pin_name
                if not found or pin_name in mux:
                    continue
                entries: list[PinMuxEntry] = []
                for position, name in enumerate(names):
                    if re.match(r'^(Reserved|[-–—])$', name, re.I):
                        continue
                    fid = position
                    if positions and position < len(positions) and positions[position].isdigit():
                        fid = int(positions[position])
                    peripheral, signal, direction = _c2000_function(name, ios[position] if position < len(ios) else "")
                    entries.append(PinMuxEntry(pin_name=pin_name, pincm=-1, function_id=fid, function_name=name,
                                               peripheral=peripheral, signal=signal, direction=direction))
                if gpio:
                    mux[pin_name] = entries
                elif len(entries) > 1 or entries[0].direction == "analog":
                    mux[pin_name] = entries
    packages: list[PackageInfo] = []
    for label, entry in raw.items():
        pins: list[PackagePin] = []
        for name, numbers in entry["pins"].items():
            gpio = re.match(r'^GPIO(\d+)$', name)
            kind = "io" if gpio or name in mux else _classify(name.split("/")[0])
            for number in numbers:
                pins.append(PackagePin(number=number, name=name, port=("A" if gpio and int(gpio.group(1)) < 32 else "B") if gpio else "",
                                       gpio_num=int(gpio.group(1)) if gpio else -1, kind=kind))
        pins.sort(key=lambda p: p.number)
        if len(pins) < 16:
            continue
        codes = entry["codes"]
        count = max(p.number for p in pins) if not codes[0].startswith("Z") else len(pins)
        kind = _C2000_PACKAGES.get(codes[0], codes[0])
        # the name becomes part of a module name (package_generator): no spaces; the TI codes are in the log
        log.info("C2000 package %s-%d: TI package codes %s", kind, count, "/".join(codes))
        packages.append(PackageInfo(name=f"{kind}-{count}", pin_count=count, pins=pins))
    packages.sort(key=lambda p: -p.pin_count)
    return packages, mux


def _ti_mspm0_part(device: DeviceSummary, texts: list[str], pdf_path: str = "") -> None:
    """The full part number and its own memory sizes. One data sheet covers several parts (MSPM0C1104 and
    MSPM0C1103): the one the file is named after counts, else the first one in the text. The sizes come from the
    device comparison table (``MSPM0C1103SRUKR 8 / 1``)."""
    front = "\n".join(texts[:12])
    parts = list(dict.fromkeys(m.upper() for m in _RE_TI_SOC.findall(front)))
    if not parts:
        return
    # the upload's name: only its last path component, and only a part this data sheet is about
    named = [m.upper() for m in _RE_TI_SOC.findall(re.split(r"[\\/]", pdf_path)[-1])]
    device.soc = next((n for n in named if n in parts), parts[0])
    sizes = re.findall(rf"{device.soc}\w*\s+(\d+)\s*/\s*(\d+)\b", front, re.I)
    if sizes:
        flash, sram = max(set(sizes), key=sizes.count)
        device.flash_size_kb, device.sram_size_kb = int(flash), int(sram)


def _parse_ti(pdf: pdfplumber.PDF, texts: list[str], pdf_path: str = "") -> DatasheetInfo:
    info = DatasheetInfo(device=_extract_summary(texts, "ti"))
    _ti_mspm0_part(info.device, texts, pdf_path)
    if re.search(r'TMS320F28|\bC28x\b', "\n".join(texts[:6])):
        info.packages, info.pin_mux = _ti_c2000_signal_tables(pdf, texts)
        if info.packages:
            log.info("TI C2000: %s  pins=%d  pkgs=%d", info.device.soc, len(info.pin_mux), len(info.packages))
            return info
    packages, pin_mux = _ti_iomux_tables(pdf, texts)   # the newer one-row-per-signal layout (MSPM0C110x)
    if pin_mux:
        info.packages, info.pin_mux = packages, pin_mux
        log.info("TI (IOMUX table): %s  pins=%d  pkgs=%d", info.device.soc, len(info.pin_mux), len(info.packages))
        return info
    pincm = _ti_find_pincm(pdf, texts)
    info.pin_mux = _ti_parse_pincm(pincm) if pincm else _ti_text_fallback_mux(texts)
    raw = _ti_find_packages(pdf, texts)
    if raw:
        info.packages = _ti_build_packages(raw)
    log.info("TI: %s  flash=%dKB sram=%dKB  pins=%d  pkgs=%d",
             info.device.soc, info.device.flash_size_kb,
             info.device.sram_size_kb, len(info.pin_mux), len(info.packages))
    return info


def _parse_stm32_like(pdf: pdfplumber.PDF, texts: list[str], vendor: str) -> DatasheetInfo:
    info = DatasheetInfo(device=_extract_summary(texts, vendor))
    af = _stm32_find_af_tables(pdf, texts)
    if af:
        info.pin_mux = _stm32_parse_af(af)
    pdt = _stm32_find_pindef(pdf, texts)
    if pdt:
        pkgs, extra = _stm32_parse_pindef(pdt)
        info.packages = pkgs
        for pin, entries in extra.items():
            existing = {e.function_name for e in info.pin_mux.get(pin, [])}
            for e in entries:
                if e.function_name not in existing:
                    info.pin_mux.setdefault(pin, []).append(e)
    if not info.pin_mux:
        info.pin_mux = _generic_find_pinmux(pdf, texts)
    if not info.packages:
        info.packages = _generic_find_packages(pdf, texts)
    log.info("STM32-like(%s): %s  flash=%dKB sram=%dKB  pins=%d  pkgs=%d",
             vendor, info.device.soc, info.device.flash_size_kb,
             info.device.sram_size_kb, len(info.pin_mux), len(info.packages))
    return info


def _parse_nordic(pdf: pdfplumber.PDF, texts: list[str]) -> DatasheetInfo:
    info = DatasheetInfo(device=_extract_summary(texts, "nordic"))
    info.packages, info.pin_mux = _nordic_find_pin_assignments(pdf, texts)
    if not info.packages:
        info.packages = _generic_find_packages(pdf, texts)
    if not info.pin_mux:
        info.pin_mux = _generic_find_pinmux(pdf, texts)
    log.info("Nordic: %s  flash=%dKB sram=%dKB  pins=%d  pkgs=%d",
             info.device.soc, info.device.flash_size_kb,
             info.device.sram_size_kb, len(info.pin_mux), len(info.packages))
    return info


def _parse_generic(pdf: pdfplumber.PDF, texts: list[str], vendor: str) -> DatasheetInfo:
    info = DatasheetInfo(device=_extract_summary(texts, vendor))
    info.pin_mux = _generic_find_pinmux(pdf, texts)
    info.packages = _generic_find_packages(pdf, texts)
    log.info("Generic(%s): %s  flash=%dKB sram=%dKB  pins=%d  pkgs=%d",
             vendor, info.device.soc, info.device.flash_size_kb,
             info.device.sram_size_kb, len(info.pin_mux), len(info.packages))
    return info


# ═══════════════════════════════════════════════════════════════════════
#  Public API
# ═══════════════════════════════════════════════════════════════════════

def parse_datasheet(pdf_path: str, verbose: bool = False) -> DatasheetInfo:
    """
    Parse an MCU datasheet PDF and return structured pin/package data.

    Auto-detects the vendor and dispatches to the best parsing strategy.
    Covers 18+ vendor families with a generic fallback for unknown PDFs.

    Parameters
    ----------
    pdf_path : str
        Path to the manufacturer PDF file.
    verbose : bool
        If True, enable debug logging.

    Returns
    -------
    DatasheetInfo
    """
    # Always suppress pdfminer's extremely verbose per-token debug logging
    logging.getLogger("pdfminer").setLevel(logging.WARNING)

    if verbose:
        logging.basicConfig(level=logging.DEBUG)

    log.info("Parsing datasheet: %s", pdf_path)

    import pdfplumber

    with pdfplumber.open(pdf_path) as pdf:
        front_texts = _extract_front_text(pdf)
        vendor = _detect_vendor(front_texts)
        log.info("Detected vendor: %s", vendor)

        if vendor == "nordic":
            texts = _extract_nordic_text(pdf, front_texts)
            log.info("Extracted Nordic front matter and pin-assignment pages from %d-page PDF", len(texts))
            return _parse_nordic(pdf, texts)

        texts = _extract_all_text(pdf, pdf_path=pdf_path)
        log.info("Extracted text from %d pages", len(texts))

        if vendor == "ti":
            return _parse_ti(pdf, texts, pdf_path)
        if vendor in _STM32_LIKE:
            return _parse_stm32_like(pdf, texts, vendor)

        # Generic path (Nordic, NXP, Microchip, Infineon, Renesas, …)
        info = _parse_generic(pdf, texts, vendor)
        if not info.pin_mux and not info.packages:
            log.info("Generic found nothing, retrying with STM32-like logic…")
            info2 = _parse_stm32_like(pdf, texts, vendor)
            if info2.pin_mux or info2.packages:
                return info2
        return info
