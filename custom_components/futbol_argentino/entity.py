"""Entidades base y helpers compartidos de DeviceInfo para Fútbol Argentino."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import FutbolArgentinoCoordinator
from .models import LeagueData, TeamData


def build_hub_device_info(entry: ConfigEntry) -> DeviceInfo:
    """Construye DeviceInfo para el hub principal de la integración."""
    return DeviceInfo(
        identifiers={(DOMAIN, f"{entry.entry_id}_hub")},
        name="Fútbol Argentino",
        manufacturer="Fútbol Argentino",
        model="Monitor de Torneos AFA & CONMEBOL",
        entry_type=DeviceEntryType.SERVICE,
    )


def build_team_device_info(
    entry: ConfigEntry,
    team_id: str,
    name: str,
    via_device_id: str | None = None,
) -> DeviceInfo:
    """Construye DeviceInfo para un club seguido."""
    if via_device_id is not None:
        return DeviceInfo(
            identifiers={(DOMAIN, f"{entry.entry_id}_team_{team_id}")},
            name=f"Equipo: {name}",
            manufacturer="Fútbol Argentino",
            model="Seguimiento de Club",
            via_device_id=via_device_id,
        )
    return DeviceInfo(
        identifiers={(DOMAIN, f"{entry.entry_id}_team_{team_id}")},
        name=f"Equipo: {name}",
        manufacturer="Fútbol Argentino",
        model="Seguimiento de Club",
    )


def build_league_device_info(
    entry: ConfigEntry,
    slug: str,
    name: str,
    via_device_id: str | None = None,
) -> DeviceInfo:
    """Construye DeviceInfo para un campeonato."""
    if via_device_id is not None:
        return DeviceInfo(
            identifiers={(DOMAIN, f"{entry.entry_id}_league_{slug}")},
            name=f"Torneo: {name}",
            manufacturer="Fútbol Argentino",
            model="Competencia",
            via_device_id=via_device_id,
        )
    return DeviceInfo(
        identifiers={(DOMAIN, f"{entry.entry_id}_league_{slug}")},
        name=f"Torneo: {name}",
        manufacturer="Fútbol Argentino",
        model="Competencia",
    )


class FutbolArgentinoHubEntity(CoordinatorEntity[FutbolArgentinoCoordinator]):
    """Entidad base asociada al dispositivo Hub."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: FutbolArgentinoCoordinator,
        entry: ConfigEntry,
        unique_suffix: str,
    ) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.entry_id}_{unique_suffix}"
        self._attr_device_info = build_hub_device_info(entry)


class FutbolArgentinoTeamEntity(CoordinatorEntity[FutbolArgentinoCoordinator]):
    """Entidad base asociada a un equipo seguido."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: FutbolArgentinoCoordinator,
        entry: ConfigEntry,
        team_id: str,
        unique_suffix: str,
    ) -> None:
        super().__init__(coordinator)
        self._team_id = team_id
        tdata = self._team_data
        tname = tdata.team.name if tdata else f"Equipo {team_id}"
        self._attr_unique_id = f"{entry.entry_id}_team_{team_id}_{unique_suffix}"
        self._attr_device_info = build_team_device_info(
            entry, team_id, tname, coordinator.hub_device_id
        )

    @property
    def _team_data(self) -> TeamData | None:
        if not self.coordinator.data:
            return None
        return self.coordinator.data.teams.get(self._team_id)

    @property
    def available(self) -> bool:
        return super().available and self._team_data is not None


class FutbolArgentinoLeagueEntity(CoordinatorEntity[FutbolArgentinoCoordinator]):
    """Entidad base asociada a un campeonato."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: FutbolArgentinoCoordinator,
        entry: ConfigEntry,
        league_slug: str,
        unique_suffix: str,
    ) -> None:
        super().__init__(coordinator)
        self._league_slug = league_slug
        ldata = self._league_data
        lname = ldata.league_name if ldata else league_slug
        self._attr_unique_id = f"{entry.entry_id}_league_{league_slug}_{unique_suffix}"
        self._attr_device_info = build_league_device_info(
            entry, league_slug, lname, coordinator.hub_device_id
        )

    @property
    def _league_data(self) -> LeagueData | None:
        if not self.coordinator.data:
            return None
        return self.coordinator.data.leagues.get(self._league_slug)

    @property
    def available(self) -> bool:
        return super().available and self._league_data is not None
