"""Modelos de datos normalizados y parsers de respuestas JSON de ESPN."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any

from .const import ARGENTINE_DERBIES, LEAGUE_SPECS


def _safe_int(value: Any, default: int = 0) -> int:
    if value is None:
        return default
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (int, float)):
        return int(value)
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return default
        try:
            return int(float(text))
        except ValueError:
            return default
    return default


def _safe_float(value: Any, default: float = 0.0) -> float:
    if value is None:
        return default
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.strip())
        except ValueError:
            return default
    return default


def extract_score(raw_score: Any) -> int | None:
    """Extrae el marcador numérico desde formatos str, int o dict de ESPN."""
    if raw_score is None:
        return None
    if isinstance(raw_score, dict):
        if "value" in raw_score and raw_score["value"] is not None:
            return _safe_int(raw_score["value"])
        if "displayValue" in raw_score:
            return _safe_int(raw_score["displayValue"])
        return None
    if isinstance(raw_score, str) and not raw_score.strip():
        return None
    return _safe_int(raw_score)


def extract_logo(team_dict: dict[str, Any]) -> str | None:
    """Obtiene la URL del escudo de un club desde respuestas teams, scoreboard o standings."""
    logo = team_dict.get("logo")
    if isinstance(logo, str) and logo.strip():
        return logo.strip()
    logos = team_dict.get("logos")
    if isinstance(logos, list) and logos:
        for item in logos:
            if isinstance(item, dict) and item.get("href"):
                return str(item["href"]).strip()
    return None


def parse_iso_utc(raw_date: str | None) -> datetime | None:
    """Convierte timestamps ISO de ESPN (ej. 2026-11-20T23:00Z) a UTC aware."""
    if not raw_date or not isinstance(raw_date, str):
        return None
    cleaned = raw_date.strip()
    if cleaned.endswith("Z"):
        cleaned = f"{cleaned[:-1]}+00:00"
    try:
        parsed = datetime.fromisoformat(cleaned)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def detect_derby(home_id: str, away_id: str) -> str | None:
    """Devuelve el nombre del clásico si ambos clubes conforman una rivalidad conocida."""
    if not home_id or not away_id:
        return None
    return ARGENTINE_DERBIES.get(frozenset({str(home_id), str(away_id)}))


@dataclass
class TeamInfo:
    """Información normalizada de un club."""

    team_id: str
    name: str
    short_name: str
    abbreviation: str
    color: str | None = None
    alternate_color: str | None = None
    logo_url: str | None = None
    local_logo_url: str | None = None
    league_slugs: list[str] = field(default_factory=list)

    def effective_logo(self) -> str | None:
        return self.local_logo_url or self.logo_url

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class MatchEvent:
    """Evento cronológico dentro de un partido (gol, tarjeta, penal)."""

    minute: str
    clock_seconds: float
    event_type: str  # goal | own_goal | penalty | yellow_card | red_card | other
    text: str
    team_id: str
    player_name: str | None = None
    is_scoring: bool = False
    is_red_card: bool = False
    is_yellow_card: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class MatchInfo:
    """Partido normalizado independiente de endpoint (scoreboard o schedule)."""

    match_id: str
    league_slug: str
    league_name: str
    date_utc: str
    state: str  # pre | in | post
    status_name: str
    status_detail: str
    clock_display: str
    home_team_id: str
    home_team_name: str
    home_team_short: str
    home_abbr: str
    home_logo: str | None
    home_color: str | None
    home_score: int | None
    home_form: str | None
    away_team_id: str
    away_team_name: str
    away_team_short: str
    away_abbr: str
    away_logo: str | None
    away_color: str | None
    away_score: int | None
    away_form: str | None
    venue_name: str | None = None
    venue_city: str | None = None
    season_name: str | None = None
    round_name: str | None = None
    derby_name: str | None = None
    odds_summary: str | None = None
    events: list[MatchEvent] = field(default_factory=list)
    involves_argentine_club: bool = True

    @property
    def is_live(self) -> bool:
        return self.state == "in"

    @property
    def is_finished(self) -> bool:
        return self.state == "post"

    @property
    def is_scheduled(self) -> bool:
        return self.state == "pre"

    @property
    def is_derby(self) -> bool:
        return self.derby_name is not None

    def normalized_phase(self) -> str:
        """Mapea el estado de ESPN a fase legible consistente (PRE, LIVE, HT, FT, PST)."""
        upper_name = self.status_name.upper()
        if "HALFTIME" in upper_name:
            return "HT"
        if "POSTPONED" in upper_name or "SUSPENDED" in upper_name:
            return "PST"
        if "CANCELED" in upper_name:
            return "CANC"
        if self.state == "in":
            return "LIVE"
        if self.state == "post":
            return "FT"
        return "PRE"

    def kickoff_datetime(self) -> datetime | None:
        return parse_iso_utc(self.date_utc)

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["phase"] = self.normalized_phase()
        payload["is_derby"] = self.is_derby
        return payload


@dataclass
class StandingEntry:
    """Fila normalizada en una tabla de posiciones, Tabla Anual o Promedios."""

    team_id: str
    team_name: str
    abbreviation: str
    logo_url: str | None
    rank: int
    played: int
    won: int
    drawn: int
    lost: int
    goals_for: int
    goals_against: int
    goal_diff: int
    points: int
    ppg: float = 0.0
    zone: str | None = None
    zone_color: str | None = None
    deductions: int = 0
    note: str | None = None
    season_breakdown: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "team_id": self.team_id,
            "team_name": self.team_name,
            "abbreviation": self.abbreviation,
            "logo_url": self.logo_url,
            "rank": self.rank,
            "played": self.played,
            "won": self.won,
            "drawn": self.drawn,
            "lost": self.lost,
            "goals_for": self.goals_for,
            "goals_against": self.goals_against,
            "goal_diff": self.goal_diff,
            "points": self.points,
            "ppg": self.ppg,
        }
        if self.zone:
            payload["zone"] = self.zone
        if self.zone_color:
            payload["zone_color"] = self.zone_color
        if self.deductions:
            payload["deductions"] = self.deductions
        if self.note:
            payload["note"] = self.note
        if self.season_breakdown:
            payload["season_breakdown"] = self.season_breakdown
        return payload


@dataclass
class StandingsGroup:
    """Grupo o tabla completa dentro de un torneo (ej. Grupo A, Grupo B, Tabla General)."""

    group_id: str
    name: str
    entries: list[StandingEntry] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "group_id": self.group_id,
            "name": self.name,
            "entries": [entry.to_dict() for entry in self.entries],
        }


@dataclass
class LeagueData:
    """Datos consolidados para un campeonato."""

    league_slug: str
    league_name: str
    short_name: str
    season_display: str
    today_matches: list[MatchInfo] = field(default_factory=list)
    week_matches: list[MatchInfo] = field(default_factory=list)
    standings_groups: list[StandingsGroup] = field(default_factory=list)
    annual_table: list[StandingEntry] = field(default_factory=list)
    promedios_table: list[StandingEntry] = field(default_factory=list)
    calendar_dates: list[str] = field(default_factory=list)


@dataclass
class TeamData:
    """Estado consolidado para un equipo seguido a través de todas sus competencias."""

    team: TeamInfo
    current_or_next_match: MatchInfo | None = None
    last_match: MatchInfo | None = None
    upcoming_matches: list[MatchInfo] = field(default_factory=list)
    recent_matches: list[MatchInfo] = field(default_factory=list)
    recent_form: list[str] = field(default_factory=list)  # ["W", "D", "L", ...]
    primary_standing: StandingEntry | None = None
    annual_standing: StandingEntry | None = None
    promedio_standing: StandingEntry | None = None


@dataclass
class CoordinatorData:
    """Contenedor completo expuesto por el DataUpdateCoordinator."""

    leagues: dict[str, LeagueData] = field(default_factory=dict)
    teams: dict[str, TeamData] = field(default_factory=dict)
    team_catalog: dict[str, TeamInfo] = field(default_factory=dict)
    argentine_team_ids: set[str] = field(default_factory=set)
    cache_stats: dict[str, Any] = field(default_factory=dict)
    last_updated_utc: str | None = None


def parse_espn_teams(
    payload: dict[str, Any], league_slug: str
) -> dict[str, TeamInfo]:
    """Extrae el catálogo de clubes desde /teams de ESPN."""
    result: dict[str, TeamInfo] = {}
    sports = payload.get("sports") or []
    for sport in sports:
        for league in sport.get("leagues") or []:
            for wrapper in league.get("teams") or []:
                team = wrapper.get("team") if isinstance(wrapper, dict) else None
                if not isinstance(team, dict):
                    continue
                team_id = str(team.get("id", "")).strip()
                if not team_id:
                    continue
                name = str(team.get("displayName") or team.get("name") or team_id)
                short = str(team.get("shortDisplayName") or name).strip()
                abbr = str(team.get("abbreviation") or short[:4].upper()).strip()
                color = team.get("color")
                alt_color = team.get("alternateColor")
                result[team_id] = TeamInfo(
                    team_id=team_id,
                    name=name,
                    short_name=short,
                    abbreviation=abbr,
                    color=f"#{color.lstrip('#')}" if color else None,
                    alternate_color=f"#{alt_color.lstrip('#')}" if alt_color else None,
                    logo_url=extract_logo(team),
                    league_slugs=[league_slug],
                )
    return result


def parse_espn_details(raw_details: list[dict[str, Any]] | None) -> list[MatchEvent]:
    """Normaliza eventos de partido (goles, tarjetas amarillas y rojas)."""
    events: list[MatchEvent] = []
    if not raw_details:
        return events
    for item in raw_details:
        if not isinstance(item, dict):
            continue
        ev_type = item.get("type") or {}
        type_text = str(ev_type.get("text") or "").strip()
        clock = item.get("clock") or {}
        minute = str(clock.get("displayValue") or "").strip()
        clock_sec = _safe_float(clock.get("value"), 0.0)
        team_obj = item.get("team") or {}
        team_id = str(team_obj.get("id", "")).strip()

        athletes = item.get("athletesInvolved") or []
        player_name: str | None = None
        if athletes and isinstance(athletes[0], dict):
            player_name = athletes[0].get("displayName") or athletes[0].get("shortName")

        is_scoring = bool(item.get("scoringPlay"))
        is_red = bool(item.get("redCard"))
        is_yellow = bool(item.get("yellowCard"))
        is_own = bool(item.get("ownGoal"))
        is_pen = bool(item.get("penaltyKick"))

        if is_own:
            kind = "own_goal"
        elif is_pen and is_scoring:
            kind = "penalty"
        elif is_scoring:
            kind = "goal"
        elif is_red:
            kind = "red_card"
        elif is_yellow:
            kind = "yellow_card"
        else:
            kind = "other"

        events.append(
            MatchEvent(
                minute=minute,
                clock_seconds=clock_sec,
                event_type=kind,
                text=type_text,
                team_id=team_id,
                player_name=player_name,
                is_scoring=is_scoring,
                is_red_card=is_red,
                is_yellow_card=is_yellow,
            )
        )
    events.sort(key=lambda ev: ev.clock_seconds)
    return events


def parse_espn_match(
    event: dict[str, Any],
    league_slug: str,
    argentine_team_ids: set[str] | None = None,
    crest_map: dict[str, str] | None = None,
) -> MatchInfo | None:
    """Convierte un evento de ESPN (scoreboard o team schedule) a MatchInfo."""
    competitions = event.get("competitions") or []
    if not competitions or not isinstance(competitions[0], dict):
        return None
    comp = competitions[0]
    competitors = comp.get("competitors") or []
    if len(competitors) < 2:
        return None

    home_comp = next(
        (c for c in competitors if c.get("homeAway") == "home"), competitors[0]
    )
    away_comp = next(
        (c for c in competitors if c.get("homeAway") == "away"), competitors[1]
    )

    home_team = home_comp.get("team") or {}
    away_team = away_comp.get("team") or {}
    home_id = str(home_team.get("id", "")).strip()
    away_id = str(away_team.get("id", "")).strip()
    if not home_id or not away_id:
        return None

    status = comp.get("status") or event.get("status") or {}
    status_type = status.get("type") or {}
    state = str(status_type.get("state") or "pre").lower()
    status_name = str(status_type.get("name") or "STATUS_SCHEDULED")
    status_detail = str(
        status_type.get("shortDetail") or status_type.get("description") or ""
    )
    clock_display = str(status.get("displayClock") or "")

    venue = comp.get("venue") or {}
    venue_addr = venue.get("address") or {}
    season = event.get("season") or {}
    season_type = season.get("type") if isinstance(season.get("type"), dict) else {}

    odds_list = comp.get("odds") or []
    odds_summary = None
    if odds_list and isinstance(odds_list[0], dict):
        odds_summary = odds_list[0].get("details")

    spec = LEAGUE_SPECS.get(league_slug)
    league_name = spec.name if spec else league_slug

    home_logo = (crest_map or {}).get(home_id) or extract_logo(home_team)
    away_logo = (crest_map or {}).get(away_id) or extract_logo(away_team)

    home_color = home_team.get("color")
    away_color = away_team.get("color")

    is_arg = True
    if spec and spec.is_international and argentine_team_ids:
        is_arg = home_id in argentine_team_ids or away_id in argentine_team_ids

    raw_date = str(comp.get("date") or event.get("date") or "")
    parsed_dt = parse_iso_utc(raw_date)
    date_utc = parsed_dt.isoformat() if parsed_dt else raw_date

    return MatchInfo(
        match_id=str(event.get("id") or comp.get("id") or ""),
        league_slug=league_slug,
        league_name=league_name,
        date_utc=date_utc,
        state=state,
        status_name=status_name,
        status_detail=status_detail,
        clock_display=clock_display,
        home_team_id=home_id,
        home_team_name=str(home_team.get("displayName") or home_team.get("name") or ""),
        home_team_short=str(
            home_team.get("shortDisplayName") or home_team.get("displayName") or ""
        ).strip(),
        home_abbr=str(home_team.get("abbreviation") or "").strip(),
        home_logo=home_logo,
        home_color=f"#{home_color.lstrip('#')}" if home_color else None,
        home_score=extract_score(home_comp.get("score")) if state != "pre" else None,
        home_form=home_comp.get("form"),
        away_team_id=away_id,
        away_team_name=str(away_team.get("displayName") or away_team.get("name") or ""),
        away_team_short=str(
            away_team.get("shortDisplayName") or away_team.get("displayName") or ""
        ).strip(),
        away_abbr=str(away_team.get("abbreviation") or "").strip(),
        away_logo=away_logo,
        away_color=f"#{away_color.lstrip('#')}" if away_color else None,
        away_score=extract_score(away_comp.get("score")) if state != "pre" else None,
        away_form=away_comp.get("form"),
        venue_name=venue.get("fullName"),
        venue_city=venue_addr.get("city"),
        season_name=season.get("displayName"),
        round_name=season_type.get("name") if season_type else None,
        derby_name=detect_derby(home_id, away_id),
        odds_summary=odds_summary,
        events=parse_espn_details(comp.get("details")),
        involves_argentine_club=is_arg,
    )


def extract_calendar_dates(payload: dict[str, Any]) -> list[str]:
    """Extrae fechas ISO YYYY-MM-DD declaradas en leagues[0].calendar de ESPN."""
    leagues = payload.get("leagues") or []
    if not leagues or not isinstance(leagues[0], dict):
        return []
    raw_cal = leagues[0].get("calendar") or []
    dates: list[str] = []
    seen: set[str] = set()
    for item in raw_cal:
        if not isinstance(item, str):
            continue
        dt = parse_iso_utc(item)
        if dt is None:
            continue
        day_str = dt.strftime("%Y-%m-%d")
        if day_str not in seen:
            seen.add(day_str)
            dates.append(day_str)
    dates.sort()
    return dates


def parse_espn_standings(
    payload: dict[str, Any],
    crest_map: dict[str, str] | None = None,
) -> list[StandingsGroup]:
    """Parsea grupos y filas desde /v2/sports/soccer/{league}/standings."""
    groups: list[StandingsGroup] = []
    raw_children = payload.get("children")
    if not isinstance(raw_children, list) or not raw_children:
        # Algunas copas devuelven standings directo en raíz
        if isinstance(payload.get("standings"), dict):
            raw_children = [{"id": "general", "name": payload.get("name", "Tabla"), "standings": payload["standings"]}]
        else:
            return groups

    for child in raw_children:
        if not isinstance(child, dict):
            continue
        standings_obj = child.get("standings") or {}
        raw_entries = standings_obj.get("entries") or []
        entries: list[StandingEntry] = []

        for idx, raw_entry in enumerate(raw_entries, start=1):
            if not isinstance(raw_entry, dict):
                continue
            team = raw_entry.get("team") or {}
            team_id = str(team.get("id", "")).strip()
            if not team_id:
                continue

            stats_map: dict[str, float] = {}
            for st in raw_entry.get("stats") or []:
                if isinstance(st, dict) and st.get("name"):
                    stats_map[str(st["name"])] = _safe_float(st.get("value"), 0.0)

            played = int(stats_map.get("gamesPlayed", 0))
            points = int(stats_map.get("points", 0))
            rank = int(stats_map.get("rank", idx)) or idx
            ppg = round(points / played, 3) if played > 0 else 0.0

            note_obj = raw_entry.get("note") or {}
            note_desc = note_obj.get("description") if isinstance(note_obj, dict) else None
            note_color = note_obj.get("color") if isinstance(note_obj, dict) else None

            entries.append(
                StandingEntry(
                    team_id=team_id,
                    team_name=str(team.get("displayName") or team.get("name") or team_id),
                    abbreviation=str(team.get("abbreviation") or "").strip(),
                    logo_url=(crest_map or {}).get(team_id) or extract_logo(team),
                    rank=rank,
                    played=played,
                    won=int(stats_map.get("wins", 0)),
                    drawn=int(stats_map.get("ties", 0)),
                    lost=int(stats_map.get("losses", 0)),
                    goals_for=int(stats_map.get("pointsFor", 0)),
                    goals_against=int(stats_map.get("pointsAgainst", 0)),
                    goal_diff=int(stats_map.get("pointDifferential", 0)),
                    points=points,
                    ppg=ppg,
                    zone=note_desc,
                    zone_color=note_color,
                    deductions=int(stats_map.get("deductions", 0)),
                    note=note_desc,
                )
            )

        entries.sort(key=lambda e: (e.rank, -e.points, -e.goal_diff, -e.goals_for))
        groups.append(
            StandingsGroup(
                group_id=str(child.get("id") or child.get("name") or "0"),
                name=str(child.get("name") or "Tabla"),
                entries=entries,
            )
        )
    return groups
