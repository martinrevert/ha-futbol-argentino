"""Diagnóstico exportable para soporte y depuración."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant

from . import FutbolArgentinoConfigEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: FutbolArgentinoConfigEntry
) -> dict[str, Any]:
    """Devuelve resumen de configuración, estado del caché y entidades cargadas."""
    coordinator = entry.runtime_data
    data = coordinator.data

    return {
        "entry": {
            "entry_id": entry.entry_id,
            "data": dict(entry.data),
            "options": dict(entry.options),
        },
        "cache_stats": data.cache_stats if data else {},
        "last_updated_utc": data.last_updated_utc if data else None,
        "leagues": {
            slug: {
                "name": lg.league_name,
                "week_matches_count": len(lg.week_matches),
                "standings_groups": [g.name for g in lg.standings_groups],
                "annual_table_count": len(lg.annual_table),
                "promedios_count": len(lg.promedios_table),
            }
            for slug, lg in (data.leagues.items() if data else {})
        },
        "followed_teams": {
            tid: {
                "name": td.team.name,
                "phase": (
                    td.current_or_next_match.normalized_phase()
                    if td.current_or_next_match
                    else "IDLE"
                ),
                "recent_form": td.recent_form,
            }
            for tid, td in (data.teams.items() if data else {})
        },
    }
