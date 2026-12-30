"""One pending command per charger, shared by both Home Assistant controls."""

from __future__ import annotations

from dataclasses import dataclass
import time

from homeassistant.exceptions import HomeAssistantError

from .const import OPTIMISTIC_GRACE_SECONDS


@dataclass(frozen=True)
class Settings:
    enabled: bool
    amps: int


@dataclass(frozen=True)
class PendingCommand:
    """A successful PUT awaiting a matching read from Emporia."""

    previous: Settings
    target: Settings
    sent: float

    @property
    def expired(self) -> bool:
        return time.monotonic() - self.sent >= OPTIMISTIC_GRACE_SECONDS

    def merge(self, observed: Settings, *, enabled: bool | None, amps: int | None) -> Settings:
        """Preserve prior intent through propagation lag without overriding a stop."""
        if enabled is False:
            return Settings(False, min(observed.amps, self.target.amps))
        if self.expired or observed.amps not in (self.previous.amps, self.target.amps):
            raise HomeAssistantError("Charger changed or did not confirm. Wait for a new poll")
        if amps is not None:
            if self.target.enabled and not observed.enabled:
                raise HomeAssistantError("Charger is off or start is still pending")
            return Settings(self.target.enabled and observed.enabled, amps)
        return Settings(True, self.target.amps)
