"""Calendarios nativos de Home Assistant para equipos y campeonatos."""

from __future__ import annotations

from datetime import datetime, timedelta

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from . import FutbolArgentinoConfigEntry
from .coordinator import FutbolArgentinoCoordinator
from .entity import FutbolArgentinoLeagueEntity, FutbolArgentinoTeamEntity
from .models import MatchInfo

PARALLEL_UPDATES = 0
MATCH_DURATION = timedelta(hours=2)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: FutbolArgentinoConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    entities: list[CalendarEntity] = []

    if coordinator.data:
        for tid in coordinator.data.teams:
            entities.append(TeamCalendarEntity(coordinator, entry, tid))
        for slug in coordinator.data.leagues:
            entities.append(LeagueCalendarEntity(coordinator, entry, slug))

    async_add_entities(entities)


def _match_to_calendar_event(match: MatchInfo) -> CalendarEvent | None:
    start = match.kickoff_datetime()
    if start is None:
        return None
    end = start + MATCH_DURATION
    score_txt = ""
    if (
        match.state != "pre"
        and match.home_score is not None
        and match.away_score is not None
    ):
        score_txt = f" ({match.home_score}-{match.away_score})"
    derby_tag = f" [{match.derby_name}]" if match.derby_name else ""
    summary = f"{match.home_team_short} vs {match.away_team_short}{score_txt}{derby_tag}"
    description = f"{match.league_name} • {match.status_detail}"
    location = match.venue_name or ""
    if match.venue_city:
        location = f"{location}, {match.venue_city}" if location else match.venue_city
    return CalendarEvent(
        start=start,
        end=end,
        summary=summary,
        description=description,
        location=location or None,
        uid=f"{match.league_slug}_{match.match_id}",
    )


def _filter_sorted_events(
    matches: list[MatchInfo], start_date: datetime, end_date: datetime
) -> list[CalendarEvent]:
    events: list[CalendarEvent] = []
    seen_ids: set[str] = set()
    for m in matches:
        if m.match_id in seen_ids:
            continue
        seen_ids.add(m.match_id)
        cal_ev = _match_to_calendar_event(m)
        if cal_ev is None:
            continue
        if cal_ev.end >= start_date and cal_ev.start <= end_date:
            events.append(cal_ev)
    events.sort(key=lambda e: e.start)
    return events


def _select_active_or_next_match(
    matches: list[MatchInfo], now_utc: datetime
) -> MatchInfo | None:
    """Devuelve el partido en curso o el próximo encuentro vigente (nunca uno vencido)."""
    live_matches: list[MatchInfo] = []
    upcoming_matches: list[MatchInfo] = []
    for match in matches:
        start = match.kickoff_datetime()
        if start is None:
            continue
        end = start + MATCH_DURATION
        if match.is_live and end + timedelta(hours=1) >= now_utc:
            live_matches.append(match)
        elif not match.is_finished and end > now_utc:
            upcoming_matches.append(match)

    if live_matches:
        live_matches.sort(key=lambda m: m.date_utc)
        return live_matches[0]
    if upcoming_matches:
        upcoming_matches.sort(key=lambda m: m.date_utc)
        return upcoming_matches[0]
    return None


class TeamCalendarEntity(FutbolArgentinoTeamEntity, CalendarEntity):
    """Calendario de partidos de un club seguido."""

    _attr_translation_key = "team_calendar"

    def __init__(
        self,
        coordinator: FutbolArgentinoCoordinator,
        entry: FutbolArgentinoConfigEntry,
        team_id: str,
    ) -> None:
        super().__init__(coordinator, entry, team_id, "calendar")

    def _all_team_matches(self) -> list[MatchInfo]:
        tdata = self._team_data
        if not tdata:
            return []
        items: list[MatchInfo] = []
        if tdata.current_or_next_match:
            items.append(tdata.current_or_next_match)
        items.extend(tdata.upcoming_matches)
        items.extend(tdata.recent_matches)
        return items

    @property
    def event(self) -> CalendarEvent | None:
        tdata = self._team_data
        if not tdata:
            return None
        target = _select_active_or_next_match(
            self._all_team_matches(), dt_util.utcnow()
        )
        return _match_to_calendar_event(target) if target else None

    async def async_get_events(
        self,
        hass: HomeAssistant,
        start_date: datetime,
        end_date: datetime,
    ) -> list[CalendarEvent]:
        return _filter_sorted_events(
            self._all_team_matches(), start_date, end_date
        )


class LeagueCalendarEntity(FutbolArgentinoLeagueEntity, CalendarEntity):
    """Calendario de encuentros de la semana para una competencia."""

    _attr_translation_key = "league_calendar"

    def __init__(
        self,
        coordinator: FutbolArgentinoCoordinator,
        entry: FutbolArgentinoConfigEntry,
        league_slug: str,
    ) -> None:
        super().__init__(coordinator, entry, league_slug, "calendar")

    @property
    def event(self) -> CalendarEvent | None:
        ldata = self._league_data
        if not ldata or not ldata.week_matches:
            return None
        target = _select_active_or_next_match(
            ldata.week_matches, dt_util.utcnow()
        )
        return _match_to_calendar_event(target) if target else None

    async def async_get_events(
        self,
        hass: HomeAssistant,
        start_date: datetime,
        end_date: datetime,
    ) -> list[CalendarEvent]:
        ldata = self._league_data
        if not ldata:
            return []
        return _filter_sorted_events(ldata.week_matches, start_date, end_date)
