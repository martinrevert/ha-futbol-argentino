"""Inicialización, rutas estáticas frontend y servicios de Fútbol Argentino."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any

import voluptuous as vol

from homeassistant.components import frontend
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import (
    CoreState,
    HomeAssistant,
    ServiceCall,
    SupportsResponse,
)
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv, device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.service import async_register_admin_service
from homeassistant.helpers.typing import ConfigType

from .cache import PersistentEndpointCache
from .const import (
    CARDS_JS_URL,
    CONF_TTL_SCOREBOARD_LIVE,
    CONF_TTL_SCOREBOARD_WEEK,
    CONF_TTL_STANDINGS,
    CONF_TTL_TEAM_SCHEDULE,
    CONF_TTL_TEAMS,
    CRESTS_BASE_URL,
    DOMAIN,
    PLATFORMS,
    SERVICE_CLEAR_CACHE,
    SERVICE_GET_WEEKLY_DIGEST,
    SERVICE_REFRESH,
    SERVICE_SET_ENDPOINT_TTL,
    STATIC_BASE_URL,
)
from .coordinator import FutbolArgentinoCoordinator
from .espn_client import EspnClient

_LOGGER = logging.getLogger(__name__)

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

type FutbolArgentinoConfigEntry = ConfigEntry[FutbolArgentinoCoordinator]


def _get_loaded_entries(hass: HomeAssistant) -> list[FutbolArgentinoConfigEntry]:
    """Devuelve las config entries cargadas o lanza ServiceValidationError."""
    loaded = [
        entry
        for entry in hass.config_entries.async_entries(DOMAIN)
        if entry.state is ConfigEntryState.LOADED
    ]
    if not loaded:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="no_loaded_entries",
        )
    return loaded


async def _async_register_frontend(hass: HomeAssistant) -> None:
    """Sirve el bundle JS de Custom Cards y la carpeta local de escudos."""
    frontend_dir = Path(__file__).parent / "frontend"
    crests_dir = frontend_dir / "crests"

    def _ensure_dirs() -> None:
        frontend_dir.mkdir(parents=True, exist_ok=True)
        crests_dir.mkdir(parents=True, exist_ok=True)

    await hass.async_add_executor_job(_ensure_dirs)

    try:
        await hass.http.async_register_static_paths(
            [
                StaticPathConfig(STATIC_BASE_URL, str(frontend_dir), True),
                StaticPathConfig(CRESTS_BASE_URL, str(crests_dir), True),
            ]
        )
    except RuntimeError:
        pass

    async def _register_lovelace_resource(*_args: Any) -> None:
        lovelace = hass.data.get("lovelace")
        if lovelace and getattr(lovelace, "mode", None) == "storage":
            resources = getattr(lovelace, "resources", None)
            if resources is not None:
                for _ in range(15):
                    if getattr(resources, "loaded", False):
                        break
                    await asyncio.sleep(1)
                if getattr(resources, "loaded", False):
                    items = list(resources.async_items())
                    existing = next(
                        (
                            item
                            for item in items
                            if str(item.get("url", "")).startswith(
                                f"{STATIC_BASE_URL}/"
                            )
                        ),
                        None,
                    )
                    try:
                        if existing is None:
                            await resources.async_create_item(
                                {"url": CARDS_JS_URL, "type": "module"}
                            )
                        elif existing.get("url") != CARDS_JS_URL:
                            await resources.async_update_item(
                                existing["id"],
                                {"url": CARDS_JS_URL, "type": "module"},
                            )
                        return
                    except Exception as err:  # noqa: BLE001
                        _LOGGER.debug(
                            "No se pudo registrar recurso Lovelace: %s", err
                        )
        frontend.add_extra_js_url(hass, CARDS_JS_URL)

    if hass.state is CoreState.running:
        hass.async_create_background_task(
            _register_lovelace_resource(),
            name=f"{DOMAIN}_register_lovelace",
        )
    else:
        hass.bus.async_listen_once(
            EVENT_HOMEASSISTANT_STARTED, _register_lovelace_resource
        )


def _async_register_services(hass: HomeAssistant) -> None:
    """Registra los servicios del dominio una única vez durante async_setup."""

    async def _handle_refresh(call: ServiceCall) -> None:
        invalidate = bool(call.data.get("invalidate_cache", True))
        entries = _get_loaded_entries(hass)
        await asyncio.gather(
            *(
                entry.runtime_data.async_force_refresh(invalidate_active=invalidate)
                for entry in entries
            )
        )

    async def _handle_clear_cache(call: ServiceCall) -> None:
        prefix = call.data.get("prefix")
        entries = _get_loaded_entries(hass)
        for entry in entries:
            coord = entry.runtime_data
            await coord.cache.async_load()
            coord.cache.invalidate(prefix=prefix)
            await coord.cache.async_flush()

    async def _handle_weekly_digest(_call: ServiceCall) -> dict[str, Any]:
        entries = _get_loaded_entries(hass)
        leagues_summary: list[dict[str, Any]] = []
        teams_summary: list[dict[str, Any]] = []
        lines: list[str] = []

        for entry in entries:
            coord = entry.runtime_data
            if coord.data is None:
                continue

            for tdata in coord.data.teams.values():
                m = tdata.current_or_next_match
                teams_summary.append(
                    {
                        "team_name": tdata.team.name,
                        "recent_form": tdata.recent_form,
                        "next_or_current": m.to_dict() if m else None,
                    }
                )
                if m:
                    lines.append(
                        f"{tdata.team.short_name}: {m.home_team_short} vs {m.away_team_short} ({m.league_name})"
                    )

            for lg in coord.data.leagues.values():
                leagues_summary.append(
                    {
                        "league_slug": lg.league_slug,
                        "league_name": lg.league_name,
                        "matches_count": len(lg.week_matches),
                        "matches": [m.to_dict() for m in lg.week_matches],
                    }
                )

        return {
            "summary_text": "\n".join(lines) if lines else "Sin partidos registrados.",
            "teams": teams_summary,
            "leagues": leagues_summary,
        }

    async def _handle_set_ttl(call: ServiceCall) -> None:
        endpoint_key_map = {
            "scoreboard_live": CONF_TTL_SCOREBOARD_LIVE,
            "scoreboard_week": CONF_TTL_SCOREBOARD_WEEK,
            "standings": CONF_TTL_STANDINGS,
            "team_schedule": CONF_TTL_TEAM_SCHEDULE,
            "teams": CONF_TTL_TEAMS,
        }
        conf_key = endpoint_key_map[call.data["endpoint"]]
        ttl_seconds = int(call.data["ttl_seconds"])
        entries = _get_loaded_entries(hass)
        for entry in entries:
            new_options = dict(entry.options) if entry.options else dict(entry.data)
            new_options[conf_key] = ttl_seconds
            hass.config_entries.async_update_entry(entry, options=new_options)
            entry.runtime_data.refresh_update_interval()

    hass.services.async_register(
        DOMAIN,
        SERVICE_REFRESH,
        _handle_refresh,
        schema=vol.Schema(
            {vol.Optional("invalidate_cache", default=True): bool}
        ),
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_CLEAR_CACHE,
        _handle_clear_cache,
        schema=vol.Schema({vol.Optional("prefix"): str}),
    )
    async_register_admin_service(
        hass,
        DOMAIN,
        SERVICE_SET_ENDPOINT_TTL,
        _handle_set_ttl,
        schema=vol.Schema(
            {
                vol.Required("endpoint"): vol.In(
                    [
                        "scoreboard_live",
                        "scoreboard_week",
                        "standings",
                        "team_schedule",
                        "teams",
                    ]
                ),
                vol.Required("ttl_seconds"): vol.All(
                    vol.Coerce(int), vol.Range(min=30, max=2592000)
                ),
            }
        ),
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_GET_WEEKLY_DIGEST,
        _handle_weekly_digest,
        supports_response=SupportsResponse.ONLY,
    )


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Configura recursos estáticos y servicios a nivel de dominio."""
    await _async_register_frontend(hass)
    _async_register_services(hass)
    return True


