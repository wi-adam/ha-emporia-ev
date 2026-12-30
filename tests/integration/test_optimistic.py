"""Composition of pending commands while cloud status lags."""

import time

from homeassistant.exceptions import HomeAssistantError
import pytest

from custom_components.emporia_ev.optimistic import PendingCommand, Settings


def test_stale_read_preserves_stop():
    pending = PendingCommand(Settings(True, 32), Settings(False, 32), time.monotonic())
    assert pending.merge(Settings(True, 32), enabled=None, amps=16) == Settings(False, 16)


def test_stale_read_preserves_rate():
    pending = PendingCommand(Settings(False, 32), Settings(False, 16), time.monotonic())
    assert pending.merge(Settings(False, 32), enabled=True, amps=None) == Settings(True, 16)


def test_external_change_and_expiry_block_start_but_allow_stop():
    for seen, age in [(12, 0), (32, 46)]:
        pending = PendingCommand(Settings(False, 32), Settings(False, 16), time.monotonic() - age)
        with pytest.raises(HomeAssistantError):
            pending.merge(Settings(False, seen), enabled=True, amps=None)
        assert not pending.merge(Settings(False, seen), enabled=False, amps=None).enabled
