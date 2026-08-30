# SPDX-License-Identifier: Apache-2.0

from src.config_merge import config_key, merge_prj_conf


def test_config_key_supports_enabled_and_disabled_symbols():
    assert config_key("CONFIG_UART=y") == "CONFIG_UART"
    assert config_key("# CONFIG_UART is not set") == "CONFIG_UART"
    assert config_key("# ordinary comment") is None


def test_merge_matches_exact_symbols_not_substrings():
    existing = "CONFIG_FOO_BAR=y\n"
    generated = "CONFIG_FOO=y\n"
    assert merge_prj_conf(existing, generated) == (
        "CONFIG_FOO_BAR=y\n\nCONFIG_FOO=y\n"
    )


def test_merge_replaces_existing_value_and_preserves_comments():
    existing = "# user comment\nCONFIG_UART=n\nCONFIG_SPI=y\n"
    generated = "CONFIG_UART=y\n"
    assert merge_prj_conf(existing, generated) == (
        "# user comment\nCONFIG_UART=y\nCONFIG_SPI=y\n"
    )


def test_merge_replaces_not_set_form():
    existing = "# CONFIG_I2C is not set\n"
    generated = "CONFIG_I2C=y\n"
    assert merge_prj_conf(existing, generated) == "CONFIG_I2C=y\n"


def test_last_generated_value_wins_without_duplicates():
    generated = "CONFIG_GPIO=n\nCONFIG_GPIO=y\n"
    assert merge_prj_conf("", generated) == "CONFIG_GPIO=y\n"
