"""Run via the isolated Green container in README.md with synthetic HTTP replies."""

import asyncio
from importlib.metadata import version
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from homeassistant import bootstrap, loader
from homeassistant.config_entries import SOURCE_USER, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError

DOMAIN = "emporia_ev"


class Response:
    def __init__(self, data, status=200):
        self.data = data
        self.status = status
        self.headers = {}

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    def raise_for_status(self):
        assert 200 <= self.status < 300

    async def read(self):
        return b"{}"

    async def json(self, **kwargs):
        return self.data


class Cloud:
    """Delayed write visibility, independent of the current poll snapshot."""

    def __init__(self):
        self.charger = {
            "deviceGid": 77,
            "loadGid": 5,
            "maxChargingRate": 40,
            "chargerOn": True,
            "chargingRate": 32,
            "icon": "Ready",
            "status": "Standby",
        }
        self.online = True
        self.code = 200
        self.writes = []
        self.refreshes = 0
        self.energy = None

    def post(self, url, **kwargs):
        assert url == "https://cognito-idp.us-east-2.amazonaws.com/"
        self.refreshes += 1
        return Response(
            {
                "AuthenticationResult": {
                    "IdToken": f"fake-id-{self.refreshes}",
                    "AccessToken": "fake-access",
                    "ExpiresIn": 3600,
                }
            }
        )

    def request(self, method, url, **kwargs):
        assert url.startswith("https://api.emporiaenergy.com/")
        assert kwargs["headers"]["authtoken"] == f"fake-id-{self.refreshes}"
        if method == "PUT":
            assert url.endswith("/devices/evcharger")
            b = kwargs["json"]
            assert b["deviceGid"] == 77 and b["maxChargingRate"] == self.charger["maxChargingRate"]
            self.writes.append((b["chargerOn"], b["chargingRate"]))
            return Response({}, 204)
        assert method == "GET"
        if self.code != 200:
            code = self.code
            self.code = 200
            return Response({}, code)
        if url.endswith("/devices"):
            return Response({"customerGid": 99, "devices": []})
        if url.endswith("/status"):
            return Response(
                {
                    "evChargers": [self.charger.copy()],
                    "devicesConnected": [{"deviceGid": 77, "connected": self.online}],
                }
            )
        assert "getDeviceListUsages" in url
        return Response(
            {
                "deviceListUsages": {
                    "devices": [{"deviceGid": 77, "channelUsages": [{"usage": self.energy}]}]
                }
            }
        )


async def check(hass):
    cloud = Cloud()
    with (
        patch("custom_components.emporia_ev.async_get_clientsession", return_value=cloud),
        patch(
            "custom_components.emporia_ev.config_flow.async_validate_login",
            return_value=("99", "fake-refresh"),
        ),
    ):
        flow = hass.config_entries.flow
        result = await flow.async_init(DOMAIN, context={"source": SOURCE_USER})
        result = await flow.async_configure(result["flow_id"], {"next_step_id": "password"})
        result = await flow.async_configure(
            result["flow_id"], {"username": "ev@example.com", "password": "fake"}
        )
        entry = result["result"]
        await hass.async_block_till_done()
        assert entry.state is ConfigEntryState.LOADED and "password" not in entry.data

        def entity(domain):
            states = hass.states.async_all(domain)
            assert len(states) == 1, states
            return states[0].entity_id

        assert not cloud.writes
        assert not hass.states.async_all("switch") and not hass.states.async_all("number")
        print("Config flow and monitoring-only setup passed")
        options = hass.config_entries.options
        opt = await options.async_init(entry.entry_id)
        await options.async_configure(
            opt["flow_id"],
            {"allow_control": True, "idle_interval": 30, "charging_interval": 15, "adaptive": True},
        )
        await hass.async_block_till_done()
        assert entry.state is ConfigEntryState.LOADED
        switch = entity("switch")
        rate = entity("number")
        co = entry.runtime_data
        assert hass.states.get(rate).attributes["max"] == 40

        async def set_rate(amps):
            await hass.services.async_call(
                "number", "set_value", {"entity_id": rate, "value": amps}, blocking=True
            )

        async def enable(on):
            await hass.services.async_call(
                "switch", "turn_on" if on else "turn_off", {"entity_id": switch}, blocking=True
            )

        try:
            await set_rate(48)
        except HomeAssistantError:
            pass
        else:
            raise AssertionError("48 A accepted on a 40 A status-only charger")
        assert not cloud.writes
        await enable(False)
        await set_rate(16)
        assert cloud.writes == [(False, 32), (False, 16)], cloud.writes
        assert hass.states.get(switch).state == "off"
        cloud.charger.update(chargerOn=False, chargingRate=16)
        await co.async_refresh()
        assert not co.pending
        cloud.charger.update(chargingRate=32)
        await co.async_refresh()
        await set_rate(16)
        await enable(True)
        assert cloud.writes[-2:] == [(False, 16), (True, 16)], cloud.writes
        assert float(hass.states.get(rate).state) == 16
        print("Both command orders and the status-only maximum passed", cloud.writes)
        cloud.charger.update(chargerOn=True, chargingRate=16, vehicle={"batteryLevel": 51})
        await co.async_refresh()
        await hass.async_block_till_done()
        assert co.data["77"].power_w is None
        assert co.data["77"].charging_state == "plugged_in_idle"
        cloud.charger["vehicle"] = {"batteryLevel": 72}
        cloud.energy = 0.12
        cloud.charger.update(icon="Charging", status="Charging")
        await co.async_refresh()
        assert co.data["77"].power_w == 7200 and co.data["77"].charging_state == "charging"
        assert any(s.state == "72" for s in hass.states.async_all("sensor"))
        cloud.code = 429
        await co.async_refresh()
        assert hass.states.get(switch).state == "unavailable"
        cloud.online = False
        await co.async_refresh()
        assert hass.states.get(rate).state == "unavailable"
        cloud.online = True
        n = cloud.refreshes
        cloud.code = 401
        await co.async_refresh()
        assert cloud.refreshes == n + 1 and hass.states.get(switch).state == "on"
        print("Power, status, vehicle, offline, throttling and token recovery passed")
        assert await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()
        # Core can retain restored, unavailable registry states after unload.
        assert entry.state is ConfigEntryState.NOT_LOADED
        assert all(
            not (state := hass.states.get(eid)) or state.state == "unavailable"
            for eid in (switch, rate)
        )
        print("Unload passed")


async def main():
    assert version("homeassistant") == "2026.12.4"
    assert version("pycognito") == "2024.5.1"
    print("Home Assistant", version("homeassistant"), "Python", sys.version)
    sys.path.insert(0, "/review")
    with TemporaryDirectory() as config:
        await asyncio.to_thread(
            Path(config, "custom_components").symlink_to, "/review/custom_components"
        )
        hass = HomeAssistant(config)
        loader.async_setup(hass)
        try:
            assert await bootstrap.async_from_config_dict(
                {
                    "homeassistant": {
                        "name": "Offline test",
                        "time_zone": "UTC",
                        "latitude": 0,
                        "longitude": 0,
                        "elevation": 0,
                        "unit_system": "metric",
                    }
                },
                hass,
            )
            await hass.async_start()
            await check(hass)
        finally:
            await hass.async_stop(force=True)


asyncio.run(main())