def _active_device_identifiers(
    entry: FutbolArgentinoConfigEntry,
    coordinator: FutbolArgentinoCoordinator,
) -> set[tuple[str, str]]:
    """Calcula el conjunto de identificadores de dispositivos activos del entry."""
    active: set[tuple[str, str]] = {(DOMAIN, f"{entry.entry_id}_hub")}
    if coordinator.data is not None:
        for slug in coordinator.data.leagues:
            active.add((DOMAIN, f"{entry.entry_id}_league_{slug}"))
        for tid in coordinator.data.teams:
            active.add((DOMAIN, f"{entry.entry_id}_team_{tid}"))
    return active


def _async_cleanup_stale_devices(
    hass: HomeAssistant,
    entry: FutbolArgentinoConfigEntry,
    coordinator: FutbolArgentinoCoordinator,
) -> None:
    """Elimina dispositivos obsoletos cuando se quitan torneos o clubes seguidos."""
    device_registry = dr.async_get(hass)
    active_identifiers = _active_device_identifiers(entry, coordinator)
    for device in dr.async_entries_for_config_entry(device_registry, entry.entry_id):
        if not (device.identifiers & active_identifiers):
            device_registry.async_update_device(
                device.id,
                remove_config_entry_id=entry.entry_id,
            )


async def async_setup_entry(
    hass: HomeAssistant, entry: FutbolArgentinoConfigEntry
) -> bool:
    """Configura la integración a partir de un ConfigEntry."""
    client = EspnClient(async_get_clientsession(hass))
    crests_dir = Path(__file__).parent / "frontend" / "crests"
    coordinator = FutbolArgentinoCoordinator(hass, entry, client, crests_dir)
    await coordinator.async_config_entry_first_refresh()

    device_registry = dr.async_get(hass)
    hub_device = device_registry.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, f"{entry.entry_id}_hub")},
        name="Fútbol Argentino",
        manufacturer="Fútbol Argentino",
        model="Monitor de Torneos AFA & CONMEBOL",
        entry_type=dr.DeviceEntryType.SERVICE,
    )
    coordinator.hub_device_id = hub_device.id

    _async_cleanup_stale_devices(hass, entry, coordinator)

    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_remove_config_entry_device(
    hass: HomeAssistant,
    config_entry: FutbolArgentinoConfigEntry,
    device_entry: dr.DeviceEntry,
) -> bool:
    """Permite eliminar desde la UI dispositivos que ya no están activos."""
    coordinator = config_entry.runtime_data
    active_identifiers = _active_device_identifiers(config_entry, coordinator)
    return not bool(device_entry.identifiers & active_identifiers)


async def async_unload_entry(
    hass: HomeAssistant, entry: FutbolArgentinoConfigEntry
) -> bool:
    """Descarga entidades y persiste caché en disco."""
    if hasattr(entry, "runtime_data") and entry.runtime_data is not None:
        await entry.runtime_data.cache.async_flush()
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(
    hass: HomeAssistant, entry: FutbolArgentinoConfigEntry
) -> None:
    """Limpia el archivo de caché persistente al eliminar la integración."""
    cache = PersistentEndpointCache(hass, entry.entry_id)
    await cache.async_remove()
