import pytest

from src.kconfig_values import coerce_bool


@pytest.mark.parametrize("value", [True, 1, -1, "1", "true", "TRUE", "yes", "on", "y"])
def test_truthy_values(value):
    assert coerce_bool(value) is True


@pytest.mark.parametrize("value", [False, 0, 0.0, None, "", "0", "false", "FALSE", "no", "off", "n"])
def test_false_values(value):
    assert coerce_bool(value) is False


def test_unknown_value_uses_default():
    assert coerce_bool("unexpected", default=True) is True
    assert coerce_bool(object(), default=False) is False
