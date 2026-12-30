"""The Emporia EV Charger integration."""

from __future__ import annotations

import logging

import aiohttp
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .client import EmporiaAuth, EmporiaClient, EmporiaError, async_revoke
from .const import PLATFORMS
from .coordinator import EmporiaDataUpdateCoordinator

_LOGGER = logging.getLogger(__name__)

type EmporiaConfigEntry = ConfigEntry[EmporiaDataUpdateCoordinator]


def _platforms(coordinator: EmporiaDataUpdateCoordinator) -> list[Platform]:
    """Unload the same platforms even after an options change."""
    return [
        p
        for p in PLATFORMS
        if coordinator.allow_control or p not in (Platform.NUMBER, Platform.SWITCH)
    ]


async def async_setup_entry(hass: HomeAssistant, entry: EmporiaConfigEntry) -> bool:
    """Set up Emporia EV Charger from a config entry."""
    session = async_get_clientsession(hass)
    auth = EmporiaAuth(
        session,
        username=entry.data.get(CONF_USERNAME),
        password=entry.data.get(CONF_PASSWORD),
        refresh_token=entry.data.get("refresh_token"),
    )
    client = EmporiaClient(session, auth)

    coordinator = EmporiaDataUpdateCoordinator(hass, client, entry)
    await coordinator.async_config_entry_first_refresh()

    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, _platforms(coordinator))
    entry.async_on_unload(entry.add_update_listener(async_reload_entry))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: EmporiaConfigEntry) -> bool:
    """Unload a config entry. The injected HA session is NOT closed here."""
    return await hass.config_entries.async_unload_platforms(entry, _platforms(entry.runtime_data))


async def async_reload_entry(hass: HomeAssistant, entry: EmporiaConfigEntry) -> None:
    """Reload the entry when its options change."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_migrate_entry(hass: HomeAssistant, entry: EmporiaConfigEntry) -> bool:
    """Migrate old config entries. VERSION is 1; refuse unknown newer versions."""
    return not entry.version > 1


async def async_remove_entry(hass: HomeAssistant, entry: EmporiaConfigEntry) -> None:
    """Revoke the entry's refresh token as the entry is deleted.

    Deleting the integration should not leave a live account credential valid
    for weeks. This is best effort, and best effort has to be enforced here:
    ``async_revoke`` raises on a non-200 and does not wrap transport failures,
    and Home Assistant logs anything raised from this hook with
    ``_LOGGER.exception``.
    """
    refresh_token = entry.data.get("refresh_token")
    if not refresh_token:
        return
    try:
        await async_revoke(async_get_clientsession(hass), refresh_token)
    except (EmporiaError, aiohttp.ClientError, TimeoutError):
        _LOGGER.debug("Revoking the Emporia refresh token failed", exc_info=True)
