"""Exercise delayed status visibility, control limits, and telemetry through HA."""

import asyncio
from dataclasses import replace
from unittest.mock import call, patch

from homeassistant.exceptions import HomeAssistantError
import pytest

from custom_components.emporia_ev.client import ChargerStatus, EmporiaConnectionError, Vehicle
from custom_components.emporia_ev.const import CONF_ALLOW_CONTROL

from .conftest import make_status

CID = "chg-1"


async def setup(hass, entry, client):
    entry.add_to_hass(hass)
    with patch("custom_components.emporia_ev.EmporiaClient", return_value=client):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    return entry.runtime_data


async def test_controls_absent_and_blocked_by_default(hass, mock_config_entry, mock_client):
    mock_config_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(mock_config_entry, options={})
    with patch("custom_components.emporia_ev.EmporiaClient", return_value=mock_client):
        assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
        await hass.async_block_till_done()
        assert hass.states.get("sensor.garage_status")
        assert not hass.states.get("switch.garage_charging")
        assert not hass.states.get("number.garage_charge_rate")
        with pytest.raises(HomeAssistantError):
            await mock_config_entry.runtime_data.async_command(CID, enabled=True)
        mock_client.async_set_charger.assert_not_awaited()
        hass.config_entries.async_update_entry(
            mock_config_entry, options={CONF_ALLOW_CONTROL: True}
        )
        await hass.async_block_till_done()
        assert hass.states.get("switch.garage_charging").state == "on"


@pytest.mark.parametrize("initial", [True, False])
async def test_both_orders_stale_intervening_poll_then_confirmation(
    hass, mock_config_entry, mock_client, initial
):
    mock_client.async_get_charger_status.return_value = {CID: make_status(enabled=initial)}
    co = await setup(hass, mock_config_entry, mock_client)
    switch = "switch.garage_charging"
    rate = "number.garage_charge_rate"
    first = ("switch", "turn_off", {"entity_id": switch})
    second = ("number", "set_value", {"entity_id": rate, "value": 16})
    if not initial:
        first, second = second, ("switch", "turn_on", {"entity_id": switch})
    await hass.services.async_call(*first, blocking=True)
    await co.async_refresh()
    await hass.services.async_call(*second, blocking=True)
    assert mock_client.async_set_charger.await_args_list == [
        call(CID, enabled=False, charge_rate_amps=32 if initial else 16),
        call(CID, enabled=not initial, charge_rate_amps=16),
    ]
    assert hass.states.get(switch).state == ("off" if initial else "on")
    assert float(hass.states.get(rate).state) == 16
    assert hass.states.get(switch).attributes["assumed_state"]
    mock_client.async_get_charger_status.return_value = {
        CID: make_status(enabled=not initial, charge_rate_amps=16)
    }
    await co.async_refresh()
    assert not co.pending
    assert not hass.states.get(switch).attributes.get("assumed_state")


async def test_concurrent_stop_and_rate_change_are_serialized(hass, mock_config_entry, mock_client):
    co = await setup(hass, mock_config_entry, mock_client)
    began = asyncio.Event()
    release = asyncio.Event()

    async def delayed(*args, **kwargs):
        began.set()
        await release.wait()

    mock_client.async_set_charger.side_effect = delayed
    async with asyncio.TaskGroup() as group:
        group.create_task(co.async_command(CID, enabled=False))
        await asyncio.wait_for(began.wait(), 2)
        group.create_task(co.async_command(CID, amps=16))
        await asyncio.sleep(0)
        assert mock_client.async_set_charger.await_count == 1
        release.set()
    assert mock_client.async_set_charger.await_args == call(CID, enabled=False, charge_rate_amps=16)


async def test_new_external_stop_is_preserved(hass, mock_config_entry, mock_client):
    co = await setup(hass, mock_config_entry, mock_client)
    mock_client.async_get_charger_status.return_value = {CID: make_status(enabled=False)}
    await co.async_command(CID, amps=24)
    mock_client.async_set_charger.assert_awaited_once_with(CID, enabled=False, charge_rate_amps=24)


