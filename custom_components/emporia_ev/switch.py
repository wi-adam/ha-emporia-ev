"""Charging switch for Emporia EV Charger."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import EmporiaConfigEntry
from .const import KEY_CHARGING
from .coordinator import EmporiaDataUpdateCoordinator
from .dynamic import async_setup_charger_platform
from .entity import EmporiaBaseEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: EmporiaConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator = entry.runtime_data

    def build(charger_id: str) -> list[Entity]:
        return [EmporiaChargingSwitch(coordinator, charger_id)]

    async_setup_charger_platform(coordinator, async_add_entities, build)


class EmporiaChargingSwitch(EmporiaBaseEntity, SwitchEntity):
    """Enable/disable charging with anti-flicker optimistic state."""

    _attr_translation_key = KEY_CHARGING
    _attr_name = "Charging"

    def __init__(self, coordinator: EmporiaDataUpdateCoordinator, charger_id: str) -> None:
        super().__init__(coordinator, charger_id, KEY_CHARGING)

    @property
    def is_on(self) -> bool | None:
        if pending := self.coordinator.pending.get(self._charger_id):
            return pending.target.enabled
        return self.status.enabled if self.status else None

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.async_command(self._charger_id, enabled=True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_command(self._charger_id, enabled=False)

    @property
    def assumed_state(self) -> bool:
        return self._charger_id in self.coordinator.pending
