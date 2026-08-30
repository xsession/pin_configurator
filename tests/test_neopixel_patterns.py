from __future__ import annotations

import json
import zipfile

import pytest

from src import neopixel_patterns as neo


def base_project(**updates):
    project = {
        "name": "Panel Alert",
        "led_count": 32,
        "brightness": 128,
        "fps": 30,
        "power_limit_ma": 1000,
        "chipset": "ws2812b",
        "color_order": "grb",
        "data_pin": "P0.06",
        "segments": [
            {
                "name": "Main",
                "start": 0,
                "stop": 32,
                "effect": "rainbow",
                "palette": "rainbow",
                "speed": 140,
                "intensity": 180,
                "colors": ["#ff0000", "#000000", "#ffffff"],
            }
        ],
    }
    project.update(updates)
    return project


def test_preview_is_deterministic_and_downsamples_large_strips():
    project = base_project(led_count=1024, segments=[{"start": 0, "stop": 1024, "effect": "twinkle", "palette": "fire"}])
    first = neo.generate_preview(project, frames=3)
    second = neo.generate_preview(project, frames=3)
    assert first["frames"] == second["frames"]
    assert first["frames"][0]["preview_stride"] == 2
    assert len(first["frames"][0]["leds"]) == 512
    assert first["summary"]["warnings"]


def test_wled_export_contains_segments_colors_effects_and_palette_ids():
    state = neo.export_wled_state(base_project())
    assert state["bri"] == 128
    assert state["seg"][0]["start"] == 0
    assert state["seg"][0]["stop"] == 32
    assert state["seg"][0]["col"][0] == [255, 0, 0]
    assert state["seg"][0]["fx"] == neo.WLED_EFFECT_IDS["rainbow"]
    assert state["seg"][0]["pal"] == neo.WLED_PALETTE_IDS["rainbow"]


def test_import_wled_state_round_trips_basic_segment_fields():
    imported = neo.import_wled_state({
        "bri": 77,
        "seg": [{
            "n": "Logo",
            "start": 4,
            "stop": 12,
            "fx": neo.WLED_EFFECT_IDS["wipe"],
            "pal": neo.WLED_PALETTE_IDS["fire"],
            "sx": 33,
            "ix": 44,
            "col": [[1, 2, 3], [4, 5, 6], [7, 8, 9]],
            "rev": True,
            "mi": True,
        }],
    })
    segment = imported["segments"][0]
    assert imported["brightness"] == 77
    assert imported["led_count"] == 12
    assert segment["name"] == "Logo"
    assert segment["effect"] == "wipe"
    assert segment["palette"] == "fire"
    assert segment["colors"][0] == "#010203"
    assert segment["reverse"] is True
    assert segment["mirror"] is True


def test_artifacts_include_wled_zephyr_arduino_and_preview_files():
    files = neo.generate_artifacts(base_project(custom_palettes=[{"name": "My", "id": "my", "stops": [{"pos": 0, "color": "#000000"}, {"pos": 255, "color": "#ffffff"}]}]))
    assert "wled/state.json" in files
    assert "wled/presets.json" in files
    assert "wled/palette0.json" in files
    assert "zephyr/src/main.c" in files
    assert "zephyr/src/neopixel_pattern.c" in files
    assert "arduino/fastled_pattern/fastled_pattern.ino" in files
    assert "pattern/preview_frames.json" in files
    assert "NEOPIXEL_LED_COUNT 32u" in files["zephyr/src/neopixel_pattern.c"]
    assert "FastLED.addLeds" in files["arduino/fastled_pattern/fastled_pattern.ino"]


def test_bundle_zip_is_created(tmp_path):
    path = neo.write_bundle_zip(base_project(), tmp_path / "bundle.zip")
    assert path.exists()
    with zipfile.ZipFile(path) as zf:
        names = set(zf.namelist())
    assert "README.md" in names
    assert "wled/state.json" in names


