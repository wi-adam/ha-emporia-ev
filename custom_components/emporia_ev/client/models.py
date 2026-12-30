"""Typed, immutable models for Emporia chargers, parsed from the cloud API.

Key names (deviceGid, chargerOn, chargingRate, maxChargingRate, icon, ...)
come from the captured fixtures in tests/library/fixtures/ (Task 3 capture,
2026-07-20). If the live API shape changes, update these parsers AND the
fixtures together — they must agree.

Important: ChargerStatus.from_evcharger() takes a FLAT evCharger dict from
the ``evChargers[]`` list in the ``GET customers/devices/status`` response —
NOT a device entry from ``GET customers/devices``. Task 7 calls it while
iterating ``payload["evChargers"]``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

# ---------------------------------------------------------------------------
# State constants
# ---------------------------------------------------------------------------

STATE_CHARGING = "charging"
STATE_PLUGGED_IN_IDLE = "plugged_in_idle"
STATE_NOT_PLUGGED_IN = "not_plugged_in"
STATE_ERROR = "error"

# ---------------------------------------------------------------------------
# Internal defaults
# ---------------------------------------------------------------------------

_DEFAULT_MIN_AMPS: int = 6


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _device_id(device: dict[str, Any]) -> str:
    return str(device["deviceGid"])


def _device_name(device: dict[str, Any]) -> str:
    props = device.get("locationProperties") or {}
    return props.get("deviceName") or device.get("model") or _device_id(device)


def _whole_number(value: Any) -> int | None:
    """Accept whole amps only. Invalid limits must never grant capability."""
    if isinstance(value, str) and value.isdecimal() and len(value) <= 3:
        value = int(value)
    return value if type(value) is int and value >= 0 else None


def _derive_charging_state(evc: dict[str, Any]) -> str | None:
    """A configured charge rate is a setpoint, never proof of power flow."""
    if evc.get("faultText"):
        return STATE_ERROR
    if evc.get("icon") == "CarNotConnected":
        return STATE_NOT_PLUGGED_IN
    if evc.get("chargerOn") is False:
        return STATE_PLUGGED_IN_IDLE
    if evc.get("status") in ("Standby", "Ready") or evc.get("icon") == "Ready":
        return STATE_PLUGGED_IN_IDLE
    if evc.get("chargerOn") is True and "Charging" in (evc.get("status"), evc.get("icon")):
        return STATE_CHARGING
    return None


# ---------------------------------------------------------------------------
# Dataclasses
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Charger:
    """Static identity and capability of a single EV charger.

    Parsed from a device entry in ``GET customers/devices`` (``devices.json``
    fixture). Fields are stable across polling cycles.
    """

    id: str
    name: str
    model: str
    serial: str
    max_amps: int | None
    min_amps: int

    @classmethod
    def from_device(cls, device: dict[str, Any]) -> Charger:
        """Build a Charger from one entry in the ``devices`` list.

        Args:
            device: A single dict from ``devices.json["devices"]``.

        Returns:
            A frozen Charger instance.
        """
        evc = device.get("evCharger") or device
        raw_max = evc.get("maxChargingRate")
        raw_min = evc.get("minChargingRate")  # not observed in API; future-proof
        return cls(
            id=_device_id(device),
            name=_device_name(device),
            model=str(device.get("model") or ""),
            serial=str(device.get("manufacturerDeviceId") or device["deviceGid"]),
            max_amps=_whole_number(raw_max),
            min_amps=_DEFAULT_MIN_AMPS if raw_min is None else (_whole_number(raw_min) or 0),
        )


@dataclass(frozen=True, slots=True)
class ChargerStatus:
    """Volatile per-poll state of a single EV charger.

    Parsed from a FLAT entry in the ``evChargers[]`` list of
    ``GET customers/devices/status`` (``device_status.json`` fixture).

    Power and energy stay unknown until a usage sample arrives.
    """

    enabled: bool | None
    charging_state: str | None
    power_w: float | None
    energy_kwh: float | None
    plugged_in: bool | None
    charge_rate_amps: int | None
    max_amps: int | None = None
    min_amps: int = _DEFAULT_MIN_AMPS
    vehicle: Vehicle | None = None

    def limits(self, charger: Charger) -> tuple[int, int] | None:
        """Intersect the live limits with discovery and the supported range."""
        if not self.max_amps or not self.min_amps or not charger.min_amps:
            return None
        low = max(_DEFAULT_MIN_AMPS, self.min_amps, charger.min_amps)
        high = min(
            48, self.max_amps, charger.max_amps if charger.max_amps is not None else self.max_amps
        )
        return (low, high) if low <= high else None

    @classmethod
    def from_evcharger(cls, evc: dict[str, Any]) -> ChargerStatus:
        """Build a ChargerStatus from one flat entry in ``evChargers[]``.

        Args:
            evc: A single dict from ``device_status.json["evChargers"]``.
                 Fields are flat (no nested ``evCharger`` sub-dict).

        Returns:
            A frozen ChargerStatus instance with ``power_w`` and
            ``energy_kwh`` unknown until the coordinator receives usage.
        """
        enabled = evc.get("chargerOn")
        return cls(
            enabled=enabled if isinstance(enabled, bool) else None,
            charging_state=_derive_charging_state(evc),
            power_w=None,
            energy_kwh=None,
            plugged_in=evc["icon"] != "CarNotConnected" if evc.get("icon") else None,
            charge_rate_amps=_whole_number(evc.get("chargingRate")),
            max_amps=_whole_number(evc.get("maxChargingRate")),
            min_amps=_whole_number(evc.get("minChargingRate", _DEFAULT_MIN_AMPS)) or 0,
            vehicle=Vehicle.from_device(evc),
        )


@dataclass(frozen=True, slots=True)
class Vehicle:
    """Optional linked-vehicle state.

    ``None`` is returned by ``from_device`` when no vehicle block exists on the
    device entry — i.e. when no car was connected at capture time.

    PROVISIONAL: The ``vehicle`` sub-dict shape has NOT been observed in a live
    capture (the only capture was with no car plugged in, so the field was
    absent). Field names ``batteryLevel`` / ``chargingStatus`` are inferred from
    the HA ecosystem and similar integrations. Re-capture with a car plugged in
    to pin the exact keys and update this parser accordingly.
    """

    battery_pct: int | None
    charging_state: str | None

    @classmethod
    def from_device(cls, device: dict[str, Any]) -> Vehicle | None:
        """Build a Vehicle from the ``vehicle`` sub-dict of a device entry, or None.

        Args:
            device: A single dict from ``devices.json["devices"]``.

        Returns:
            A frozen Vehicle instance, or None when no ``vehicle`` block exists.

        Note: UNPINNED/PROVISIONAL — which payload (STATUS vs customers/devices)
        actually carries the ``vehicle`` block is unconfirmed; re-capture with a
        car connected and reconcile before relying on vehicle battery data.
        """
        vehicle = device.get("vehicle")
        if not isinstance(vehicle, dict) or not vehicle:
            return None
        battery = _whole_number(vehicle.get("batteryLevel"))
        status = vehicle.get("chargingStatus")
        return cls(
            battery_pct=battery if battery is not None and battery <= 100 else None,
            charging_state=str(status).lower() if status is not None else None,
        )
