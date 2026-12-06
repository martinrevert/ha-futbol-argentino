"""Sensores binarios para automatizaciones de partido en vivo, día de juego y clásicos."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from . import FutbolArgentinoConfigEntry
from .coordinator import FutbolArgentinoCoordinator
from .entity import FutbolArgentinoHubEntity, FutbolArgentinoTeamEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: FutbolArgentinoConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    entities: list[BinarySensorEntity] = [
        GlobalLiveMatchBinarySensor(coordinator, entry)
    ]

    if coordinator.data:
        for tid in coordinator.data.teams:
            entities.extend(
                [
                    TeamLiveBinarySensor(coordinator, entry, tid),
                    TeamMatchDayBinarySensor(coordinator, entry, tid),
                    TeamDerbyBinarySensor(coordinator, entry, tid),
                ]
            )

    async_add_entities(entities)


class GlobalLiveMatchBinarySensor(FutbolArgentinoHubEntity, BinarySensorEntity):
    """True cuando hay cualquier partido en vivo en los torneos configurados."""

    _attr_translation_key = "global_live"
    _attr_device_class = BinarySensorDeviceClass.RUNNING

    def __init__(
        self,
        coordinator: FutbolArgentinoCoordinator,
        entry: FutbolArgentinoConfigEntry,
    ) -> None:
        super().__init__(coordinator, entry, "global_live")

    @property
    def is_on(self) -> bool:
        if not self.coordinator.data:
            return False
        return any(
            m.is_live
            for lg in self.coordinator.data.leagues.values()
            for m in lg.week_matches
        )


class TeamLiveBinarySensor(FutbolArgentinoTeamEntity, BinarySensorEntity):
    """True mientras el equipo seguido está jugando en vivo."""

    _attr_translation_key = "team_live"
    _attr_device_class = BinarySensorDeviceClass.RUNNING

    def __init__(
        self,
        coordinator: FutbolArgentinoCoordinator,
        entry: FutbolArgentinoConfigEntry,
        team_id: str,
    ) -> None:
        super().__init__(coordinator, entry, team_id, "live")

    @property
    def is_on(self) -> bool:
        tdata = self._team_data
        return bool(
            tdata
            and tdata.current_or_next_match
            and tdata.current_or_next_match.is_live
        )


class TeamMatchDayBinarySensor(FutbolArgentinoTeamEntity, BinarySensorEntity):
    """True durante el día calendario en que juega el equipo seguido."""

    _attr_translation_key = "team_matchday"

    def __init__(
        self,
        coordinator: FutbolArgentinoCoordinator,
        entry: FutbolArgentinoConfigEntry,
        team_id: str,
    ) -> None:
        super().__init__(coordinator, entry, team_id, "matchday")

    @property
    def is_on(self) -> bool:
        tdata = self._team_data
        if not tdata:
            return False
        today_local = dt_util.now().date()
        candidates = []
        if tdata.current_or_next_match:
            candidates.append(tdata.current_or_next_match)
        candidates.extend(tdata.upcoming_matches)
        for match in candidates:
            dt = match.kickoff_datetime()
            if dt and dt_util.as_local(dt).date() == today_local:
                return True
        return False


class TeamDerbyBinarySensor(FutbolArgentinoTeamEntity, BinarySensorEntity):
    """True cuando el partido actual o próximo del equipo es un Clásico."""

    _attr_translation_key = "team_derby"

    def __init__(
        self,
        coordinator: FutbolArgentinoCoordinator,
        entry: FutbolArgentinoConfigEntry,
        team_id: str,
    ) -> None:
        super().__init__(coordinator, entry, team_id, "derby")

    @property
    def is_on(self) -> bool:
        tdata = self._team_data
        return bool(
            tdata
            and tdata.current_or_next_match
            and tdata.current_or_next_match.is_derby
        )

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        tdata = self._team_data
        m = tdata.current_or_next_match if tdata else None
        if not m or not m.is_derby:
            return {}
        return {
            "derby_name": m.derby_name,
            "match_id": m.match_id,
            "home_team": m.home_team_name,
            "away_team": m.away_team_name,
        }