def test_control_characters_are_rejected():
    with pytest.raises(ValueError, match="Control characters"):
        neo.normalize_project(base_project(name="safe\nunsafe"))
    with pytest.raises(ValueError, match="Control characters"):
        neo.normalize_project(base_project(data_pin="GPIO1\nrm -rf"))


def test_flask_neopixel_endpoints():
    pytest.importorskip("flask")
    import server

    client = server.app.test_client()
    preview = client.post("/api/neopixel/preview", json={**base_project(), "frames": 2})
    assert preview.status_code == 200
    assert len(preview.get_json()["frames"]) == 2

    artifacts = client.post("/api/neopixel/artifacts", json=base_project())
    assert artifacts.status_code == 200
    assert "wled/state.json" in artifacts.get_json()["files"]

    imported = client.post("/api/neopixel/import-wled", json={"state": {"bri": 10, "seg": [{"start": 0, "stop": 5}]}})
    assert imported.status_code == 200
    assert imported.get_json()["led_count"] == 5


def test_matrix_preview_exports_grid_ledmap_and_2d_segments():
    project = base_project(
        layout="matrix",
        matrix_width=8,
        matrix_height=8,
        matrix_orientation="horizontal",
        matrix_serpentine=True,
        matrix_first_led="top-left",
        segments=[{"name": "Panel", "start": 0, "stop": 8, "startY": 0, "stopY": 8, "effect": "plasma2d", "palette": "rainbow"}],
    )
    preview = neo.generate_preview(project, frames=2)
    assert preview["project"]["layout"] == "matrix"
    assert preview["project"]["led_count"] == 64
    frame = preview["frames"][0]
    assert frame["matrix"]["width"] == 8
    assert len(frame["matrix"]["grid"]) == 8
    state = neo.export_wled_state(project)
    assert state["ledmap"] == 0
    assert state["seg"][0]["startY"] == 0
    assert state["seg"][0]["stopY"] == 8
    ledmap = neo.generate_wled_ledmap(project)
    assert ledmap == {"map": [0, 1, 2, 3, 4, 5, 6, 7, 15, 14, 13, 12, 11, 10, 9, 8, 16, 17, 18, 19, 20, 21, 22, 23, 31, 30, 29, 28, 27, 26, 25, 24, 32, 33, 34, 35, 36, 37, 38, 39, 47, 46, 45, 44, 43, 42, 41, 40, 48, 49, 50, 51, 52, 53, 54, 55, 63, 62, 61, 60, 59, 58, 57, 56], "width": 8, "height": 8}


def test_matrix_artifacts_include_ledmap_and_matrix_code():
    files = neo.generate_artifacts(base_project(
        layout="matrix",
        matrix_width=4,
        matrix_height=3,
        matrix_orientation="horizontal",
        matrix_serpentine=True,
        matrix_first_led="top-left",
        segments=[{"start": 0, "stop": 4, "startY": 0, "stopY": 3, "effect": "radial2d", "palette": "fire"}],
    ))
    assert "wled/ledmap.json" in files
    assert '"width":4' in files["wled/ledmap.json"]
    assert "NEOPIXEL_MATRIX_WIDTH 4u" in files["zephyr/src/neopixel_pattern.c"]
    assert "MATRIX_MAP" in files["arduino/fastled_pattern/fastled_pattern.ino"]


def test_import_wled_2d_segment_sets_matrix_layout():
    imported = neo.import_wled_state({
        "bri": 120,
        "seg": [{"start": 0, "stop": 16, "startY": 0, "stopY": 8, "fx": neo.WLED_EFFECT_IDS["plasma2d"]}],
    })
    assert imported["layout"] == "matrix"
    assert imported["matrix_width"] == 16
    assert imported["matrix_height"] == 8
    assert imported["led_count"] == 128
    assert imported["segments"][0]["effect"] == "plasma2d"


def test_matrix_dimension_product_is_limited():
    with pytest.raises(ValueError, match=r"matrix_width \* matrix_height"):
        neo.normalize_project(base_project(layout="matrix", matrix_width=128, matrix_height=128))
