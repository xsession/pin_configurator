"""NeoPixel / addressable LED pattern editor backend.

This module is deliberately clean-room: it models WLED-like concepts such as
segments, 2D matrices, effects, palettes, presets and playlists, but all
rendering and code emission is local project code. It exports WLED-compatible
JSON state, presets and optional ledmap files so a pattern designed in Pin
Configurator can be tried on existing WLED controllers without copying WLED UI
or firmware code.
"""
from __future__ import annotations

from hashlib import sha256
import json
import math
from pathlib import Path
import re
import tempfile
from typing import Any, Iterable
import zipfile

MAX_LEDS = 4096
MAX_PREVIEW_LEDS = 512
MAX_SEGMENTS = 32
MAX_FRAMES = 96
MAX_MATRIX_WIDTH = 128
MAX_MATRIX_HEIGHT = 128

MATRIX_PRESETS: dict[str, dict[str, Any]] = {
    "strip": {"name": "Linear strip", "layout": "strip", "width": 60, "height": 1},
    "8x8": {"name": "8 x 8 panel", "layout": "matrix", "width": 8, "height": 8, "serpentine": True, "orientation": "vertical", "first_led": "bottom-right"},
    "16x16": {"name": "16 x 16 panel", "layout": "matrix", "width": 16, "height": 16, "serpentine": True, "orientation": "vertical", "first_led": "top-left"},
    "32x8": {"name": "32 x 8 banner", "layout": "matrix", "width": 32, "height": 8, "serpentine": True, "orientation": "vertical", "first_led": "bottom-right"},
    "8x32": {"name": "8 x 32 column", "layout": "matrix", "width": 8, "height": 32, "serpentine": True, "orientation": "vertical", "first_led": "bottom-right"},
    "32x16": {"name": "32 x 16 matrix", "layout": "matrix", "width": 32, "height": 16, "serpentine": True, "orientation": "horizontal", "first_led": "top-left"},
    "32x32": {"name": "32 x 32 matrix", "layout": "matrix", "width": 32, "height": 32, "serpentine": True, "orientation": "horizontal", "first_led": "top-left"},
    "64x8": {"name": "64 x 8 ticker", "layout": "matrix", "width": 64, "height": 8, "serpentine": True, "orientation": "horizontal", "first_led": "top-left"},
}

EFFECTS: list[dict[str, Any]] = [
    {"id": "solid", "name": "Solid", "description": "Static primary color", "uses_palette": False},
    {"id": "gradient", "name": "Gradient", "description": "Palette gradient across the segment", "uses_palette": True},
    {"id": "breathe", "name": "Breathe", "description": "Smooth brightness pulse", "uses_palette": False},
    {"id": "chase", "name": "Chase", "description": "Moving grouped dots over a background", "uses_palette": True},
    {"id": "rainbow", "name": "Rainbow", "description": "Moving hue wave", "uses_palette": True},
    {"id": "twinkle", "name": "Twinkle", "description": "Sparse deterministic sparkle field", "uses_palette": True},
    {"id": "scanner", "name": "Scanner", "description": "Bouncing scanner with a short trail", "uses_palette": False},
    {"id": "wipe", "name": "Wipe", "description": "Progressive fill animation", "uses_palette": False},
    {"id": "sparkle", "name": "Sparkle", "description": "Random-looking bright pixels over the base color", "uses_palette": False},
    {"id": "plasma2d", "name": "2D Plasma", "description": "Matrix-native sine/cosine color field", "uses_palette": True, "matrix_only": True},
    {"id": "radial2d", "name": "2D Radial", "description": "Matrix-native ripples from the panel center", "uses_palette": True, "matrix_only": True},
    {"id": "matrixrain", "name": "Matrix Rain", "description": "Matrix-native falling columns", "uses_palette": False, "matrix_only": True},
    {"id": "fire2d", "name": "2D Fire", "description": "Bottom-up deterministic flame approximation", "uses_palette": True, "matrix_only": True},
]

PALETTES: dict[str, list[tuple[int, str]]] = {
    "default": [(0, "#ff9d00"), (128, "#ffeedd"), (255, "#0011ff")],
    "rainbow": [(0, "#ff0000"), (43, "#ff7f00"), (85, "#ffff00"), (128, "#00ff00"), (170, "#0000ff"), (213, "#4b0082"), (255, "#9400d3")],
    "fire": [(0, "#000000"), (40, "#7f0000"), (105, "#ff3300"), (180, "#ffaa00"), (255, "#fff7cc")],
    "ocean": [(0, "#001233"), (70, "#005f73"), (150, "#0a9396"), (220, "#94d2bd"), (255, "#e9d8a6")],
    "forest": [(0, "#081c15"), (80, "#1b4332"), (160, "#2d6a4f"), (220, "#95d5b2"), (255, "#d8f3dc")],
    "candy": [(0, "#ff006e"), (80, "#fb5607"), (145, "#ffbe0b"), (205, "#8338ec"), (255, "#3a86ff")],
    "warm": [(0, "#200000"), (80, "#ff5500"), (160, "#ffbb55"), (255, "#fff3d6")],
}

# Stable subset mapping. WLED's full IDs are firmware-version dependent for many
# effects. Solid is stable in the public API examples; the rest are exported as a
# conservative starter mapping that users can override on the WLED device.
WLED_EFFECT_IDS = {
    "solid": 0,
    "breathe": 2,
    "wipe": 3,
    "rainbow": 9,
    "chase": 28,
    "twinkle": 74,
    "sparkle": 20,
    "scanner": 31,
    "gradient": 46,
    "plasma2d": 122,
    "radial2d": 117,
    "matrixrain": 128,
    "fire2d": 68,
}

WLED_PALETTE_IDS = {
    "default": 0,
    "rainbow": 11,
    "fire": 35,
    "ocean": 51,
    "forest": 52,
    "candy": 61,
    "warm": 5,
}

DEFAULT_SEGMENT = {
    "id": 0,
    "name": "Main",
    "start": 0,
    "stop": 60,
    "startY": 0,
    "stopY": 1,
    "enabled": True,
    "selected": True,
    "reverse": False,
    "mirror": False,
    "effect": "rainbow",
    "palette": "rainbow",
    "speed": 128,
    "intensity": 128,
    "brightness": 255,
    "grouping": 1,
    "spacing": 0,
    "offset": 0,
    "colors": ["#ff9d00", "#0011ff", "#ffffff"],
}


def _clean_text(value: Any, max_len: int = 256) -> str:
    text = str(value or "").strip()
    if any(ord(char) < 32 or ord(char) == 127 for char in text):
        raise ValueError("Control characters are not allowed")
    if len(text) > max_len:
        raise ValueError(f"Value is too long (max {max_len} characters)")
    return text


