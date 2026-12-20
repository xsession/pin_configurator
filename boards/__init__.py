from .mspm0g3507_48qfp import build_mspm0g3507_48qfp
from .lp_mspm0g3507 import build_lp_mspm0g3507
from .lp_mspm0c1104 import build_lp_mspm0c1104
from .rpi_pico import build_rpi_pico

from .stm32l476_lqfp64 import build_stm32l476_lqfp64
from .stm32l476_wlcsp72 import build_stm32l476_wlcsp72
from .stm32l476_wlcsp81 import build_stm32l476_wlcsp81
from .stm32l476_lqfp100 import build_stm32l476_lqfp100
from .stm32l476_ufbga132 import build_stm32l476_ufbga132
from .stm32l476_lqfp144 import build_stm32l476_lqfp144
from .stm32l476_ufbga144 import build_stm32l476_ufbga144

from .stm32f411_ufqfpn48 import build_stm32f411_ufqfpn48
from .stm32f411_wlcsp49 import build_stm32f411_wlcsp49
from .stm32f411_lqfp100 import build_stm32f411_lqfp100
from .stm32f411_ufbga100 import build_stm32f411_ufbga100


from .stm32f427_ufbga176 import build_stm32f427_ufbga176
from .stm32f427_lqfp100 import build_stm32f427_lqfp100
from .stm32f427_lqfp144 import build_stm32f427_lqfp144
from .stm32f427_ufbga169 import build_stm32f427_ufbga169
from .stm32f427_lqfp176 import build_stm32f427_lqfp176
from .stm32f429_lqfp208 import build_stm32f429_lqfp208
from .stm32f429_tfbga216 import build_stm32f429_tfbga216
from .stm32f429_wlcsp143 import build_stm32f429_wlcsp143

from .stm32f411_lqfp64 import build_stm32f411_lqfp64

from .demo123_qfn8 import build_demo123_qfn8

BOARDS = {
    "mspm0g3507": build_mspm0g3507_48qfp,
    "lp_mspm0g3507": build_lp_mspm0g3507,
    "lp_mspm0c1104": build_lp_mspm0c1104,
    "rpi_pico": build_rpi_pico,
    "stm32l476_lqfp64": build_stm32l476_lqfp64,
    "stm32l476_wlcsp72": build_stm32l476_wlcsp72,
    "stm32l476_wlcsp81": build_stm32l476_wlcsp81,
    "stm32l476_lqfp100": build_stm32l476_lqfp100,
    "stm32l476_ufbga132": build_stm32l476_ufbga132,
    "stm32l476_lqfp144": build_stm32l476_lqfp144,
    "stm32l476_ufbga144": build_stm32l476_ufbga144,
    "stm32f411_ufqfpn48": build_stm32f411_ufqfpn48,
    "stm32f411_wlcsp49": build_stm32f411_wlcsp49,
    "stm32f411_lqfp100": build_stm32f411_lqfp100,
    "stm32f411_ufbga100": build_stm32f411_ufbga100,
    "stm32f427_ufbga176": build_stm32f427_ufbga176,
    # Backward-compatible alias for projects saved before the package-label parser fix.
    "stm32f427_ufbga2": build_stm32f427_ufbga176,
    "stm32f427_lqfp100": build_stm32f427_lqfp100,
    "stm32f427_lqfp144": build_stm32f427_lqfp144,
    "stm32f427_ufbga169": build_stm32f427_ufbga169,
    "stm32f427_lqfp176": build_stm32f427_lqfp176,
    "stm32f429_lqfp208": build_stm32f429_lqfp208,
    "stm32f429_tfbga216": build_stm32f429_tfbga216,
    "stm32f429_wlcsp143": build_stm32f429_wlcsp143,
    # The STM32F427 is not made in these packages: projects saved with these ids
    # open the STM32F429 part that is.
    "stm32f427_lqfp208": build_stm32f429_lqfp208,
    "stm32f427_bga216": build_stm32f429_tfbga216,
    "stm32f427_wlcsp143": build_stm32f429_wlcsp143,
    "stm32f411_lqfp64": build_stm32f411_lqfp64,
    "demo123": build_demo123_qfn8,
}

# Microchip PIC/dsPIC parts from the MPLAB X device packs
# (src/data/microchip_pic.json.gz, scripts/maintenance/extract_microchip_pins.py).
from src.microchip_pic import microchip_boards as _microchip_boards  # noqa: E402

for _board_id, _builder in _microchip_boards().items():
    BOARDS.setdefault(_board_id, _builder)

# Microchip / Atmel AVR parts (ATmega, ATtiny) from the AVR device packs
# (src/data/microchip_avr.json.gz, scripts/maintenance/extract_avr_pins.py).
from src.microchip_avr import avr_boards as _avr_boards  # noqa: E402

for _board_id, _builder in _avr_boards().items():
    BOARDS.setdefault(_board_id, _builder)
