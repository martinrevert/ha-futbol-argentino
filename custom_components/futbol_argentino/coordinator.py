"""Coordinador principal con caché persistente por endpoint y eventos en vivo."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone, tzinfo
import logging
from pathlib import Path
from typing import Any, Awaitable, Callable

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .cache import PersistentEndpointCache
from .const import (
    AR_TIMEZONE_NAME,
    CONF_CACHE_CRESTS,
    CONF_ENABLE_EVENTS,
    CONF_ENABLE_PROMEDIOS,
    CONF_FILTER_ARGENTINE_CUPS,
    CONF_LEAGUES,
    CONF_TEAMS,
    CONF_TTL_SCOREBOARD_LIVE,
    CONF_TTL_SCOREBOARD_WEEK,
    CONF_TTL_STANDINGS,
    CONF_TTL_TEAM_SCHEDULE,
    CONF_TTL_TEAMS,
    DEFAULT_ENDPOINT_TTLS,
    DEFAULT_LEAGUES,
    DOMAIN,
    EVENT_FULLTIME,
    EVENT_GOAL,
    EVENT_HALFTIME,
    EVENT_KICKOFF,
    EVENT_RED_CARD,
    LEAGUE_SPECS,
    LIVE_POLL_INTERVAL_SECONDS,
    LIVE_WINDOW_MAX_AFTER_KICKOFF_SECONDS,
    PRE_MATCH_WAKE_MARGIN_SECONDS,
    TTL_ARCHIVE_SECONDS,
)
from .crests import CrestCacheManager
from .espn_client import EspnClient, EspnClientError
from .models import (
    CoordinatorData,
    LeagueData,
    MatchEvent,
    MatchInfo,
    StandingEntry,
    StandingsGroup,
    TeamData,
    TeamInfo,
    extract_calendar_dates,
    parse_espn_match,
    parse_espn_standings,
    parse_espn_teams,
)
from .standings_calc import compute_annual_table, compute_promedios

_LOGGER = logging.getLogger(__name__)
MAX_CONCURRENT_REQUESTS = 4


class FutbolArgentinoCoordinator(DataUpdateCoordinator[CoordinatorData]):
    """Orquesta caché por endpoint, cálculos AFA y eventos de partido."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        client: EspnClient,
        crests_dir: Path,
    ) -> None:
        self.entry = entry
        self.client = client
        self.cache = PersistentEndpointCache(hass, entry.entry_id)
        self.crests = CrestCacheManager(hass, client, crests_dir)
        self.ar_tz: tzinfo = timezone(timedelta(hours=-3))
        self.hub_device_id: str | None = None
        self._force_refresh = False
        self._semaphore = asyncio.Semaphore(MAX_CONCURRENT_REQUESTS)

        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN}_{entry.entry_id}",
            update_interval=timedelta(seconds=self._min_active_ttl()),
        )

    async def _async_setup(self) -> None:
        """Inicialización asíncrona única (caché y zona horaria sin bloquear el loop)."""
        await self.cache.async_load()
        tz = await dt_util.async_get_time_zone(AR_TIMEZONE_NAME)
        if tz is not None:
            self.ar_tz = tz

    def _cfg(self, key: str, default: Any = None) -> Any:
        if key in self.entry.options:
            return self.entry.options[key]
        return self.entry.data.get(key, default)

    def get_endpoint_ttl(self, key: str) -> int:
        default_val = DEFAULT_ENDPOINT_TTLS.get(key, 86400)
        return max(30, int(self._cfg(key, default_val)))

    def _min_active_ttl(self) -> int:
        return min(
            self.get_endpoint_ttl(CONF_TTL_SCOREBOARD_LIVE),
            self.get_endpoint_ttl(CONF_TTL_SCOREBOARD_WEEK),
            self.get_endpoint_ttl(CONF_TTL_STANDINGS),
            self.get_endpoint_ttl(CONF_TTL_TEAM_SCHEDULE),
        )

    def refresh_update_interval(self) -> None:
        """Actualiza dinámicamente la frecuencia del coordinador tras cambios de TTL."""
        if self.data is not None:
            self._update_smart_interval(self.data, dt_util.utcnow())
        else:
            self.update_interval = timedelta(seconds=self._min_active_ttl())

    @staticmethod
    def _match_in_live_window(match: MatchInfo, now_utc: datetime) -> bool:
        """Devuelve True si el partido está en juego o dentro de la ventana activa."""
        if match.is_live:
            return True
        if match.is_finished:
            return False
        kickoff = match.kickoff_datetime()
        if kickoff is None:
            return False
        window_start = kickoff - timedelta(seconds=PRE_MATCH_WAKE_MARGIN_SECONDS)
        window_end = kickoff + timedelta(seconds=LIVE_WINDOW_MAX_AFTER_KICKOFF_SECONDS)
        return window_start <= now_utc <= window_end

    @classmethod
    def _league_has_active_window(cls, league: LeagueData, now_utc: datetime) -> bool:
        """Devuelve True si el torneo tiene algún partido en vivo o por comenzar."""
        return any(
            cls._match_in_live_window(match, now_utc)
            for match in league.week_matches
        )

    def _effective_live_poll_seconds(self) -> int:
        """TTL efectivo durante ventana de partido en vivo (respeta valores menores a 60s)."""
        return max(
            30,
            min(
                self.get_endpoint_ttl(CONF_TTL_SCOREBOARD_LIVE),
                LIVE_POLL_INTERVAL_SECONDS,
            ),
        )

    def _update_smart_interval(
        self, data: CoordinatorData, now_utc: datetime
    ) -> None:
        """Ajusta el intervalo automáticamente: 60s en partido en vivo, reposo hasta próximo inicio."""
        configured_min = self._min_active_ttl()
        live_poll = self._effective_live_poll_seconds()

        if any(
            self._league_has_active_window(lg, now_utc)
            for lg in data.leagues.values()
        ):
            next_seconds = live_poll
        else:
            next_kickoffs = [
                kickoff
                for lg in data.leagues.values()
                for m in lg.week_matches
                if not m.is_finished
                and (kickoff := m.kickoff_datetime()) is not None
                and kickoff > now_utc
            ]
            if next_kickoffs:
                earliest = min(next_kickoffs)
                wake_at = earliest - timedelta(seconds=PRE_MATCH_WAKE_MARGIN_SECONDS)
                seconds_until_wake = int((wake_at - now_utc).total_seconds())
                if seconds_until_wake <= 0:
                    next_seconds = live_poll
                else:
                    next_seconds = min(
                        configured_min,
                        max(live_poll, seconds_until_wake),
                    )
            else:
                next_seconds = configured_min

        self.update_interval = timedelta(seconds=max(30, next_seconds))
        _LOGGER.debug(
            "Próxima actualización del coordinador en %ds", next_seconds
        )

    async def async_force_refresh(self, invalidate_active: bool = True) -> None:
        """Fuerza actualización desde la API limpiando opcionalmente endpoints activos."""
        if invalidate_active:
            await self.cache.async_load()
            for prefix in (
                "scoreboard_live:",
                "scoreboard_week:",
                "standings:",
                "team_schedule:",
            ):
                self.cache.invalidate(prefix)
        self._force_refresh = True
        try:
            await self.async_request_refresh()
        finally:
            self._force_refresh = False

    async def _cached_fetch(
        self,
        cache_key: str,
        ttl: int,
        fetcher: Callable[[], Awaitable[dict[str, Any]]],
        counters: dict[str, int],
    ) -> dict[str, Any] | None:
        """Lee del caché si está vigente; ante error de red usa copia vencida."""
        if not self._force_refresh:
            fresh = self.cache.get_fresh(cache_key, ttl)
            if fresh is not None:
                counters["ok"] += 1
                return fresh

        try:
            async with self._semaphore:
                payload = await fetcher()
        except EspnClientError as err:
            counters["failed"] += 1
            stale = self.cache.get_stale(cache_key)
            if stale is not None:
                counters["ok"] += 1
                _LOGGER.warning(
                    "Fallo consultando %s (%s); usando caché previo", cache_key, err
                )
                return stale
            _LOGGER.warning("No se pudo obtener %s: %s", cache_key, err)
            return None

        self.cache.set(cache_key, payload, ttl)
        counters["ok"] += 1
        return payload

    async def _async_update_data(self) -> CoordinatorData:
        await self.cache.async_load()
        self.refresh_update_interval()

        counters = {"ok": 0, "failed": 0}

        selected_leagues: list[str] = list(
            self._cfg(CONF_LEAGUES, DEFAULT_LEAGUES)
        )
        followed_team_ids: list[str] = [
            str(tid) for tid in self._cfg(CONF_TEAMS, [])
        ]
        filter_arg_cups: bool = bool(self._cfg(CONF_FILTER_ARGENTINE_CUPS, True))
        cache_crests: bool = bool(self._cfg(CONF_CACHE_CRESTS, True))
        enable_promedios: bool = bool(self._cfg(CONF_ENABLE_PROMEDIOS, True))
        enable_events: bool = bool(self._cfg(CONF_ENABLE_EVENTS, True))

        ttl_teams = self.get_endpoint_ttl(CONF_TTL_TEAMS)
        ttl_live = self.get_endpoint_ttl(CONF_TTL_SCOREBOARD_LIVE)
        ttl_week = self.get_endpoint_ttl(CONF_TTL_SCOREBOARD_WEEK)
        ttl_standings = self.get_endpoint_ttl(CONF_TTL_STANDINGS)
        ttl_schedule = self.get_endpoint_ttl(CONF_TTL_TEAM_SCHEDULE)

        # 1. Catálogo de clubes + pool de equipos argentinos (en paralelo)
        team_catalog: dict[str, TeamInfo] = {}
        argentine_team_ids: set[str] = set()

        pool_leagues = set(selected_leagues)
        if any(
            LEAGUE_SPECS.get(slug) and LEAGUE_SPECS[slug].is_international
            for slug in selected_leagues
        ) and filter_arg_cups:
            pool_leagues.update({"arg.1", "arg.2", "arg.copa"})

        sorted_pool = sorted(pool_leagues)
        raw_teams_list = await asyncio.gather(
            *(
                self._cached_fetch(
                    f"teams:{slug}",
                    ttl_teams,
                    lambda s=slug: self.client.async_get_teams(s),
                    counters,
                )
                for slug in sorted_pool
            )
        )

        for slug, raw_teams in zip(sorted_pool, raw_teams_list, strict=True):
            if not raw_teams:
                continue
            parsed = parse_espn_teams(raw_teams, slug)
            spec = LEAGUE_SPECS.get(slug)
            if spec and spec.is_argentine_pool:
                argentine_team_ids.update(parsed.keys())
            for tid, info in parsed.items():
                if tid in team_catalog:
                    if slug not in team_catalog[tid].league_slugs:
                        team_catalog[tid].league_slugs.append(slug)
                    if not team_catalog[tid].logo_url and info.logo_url:
                        team_catalog[tid].logo_url = info.logo_url
                else:
                    team_catalog[tid] = info

        # Asegurar caché local de escudos (descarga 1 vez cada PNG faltante)
        crest_teams = {
            tid: info
            for tid, info in team_catalog.items()
            if tid in followed_team_ids
            or any(s in selected_leagues for s in info.league_slugs)
        }
        crest_map = await self.crests.async_ensure_crests(crest_teams, cache_crests)

        now_utc = dt_util.utcnow()
        now_ar = dt_util.now(self.ar_tz)
        today_ar_str = now_ar.strftime("%Y-%m-%d")
        yesterday_ar_str = (now_ar - timedelta(days=1)).strftime("%Y-%m-%d")
        week_start = yesterday_ar_str
        week_end = (now_ar + timedelta(days=6)).strftime("%Y-%m-%d")

        leagues_out: dict[str, LeagueData] = {}
        all_matches_by_id: dict[str, MatchInfo] = {}

        # 2. Scoreboards (hoy + semana) y tablas por cada liga seleccionada
        valid_slugs = [slug for slug in selected_leagues if slug in LEAGUE_SPECS]
        prev_leagues = self.data.leagues if self.data is not None else {}
        live_poll_ttl = self._effective_live_poll_seconds()
        live_cache_ttl = max(15, live_poll_ttl - 5)
        league_results = await asyncio.gather(
            *(
                self._async_fetch_league_data(
                    slug=slug,
                    now_utc=now_utc,
                    now_ar_year=now_ar.year,
                    today_ar_str=today_ar_str,
                    yesterday_ar_str=yesterday_ar_str,
                    week_start=week_start,
                    week_end=week_end,
                    ttl_live=(
                        live_cache_ttl
                        if (
                            slug in prev_leagues
                            and self._league_has_active_window(
                                prev_leagues[slug], now_utc
                            )
                        )
                        else ttl_live
                    ),
                    live_poll_ttl=live_cache_ttl,
                    ttl_week=ttl_week,
                    ttl_standings=ttl_standings,
                    filter_arg_cups=filter_arg_cups,
                    enable_promedios=enable_promedios,
                    argentine_team_ids=argentine_team_ids,
                    crest_map=crest_map,
                    counters=counters,
                )
                for slug in valid_slugs
            )
        )

        for ldata in league_results:
            leagues_out[ldata.league_slug] = ldata
            for match in ldata.week_matches:
                all_matches_by_id[match.match_id] = match

        if counters["ok"] == 0 and counters["failed"] > 0:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="update_failed",
            )

        # 3. Enriquecimiento por cada equipo seguido (en paralelo)
        arg1_league = leagues_out.get("arg.1")
        team_results = await asyncio.gather(
            *(
                self._async_build_team_data(
                    tid=tid,
                    team_catalog=team_catalog,
                    selected_leagues=valid_slugs,
                    all_matches_by_id=all_matches_by_id,
                    leagues_out=leagues_out,
                    arg1_league=arg1_league,
                    ttl_schedule=ttl_schedule,
                    argentine_team_ids=argentine_team_ids,
                    crest_map=crest_map,
                    counters=counters,
                )
                for tid in followed_team_ids
            )
        )
        teams_out: dict[str, TeamData] = {
            tdata.team.team_id: tdata for tdata in team_results
        }

        ttl_summary = {
            "scoreboard_live:": ttl_live,
            "scoreboard_week:": ttl_week,
            "scoreboard_finished_day:": TTL_ARCHIVE_SECONDS,
            "standings:arg.1:archive:": TTL_ARCHIVE_SECONDS,
            "standings:arg.copa_lpf:": TTL_ARCHIVE_SECONDS,
            "standings:": ttl_standings,
            "team_schedule:": ttl_schedule,
            "teams:": ttl_teams,
        }

        new_data = CoordinatorData(
            leagues=leagues_out,
            teams=teams_out,
            team_catalog=team_catalog,
            argentine_team_ids=argentine_team_ids,
            cache_stats={
                **self.cache.stats(ttl_summary),
                "espn_requests_session": self.client.requests_session,
            },
            last_updated_utc=dt_util.utcnow().isoformat(),
        )

        # 4. Detectar goles/eventos y disparar al Event Bus si hubo snapshot previo
        if self.data is not None:
            self._invalidate_on_finished_matches(self.data, new_data)
            if enable_events:
                self._emit_match_events(self.data, new_data, set(followed_team_ids))

        # 5. Ajustar intervalo inteligente para próximo partido / ventana en vivo
        self._update_smart_interval(new_data, dt_util.utcnow())

        return new_data

    def _invalidate_on_finished_matches(
        self, prev_data: CoordinatorData, new_data: CoordinatorData
    ) -> None:
        """Invalida standings/fixture de una liga cuando finaliza un partido."""
        prev_matches = {
            m.match_id: m
            for lg in prev_data.leagues.values()
            for m in lg.week_matches
        }
        finished_slugs: set[str] = set()
        for slug, lg in new_data.leagues.items():
            for curr in lg.week_matches:
                prev = prev_matches.get(curr.match_id)
                if prev is not None and not prev.is_finished and curr.is_finished:
                    finished_slugs.add(slug)
        for slug in finished_slugs:
            self.cache.invalidate(f"standings:{slug}:")
            self.cache.invalidate(f"team_schedule:{slug}:")

    async def _async_fetch_league_data(
        self,
        *,
        slug: str,
        now_utc: datetime,
        now_ar_year: int,
        today_ar_str: str,
        yesterday_ar_str: str,
        week_start: str,
        week_end: str,
        ttl_live: int,
        live_poll_ttl: int,
        ttl_week: int,
        ttl_standings: int,
        filter_arg_cups: bool,
        enable_promedios: bool,
        argentine_team_ids: set[str],
        crest_map: dict[str, str],
        counters: dict[str, int],
    ) -> LeagueData:
        """Obtiene scoreboard semanal y tablas de un torneo en paralelo."""
        spec = LEAGUE_SPECS[slug]

        today_task = self._cached_fetch(
            f"scoreboard_live:{slug}",
            ttl_live,
            lambda s=slug: self.client.async_get_scoreboard(s),
            counters,
        )
        standings_task = (
            self._cached_fetch(
                f"standings:{slug}:current",
                ttl_standings,
                lambda s=slug: self.client.async_get_standings(s),
                counters,
            )
            if spec.has_standings
            else asyncio.sleep(0, result=None)
        )
        today_payload, raw_st = await asyncio.gather(today_task, standings_task)

        def _parse_today(payload: dict[str, Any] | None) -> tuple[list[MatchInfo], list[str], str]:
            matches_parsed: list[MatchInfo] = []
            dates_parsed: list[str] = []
            season_str = str(now_ar_year)
            if not payload:
                return matches_parsed, dates_parsed, season_str
            leagues_meta = payload.get("leagues") or []
            if leagues_meta and isinstance(leagues_meta[0], dict):
                s_obj = leagues_meta[0].get("season") or {}
                season_str = str(s_obj.get("displayName") or season_str)
            dates_parsed = extract_calendar_dates(payload)
            for ev in payload.get("events") or []:
                m = parse_espn_match(ev, slug, argentine_team_ids, crest_map)
                if m and (
                    not (spec.is_international and filter_arg_cups)
                    or m.involves_argentine_club
                ):
                    matches_parsed.append(m)
            return matches_parsed, dates_parsed, season_str

        today_matches, cal_dates, season_display = _parse_today(today_payload)

        # Si el payload vino de caché largo (ej. 24h tras reinicio) pero contiene un
        # partido en ventana en vivo ahora mismo, reconsultar con el TTL en vivo.
        if (
            ttl_live > live_poll_ttl
            and any(self._match_in_live_window(m, now_utc) for m in today_matches)
        ):
            refreshed_payload = await self._cached_fetch(
                f"scoreboard_live:{slug}",
                live_poll_ttl,
                lambda s=slug: self.client.async_get_scoreboard(s),
                counters,
            )
            if refreshed_payload:
                today_payload = refreshed_payload
                today_matches, cal_dates, season_display = _parse_today(today_payload)

        week_matches_map: dict[str, MatchInfo] = {
            m.match_id: m for m in today_matches
        }

        target_days = [
            d
            for d in cal_dates
            if week_start <= d <= week_end
            and not (d == today_ar_str and today_matches)
        ]

        day_payloads = await asyncio.gather(
            *(
                self._cached_fetch(
                    f"{'scoreboard_finished_day' if day_iso < yesterday_ar_str else 'scoreboard_week'}:{slug}:{day_iso.replace('-', '')}",
                    TTL_ARCHIVE_SECONDS if day_iso < yesterday_ar_str else ttl_week,
                    lambda s=slug, d=day_iso.replace("-", ""): self.client.async_get_scoreboard(s, d),
                    counters,
                )
                for day_iso in target_days
            )
        )

        for day_payload in day_payloads:
            if not day_payload:
                continue
            for ev in day_payload.get("events") or []:
                m = parse_espn_match(ev, slug, argentine_team_ids, crest_map)
                if not m:
                    continue
                if spec.is_international and filter_arg_cups and not m.involves_argentine_club:
                    continue
                # Nunca pisar un partido ya obtenido desde scoreboard_live con caché semanal
                if m.match_id not in week_matches_map:
                    week_matches_map[m.match_id] = m

        week_matches = sorted(
            week_matches_map.values(),
            key=lambda item: item.date_utc,
        )

        standings_groups: list[StandingsGroup] = (
            parse_espn_standings(raw_st, crest_map) if raw_st else []
        )
        annual_table: list[StandingEntry] = []
        promedios_table: list[StandingEntry] = []

        if slug == "arg.1" and enable_promedios:
            annual_table, promedios_table = await self._async_build_arg1_tables(
                now_ar_year,
                ttl_standings,
                crest_map,
                standings_groups,
                counters,
            )

        return LeagueData(
            league_slug=slug,
            league_name=spec.name,
            short_name=spec.short_name,
            season_display=season_display,
            today_matches=today_matches,
            week_matches=week_matches,
            standings_groups=standings_groups,
            annual_table=annual_table,
            promedios_table=promedios_table,
            calendar_dates=cal_dates,
        )

    async def _async_build_team_data(
        self,
        *,
        tid: str,
        team_catalog: dict[str, TeamInfo],
        selected_leagues: list[str],
        all_matches_by_id: dict[str, MatchInfo],
        leagues_out: dict[str, LeagueData],
        arg1_league: LeagueData | None,
        ttl_schedule: int,
        argentine_team_ids: set[str],
        crest_map: dict[str, str],
        counters: dict[str, int],
    ) -> TeamData:
        """Consolida partidos, racha y posiciones de un equipo seguido."""
        t_info = team_catalog.get(tid) or TeamInfo(
            team_id=tid,
            name=f"Equipo {tid}",
            short_name=f"Equipo {tid}",
            abbreviation=tid[:4],
        )
        sched_slugs = [
            s for s in t_info.league_slugs if s in ("arg.1", "arg.2", "arg.copa")
        ] or selected_leagues[:1]

        team_matches: dict[str, MatchInfo] = {
            m.match_id: m
            for m in all_matches_by_id.values()
            if m.home_team_id == tid or m.away_team_id == tid
        }

        sched_tasks = []
        sched_meta: list[str] = []
        for s_slug in sched_slugs[:2]:
            sched_tasks.append(
                self._cached_fetch(
                    f"team_schedule:{s_slug}:{tid}:all",
                    ttl_schedule,
                    lambda ls=s_slug, t=tid: self.client.async_get_team_schedule(ls, t, False),
                    counters,
                )
            )
            sched_meta.append(s_slug)
            sched_tasks.append(
                self._cached_fetch(
                    f"team_schedule:{s_slug}:{tid}:next",
                    ttl_schedule,
                    lambda ls=s_slug, t=tid: self.client.async_get_team_schedule(ls, t, True),
                    counters,
                )
            )
            sched_meta.append(s_slug)

        sched_payloads = await asyncio.gather(*sched_tasks)
        for s_slug, sched_payload in zip(sched_meta, sched_payloads, strict=True):
            if not sched_payload:
                continue
            for ev in sched_payload.get("events") or []:
                m = parse_espn_match(ev, s_slug, argentine_team_ids, crest_map)
                if m and m.match_id not in team_matches:
                    team_matches[m.match_id] = m
                elif (
                    m
                    and m.match_id in team_matches
                    and not team_matches[m.match_id].events
                    and m.events
                    and (
                        m.state == team_matches[m.match_id].state
                        or m.is_finished
                    )
                ):
                    team_matches[m.match_id] = m

        sorted_matches = sorted(team_matches.values(), key=lambda m: m.date_utc)
        live_matches = [m for m in sorted_matches if m.is_live]
        upcoming = [m for m in sorted_matches if m.is_scheduled]
        finished = [m for m in sorted_matches if m.is_finished]

        current_or_next: MatchInfo | None = None
        if live_matches:
            current_or_next = live_matches[0]
        elif upcoming:
            current_or_next = upcoming[0]
        elif finished:
            current_or_next = finished[-1]

        last_match = finished[-1] if finished else None
        recent_matches = list(reversed(finished[-5:]))
        recent_form = [self._match_result_letter(m, tid) for m in finished[-5:]]

        primary_standing = self._find_team_standing(
            leagues_out, tid, t_info.league_slugs
        )
        annual_standing = (
            next((e for e in arg1_league.annual_table if e.team_id == tid), None)
            if arg1_league
            else None
        )
        promedio_standing = (
            next((e for e in arg1_league.promedios_table if e.team_id == tid), None)
            if arg1_league
            else None
        )

        return TeamData(
            team=t_info,
            current_or_next_match=current_or_next,
            last_match=last_match,
            upcoming_matches=upcoming[:5],
            recent_matches=recent_matches,
            recent_form=recent_form,
            primary_standing=primary_standing,
            annual_standing=annual_standing,
            promedio_standing=promedio_standing,
        )

    async def _async_build_arg1_tables(
        self,
        current_year: int,
        ttl_standings: int,
        crest_map: dict[str, str],
        current_groups: list[StandingsGroup],
        counters: dict[str, int],
    ) -> tuple[list[StandingEntry], list[StandingEntry]]:
        """Obtiene Apertura + Clausura del año y últimos 2 años previos en paralelo."""
        prev_1 = current_year - 1
        prev_2 = current_year - 2

        tasks: list[Awaitable[dict[str, Any] | None]] = [
            self._cached_fetch(
                f"standings:arg.1:{current_year}:st1",
                ttl_standings,
                lambda y=current_year: self.client.async_get_standings("arg.1", y, 1),
                counters,
            ),
            self._cached_fetch(
                f"standings:arg.1:{current_year}:st6",
                ttl_standings,
                lambda y=current_year: self.client.async_get_standings("arg.1", y, 6),
                counters,
            ),
            self._cached_fetch(
                f"standings:arg.1:archive:{prev_1}:st1",
                TTL_ARCHIVE_SECONDS,
                lambda y=prev_1: self.client.async_get_standings("arg.1", y, 1),
                counters,
            ),
            self._cached_fetch(
                f"standings:arg.1:archive:{prev_1}:st6",
                TTL_ARCHIVE_SECONDS,
                lambda y=prev_1: self.client.async_get_standings("arg.1", y, 6),
                counters,
            ),
            self._cached_fetch(
                f"standings:arg.1:archive:{prev_2}:st1",
                TTL_ARCHIVE_SECONDS,
                lambda y=prev_2: self.client.async_get_standings("arg.1", y, 1),
                counters,
            ),
        ]
        if prev_2 == 2024:
            tasks.append(
                self._cached_fetch(
                    "standings:arg.copa_lpf:archive:2024",
                    TTL_ARCHIVE_SECONDS,
                    lambda: self.client.async_get_standings("arg.copa_lpf", 2024),
                    counters,
                )
            )

        results = await asyncio.gather(*tasks)
        ap_cur_raw, cl_cur_raw, prev1_ap, prev1_cl, prev2_lpf = results[:5]
        prev2_clpf = results[5] if len(results) > 5 else None

        cur_tournaments: list[list[StandingsGroup]] = []
        if ap_cur_raw:
            cur_tournaments.append(parse_espn_standings(ap_cur_raw, crest_map))
        if cl_cur_raw:
            cur_tournaments.append(parse_espn_standings(cl_cur_raw, crest_map))
        if not cur_tournaments and current_groups:
            cur_tournaments.append(current_groups)

        annual_table = compute_annual_table(cur_tournaments)

        active_ids: set[str] = {
            e.team_id for g in current_groups for e in g.entries
        } or {e.team_id for e in annual_table}

        season_tournaments: dict[int, list[list[StandingsGroup]]] = {
            current_year: cur_tournaments
        }

        p1_list: list[list[StandingsGroup]] = []
        if prev1_ap:
            p1_list.append(parse_espn_standings(prev1_ap, crest_map))
        if prev1_cl:
            p1_list.append(parse_espn_standings(prev1_cl, crest_map))
        if p1_list:
            season_tournaments[prev_1] = p1_list

        p2_list: list[list[StandingsGroup]] = []
        if prev2_lpf:
            p2_list.append(parse_espn_standings(prev2_lpf, crest_map))
        if prev2_clpf:
            p2_list.append(parse_espn_standings(prev2_clpf, crest_map))
        if p2_list:
            season_tournaments[prev_2] = p2_list

        promedios_table = compute_promedios(season_tournaments, active_ids)
        return annual_table, promedios_table

    @staticmethod
    def _match_result_letter(match: MatchInfo, team_id: str) -> str:
        hs = match.home_score or 0
        as_ = match.away_score or 0
        if hs == as_:
            return "E"
        if match.home_team_id == team_id:
            return "G" if hs > as_ else "P"
        return "G" if as_ > hs else "P"

    @staticmethod
    def _find_team_standing(
        leagues: dict[str, LeagueData], team_id: str, team_leagues: list[str]
    ) -> StandingEntry | None:
        order = ["arg.1", "arg.2", *team_leagues]
        seen: set[str] = set()
        for slug in order:
            if slug in seen or slug not in leagues:
                continue
            seen.add(slug)
            for group in leagues[slug].standings_groups:
                for entry in group.entries:
                    if entry.team_id == team_id:
                        return entry
        return None

    def _emit_match_events(
        self,
        prev_data: CoordinatorData,
        new_data: CoordinatorData,
        followed_ids: set[str],
    ) -> None:
        """Compara snapshots consecutivos y dispara eventos en el Bus de HA."""
        prev_matches: dict[str, MatchInfo] = {}
        for lg in prev_data.leagues.values():
            for m in lg.week_matches:
                prev_matches[m.match_id] = m

        new_matches: dict[str, MatchInfo] = {}
        for lg in new_data.leagues.values():
            for m in lg.week_matches:
                new_matches[m.match_id] = m

        for mid, curr in new_matches.items():
            prev = prev_matches.get(mid)
            if prev is None:
                continue

            involves_followed = (
                curr.home_team_id in followed_ids
                or curr.away_team_id in followed_ids
            )
            prev_phase = prev.normalized_phase()
            curr_phase = curr.normalized_phase()

            base_payload = {
                "match_id": curr.match_id,
                "league_slug": curr.league_slug,
                "league_name": curr.league_name,
                "home_team_id": curr.home_team_id,
                "home_team_name": curr.home_team_name,
                "home_color": curr.home_color,
                "home_logo": curr.home_logo,
                "away_team_id": curr.away_team_id,
                "away_team_name": curr.away_team_name,
                "away_color": curr.away_color,
                "away_logo": curr.away_logo,
                "home_score": curr.home_score or 0,
                "away_score": curr.away_score or 0,
                "clock": curr.clock_display,
                "is_followed_team": involves_followed,
                "is_derby": curr.is_derby,
                "derby_name": curr.derby_name,
            }

            if prev_phase == "PRE" and curr_phase == "LIVE":
                self.hass.bus.async_fire(EVENT_KICKOFF, base_payload)
            elif prev_phase == "LIVE" and curr_phase == "HT":
                self.hass.bus.async_fire(EVENT_HALFTIME, base_payload)
            elif prev_phase in ("LIVE", "HT") and curr_phase == "FT":
                self.hass.bus.async_fire(EVENT_FULLTIME, base_payload)

            p_home = prev.home_score or 0
            p_away = prev.away_score or 0
            c_home = curr.home_score or 0
            c_away = curr.away_score or 0

            if c_home > p_home:
                scorer_ev = self._latest_event_for_team(
                    curr.events, curr.home_team_id, scoring=True
                )
                self.hass.bus.async_fire(
                    EVENT_GOAL,
                    {
                        **base_payload,
                        "scoring_team_id": curr.home_team_id,
                        "scoring_team_name": curr.home_team_name,
                        "scoring_team_color": curr.home_color,
                        "scoring_team_logo": curr.home_logo,
                        "scorer": scorer_ev.player_name if scorer_ev else None,
                        "minute": scorer_ev.minute if scorer_ev else curr.clock_display,
                    },
                )

            if c_away > p_away:
                scorer_ev = self._latest_event_for_team(
                    curr.events, curr.away_team_id, scoring=True
                )
                self.hass.bus.async_fire(
                    EVENT_GOAL,
                    {
                        **base_payload,
                        "scoring_team_id": curr.away_team_id,
                        "scoring_team_name": curr.away_team_name,
                        "scoring_team_color": curr.away_color,
                        "scoring_team_logo": curr.away_logo,
                        "scorer": scorer_ev.player_name if scorer_ev else None,
                        "minute": scorer_ev.minute if scorer_ev else curr.clock_display,
                    },
                )

            prev_reds = sum(1 for ev in prev.events if ev.is_red_card)
            curr_reds = [ev for ev in curr.events if ev.is_red_card]
            if len(curr_reds) > prev_reds:
                latest_red = curr_reds[-1]
                self.hass.bus.async_fire(
                    EVENT_RED_CARD,
                    {
                        **base_payload,
                        "team_id": latest_red.team_id,
                        "player": latest_red.player_name,
                        "minute": latest_red.minute,
                    },
                )

    @staticmethod
    def _latest_event_for_team(
        events: list[MatchEvent], team_id: str, scoring: bool = True
    ) -> MatchEvent | None:
        matching = [
            ev
            for ev in events
            if ev.team_id == team_id and (not scoring or ev.is_scoring)
        ]
        return matching[-1] if matching else None
