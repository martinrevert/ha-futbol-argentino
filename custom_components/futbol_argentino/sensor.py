"""Sensores de equipos seguidos, campeonatos y estado del caché."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import FutbolArgentinoConfigEntry
from .coordinator import FutbolArgentinoCoordinator
from .entity import (
    FutbolArgentinoHubEntity,
    FutbolArgentinoLeagueEntity,
    FutbolArgentinoTeamEntity,
)

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: FutbolArgentinoConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    entities: list[SensorEntity] = [
        FutbolArgentinoCacheSensor(coordinator, entry)
    ]

    if coordinator.data:
        for tid in coordinator.data.teams:
            entities.extend(
                [
                    TeamMatchSensor(coordinator, entry, tid),
                    TeamNextMatchSensor(coordinator, entry, tid),
                    TeamPositionSensor(coordinator, entry, tid),
                ]
            )
        for slug in coordinator.data.leagues:
            entities.extend(
                [
                    LeagueWeekSensor(coordinator, entry, slug),
                    LeagueStandingsSensor(coordinator, entry, slug),
                ]
            )

    async_add_entities(entities)


class FutbolArgentinoCacheSensor(FutbolArgentinoHubEntity, SensorEntity):
    """Muestra la salud del caché por endpoint y requests de la sesión."""

    _attr_translation_key = "cache_status"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _unrecorded_attributes = frozenset({"endpoints"})

    def __init__(
        self,
        coordinator: FutbolArgentinoCoordinator,
        entry: FutbolArgentinoConfigEntry,
    ) -> None:
        super().__init__(coordinator, entry, "cache_status")

    @property
    def native_value(self) -> int:
        if not self.coordinator.data:
            return 0
        return int(self.coordinator.data.cache_stats.get("cached_count", 0))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        if not self.coordinator.data:
            return {}
        stats = self.coordinator.data.cache_stats
        return {
            "last_updated_utc": self.coordinator.data.last_updated_utc,
            "espn_requests_session": stats.get("espn_requests_session", 0),
            "session_hits": stats.get("session_hits", 0),
            "session_misses": stats.get("session_misses", 0),
            "endpoints": stats.get("endpoints", {}),
        }


class _BaseTeamSensor(FutbolArgentinoTeamEntity, SensorEntity):
    """Sensor base para equipos seguidos con escudo como entity_picture."""

    @property
    def entity_picture(self) -> str | None:
        tdata = self._team_data
        return tdata.team.effective_logo() if tdata else None


class TeamMatchSensor(_BaseTeamSensor):
    """Estado del partido actual o próximo del club seguido."""

    _attr_translation_key = "team_match"
    _unrecorded_attributes = frozenset(
        {
            "match",
            "last_match",
            "upcoming_matches",
            "recent_matches",
            "standing",
            "annual_standing",
            "promedio_standing",
        }
    )

    def __init__(
        self,
        coordinator: FutbolArgentinoCoordinator,
        entry: FutbolArgentinoConfigEntry,
        team_id: str,
    ) -> None:
        super().__init__(coordinator, entry, team_id, "match")

    @property
    def native_value(self) -> str:
        tdata = self._team_data
        if not tdata or not tdata.current_or_next_match:
            return "IDLE"
        return tdata.current_or_next_match.normalized_phase()

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        tdata = self._team_data
        if not tdata:
            return {}
        m = tdata.current_or_next_match
        return {
            "team_id": tdata.team.team_id,
            "team_name": tdata.team.name,
            "team_short": tdata.team.short_name,
            "team_abbr": tdata.team.abbreviation,
            "team_color": tdata.team.color,
            "team_logo": tdata.team.effective_logo(),
            "match": m.to_dict() if m else None,
            "last_match": tdata.last_match.to_dict() if tdata.last_match else None,
            "upcoming_matches": [item.to_dict() for item in tdata.upcoming_matches],
            "recent_matches": [item.to_dict() for item in tdata.recent_matches],
            "recent_form": tdata.recent_form,
            "standing": tdata.primary_standing.to_dict()
            if tdata.primary_standing
            else None,
            "annual_standing": tdata.annual_standing.to_dict()
            if tdata.annual_standing
            else None,
            "promedio_standing": tdata.promedio_standing.to_dict()
            if tdata.promedio_standing
            else None,
            "is_derby": m.is_derby if m else False,
            "derby_name": m.derby_name if m else None,
        }


class TeamNextMatchSensor(_BaseTeamSensor):
    """Timestamp del próximo encuentro programado (o en curso)."""

    _attr_translation_key = "team_next_match"
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(
        self,
        coordinator: FutbolArgentinoCoordinator,
        entry: FutbolArgentinoConfigEntry,
        team_id: str,
    ) -> None:
        super().__init__(coordinator, entry, team_id, "next_kickoff")

    @property
    def native_value(self) -> datetime | None:
        tdata = self._team_data
        if not tdata or not tdata.current_or_next_match:
            return None
        if tdata.current_or_next_match.is_finished and not tdata.upcoming_matches:
            return None
        target = (
            tdata.upcoming_matches[0]
            if tdata.upcoming_matches
            else tdata.current_or_next_match
        )
        return target.kickoff_datetime()


class TeamPositionSensor(_BaseTeamSensor):
    """Posición actual del club en la tabla principal."""

    _attr_translation_key = "team_position"

    def __init__(
        self,
        coordinator: FutbolArgentinoCoordinator,
        entry: FutbolArgentinoConfigEntry,
        team_id: str,
    ) -> None:
        super().__init__(coordinator, entry, team_id, "position")

    @property
    def native_value(self) -> int | None:
        tdata = self._team_data
        if not tdata or not tdata.primary_standing:
            return None
        return tdata.primary_standing.rank

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        tdata = self._team_data
        if not tdata or not tdata.primary_standing:
            return {}
        st = tdata.primary_standing
        attrs: dict[str, Any] = {
            "points": st.points,
            "played": st.played,
            "won": st.won,
            "drawn": st.drawn,
            "lost": st.lost,
            "goal_diff": st.goal_diff,
            "zone": st.zone,
        }
        if tdata.annual_standing:
            attrs["annual_rank"] = tdata.annual_standing.rank
            attrs["annual_points"] = tdata.annual_standing.points
            attrs["annual_zone"] = tdata.annual_standing.zone
        if tdata.promedio_standing:
            attrs["promedio"] = tdata.promedio_standing.ppg
            attrs["promedio_rank"] = tdata.promedio_standing.rank
            attrs["promedio_zone"] = tdata.promedio_standing.zone
        return attrs


class LeagueWeekSensor(FutbolArgentinoLeagueEntity, SensorEntity):
    """Encuentros de la semana para un campeonato."""

    _attr_translation_key = "league_week"
    _unrecorded_attributes = frozenset(
        {"week_matches", "today_matches", "calendar_dates"}
    )

    def __init__(
        self,
        coordinator: FutbolArgentinoCoordinator,
        entry: FutbolArgentinoConfigEntry,
        league_slug: str,
    ) -> None:
        super().__init__(coordinator, entry, league_slug, "week")

    @property
    def native_value(self) -> int:
        ldata = self._league_data
        return len(ldata.week_matches) if ldata else 0

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        ldata = self._league_data
        if not ldata:
            return {}
        return {
            "league_slug": ldata.league_slug,
            "league_name": ldata.league_name,
            "short_name": ldata.short_name,
            "season_display": ldata.season_display,
            "live_count": sum(1 for m in ldata.week_matches if m.is_live),
            "week_matches": [m.to_dict() for m in ldata.week_matches],
            "today_matches": [m.to_dict() for m in ldata.today_matches],
            "calendar_dates": ldata.calendar_dates,
        }


class LeagueStandingsSensor(FutbolArgentinoLeagueEntity, SensorEntity):
    """Tabla de posiciones, Tabla Anual y Promedios de un campeonato."""

    _attr_translation_key = "league_standings"
    _unrecorded_attributes = frozenset(
        {"groups", "annual_table", "promedios_table"}
    )

    def __init__(
        self,
        coordinator: FutbolArgentinoCoordinator,
        entry: FutbolArgentinoConfigEntry,
        league_slug: str,
    ) -> None:
        super().__init__(coordinator, entry, league_slug, "standings")

    @property
    def native_value(self) -> str | None:
        ldata = self._league_data
        if not ldata or not ldata.standings_groups:
            return None
        first_entries = ldata.standings_groups[0].entries
        return first_entries[0].team_name if first_entries else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        ldata = self._league_data
        if not ldata:
            return {}
        return {
            "league_slug": ldata.league_slug,
            "league_name": ldata.league_name,
            "short_name": ldata.short_name,
            "season_display": ldata.season_display,
            "groups": [g.to_dict() for g in ldata.standings_groups],
            "annual_table": [e.to_dict() for e in ldata.annual_table],
            "promedios_table": [e.to_dict() for e in ldata.promedios_table],
        }
