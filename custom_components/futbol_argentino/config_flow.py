"""Flujo de configuración e interfaz de opciones para Fútbol Argentino."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigEntryState,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    BooleanSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)

from .const import (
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
    LEAGUE_SPECS,
)
from .espn_client import EspnClient, EspnClientError
from .models import TeamInfo, parse_espn_teams

_LOGGER = logging.getLogger(__name__)


async def _async_discover_teams(
    client: EspnClient, league_slugs: list[str]
) -> dict[str, TeamInfo]:
    """Descubre los clubes disponibles en paralelo para las ligas elegidas."""

    async def _fetch_one(slug: str) -> tuple[str, dict[str, Any] | None]:
        try:
            return slug, await client.async_get_teams(slug)
        except EspnClientError as err:
            _LOGGER.warning("No se pudieron cargar equipos de %s: %s", slug, err)
            return slug, None

    responses = await asyncio.gather(*(_fetch_one(slug) for slug in league_slugs))
    catalog: dict[str, TeamInfo] = {}
    for slug, payload in responses:
        if not payload:
            continue
        parsed = parse_espn_teams(payload, slug)
        for tid, info in parsed.items():
            if tid in catalog:
                if slug not in catalog[tid].league_slugs:
                    catalog[tid].league_slugs.append(slug)
            else:
                catalog[tid] = info
    return catalog


def _league_options() -> list[SelectOptionDict]:
    return [
        SelectOptionDict(value=slug, label=spec.name)
        for slug, spec in LEAGUE_SPECS.items()
    ]


def _team_options(catalog: dict[str, TeamInfo]) -> list[SelectOptionDict]:
    items = sorted(catalog.values(), key=lambda t: t.name.lower())
    options: list[SelectOptionDict] = []
    for info in items:
        leagues_label = ", ".join(
            LEAGUE_SPECS[s].short_name
            for s in info.league_slugs
            if s in LEAGUE_SPECS
        )
        label = f"{info.name} ({info.abbreviation})"
        if leagues_label:
            label = f"{label} — {leagues_label}"
        options.append(SelectOptionDict(value=info.team_id, label=label))
    return options


def _preferences_schema(defaults: dict[str, Any]) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(
                CONF_TTL_SCOREBOARD_LIVE,
                default=defaults.get(
                    CONF_TTL_SCOREBOARD_LIVE,
                    DEFAULT_ENDPOINT_TTLS[CONF_TTL_SCOREBOARD_LIVE],
                ),
            ): NumberSelector(
                NumberSelectorConfig(
                    min=30,
                    max=604800,
                    step=30,
                    unit_of_measurement="s",
                    mode=NumberSelectorMode.BOX,
                )
            ),
            vol.Required(
                CONF_TTL_SCOREBOARD_WEEK,
                default=defaults.get(
                    CONF_TTL_SCOREBOARD_WEEK,
                    DEFAULT_ENDPOINT_TTLS[CONF_TTL_SCOREBOARD_WEEK],
                ),
            ): NumberSelector(
                NumberSelectorConfig(
                    min=300,
                    max=604800,
                    step=300,
                    unit_of_measurement="s",
                    mode=NumberSelectorMode.BOX,
                )
            ),
            vol.Required(
                CONF_TTL_STANDINGS,
                default=defaults.get(
                    CONF_TTL_STANDINGS,
                    DEFAULT_ENDPOINT_TTLS[CONF_TTL_STANDINGS],
                ),
            ): NumberSelector(
                NumberSelectorConfig(
                    min=300,
                    max=604800,
                    step=300,
                    unit_of_measurement="s",
                    mode=NumberSelectorMode.BOX,
                )
            ),
            vol.Required(
                CONF_TTL_TEAM_SCHEDULE,
                default=defaults.get(
                    CONF_TTL_TEAM_SCHEDULE,
                    DEFAULT_ENDPOINT_TTLS[CONF_TTL_TEAM_SCHEDULE],
                ),
            ): NumberSelector(
                NumberSelectorConfig(
                    min=300,
                    max=604800,
                    step=300,
                    unit_of_measurement="s",
                    mode=NumberSelectorMode.BOX,
                )
            ),
            vol.Required(
                CONF_TTL_TEAMS,
                default=defaults.get(
                    CONF_TTL_TEAMS,
                    DEFAULT_ENDPOINT_TTLS[CONF_TTL_TEAMS],
                ),
            ): NumberSelector(
                NumberSelectorConfig(
                    min=3600,
                    max=2592000,
                    step=3600,
                    unit_of_measurement="s",
                    mode=NumberSelectorMode.BOX,
                )
            ),
            vol.Required(
                CONF_CACHE_CRESTS,
                default=defaults.get(CONF_CACHE_CRESTS, True),
            ): BooleanSelector(),
            vol.Required(
                CONF_ENABLE_PROMEDIOS,
                default=defaults.get(CONF_ENABLE_PROMEDIOS, True),
            ): BooleanSelector(),
            vol.Required(
                CONF_ENABLE_EVENTS,
                default=defaults.get(CONF_ENABLE_EVENTS, True),
            ): BooleanSelector(),
        }
    )


class FutbolArgentinoConfigFlow(ConfigFlow, domain=DOMAIN):
    """ConfigFlow multi-paso sin API Key."""

    VERSION = 1

    def __init__(self) -> None:
        self._leagues: list[str] = list(DEFAULT_LEAGUES)
        self._filter_arg_cups: bool = True
        self._teams_catalog: dict[str, TeamInfo] = {}
        self._selected_teams: list[str] = []
        self._is_reconfigure: bool = False
        self._reconfigure_defaults: dict[str, Any] = {}

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: ConfigEntry,
    ) -> FutbolArgentinoOptionsFlow:
        return FutbolArgentinoOptionsFlow()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()

        errors: dict[str, str] = {}
        if user_input is not None:
            leagues = list(user_input.get(CONF_LEAGUES, []))
            if not leagues:
                errors[CONF_LEAGUES] = "no_leagues"
            else:
                self._leagues = leagues
                self._filter_arg_cups = bool(
                    user_input.get(CONF_FILTER_ARGENTINE_CUPS, True)
                )
                try:
                    client = EspnClient(async_get_clientsession(self.hass))
                    discover_slugs = [
                        s for s in leagues if not LEAGUE_SPECS[s].is_international
                    ] or leagues
                    self._teams_catalog = await _async_discover_teams(
                        client, discover_slugs
                    )
                    if not self._teams_catalog and discover_slugs != leagues:
                        self._teams_catalog = await _async_discover_teams(
                            client, leagues
                        )
                    if not self._teams_catalog:
                        errors["base"] = "cannot_connect"
                    else:
                        return await self.async_step_teams()
                except Exception:  # noqa: BLE001
                    _LOGGER.exception("Error inesperado durante el setup")
                    errors["base"] = "unknown"

        schema = vol.Schema(
            {
                vol.Required(CONF_LEAGUES, default=self._leagues): SelectSelector(
                    SelectSelectorConfig(
                        options=_league_options(),
                        multiple=True,
                        mode=SelectSelectorMode.LIST,
                    )
                ),
                vol.Required(
                    CONF_FILTER_ARGENTINE_CUPS, default=self._filter_arg_cups
                ): BooleanSelector(),
            }
        )
        return self.async_show_form(
            step_id="user", data_schema=schema, errors=errors
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Permite reconfigurar torneos, equipos y caché sin eliminar la integración."""
        reconfigure_entry = self._get_reconfigure_entry()
        merged = {**reconfigure_entry.data, **reconfigure_entry.options}
        self._is_reconfigure = True
        self._reconfigure_defaults = merged

        errors: dict[str, str] = {}
        current_leagues = list(merged.get(CONF_LEAGUES, DEFAULT_LEAGUES))
        current_filter = bool(merged.get(CONF_FILTER_ARGENTINE_CUPS, True))

        if user_input is not None:
            leagues = list(user_input.get(CONF_LEAGUES, []))
            if not leagues:
                errors[CONF_LEAGUES] = "no_leagues"
            else:
                self._leagues = leagues
                self._filter_arg_cups = bool(
                    user_input.get(CONF_FILTER_ARGENTINE_CUPS, True)
                )
                try:
                    if reconfigure_entry.state is ConfigEntryState.LOADED:
                        coordinator = reconfigure_entry.runtime_data
                        if (
                            coordinator
                            and coordinator.data
                            and coordinator.data.team_catalog
                        ):
                            self._teams_catalog = dict(coordinator.data.team_catalog)

                    missing_leagues = [
                        s
                        for s in leagues
                        if not LEAGUE_SPECS[s].is_international
                        and not any(
                            s in t.league_slugs for t in self._teams_catalog.values()
                        )
                    ]
                    if not self._teams_catalog or missing_leagues:
                        client = EspnClient(async_get_clientsession(self.hass))
                        discover = (
                            missing_leagues
                            or [
                                s
                                for s in leagues
                                if not LEAGUE_SPECS[s].is_international
                            ]
                            or leagues
                        )
                        fetched = await _async_discover_teams(client, discover)
                        self._teams_catalog.update(fetched)

                    if not self._teams_catalog:
                        errors["base"] = "cannot_connect"
                    else:
                        return await self.async_step_teams()
                except Exception:  # noqa: BLE001
                    _LOGGER.exception("Error inesperado durante la reconfiguración")
                    errors["base"] = "unknown"

        schema = vol.Schema(
            {
                vol.Required(CONF_LEAGUES, default=current_leagues): SelectSelector(
                    SelectSelectorConfig(
                        options=_league_options(),
                        multiple=True,
                        mode=SelectSelectorMode.LIST,
                    )
                ),
                vol.Required(
                    CONF_FILTER_ARGENTINE_CUPS, default=current_filter
                ): BooleanSelector(),
            }
        )
        return self.async_show_form(
            step_id="reconfigure", data_schema=schema, errors=errors
        )

    async def async_step_teams(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            self._selected_teams = list(user_input.get(CONF_TEAMS, []))
            return await self.async_step_preferences()

        default_teams = (
            [
                str(tid)
                for tid in self._reconfigure_defaults.get(CONF_TEAMS, [])
                if str(tid) in self._teams_catalog
            ]
            if self._is_reconfigure
            else []
        )
        schema = vol.Schema(
            {
                vol.Optional(CONF_TEAMS, default=default_teams): SelectSelector(
                    SelectSelectorConfig(
                        options=_team_options(self._teams_catalog),
                        multiple=True,
                        mode=SelectSelectorMode.DROPDOWN,
                    )
                )
            }
        )
        return self.async_show_form(step_id="teams", data_schema=schema)

    async def async_step_preferences(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            data = {
                CONF_LEAGUES: self._leagues,
                CONF_FILTER_ARGENTINE_CUPS: self._filter_arg_cups,
                CONF_TEAMS: self._selected_teams,
                CONF_TTL_SCOREBOARD_LIVE: int(user_input[CONF_TTL_SCOREBOARD_LIVE]),
                CONF_TTL_SCOREBOARD_WEEK: int(user_input[CONF_TTL_SCOREBOARD_WEEK]),
                CONF_TTL_STANDINGS: int(user_input[CONF_TTL_STANDINGS]),
                CONF_TTL_TEAM_SCHEDULE: int(user_input[CONF_TTL_TEAM_SCHEDULE]),
                CONF_TTL_TEAMS: int(user_input[CONF_TTL_TEAMS]),
                CONF_CACHE_CRESTS: bool(user_input[CONF_CACHE_CRESTS]),
                CONF_ENABLE_PROMEDIOS: bool(user_input[CONF_ENABLE_PROMEDIOS]),
                CONF_ENABLE_EVENTS: bool(user_input[CONF_ENABLE_EVENTS]),
            }
            if self._is_reconfigure:
                reconfigure_entry = self._get_reconfigure_entry()
                await self.async_set_unique_id(DOMAIN)
                self._abort_if_unique_id_mismatch()
                return self.async_update_reload_and_abort(
                    reconfigure_entry,
                    data_updates=data,
                    options={},
                )
            return self.async_create_entry(
                title="Fútbol Argentino",
                data=data,
            )

        return self.async_show_form(
            step_id="preferences",
            data_schema=_preferences_schema(
                self._reconfigure_defaults if self._is_reconfigure else {}
            ),
        )


class FutbolArgentinoOptionsFlow(OptionsFlowWithReload):
    """Permite ajustar equipos, torneos y TTLs de caché en caliente."""

    def __init__(self) -> None:
        self._leagues: list[str] = []
        self._filter_arg_cups: bool = True
        self._teams_catalog: dict[str, TeamInfo] = {}
        self._selected_teams: list[str] = []

    def _current(self, key: str, default: Any = None) -> Any:
        if key in self.config_entry.options:
            return self.config_entry.options[key]
        return self.config_entry.data.get(key, default)

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        current_leagues = list(self._current(CONF_LEAGUES, DEFAULT_LEAGUES))
        current_filter = bool(self._current(CONF_FILTER_ARGENTINE_CUPS, True))

        if user_input is not None:
            leagues = list(user_input.get(CONF_LEAGUES, []))
            if not leagues:
                errors[CONF_LEAGUES] = "no_leagues"
            else:
                self._leagues = leagues
                self._filter_arg_cups = bool(
                    user_input.get(CONF_FILTER_ARGENTINE_CUPS, True)
                )
                if self.config_entry.state is ConfigEntryState.LOADED:
                    coordinator = self.config_entry.runtime_data
                    if coordinator and coordinator.data and coordinator.data.team_catalog:
                        self._teams_catalog = dict(coordinator.data.team_catalog)

                missing_leagues = [
                    s
                    for s in leagues
                    if not LEAGUE_SPECS[s].is_international
                    and not any(
                        s in t.league_slugs for t in self._teams_catalog.values()
                    )
                ]
                if not self._teams_catalog or missing_leagues:
                    client = EspnClient(async_get_clientsession(self.hass))
                    discover = missing_leagues or [
                        s for s in leagues if not LEAGUE_SPECS[s].is_international
                    ] or leagues
                    fetched = await _async_discover_teams(client, discover)
                    self._teams_catalog.update(fetched)

                return await self.async_step_teams()

        schema = vol.Schema(
            {
                vol.Required(CONF_LEAGUES, default=current_leagues): SelectSelector(
                    SelectSelectorConfig(
                        options=_league_options(),
                        multiple=True,
                        mode=SelectSelectorMode.LIST,
                    )
                ),
                vol.Required(
                    CONF_FILTER_ARGENTINE_CUPS, default=current_filter
                ): BooleanSelector(),
            }
        )
        return self.async_show_form(
            step_id="init", data_schema=schema, errors=errors
        )

    async def async_step_teams(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        current_teams = [
            str(tid)
            for tid in self._current(CONF_TEAMS, [])
            if str(tid) in self._teams_catalog
        ]

        if user_input is not None:
            self._selected_teams = list(user_input.get(CONF_TEAMS, []))
            return await self.async_step_preferences()

        schema = vol.Schema(
            {
                vol.Optional(CONF_TEAMS, default=current_teams): SelectSelector(
                    SelectSelectorConfig(
                        options=_team_options(self._teams_catalog),
                        multiple=True,
                        mode=SelectSelectorMode.DROPDOWN,
                    )
                )
            }
        )
        return self.async_show_form(step_id="teams", data_schema=schema)

    async def async_step_preferences(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            options_data = {
                CONF_LEAGUES: self._leagues,
                CONF_FILTER_ARGENTINE_CUPS: self._filter_arg_cups,
                CONF_TEAMS: self._selected_teams,
                CONF_TTL_SCOREBOARD_LIVE: int(user_input[CONF_TTL_SCOREBOARD_LIVE]),
                CONF_TTL_SCOREBOARD_WEEK: int(user_input[CONF_TTL_SCOREBOARD_WEEK]),
                CONF_TTL_STANDINGS: int(user_input[CONF_TTL_STANDINGS]),
                CONF_TTL_TEAM_SCHEDULE: int(user_input[CONF_TTL_TEAM_SCHEDULE]),
                CONF_TTL_TEAMS: int(user_input[CONF_TTL_TEAMS]),
                CONF_CACHE_CRESTS: bool(user_input[CONF_CACHE_CRESTS]),
                CONF_ENABLE_PROMEDIOS: bool(user_input[CONF_ENABLE_PROMEDIOS]),
                CONF_ENABLE_EVENTS: bool(user_input[CONF_ENABLE_EVENTS]),
            }
            return self.async_create_entry(data=options_data)

        defaults = {
            CONF_TTL_SCOREBOARD_LIVE: self._current(
                CONF_TTL_SCOREBOARD_LIVE,
                DEFAULT_ENDPOINT_TTLS[CONF_TTL_SCOREBOARD_LIVE],
            ),
            CONF_TTL_SCOREBOARD_WEEK: self._current(
                CONF_TTL_SCOREBOARD_WEEK,
                DEFAULT_ENDPOINT_TTLS[CONF_TTL_SCOREBOARD_WEEK],
            ),
            CONF_TTL_STANDINGS: self._current(
                CONF_TTL_STANDINGS,
                DEFAULT_ENDPOINT_TTLS[CONF_TTL_STANDINGS],
            ),
            CONF_TTL_TEAM_SCHEDULE: self._current(
                CONF_TTL_TEAM_SCHEDULE,
                DEFAULT_ENDPOINT_TTLS[CONF_TTL_TEAM_SCHEDULE],
            ),
            CONF_TTL_TEAMS: self._current(
                CONF_TTL_TEAMS,
                DEFAULT_ENDPOINT_TTLS[CONF_TTL_TEAMS],
            ),
            CONF_CACHE_CRESTS: self._current(CONF_CACHE_CRESTS, True),
            CONF_ENABLE_PROMEDIOS: self._current(CONF_ENABLE_PROMEDIOS, True),
            CONF_ENABLE_EVENTS: self._current(CONF_ENABLE_EVENTS, True),
        }
        return self.async_show_form(
            step_id="preferences",
            data_schema=_preferences_schema(defaults),
        )
