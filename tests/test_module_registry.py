# SPDX-License-Identifier: Apache-2.0
"""Pure Module Configurator regression coverage."""

from src.module_registry import ZEPHYR_MODULES, build_module_config, get_all_modules, get_module


def test_module_catalog_is_well_formed_and_unique():
    modules = get_all_modules()
    assert modules
    ids = [module["id"] for module in modules]
    assert len(ids) == len(set(ids))
    for module in modules:
        assert module["name"]
        assert module["categories"]
        keys = []
        for category in module["categories"]:
            assert category["id"] and category["title"]
            for option in category["options"]:
                assert option["key"].startswith("CONFIG_")
                assert option["type"] in {"bool", "int", "choice", "string"}
                assert "default" in option
                keys.append(option["key"])
        assert len(keys) == len(set(keys)), f"duplicate Kconfig key inside module {module['id']}"


def test_get_module_returns_catalog_entry():
    first = ZEPHYR_MODULES[0]
    assert get_module(first["id"])["name"] == first["name"]
    assert get_module("does-not-exist") is None


def test_module_config_boolean_strings_are_not_truthy_by_accident():
    # Pick the first module whose first option is a bool master switch.
    module = next(
        item for item in ZEPHYR_MODULES
        if item["categories"] and item["categories"][0]["options"]
        and item["categories"][0]["options"][0]["type"] == "bool"
    )
    key = module["categories"][0]["options"][0]["key"]
    disabled = build_module_config({module["id"]: {key: "false"}})
    enabled = build_module_config({module["id"]: {key: "true"}})
    assert f"{key}=n" in disabled["overlay_conf"]
    assert f"{key}=y" in enabled["overlay_conf"]


def test_module_config_int_coercion_and_invalid_fallback():
    candidate = None
    for module in ZEPHYR_MODULES:
        for category in module["categories"]:
            for option in category["options"]:
                if option["type"] == "int":
                    candidate = (module, option)
                    break
            if candidate:
                break
        if candidate:
            break
    assert candidate
    module, option = candidate
    changed = build_module_config({module["id"]: {option["key"]: "12345"}})
    assert f"{option['key']}=12345" in changed["overlay_conf"]
    invalid = build_module_config({module["id"]: {option["key"]: "not-an-int"}})
    assert f"{option['key']}={option['default']}" in invalid["overlay_conf"]


def test_module_config_string_values_are_quoted_for_kconfig():
    changed = build_module_config({"bluetooth": {"CONFIG_BT": True, "CONFIG_BT_DEVICE_NAME": "My BLE \"Node\""}})
    assert 'CONFIG_BT_DEVICE_NAME="My BLE \\"Node\\""' in changed["overlay_conf"]
    assert 'CONFIG_BT_DEVICE_NAME=My BLE' not in changed["overlay_conf"]


def test_module_catalog_uses_string_type_not_legacy_text_alias():
    for module in ZEPHYR_MODULES:
        for category in module["categories"]:
            for option in category["options"]:
                assert option["type"] != "text", option["key"]