@pytest.mark.parametrize(
    "status",
    [
        None,
        replace(make_status(), max_amps=None),
        replace(make_status(), max_amps=20),
        replace(make_status(), min_amps=32),
        replace(make_status(), enabled=None),
        replace(make_status(), charge_rate_amps=None),
        make_status(charging_state="error"),
    ],
)
async def test_live_preflight_rejects_unsafe_write(hass, mock_config_entry, mock_client, status):
    co = await setup(hass, mock_config_entry, mock_client)
    mock_client.async_get_charger_status.return_value = {CID: status} if status else {}
    with pytest.raises(HomeAssistantError):
        await co.async_command(CID, amps=24)
    mock_client.async_set_charger.assert_not_awaited()


async def test_limits_reconcile_and_unknown_disables_slider(hass, mock_config_entry, mock_client):
    co = await setup(hass, mock_config_entry, mock_client)
    for limit in (40, None, 20):
        mock_client.async_get_charger_status.return_value = {
            CID: replace(make_status(charge_rate_amps=16), max_amps=limit)
        }
        await co.async_refresh()
        state = hass.states.get("number.garage_charge_rate")
        if limit is None:
            assert state.state == "unavailable"
        else:
            assert state.attributes["max"] == limit


async def test_timeout_blocks_unconfirmed_followup(hass, mock_config_entry, mock_client):
    co = await setup(hass, mock_config_entry, mock_client)
    mock_client.async_set_charger.side_effect = EmporiaConnectionError("timeout")
    with pytest.raises(HomeAssistantError):
        await co.async_command(CID, enabled=False)
    assert not co.pending
    with pytest.raises(HomeAssistantError, match="Previous write"):
        await co.async_command(CID, amps=24)
    mock_client.async_set_charger.assert_awaited_once()


@pytest.mark.parametrize(
    ("usage", "state"), [(None, None), (0, "plugged_in_idle"), (0.12, "charging")]
)
async def test_setpoint_is_not_measured_power(hass, mock_config_entry, mock_client, usage, state):
    mock_client.async_get_charger_status.return_value = {
        CID: ChargerStatus.from_evcharger(
            {"icon": "Connected", "chargerOn": True, "chargingRate": 32, "maxChargingRate": 40}
        )
    }
    mock_client.async_get_energy.return_value = {} if usage is None else {CID: usage}
    co = await setup(hass, mock_config_entry, mock_client)
    assert co.data[CID].charging_state == state
    assert co.data[CID].power_w == (None if usage is None else usage * 60000)


async def test_live_battery_appears_updates_disappears(hass, mock_config_entry, mock_client):
    co = await setup(hass, mock_config_entry, mock_client)
    eid = "sensor.garage_vehicle_battery"
    assert not hass.states.get(eid)
    for pct in (51, 72, None, 80):
        vehicle = Vehicle(pct, None) if pct else None
        mock_client.async_get_charger_status.return_value = {
            CID: replace(make_status(), vehicle=vehicle)
        }
        await co.async_refresh()
        await hass.async_block_till_done()
        assert hass.states.get(eid).state == (str(pct) if pct else "unavailable")
    assert not hass.states.get(eid + "_2")


async def test_external_stop_clears_pending_enabled_state(hass, mock_config_entry, mock_client):
    co = await setup(hass, mock_config_entry, mock_client)
    await co.async_command(CID, amps=16)
    mock_client.async_get_charger_status.return_value = {CID: make_status(enabled=False)}
    await co.async_refresh()
    assert hass.states.get("switch.garage_charging").state == "off"
    assert not co.pending


async def test_set_rate_cannot_enable_when_last_state_was_off(hass, mock_config_entry, mock_client):
    mock_client.async_get_charger_status.return_value = {CID: make_status(enabled=False)}
    co = await setup(hass, mock_config_entry, mock_client)
    mock_client.async_get_charger_status.return_value = {CID: make_status(enabled=True)}
    with pytest.raises(HomeAssistantError):
        await co.async_command(CID, amps=16)
    mock_client.async_set_charger.assert_not_awaited()


async def test_lowered_limit_clears_pending_rate(hass, mock_config_entry, mock_client):
    co = await setup(hass, mock_config_entry, mock_client)
    await co.async_command(CID, amps=40)
    mock_client.async_get_charger_status.return_value = {CID: replace(make_status(), max_amps=32)}
    await co.async_refresh()
    state = hass.states.get("number.garage_charge_rate")
    assert float(state.state) == state.attributes["max"] == 32
    assert not co.pending
