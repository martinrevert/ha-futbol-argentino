"""Interruptor de Modo Sin Spoilers persistido entre reinicios."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import FutbolArgentinoConfigEntry
from .entity import build_hub_device_info

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: FutbolArgentinoConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    async_add_entities([NoSpoilersSwitch(entry)])


class NoSpoilersSwitch(RestoreEntity, SwitchEntity):
    """Oculta marcadores en las Custom Cards para ver partidos en diferido."""

    _attr_has_entity_name = True
    _attr_translation_key = "no_spoilers"

    def __init__(self, entry: FutbolArgentinoConfigEntry) -> None:
        self._attr_unique_id = f"{entry.entry_id}_no_spoilers"
        self._attr_device_info = build_hub_device_info(entry)
        self._attr_is_on = False

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last_state = await self.async_get_last_state()
        if last_state is not None:
            self._attr_is_on = last_state.state == STATE_ON

    async def async_turn_on(self, **kwargs: Any) -> None:
        self._attr_is_on = True
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:
        self._attr_is_on = False
        self.async_write_ha_state()
