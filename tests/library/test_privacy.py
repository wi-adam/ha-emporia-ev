"""Check the shipped dependency and the offline capture sanitizer."""

from importlib.metadata import version
import json
from pathlib import Path

from scripts.scrub_fixtures import FAKE_TOKEN, _scrub

ROOT = Path(__file__).resolve().parents[2]


def test_pin_never_survives_scrubbing():
    for key in ("breakerPIN", "breakerPin", "breaker_pin"):
        assert _scrub({"items": [{key: "sensitive"}]}) == {"items": [{key: FAKE_TOKEN}]}
    for filename in ("devices.json", "device_status.json"):
        payload = json.loads((ROOT / "tests/library/fixtures" / filename).read_text())
        item = (
            payload["evChargers"][0]
            if "evChargers" in payload
            else payload["devices"][0]["evCharger"]
        )
        assert item["breakerPIN"] == FAKE_TOKEN


def test_pycognito_is_a_declared_runtime_requirement():
    manifest = json.loads((ROOT / "custom_components/emporia_ev/manifest.json").read_text())
    assert f"pycognito=={version('pycognito')}" in manifest["requirements"]