def _clean_token(value: Any, field: str, max_len: int = 80) -> str:
    text = _clean_text(value, max_len)
    if text and not re.fullmatch(r"[A-Za-z0-9_.:+/@-]+", text):
        raise ValueError(f"Invalid characters in {field}")
    return text


def _clean_id(value: Any, allowed: Iterable[str], default: str) -> str:
    token = _clean_token(value, "id", 64).lower()
    return token if token in set(allowed) else default


def _int_value(value: Any, field: str, *, minimum: int, maximum: int, default: int) -> int:
    if value in (None, ""):
        return default
    try:
        result = int(str(value), 0)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field} must be an integer") from exc
    if result < minimum or result > maximum:
        raise ValueError(f"{field} must be between {minimum} and {maximum}")
    return result


def _bool_value(value: Any, default: bool = False) -> bool:
    if value in (None, ""):
        return default
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on"}
    return bool(value)


def _hex_to_rgb(value: Any, fallback: str = "#000000") -> tuple[int, int, int]:
    text = str(value or fallback).strip()
    if re.fullmatch(r"[0-9A-Fa-f]{6}", text):
        text = f"#{text}"
    if not re.fullmatch(r"#[0-9A-Fa-f]{6}", text):
        text = fallback
    return int(text[1:3], 16), int(text[3:5], 16), int(text[5:7], 16)


def _rgb_to_hex(rgb: tuple[int, int, int]) -> str:
    r, g, b = (max(0, min(255, int(channel))) for channel in rgb)
    return f"#{r:02x}{g:02x}{b:02x}"


def _scale(rgb: tuple[int, int, int], amount: float) -> tuple[int, int, int]:
    amount = max(0.0, min(1.0, float(amount)))
    return tuple(max(0, min(255, round(channel * amount))) for channel in rgb)  # type: ignore[return-value]


def _lerp(a: int, b: int, t: float) -> int:
    return round(a + (b - a) * max(0.0, min(1.0, t)))


