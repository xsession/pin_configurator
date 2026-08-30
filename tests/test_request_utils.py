import pytest

from src.request_utils import JsonBodyError, require_json_object


class FakeRequest:
    def __init__(self, body, *, is_json=True):
        self.body = body
        self.is_json = is_json

    def get_json(self, *, silent=False):
        return self.body


def test_accepts_json_object():
    assert require_json_object(FakeRequest({"value": 1})) == {"value": 1}


def test_rejects_json_array():
    with pytest.raises(JsonBodyError, match="must be an object"):
        require_json_object(FakeRequest([1, 2]))


def test_rejects_invalid_or_empty_json():
    with pytest.raises(JsonBodyError, match="invalid or empty JSON"):
        require_json_object(FakeRequest(None))


def test_rejects_wrong_content_type():
    with pytest.raises(JsonBodyError, match="application/json"):
        require_json_object(FakeRequest({"x": 1}, is_json=False))
