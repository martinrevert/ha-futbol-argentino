"""Constantes y configuración por defecto para Fútbol Argentino."""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.const import Platform

DOMAIN = "futbol_argentino"
VERSION = "1.0.3"  # x-release-please-version

AR_TIMEZONE_NAME = "America/Argentina/Buenos_Aires"

ESPN_SITE_BASE = "https://site.api.espn.com/apis/site/v2/sports/soccer"
ESPN_STANDINGS_BASE = "https://site.api.espn.com/apis/v2/sports/soccer"
ESPN_DEFAULT_PARAMS = {"lang": "es", "region": "ar"}

# Rutas estáticas frontend
STATIC_BASE_URL = "/futbol_argentino/static"
CARDS_JS_FILENAME = "futbol-argentino-cards.js"
CARDS_JS_URL = f"{STATIC_BASE_URL}/{CARDS_JS_FILENAME}?v={VERSION}"
CRESTS_BASE_URL = "/futbol_argentino/crests"

# Configuración y opciones
CONF_LEAGUES = "leagues"
CONF_TEAMS = "teams"
CONF_FILTER_ARGENTINE_CUPS = "filter_argentine_cups"
CONF_CACHE_CRESTS = "cache_crests"
CONF_ENABLE_PROMEDIOS = "enable_promedios"
CONF_ENABLE_EVENTS = "enable_events"

CONF_TTL_SCOREBOARD_LIVE = "ttl_scoreboard_live"
CONF_TTL_SCOREBOARD_WEEK = "ttl_scoreboard_week"
CONF_TTL_STANDINGS = "ttl_standings"
CONF_TTL_TEAM_SCHEDULE = "ttl_team_schedule"
CONF_TTL_TEAMS = "ttl_teams"

# Política por defecto: 24 horas (86400s) en reposo; sondeo automático cada 60s durante partidos en vivo
DEFAULT_TTL_SECONDS = 86400
LIVE_POLL_INTERVAL_SECONDS = 60
PRE_MATCH_WAKE_MARGIN_SECONDS = 300
LIVE_WINDOW_MAX_AFTER_KICKOFF_SECONDS = 150 * 60
TTL_ARCHIVE_SECONDS = 30 * 86400  # 30 días para fechas pasadas y temporadas cerradas
TTL_TEAMS_SECONDS = 7 * 86400     # 7 días para listado de clubes y escudos

DEFAULT_ENDPOINT_TTLS: dict[str, int] = {
    CONF_TTL_SCOREBOARD_LIVE: DEFAULT_TTL_SECONDS,
    CONF_TTL_SCOREBOARD_WEEK: DEFAULT_TTL_SECONDS,
    CONF_TTL_STANDINGS: DEFAULT_TTL_SECONDS,
    CONF_TTL_TEAM_SCHEDULE: DEFAULT_TTL_SECONDS,
    CONF_TTL_TEAMS: TTL_TEAMS_SECONDS,
}

# Eventos en el Event Bus de Home Assistant
EVENT_GOAL = f"{DOMAIN}_goal"
EVENT_KICKOFF = f"{DOMAIN}_kickoff"
EVENT_HALFTIME = f"{DOMAIN}_halftime"
EVENT_FULLTIME = f"{DOMAIN}_fulltime"
EVENT_RED_CARD = f"{DOMAIN}_red_card"

# Servicios
SERVICE_REFRESH = "refresh"
SERVICE_CLEAR_CACHE = "clear_cache"
SERVICE_SET_ENDPOINT_TTL = "set_endpoint_ttl"
SERVICE_GET_WEEKLY_DIGEST = "get_weekly_digest"

# Plataformas HA
PLATFORMS: list[Platform] = [
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
    Platform.CALENDAR,
    Platform.SWITCH,
    Platform.BUTTON,
]


@dataclass(frozen=True)
class LeagueSpec:
    """Metadatos de una competencia soportada en ESPN."""

    slug: str
    name: str
    short_name: str
    has_standings: bool
    has_annual_table: bool
    has_promedios: bool
    is_international: bool
    is_argentine_pool: bool


LEAGUE_SPECS: dict[str, LeagueSpec] = {
    "arg.1": LeagueSpec(
        slug="arg.1",
        name="Liga Profesional de Fútbol",
        short_name="Liga Profesional",
        has_standings=True,
        has_annual_table=True,
        has_promedios=True,
        is_international=False,
        is_argentine_pool=True,
    ),
    "arg.copa": LeagueSpec(
        slug="arg.copa",
        name="Copa Argentina",
        short_name="Copa Argentina",
        has_standings=False,
        has_annual_table=False,
        has_promedios=False,
        is_international=False,
        is_argentine_pool=True,
    ),
    "arg.2": LeagueSpec(
        slug="arg.2",
        name="Primera Nacional",
        short_name="Primera Nacional",
        has_standings=True,
        has_annual_table=False,
        has_promedios=False,
        is_international=False,
        is_argentine_pool=True,
    ),
    "conmebol.libertadores": LeagueSpec(
        slug="conmebol.libertadores",
        name="Copa Libertadores",
        short_name="Libertadores",
        has_standings=True,
        has_annual_table=False,
        has_promedios=False,
        is_international=True,
        is_argentine_pool=False,
    ),
    "conmebol.sudamericana": LeagueSpec(
        slug="conmebol.sudamericana",
        name="Copa Sudamericana",
        short_name="Sudamericana",
        has_standings=True,
        has_annual_table=False,
        has_promedios=False,
        is_international=True,
        is_argentine_pool=False,
    ),
}

DEFAULT_LEAGUES = ["arg.1", "arg.copa", "conmebol.libertadores", "conmebol.sudamericana"]

# Rivalidades / Clásicos del Fútbol Argentino mapeados por ID exacto de ESPN
ARGENTINE_DERBIES: dict[frozenset[str], str] = {
    frozenset({"5", "16"}): "Superclásico",
    frozenset({"11", "15"}): "Clásico de Avellaneda",
    frozenset({"18", "10"}): "Clásico Porteño",
    frozenset({"8", "9"}): "Clásico Platense",
    frozenset({"17", "14"}): "Clásico Rosarino",
    frozenset({"19", "4"}): "Clásico Cordobés",
    frozenset({"12", "235"}): "Clásico del Sur",
    frozenset({"20", "7"}): "Clásico Santafesino",
    frozenset({"9744", "11972"}): "Clásico Mendocino",
    frozenset({"6", "10146"}): "Clásico de Villa Crespo",
    frozenset({"3", "7764"}): "Clásico",
    frozenset({"9743", "21"}): "Clásico del Oeste",
}
