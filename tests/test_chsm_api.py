# SPDX-License-Identifier: Apache-2.0
"""Flask API coverage for CHSM generation."""

from src.chsm_unified import sample_machine


def test_chsm_generate_api_returns_artifact_bundle(client):
    response = client.post("/api/chsm/generate", json={"machine": sample_machine()})
    assert response.status_code == 200
    data = response.get_json()
    assert data["findings"] == []
    assert "chsm/TrafficLightController.c" in data["artifacts"]
    assert "chsm/state_machine.mmd" in data["artifacts"]


def test_chsm_validate_api_returns_findings(client):
    response = client.post(
        "/api/chsm/validate",
        json={"machine": {"name": "Broken", "states": [{"id": "a"}], "transitions": [{"source": "a", "target": "b", "event": "GO"}]}},
    )
    assert response.status_code == 200
    codes = {finding["code"] for finding in response.get_json()["findings"]}
    assert "BAD_TRANSITION_TARGET" in codes
