"""Botón de actualización manual explícita."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import FutbolArgentinoConfigEntry
from .coordinator import FutbolArgentinoCoordinator
from .entity import FutbolArgentinoHubEntity

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: FutbolArgentinoConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    async_add_entities([RefreshNowButton(entry.runtime_data, entry)])


class RefreshNowButton(FutbolArgentinoHubEntity, ButtonEntity):
    """Fuerza consulta fresca a ESPN invalidando el caché activo."""

    _attr_translation_key = "refresh_now"

    def __init__(
        self,
        coordinator: FutbolArgentinoCoordinator,
        entry: FutbolArgentinoConfigEntry,
    ) -> None:
        super().__init__(coordinator, entry, "refresh_now")

    async def async_press(self) -> None:
        await self.coordinator.async_force_refresh(invalidate_active=True)
