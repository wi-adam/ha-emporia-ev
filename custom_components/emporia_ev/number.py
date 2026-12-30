"""Charge-rate number entity for Emporia EV Charger."""

from __future__ import annotations

import math

from homeassistant.components.number import NumberDeviceClass, NumberEntity, NumberMode
from homeassistant.const import EntityCategory, UnitOfElectricCurrent
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import EmporiaConfigEntry
from .const import DEFAULT_MIN_AMPS, KEY_CHARGE_RATE
from .coordinator import EmporiaDataUpdateCoordinator
from .dynamic import async_setup_charger_platform
from .entity import EmporiaBaseEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: EmporiaConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator = entry.runtime_data

    def build(charger_id: str) -> list[Entity]:
        return [EmporiaChargeRateNumber(coordinator, charger_id)]

    async_setup_charger_platform(coordinator, async_add_entities, build)


class EmporiaChargeRateNumber(EmporiaBaseEntity, NumberEntity):
    """Charge-rate slider in amps."""

    _attr_translation_key = KEY_CHARGE_RATE
    _attr_name = "Charge rate"
    _attr_mode = NumberMode.SLIDER
    _attr_device_class = NumberDeviceClass.CURRENT
    _attr_native_unit_of_measurement = UnitOfElectricCurrent.AMPERE
    _attr_native_step = 1
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: EmporiaDataUpdateCoordinator, charger_id: str) -> None:
        super().__init__(coordinator, charger_id, KEY_CHARGE_RATE)

    @property
    def _limits(self) -> tuple[int, int] | None:
        return self.status.limits(self.charger) if self.status else None

    @property
    def available(self) -> bool:
        return super().available and self._limits is not None

    @property
    def native_min_value(self) -> float:
        return limits[0] if (limits := self._limits) else DEFAULT_MIN_AMPS

    @property
    def native_max_value(self) -> float:
        return limits[1] if (limits := self._limits) else DEFAULT_MIN_AMPS

    @property
    def assumed_state(self) -> bool:
        return self._charger_id in self.coordinator.pending

    @property
    def native_value(self) -> float | None:
        if pending := self.coordinator.pending.get(self._charger_id):
            return pending.target.amps
        return self.status.charge_rate_amps if self.status else None

    async def async_set_native_value(self, value: float) -> None:
        if not math.isfinite(value) or value != int(value):
            raise HomeAssistantError("Charge rate must be whole amps")
        await self.coordinator.async_command(self._charger_id, amps=int(value))
