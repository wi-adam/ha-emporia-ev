"""Diagnostics support for Emporia EV Charger."""

from __future__ import annotations

from dataclasses import asdict, is_dataclass
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from . import EmporiaConfigEntry

TO_REDACT = {
    "account_id",
    "breakerPIN",
    "id",
    "username",
    "password",
    "email",
    "id_token",
    "access_token",
    "refresh_token",
    "name",
    "serial",
    "serial_number",
}


def _dump(obj: Any) -> Any:
    return asdict(obj) if is_dataclass(obj) and not isinstance(obj, type) else obj


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: EmporiaConfigEntry
) -> dict[str, Any]:
    """Return redacted diagnostics for a config entry."""
    coordinator = entry.runtime_data
    keys = sorted(
        set(coordinator.chargers) | set(coordinator.data or {}) | set(coordinator.vehicles)
    )
    labels = {cid: f"charger_{i}" for i, cid in enumerate(keys, 1)}

    def anonymize(items: dict[str, Any]) -> dict[str, Any]:
        return {labels[cid]: _dump(obj) for cid, obj in items.items()}

    return {
        "entry": {
            "title": "Emporia",
            "version": entry.version,
            "data": async_redact_data(dict(entry.data), TO_REDACT),
            "options": dict(entry.options),
        },
        "chargers": async_redact_data(anonymize(coordinator.chargers), TO_REDACT),
        "status": async_redact_data(anonymize(coordinator.data or {}), TO_REDACT),
        "vehicles": async_redact_data(anonymize(coordinator.vehicles), TO_REDACT),
    }