def _mix(a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    return _lerp(a[0], b[0], t), _lerp(a[1], b[1], t), _lerp(a[2], b[2], t)


def normalize_color(value: Any, fallback: str = "#000000") -> str:
    return _rgb_to_hex(_hex_to_rgb(value, fallback))


def normalize_custom_palette(raw: dict[str, Any] | None, index: int = 0) -> dict[str, Any]:
    raw = raw or {}
    name = _clean_text(raw.get("name") or f"Custom {index + 1}", 64)
    palette_id = _clean_token(raw.get("id") or f"custom_{index + 1}", "palette id", 64).lower()
    stops: list[dict[str, Any]] = []
    for stop in raw.get("stops") or []:
        if not isinstance(stop, dict):
            continue
        stops.append({
            "pos": _int_value(stop.get("pos"), "palette stop", minimum=0, maximum=255, default=0),
            "color": normalize_color(stop.get("color"), "#ffffff"),
        })
    if not stops:
        stops = [{"pos": 0, "color": "#000000"}, {"pos": 255, "color": "#ffffff"}]
    stops = sorted(stops, key=lambda item: item["pos"])[:16]
    if stops[0]["pos"] != 0:
        stops.insert(0, {"pos": 0, "color": stops[0]["color"]})
    if stops[-1]["pos"] != 255:
        stops.append({"pos": 255, "color": stops[-1]["color"]})
    return {"id": palette_id, "name": name, "stops": stops}


def _palette_stops(project: dict[str, Any], palette_id: str) -> list[tuple[int, str]]:
    if palette_id in PALETTES:
        return PALETTES[palette_id]
    for palette in project.get("custom_palettes", []):
        if palette.get("id") == palette_id:
            return [(int(stop["pos"]), str(stop["color"])) for stop in palette.get("stops", [])]
    return PALETTES["default"]


def sample_palette(project: dict[str, Any], palette_id: str, position: float) -> tuple[int, int, int]:
    stops = _palette_stops(project, palette_id)
    pos = int(round(max(0.0, min(1.0, position)) * 255))
    if pos <= stops[0][0]:
        return _hex_to_rgb(stops[0][1])
    for left, right in zip(stops, stops[1:]):
        if pos <= right[0]:
            span = max(1, right[0] - left[0])
            return _mix(_hex_to_rgb(left[1]), _hex_to_rgb(right[1]), (pos - left[0]) / span)
    return _hex_to_rgb(stops[-1][1])


def _normalize_matrix(raw: dict[str, Any]) -> dict[str, Any]:
    layout = _clean_id(raw.get("layout") or raw.get("geometry"), {"strip", "matrix"}, "strip")
    preset_id = _clean_token(raw.get("matrix_preset") or "custom", "matrix_preset", 32).lower() or "custom"
    preset = MATRIX_PRESETS.get(preset_id, {})
    if preset.get("layout") == "matrix" and raw.get("layout") in (None, ""):
        layout = "matrix"
    if layout == "matrix":
        width = _int_value(raw.get("matrix_width") or raw.get("width") or preset.get("width"), "matrix_width", minimum=1, maximum=MAX_MATRIX_WIDTH, default=16)
        height = _int_value(raw.get("matrix_height") or raw.get("height") or preset.get("height"), "matrix_height", minimum=1, maximum=MAX_MATRIX_HEIGHT, default=16)
        if width * height > MAX_LEDS:
            raise ValueError(f"matrix_width * matrix_height must be <= {MAX_LEDS}")
        orientation = _clean_id(raw.get("matrix_orientation") or preset.get("orientation"), {"horizontal", "vertical"}, "horizontal")
        first_led = _clean_id(raw.get("matrix_first_led") or preset.get("first_led"), {"top-left", "top-right", "bottom-left", "bottom-right"}, "top-left")
        return {
            "layout": "matrix",
            "matrix_preset": preset_id if preset_id in MATRIX_PRESETS else "custom",
            "matrix_width": width,
            "matrix_height": height,
            "matrix_orientation": orientation,
            "matrix_serpentine": _bool_value(raw.get("matrix_serpentine"), bool(preset.get("serpentine", True))),
            "matrix_first_led": first_led,
            "led_count": width * height,
        }
    led_count = _int_value(raw.get("led_count"), "led_count", minimum=1, maximum=MAX_LEDS, default=int(preset.get("width", 60) or 60))
    return {
        "layout": "strip",
        "matrix_preset": "strip",
        "matrix_width": led_count,
        "matrix_height": 1,
        "matrix_orientation": "horizontal",
        "matrix_serpentine": False,
        "matrix_first_led": "top-left",
        "led_count": led_count,
    }


def normalize_segment(raw: dict[str, Any] | None, led_count: int, index: int = 0, matrix: dict[str, Any] | None = None) -> dict[str, Any]:
    merged = {**DEFAULT_SEGMENT, **(raw or {})}
    matrix = matrix or {"layout": "strip", "matrix_width": led_count, "matrix_height": 1}
    is_matrix = matrix.get("layout") == "matrix"
    width = int(matrix.get("matrix_width", led_count))
    height = int(matrix.get("matrix_height", 1))
    if is_matrix:
        start = _int_value(merged.get("start"), "segment start", minimum=0, maximum=max(0, width - 1), default=0)
        stop = _int_value(merged.get("stop"), "segment stop", minimum=start + 1, maximum=width, default=width)
        start_y = _int_value(merged.get("startY") if "startY" in merged else merged.get("start_y"), "segment startY", minimum=0, maximum=max(0, height - 1), default=0)
        stop_y = _int_value(merged.get("stopY") if "stopY" in merged else merged.get("stop_y"), "segment stopY", minimum=start_y + 1, maximum=height, default=height)
    else:
        start = _int_value(merged.get("start"), "segment start", minimum=0, maximum=max(0, led_count - 1), default=0)
        stop = _int_value(merged.get("stop"), "segment stop", minimum=start + 1, maximum=led_count, default=led_count)
        start_y = 0
        stop_y = 1
    effect_ids = [item["id"] for item in EFFECTS]
    palette = _clean_token(merged.get("palette") or "default", "palette", 64).lower() or "default"
    colors = list(merged.get("colors") or DEFAULT_SEGMENT["colors"])
    colors = [normalize_color(color, DEFAULT_SEGMENT["colors"][min(i, 2)]) for i, color in enumerate(colors[:3])]
    while len(colors) < 3:
        colors.append(DEFAULT_SEGMENT["colors"][len(colors)])
    return {
        "id": _int_value(merged.get("id"), "segment id", minimum=0, maximum=255, default=index),
        "name": _clean_text(merged.get("name") or f"Segment {index + 1}", 64),
        "start": start,
        "stop": stop,
        "startY": start_y,
        "stopY": stop_y,
        "enabled": _bool_value(merged.get("enabled"), True),
        "selected": _bool_value(merged.get("selected"), index == 0),
        "reverse": _bool_value(merged.get("reverse"), False),
        "mirror": _bool_value(merged.get("mirror"), False),
        "effect": _clean_id(merged.get("effect"), effect_ids, "solid"),
        "palette": palette,
        "speed": _int_value(merged.get("speed"), "speed", minimum=0, maximum=255, default=128),
        "intensity": _int_value(merged.get("intensity"), "intensity", minimum=0, maximum=255, default=128),
        "brightness": _int_value(merged.get("brightness"), "segment brightness", minimum=0, maximum=255, default=255),
        "grouping": _int_value(merged.get("grouping"), "grouping", minimum=1, maximum=255, default=1),
        "spacing": _int_value(merged.get("spacing"), "spacing", minimum=0, maximum=255, default=0),
        "offset": _int_value(merged.get("offset"), "offset", minimum=-MAX_LEDS, maximum=MAX_LEDS, default=0),
        "colors": colors,
    }


def normalize_project(raw: dict[str, Any] | None) -> dict[str, Any]:
    raw = raw or {}
    matrix = _normalize_matrix(raw)
    led_count = int(matrix["led_count"])
    custom_palettes = [normalize_custom_palette(item, i) for i, item in enumerate(raw.get("custom_palettes") or []) if isinstance(item, dict)][:16]
    segments_raw = raw.get("segments") if isinstance(raw.get("segments"), list) else []
    if not segments_raw:
        if matrix["layout"] == "matrix":
            segments_raw = [{**DEFAULT_SEGMENT, "stop": matrix["matrix_width"], "stopY": matrix["matrix_height"], "effect": "plasma2d", "palette": "rainbow"}]
        else:
            segments_raw = [{**DEFAULT_SEGMENT, "stop": led_count}]
    segments = [normalize_segment(item if isinstance(item, dict) else {}, led_count, i, matrix) for i, item in enumerate(segments_raw[:MAX_SEGMENTS])]
    known_palettes = set(PALETTES) | {palette["id"] for palette in custom_palettes}
    for segment in segments:
        if segment["palette"] not in known_palettes:
            segment["palette"] = "default"
    playlists = []
    for i, item in enumerate(raw.get("playlists") or []):
        if not isinstance(item, dict):
            continue
        presets = []
        for preset in item.get("presets") or []:
            try:
                presets.append(_int_value(preset, "playlist preset", minimum=1, maximum=250, default=1))
            except ValueError:
                continue
        if presets:
            playlists.append({
                "id": _int_value(item.get("id"), "playlist id", minimum=1, maximum=250, default=i + 1),
                "name": _clean_text(item.get("name") or f"Playlist {i + 1}", 64),
                "presets": presets[:64],
                "durations": [_int_value(d, "playlist duration", minimum=1, maximum=65535, default=100) for d in (item.get("durations") or [])[:64]],
                "transition": _int_value(item.get("transition"), "playlist transition", minimum=0, maximum=65535, default=7),
                "repeat": _int_value(item.get("repeat"), "playlist repeat", minimum=0, maximum=65535, default=0),
            })
    project = {
        "schema_version": 2,
        "name": _clean_text(raw.get("name") or "NeoPixel Pattern", 80),
        "description": _clean_text(raw.get("description") or "", 512),
        "driver": _clean_id(raw.get("driver"), {"zephyr", "arduino-fastled", "arduino-adafruit", "wled-json"}, "zephyr"),
        "led_count": led_count,
        "color_order": _clean_id(raw.get("color_order"), {"rgb", "grb", "brg", "rbg", "gbr", "bgr", "rgbw", "grbw"}, "grb"),
        "chipset": _clean_id(raw.get("chipset"), {"ws2812", "ws2812b", "sk6812", "apa102", "dotstar", "generic"}, "ws2812b"),
        "data_pin": _clean_token(raw.get("data_pin"), "data_pin", 64),
        "clock_pin": _clean_token(raw.get("clock_pin"), "clock_pin", 64),
        "brightness": _int_value(raw.get("brightness"), "brightness", minimum=0, maximum=255, default=160),
        "fps": _int_value(raw.get("fps"), "fps", minimum=1, maximum=120, default=30),
        "power_limit_ma": _int_value(raw.get("power_limit_ma"), "power_limit_ma", minimum=0, maximum=200_000, default=0),
        "segments": segments,
        "custom_palettes": custom_palettes,
        "playlists": playlists,
    }
    project.update(matrix)
    return project


def is_matrix_project(project: dict[str, Any]) -> bool:
    return project.get("layout") == "matrix"


def matrix_xy_to_index(project: dict[str, Any], x: int, y: int) -> int:
    """Map logical top-left-origin matrix coordinates to physical LED index."""
    width = int(project.get("matrix_width", project.get("led_count", 1)))
    height = int(project.get("matrix_height", 1))
    x = max(0, min(width - 1, int(x)))
    y = max(0, min(height - 1, int(y)))
    first = str(project.get("matrix_first_led", "top-left"))
    orientation = str(project.get("matrix_orientation", "horizontal"))
    serpentine = bool(project.get("matrix_serpentine", False))
    start_right = first.endswith("right")
    start_bottom = first.startswith("bottom")
    if orientation == "vertical":
        major = (width - 1 - x) if start_right else x
        minor = (height - 1 - y) if start_bottom else y
        if serpentine and major % 2 == 1:
            minor = height - 1 - minor
        return major * height + minor
    major = (height - 1 - y) if start_bottom else y
    minor = (width - 1 - x) if start_right else x
    if serpentine and major % 2 == 1:
        minor = width - 1 - minor
    return major * width + minor


def generate_wled_ledmap(raw: dict[str, Any] | None) -> dict[str, Any] | None:
    project = normalize_project(raw)
    if not is_matrix_project(project):
        return None
    width = int(project["matrix_width"])
    height = int(project["matrix_height"])
    return {
        "map": [matrix_xy_to_index(project, x, y) for y in range(height) for x in range(width)],
        "width": width,
        "height": height,
    }


def _segment_virtual_position(segment: dict[str, Any], absolute_index: int) -> tuple[int, float]:
    length = max(1, int(segment["stop"]) - int(segment["start"]))
    local = absolute_index - int(segment["start"])
    if segment.get("reverse"):
        local = length - 1 - local
    if segment.get("mirror") and length > 1:
        half = max(1, math.ceil(length / 2))
        if local >= half:
            local = length - 1 - local
    local = (local + int(segment.get("offset", 0))) % length
    return local, local / max(1, length - 1)


def _segment_matrix_position(segment: dict[str, Any], x: int, y: int) -> tuple[int, float, float, float]:
    width = max(1, int(segment["stop"]) - int(segment["start"]))
    height = max(1, int(segment["stopY"]) - int(segment["startY"]))
    local_x = x - int(segment["start"])
    local_y = y - int(segment["startY"])
    if segment.get("reverse"):
        local_x = width - 1 - local_x
    if segment.get("mirror") and width > 1:
        half = max(1, math.ceil(width / 2))
        if local_x >= half:
            local_x = width - 1 - local_x
    local_x = (local_x + int(segment.get("offset", 0))) % width
    ux = local_x / max(1, width - 1)
    uy = local_y / max(1, height - 1)
    local = local_y * width + local_x
    return local, (ux + uy) / 2.0, ux, uy


def _hash01(seed: int) -> float:
    value = (seed * 1103515245 + 12345) & 0x7fffffff
    return (value % 10000) / 10000.0


def _render_effect(project: dict[str, Any], segment: dict[str, Any], absolute_index: int, frame_index: int, *, xy: tuple[int, int] | None = None) -> tuple[int, int, int]:
    primary = _hex_to_rgb(segment["colors"][0])
    secondary = _hex_to_rgb(segment["colors"][1])
    tertiary = _hex_to_rgb(segment["colors"][2])
    if xy is not None:
        local, x, ux, uy = _segment_matrix_position(segment, xy[0], xy[1])
        length = max(1, (int(segment["stop"]) - int(segment["start"])) * (int(segment["stopY"]) - int(segment["startY"])))
    else:
        length = max(1, int(segment["stop"]) - int(segment["start"]))
        local, x = _segment_virtual_position(segment, absolute_index)
        ux, uy = x, 0.0
    speed = int(segment.get("speed", 128)) / 255.0
    intensity = int(segment.get("intensity", 128)) / 255.0
    phase = (frame_index * (0.02 + speed * 0.18)) % 1.0
    effect = segment["effect"]

    group = int(segment.get("grouping", 1))
    spacing = int(segment.get("spacing", 0))
    cycle = max(1, group + spacing)
    grouped_on = (local % cycle) < group

    if effect == "solid":
        rgb = primary
    elif effect == "gradient":
        rgb = sample_palette(project, segment["palette"], x)
    elif effect == "breathe":
        pulse = 0.18 + 0.82 * ((math.sin((frame_index * (0.12 + speed * 0.6)) + math.pi * 1.5) + 1.0) / 2.0)
        rgb = _scale(primary, pulse)
    elif effect == "chase":
        dot = int((phase * length) % length)
        distance = min((local - dot) % length, (dot - local) % length)
        width = max(1, round(1 + intensity * 8))
        if grouped_on and distance <= width:
            rgb = sample_palette(project, segment["palette"], (x + phase) % 1.0)
        else:
            rgb = _scale(secondary, 0.25)
    elif effect == "rainbow":
        rgb = sample_palette(project, segment["palette"], (x + phase) % 1.0)
    elif effect == "twinkle":
        seed = absolute_index * 97 + int(frame_index * (1 + speed * 10)) * 131
        star = _hash01(seed)
        threshold = 0.94 - intensity * 0.25
        if star > threshold:
            rgb = sample_palette(project, segment["palette"], star)
        else:
            rgb = _scale(secondary, 0.12)
    elif effect == "scanner":
        travel = (math.sin(frame_index * (0.05 + speed * 0.18)) + 1.0) / 2.0
        center = travel * (length - 1)
        distance = abs(local - center)
        trail = max(1.0, 2.0 + intensity * 12.0)
        rgb = _mix(_scale(secondary, 0.08), primary, max(0.0, 1.0 - distance / trail))
    elif effect == "wipe":
        fill = int((phase * (length + 1)) % (length + 1))
        rgb = primary if local <= fill else _scale(secondary, 0.12)
    elif effect == "sparkle":
        seed = absolute_index * 193 + frame_index * max(1, round(1 + speed * 12))
        spark = _hash01(seed)
        rgb = tertiary if spark > (0.985 - intensity * 0.12) else primary
    elif effect == "plasma2d":
        wave = (math.sin((ux + phase) * math.tau * (1.0 + intensity * 3.0)) + math.cos((uy - phase) * math.tau * (1.0 + speed * 3.0)) + 2.0) / 4.0
        rgb = sample_palette(project, segment["palette"], wave)
    elif effect == "radial2d":
        distance = math.sqrt((ux - 0.5) ** 2 + (uy - 0.5) ** 2) * 1.414
        rgb = sample_palette(project, segment["palette"], (distance - phase) % 1.0)
    elif effect == "matrixrain":
        column_seed = _hash01((xy[0] if xy else absolute_index) * 53 + 17)
        drop = (phase * (1.0 + speed * 4.0) + column_seed) % 1.0
        distance = abs(uy - drop)
        tail = max(0.05, 0.35 * intensity)
        gain = max(0.0, 1.0 - distance / tail)
        rgb = _mix(_scale(secondary, 0.05), primary, gain)
        if gain > 0.8:
            rgb = _mix(rgb, tertiary, 0.45)
    elif effect == "fire2d":
        seed = _hash01((xy[0] if xy else local) * 71 + frame_index * 19)
        heat = max(0.0, 1.0 - uy) * (0.65 + 0.35 * seed)
        heat += 0.18 * math.sin((ux * 5.0 + phase * 8.0) * math.tau)
        rgb = sample_palette(project, segment["palette"], max(0.0, min(1.0, heat)))
    else:
        rgb = primary

    segment_gain = int(segment.get("brightness", 255)) / 255.0
    global_gain = int(project.get("brightness", 255)) / 255.0
    return _scale(rgb, segment_gain * global_gain)


def _render_strip_frame(project: dict[str, Any], frame_index: int, preview_limit: int | None) -> dict[str, Any]:
    led_count = project["led_count"]
    limit = led_count if preview_limit is None else min(led_count, max(1, preview_limit))
    stride = max(1, math.ceil(led_count / limit))
    leds = ["#000000" for _ in range(math.ceil(led_count / stride))]
    for segment in project["segments"]:
        if not segment.get("enabled", True):
            continue
        for absolute in range(segment["start"], segment["stop"], stride):
            slot = min(len(leds) - 1, absolute // stride)
            leds[slot] = _rgb_to_hex(_render_effect(project, segment, absolute, frame_index))
    return {"leds": leds, "preview_stride": stride}


def _render_matrix_frame(project: dict[str, Any], frame_index: int, preview_limit: int | None) -> dict[str, Any]:
    width = int(project["matrix_width"])
    height = int(project["matrix_height"])
    total = width * height
    limit = total if preview_limit is None else min(total, max(1, preview_limit))
    cell_stride = max(1, math.ceil(math.sqrt(total / limit)))
    sample_width = math.ceil(width / cell_stride)
    sample_height = math.ceil(height / cell_stride)
    grid = [["#000000" for _ in range(sample_width)] for _ in range(sample_height)]
    indices = [[-1 for _ in range(sample_width)] for _ in range(sample_height)]
    for gy, y in enumerate(range(0, height, cell_stride)):
        for gx, x in enumerate(range(0, width, cell_stride)):
            physical = matrix_xy_to_index(project, x, y)
            color = "#000000"
            for segment in project["segments"]:
                if not segment.get("enabled", True):
                    continue
                if segment["start"] <= x < segment["stop"] and segment["startY"] <= y < segment["stopY"]:
                    color = _rgb_to_hex(_render_effect(project, segment, physical, frame_index, xy=(x, y)))
            grid[gy][gx] = color
            indices[gy][gx] = physical
    return {
        "leds": [color for row in grid for color in row],
        "preview_stride": cell_stride,
        "matrix": {
            "width": width,
            "height": height,
            "sample_width": sample_width,
            "sample_height": sample_height,
            "cell_stride": cell_stride,
            "grid": grid,
            "indices": indices,
            "orientation": project["matrix_orientation"],
            "serpentine": project["matrix_serpentine"],
            "first_led": project["matrix_first_led"],
        },
    }


def render_frame(raw: dict[str, Any] | None, frame_index: int = 0, *, preview_limit: int | None = None) -> dict[str, Any]:
    project = normalize_project(raw)
    rendered = _render_matrix_frame(project, frame_index, preview_limit) if is_matrix_project(project) else _render_strip_frame(project, frame_index, preview_limit)
    rendered.update({
        "frame_index": frame_index,
        "led_count": project["led_count"],
        "layout": project["layout"],
        "segments": project["segments"],
    })
    return rendered


def generate_preview(raw: dict[str, Any] | None, frames: int = 12) -> dict[str, Any]:
    project = normalize_project(raw)
    frame_count = _int_value(frames, "frames", minimum=1, maximum=MAX_FRAMES, default=12)
    rendered = [render_frame(project, index, preview_limit=MAX_PREVIEW_LEDS) for index in range(frame_count)]
    unique_colors = sorted({color for frame in rendered for color in frame["leds"]})
    estimated_ma = round(project["led_count"] * 60 * (project["brightness"] / 255.0), 1)
    warnings: list[str] = []
    if project["power_limit_ma"] and estimated_ma > project["power_limit_ma"]:
        warnings.append(f"Estimated full-white current {estimated_ma:.0f} mA exceeds configured limit {project['power_limit_ma']} mA.")
    if project["led_count"] > MAX_PREVIEW_LEDS:
        warnings.append(f"Preview is down-sampled by {rendered[0]['preview_stride']}x from {project['led_count']} LEDs.")
    if is_matrix_project(project):
        warnings.append("Matrix preview uses logical top-left coordinates and the configured ledmap to show physical LED indices.")
    return {
        "project": project,
        "frames": rendered,
        "summary": {
            "frame_count": frame_count,
            "unique_preview_colors": len(unique_colors),
            "estimated_full_white_ma": estimated_ma,
            "warnings": warnings,
        },
    }


def _rgb_array(color: str) -> list[int]:
    return list(_hex_to_rgb(color))


def export_wled_state(raw: dict[str, Any] | None) -> dict[str, Any]:
    project = normalize_project(raw)
    seg = []
    for index, segment in enumerate(project["segments"]):
        item = {
            "id": index,
            "n": segment["name"],
            "start": segment["start"],
            "stop": segment["stop"],
            "on": bool(segment["enabled"]),
            "bri": segment["brightness"],
            "col": [_rgb_array(color) for color in segment["colors"][:3]],
            "fx": WLED_EFFECT_IDS.get(segment["effect"], 0),
            "sx": segment["speed"],
            "ix": segment["intensity"],
            "pal": WLED_PALETTE_IDS.get(segment["palette"], 0),
            "rev": bool(segment["reverse"]),
            "mi": bool(segment["mirror"]),
            "grp": segment["grouping"],
            "spc": segment["spacing"],
            "of": segment["offset"],
            "sel": bool(segment["selected"]),
        }
        if is_matrix_project(project):
            item["startY"] = segment["startY"]
            item["stopY"] = segment["stopY"]
        seg.append(item)
    state = {"on": True, "bri": project["brightness"], "mainseg": 0, "seg": seg}
    if is_matrix_project(project):
        state["ledmap"] = 0
    return state


def import_wled_state(raw_state: dict[str, Any] | None) -> dict[str, Any]:
    raw_state = raw_state or {}
    seg_raw = raw_state.get("seg") or []
    if isinstance(seg_raw, dict):
        seg_raw = [seg_raw]
    segments = []
    effect_by_id = {value: key for key, value in WLED_EFFECT_IDS.items()}
    palette_by_id = {value: key for key, value in WLED_PALETTE_IDS.items()}
    led_count = 1
    matrix_width = 1
    matrix_height = 1
    has_2d = False
    for index, segment in enumerate(seg_raw[:MAX_SEGMENTS]):
        if not isinstance(segment, dict):
            continue
        colors = []
        for color in segment.get("col") or []:
            if isinstance(color, str):
                colors.append(normalize_color(color))
            elif isinstance(color, list) and len(color) >= 3:
                colors.append(_rgb_to_hex((int(color[0]), int(color[1]), int(color[2]))))
        start = _int_value(segment.get("start"), "segment start", minimum=0, maximum=MAX_LEDS - 1, default=0)
        stop = _int_value(segment.get("stop") or segment.get("len"), "segment stop", minimum=start + 1, maximum=MAX_LEDS, default=max(start + 1, 60))
        start_y = _int_value(segment.get("startY") if "startY" in segment else segment.get("start_y"), "segment startY", minimum=0, maximum=MAX_MATRIX_HEIGHT - 1, default=0)
        stop_y = _int_value(segment.get("stopY") if "stopY" in segment else segment.get("stop_y"), "segment stopY", minimum=start_y + 1, maximum=MAX_MATRIX_HEIGHT, default=1)
        if "startY" in segment or "stopY" in segment or "start_y" in segment or "stop_y" in segment:
            has_2d = True
            matrix_width = max(matrix_width, stop)
            matrix_height = max(matrix_height, stop_y)
        led_count = max(led_count, stop if not has_2d else matrix_width * matrix_height)
        segments.append({
            "id": index,
            "name": _clean_text(segment.get("n") or segment.get("name") or f"Segment {index + 1}", 64),
            "start": start,
            "stop": stop,
            "startY": start_y,
            "stopY": stop_y,
            "enabled": _bool_value(segment.get("on"), True),
            "selected": _bool_value(segment.get("sel"), index == 0),
            "reverse": _bool_value(segment.get("rev"), False),
            "mirror": _bool_value(segment.get("mi"), False),
            "effect": effect_by_id.get(_int_value(segment.get("fx"), "fx", minimum=0, maximum=999, default=0), "solid"),
            "palette": palette_by_id.get(_int_value(segment.get("pal"), "pal", minimum=0, maximum=255, default=0), "default"),
            "speed": _int_value(segment.get("sx"), "speed", minimum=0, maximum=255, default=128),
            "intensity": _int_value(segment.get("ix"), "intensity", minimum=0, maximum=255, default=128),
            "brightness": _int_value(segment.get("bri"), "segment brightness", minimum=0, maximum=255, default=255),
            "grouping": _int_value(segment.get("grp"), "grouping", minimum=1, maximum=255, default=1),
            "spacing": _int_value(segment.get("spc"), "spacing", minimum=0, maximum=255, default=0),
            "offset": _int_value(segment.get("of"), "offset", minimum=-MAX_LEDS, maximum=MAX_LEDS, default=0),
            "colors": colors or DEFAULT_SEGMENT["colors"],
        })
    project = {
        "name": "Imported WLED Pattern",
        "driver": "wled-json",
        "layout": "matrix" if has_2d else "strip",
        "led_count": led_count,
        "matrix_width": matrix_width if has_2d else led_count,
        "matrix_height": matrix_height if has_2d else 1,
        "matrix_orientation": "horizontal",
        "matrix_serpentine": True if has_2d else False,
        "matrix_first_led": "top-left",
        "brightness": _int_value(raw_state.get("bri"), "brightness", minimum=0, maximum=255, default=160),
        "segments": segments or [{**DEFAULT_SEGMENT, "stop": led_count}],
    }
    return normalize_project(project)


def export_custom_palette_files(raw: dict[str, Any] | None) -> dict[str, str]:
    project = normalize_project(raw)
    files: dict[str, str] = {}
    for index, palette in enumerate(project["custom_palettes"]):
        data: list[int] = []
        for stop in palette["stops"]:
            r, g, b = _hex_to_rgb(stop["color"])
            data.extend([int(stop["pos"]), r, g, b])
        files[f"wled/palette{index}.json"] = json.dumps({"palette": data}, indent=2) + "\n"
    ledmap = generate_wled_ledmap(project)
    if ledmap is not None:
        files["wled/ledmap.json"] = json.dumps(ledmap, separators=(",", ":")) + "\n"
    return files


def _segment_array_c(project: dict[str, Any]) -> str:
    lines = []
    for segment in project["segments"]:
        r, g, b = _hex_to_rgb(segment["colors"][0])
        lines.append(
            f"  {{{segment['start']}u, {segment['stop']}u, {segment['startY']}u, {segment['stopY']}u, {segment['speed']}u, {segment['intensity']}u, "
            f"{segment['brightness']}u, {r}u, {g}u, {b}u}}, /* {segment['name']} / {segment['effect']} */"
        )
    return "\n".join(lines)


def _c_ledmap_array(project: dict[str, Any]) -> str:
    ledmap = generate_wled_ledmap(project) or {"map": list(range(project["led_count"]))}
    values = [f"{int(item)}u" for item in ledmap["map"]]
    rows = [", ".join(values[i:i + 16]) for i in range(0, len(values), 16)]
    return ",\n  ".join(rows)


def generate_c_renderer(raw: dict[str, Any] | None) -> str:
    project = normalize_project(raw)
    matrix_code = ""
    matrix_render = ""
    if is_matrix_project(project):
        matrix_code = f"""
#define NEOPIXEL_MATRIX_WIDTH {project['matrix_width']}u
#define NEOPIXEL_MATRIX_HEIGHT {project['matrix_height']}u
static const uint16_t NEOPIXEL_LED_MAP[NEOPIXEL_LED_COUNT] = {{
  {_c_ledmap_array(project)}
}};
"""
        matrix_render = """
    for (uint16_t y = seg->start_y; y < seg->stop_y && y < NEOPIXEL_MATRIX_HEIGHT; ++y) {
      for (uint16_t x = seg->start; x < seg->stop && x < NEOPIXEL_MATRIX_WIDTH; ++x) {
        uint16_t natural = (uint16_t)(y * NEOPIXEL_MATRIX_WIDTH + x);
        uint16_t i = NEOPIXEL_LED_MAP[natural];
        if (i >= count) { continue; }
        pixels[i].r = scale8(seg->r, gain);
        pixels[i].g = scale8(seg->g, gain);
        pixels[i].b = scale8(seg->b, gain);
      }
    }
"""
    else:
        matrix_render = """
    for (size_t i = seg->start; i < seg->stop && i < count; ++i) {
      pixels[i].r = scale8(seg->r, gain);
      pixels[i].g = scale8(seg->g, gain);
      pixels[i].b = scale8(seg->b, gain);
    }
"""
    return f"""/* Generated by Pin Configurator NeoPixel Pattern Editor. */
#include <stdint.h>
#include <stddef.h>

#define NEOPIXEL_LED_COUNT {project['led_count']}u
#define NEOPIXEL_SEGMENT_COUNT {len(project['segments'])}u
#define NEOPIXEL_DEFAULT_BRIGHTNESS {project['brightness']}u
{matrix_code}
typedef struct {{ uint8_t r, g, b; }} neopixel_rgb_t;
typedef struct {{
  uint16_t start;
  uint16_t stop;
  uint16_t start_y;
  uint16_t stop_y;
  uint8_t speed;
  uint8_t intensity;
  uint8_t brightness;
  uint8_t r;
  uint8_t g;
  uint8_t b;
}} neopixel_segment_t;

static const neopixel_segment_t NEOPIXEL_SEGMENTS[NEOPIXEL_SEGMENT_COUNT] = {{
{_segment_array_c(project)}
}};

static uint8_t scale8(uint8_t value, uint8_t amount) {{
  return (uint8_t)(((uint16_t)value * (uint16_t)amount) / 255u);
}}

void neopixel_render_frame(neopixel_rgb_t *pixels, size_t count, uint32_t frame) {{
  for (size_t i = 0; i < count; ++i) {{
    pixels[i] = (neopixel_rgb_t){{0, 0, 0}};
  }}
  for (size_t s = 0; s < NEOPIXEL_SEGMENT_COUNT; ++s) {{
    const neopixel_segment_t *seg = &NEOPIXEL_SEGMENTS[s];
    uint8_t gain = scale8(seg->brightness, NEOPIXEL_DEFAULT_BRIGHTNESS);
{matrix_render}  }}
  (void)frame;
}}
"""


def generate_zephyr_main(raw: dict[str, Any] | None) -> str:
    project = normalize_project(raw)
    title = "LED matrix" if is_matrix_project(project) else "LED strip"
    return f"""/* Generated Zephyr LED strip demo for {project['name']} ({title}). */
#include <zephyr/device.h>
#include <zephyr/drivers/led_strip.h>
#include <zephyr/kernel.h>
#include <zephyr/logging/log.h>
#include "neopixel_pattern.h"

LOG_MODULE_REGISTER(neopixel_pattern, LOG_LEVEL_INF);

#define STRIP_NODE DT_ALIAS(led_strip)
#if !DT_NODE_HAS_STATUS(STRIP_NODE, okay)
#error "Define alias led-strip = &your_led_strip_node in the generated overlay."
#endif

static const struct device *const strip = DEVICE_DT_GET(STRIP_NODE);
static neopixel_rgb_t pattern_pixels[NEOPIXEL_LED_COUNT];
static struct led_rgb zephyr_pixels[NEOPIXEL_LED_COUNT];

int main(void) {{
  if (!device_is_ready(strip)) {{
    LOG_ERR("LED strip device is not ready");
    return 0;
  }}
  uint32_t frame = 0;
  while (1) {{
    neopixel_render_frame(pattern_pixels, NEOPIXEL_LED_COUNT, frame++);
    for (size_t i = 0; i < NEOPIXEL_LED_COUNT; ++i) {{
      zephyr_pixels[i].r = pattern_pixels[i].r;
      zephyr_pixels[i].g = pattern_pixels[i].g;
      zephyr_pixels[i].b = pattern_pixels[i].b;
    }}
    (void)led_strip_update_rgb(strip, zephyr_pixels, NEOPIXEL_LED_COUNT);
    k_sleep(K_MSEC({round(1000 / project['fps'])}));
  }}
}}
"""


def generate_zephyr_overlay(raw: dict[str, Any] | None) -> str:
    project = normalize_project(raw)
    pin_note = project["data_pin"] or "<set data pin in board pinctrl/SPI/I2S binding>"
    layout_note = f"Matrix {project['matrix_width']}x{project['matrix_height']} mapped through generated ledmap" if is_matrix_project(project) else "Linear strip"
    return f"""/* Generated overlay starter for {project['chipset']} / {project['color_order'].upper()}.
 * Layout: {layout_note}.
 * Board-specific LED-strip bindings differ. Keep this file as a safe annotated
 * starting point and adapt bus/pinctrl details to your board.
 * Requested data pin: {pin_note}
 */
/ {{
    aliases {{
        led-strip = &generated_led_strip;
    }};
}};

/* Example shape for Zephyr led-strip compatible drivers. Replace the bus node
 * and required properties with the binding used by your board/SoC.
 */
&spi0 {{
    status = "okay";
    generated_led_strip: led_strip@0 {{
        compatible = "worldsemi,ws2812-spi";
        reg = <0>;
        chain-length = <{project['led_count']}>;
        spi-max-frequency = <4000000>;
        color-mapping = <LED_COLOR_ID_GREEN LED_COLOR_ID_RED LED_COLOR_ID_BLUE>;
    }};
}};
"""


def _arduino_ledmap_array(project: dict[str, Any]) -> str:
    ledmap = generate_wled_ledmap(project) or {"map": list(range(project["led_count"]))}
    values = [str(int(item)) for item in ledmap["map"]]
    return ",\n  ".join(", ".join(values[i:i + 16]) for i in range(0, len(values), 16))


def generate_arduino_fastled(raw: dict[str, Any] | None) -> str:
    project = normalize_project(raw)
    pin = project["data_pin"] or "6"
    chipset = "WS2812B" if project["chipset"] in {"ws2812", "ws2812b"} else project["chipset"].upper()
    order = project["color_order"].upper().replace("W", "")
    matrix_defs = ""
    if is_matrix_project(project):
        matrix_defs = f"""
#define MATRIX_WIDTH {project['matrix_width']}
#define MATRIX_HEIGHT {project['matrix_height']}
const uint16_t MATRIX_MAP[LED_COUNT] = {{
  {_arduino_ledmap_array(project)}
}};
"""
    return f"""// Generated by Pin Configurator NeoPixel Pattern Editor.
#include <FastLED.h>

#define LED_PIN {pin}
#define LED_COUNT {project['led_count']}
#define COLOR_ORDER {order}
#define CHIPSET {chipset}
#define FRAME_DELAY_MS {round(1000 / project['fps'])}
{matrix_defs}
CRGB leds[LED_COUNT];

void setup() {{
  FastLED.addLeds<CHIPSET, LED_PIN, COLOR_ORDER>(leds, LED_COUNT);
  FastLED.setBrightness({project['brightness']});
}}

void loop() {{
  static uint32_t frame = 0;
  fill_solid(leds, LED_COUNT, CRGB::Black);
{_arduino_segments(project)}
  FastLED.show();
  frame++;
  delay(FRAME_DELAY_MS);
}}
"""


def _arduino_segments(project: dict[str, Any]) -> str:
    lines: list[str] = []
    for segment in project["segments"]:
        r, g, b = _hex_to_rgb(segment["colors"][0])
        lines.append(f"  // {segment['name']} / {segment['effect']}")
        if is_matrix_project(project):
            lines.append(f"  for (int y = {segment['startY']}; y < {segment['stopY']} && y < MATRIX_HEIGHT; ++y) {{")
            lines.append(f"    for (int x = {segment['start']}; x < {segment['stop']} && x < MATRIX_WIDTH; ++x) {{")
            lines.append(f"      uint16_t idx = MATRIX_MAP[y * MATRIX_WIDTH + x];")
            lines.append(f"      if (idx < LED_COUNT) leds[idx] = CRGB({r}, {g}, {b});")
            lines.append("    }")
            lines.append("  }")
        else:
            lines.append(f"  for (int i = {segment['start']}; i < {segment['stop']} && i < LED_COUNT; ++i) {{ leds[i] = CRGB({r}, {g}, {b}); }}")
    return "\n".join(lines)


def generate_presets_json(raw: dict[str, Any] | None) -> dict[str, Any]:
    project = normalize_project(raw)
    preset = {
        "n": project["name"][:32],
        "ql": "NP",
        "on": True,
        "bri": project["brightness"],
        "mainseg": 0,
        "seg": export_wled_state(project)["seg"],
    }
    if is_matrix_project(project):
        preset["ledmap"] = 0
    return {"1": preset}


def generate_artifacts(raw: dict[str, Any] | None) -> dict[str, str]:
    project = normalize_project(raw)
    preview = generate_preview(project, frames=12)
    wled_state = export_wled_state(project)
    files = {
        "README.md": _readme(project),
        "pattern/neopixel_pattern.project.json": json.dumps(project, indent=2) + "\n",
        "pattern/preview_frames.json": json.dumps(preview, indent=2) + "\n",
        "wled/state.json": json.dumps(wled_state, indent=2) + "\n",
        "wled/presets.json": json.dumps(generate_presets_json(project), indent=2) + "\n",
        "zephyr/CMakeLists.txt": "cmake_minimum_required(VERSION 3.20.0)\nfind_package(Zephyr REQUIRED HINTS $ENV{ZEPHYR_BASE})\nproject(pin_configurator_neopixel_pattern)\ntarget_sources(app PRIVATE src/main.c src/neopixel_pattern.c)\n",
        "zephyr/prj.conf": "CONFIG_LED_STRIP=y\nCONFIG_LOG=y\nCONFIG_MAIN_STACK_SIZE=2048\n",
        "zephyr/app.overlay": generate_zephyr_overlay(project),
        "zephyr/src/main.c": generate_zephyr_main(project),
        "zephyr/src/neopixel_pattern.c": generate_c_renderer(project),
        "zephyr/src/neopixel_pattern.h": _pattern_header(project),
        "arduino/fastled_pattern/fastled_pattern.ino": generate_arduino_fastled(project),
    }
    files.update(export_custom_palette_files(project))
    return files


def _pattern_header(project: dict[str, Any] | None = None) -> str:
    project = normalize_project(project or {})
    matrix = ""
    if is_matrix_project(project):
        matrix = f"\n#define NEOPIXEL_MATRIX_WIDTH {project['matrix_width']}u\n#define NEOPIXEL_MATRIX_HEIGHT {project['matrix_height']}u\n"
    return f"""#pragma once
#include <stddef.h>
#include <stdint.h>

typedef struct {{ uint8_t r, g, b; }} neopixel_rgb_t;
void neopixel_render_frame(neopixel_rgb_t *pixels, size_t count, uint32_t frame);

#ifndef NEOPIXEL_LED_COUNT
#define NEOPIXEL_LED_COUNT {project['led_count']}u
#endif{matrix}
"""


def _readme(project: dict[str, Any]) -> str:
    layout = "matrix" if is_matrix_project(project) else "strip"
    matrix_notes = ""
    if is_matrix_project(project):
        matrix_notes = f"""
- Matrix size: {project['matrix_width']} x {project['matrix_height']}
- First LED: {project['matrix_first_led']}
- Orientation: {project['matrix_orientation']}
- Serpentine: {project['matrix_serpentine']}
- WLED `wled/ledmap.json` is included. Upload it through the WLED `/edit` page when your physical wiring should be mapped to logical top-left matrix coordinates.
"""
    return f"""# {project['name']}

Generated by Pin Configurator's NeoPixel Pattern Editor.

## Contents

- `pattern/neopixel_pattern.project.json` - normalized editor model
- `pattern/preview_frames.json` - rendered preview frames for offline inspection
- `wled/state.json` - WLED JSON API compatible state export
- `wled/presets.json` - WLED preset backup starter
- `wled/ledmap.json` - WLED matrix mapping file when layout is matrix
- `zephyr/` - Zephyr `led_strip` starter app
- `arduino/fastled_pattern/` - FastLED starter sketch

## Hardware notes

- Layout: {layout}
- LED count: {project['led_count']}
{matrix_notes}- Chipset: {project['chipset']}
- Color order: {project['color_order'].upper()}
- Data pin: {project['data_pin'] or 'not specified'}
- Preview FPS: {project['fps']}

The generated Zephyr overlay is intentionally an annotated starter because LED
strip bindings and pinctrl details differ between boards. Validate voltage
levels, current budget, level shifting, and the exact bus binding before driving
a real LED strip or matrix.
"""


def write_bundle_zip(raw: dict[str, Any] | None, destination: str | Path | None = None) -> Path:
    files = generate_artifacts(raw)
    if destination is None:
        handle = tempfile.NamedTemporaryFile(prefix="neopixel-pattern-bundle-", suffix=".zip", delete=False)
        path = Path(handle.name)
        handle.close()
    else:
        path = Path(destination)
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, content in sorted(files.items()):
            zf.writestr(name, content)
    return path


def bundle_digest(raw: dict[str, Any] | None) -> dict[str, Any]:
    files = generate_artifacts(raw)
    digest = sha256()
    for name, content in sorted(files.items()):
        digest.update(name.encode("utf-8"))
        digest.update(b"\0")
        digest.update(content.encode("utf-8"))
    return {"files": len(files), "sha256": digest.hexdigest()}


def capabilities() -> dict[str, Any]:
    return {
        "effects": EFFECTS,
        "palettes": [
            {"id": palette_id, "name": palette_id.replace("_", " ").title(), "stops": [{"pos": pos, "color": color} for pos, color in stops]}
            for palette_id, stops in PALETTES.items()
        ],
        "matrix_presets": [{"id": preset_id, **preset} for preset_id, preset in MATRIX_PRESETS.items()],
        "matrix_first_leds": ["top-left", "top-right", "bottom-left", "bottom-right"],
        "matrix_orientations": ["horizontal", "vertical"],
        "max_leds": MAX_LEDS,
        "max_preview_leds": MAX_PREVIEW_LEDS,
        "max_segments": MAX_SEGMENTS,
        "exports": ["WLED JSON state", "WLED presets.json", "WLED ledmap.json", "Zephyr led_strip starter", "Arduino FastLED starter", "matrix preview frames"],
    }
