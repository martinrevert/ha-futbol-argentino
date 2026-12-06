"""Cliente HTTP asíncrono para los endpoints JSON públicos de ESPN."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import aiohttp

from .const import ESPN_DEFAULT_PARAMS, ESPN_SITE_BASE, ESPN_STANDINGS_BASE

_LOGGER = logging.getLogger(__name__)
REQUEST_TIMEOUT_SECONDS = 20


class EspnClientError(Exception):
    """Error de comunicación o respuesta inválida desde ESPN."""


class EspnClient:
    """Cliente aiohttp liviano y no bloqueante para ESPN Soccer API."""

    def __init__(self, session: aiohttp.ClientSession) -> None:
        self._session = session
        self.requests_session = 0

    async def _get_json(
        self, url: str, params: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        merged_params = dict(ESPN_DEFAULT_PARAMS)
        if params:
            merged_params.update({k: v for k, v in params.items() if v is not None})

        self.requests_session += 1
        _LOGGER.debug("GET ESPN %s params=%s", url, merged_params)
        try:
            async with asyncio.timeout(REQUEST_TIMEOUT_SECONDS):
                async with self._session.get(
                    url,
                    params=merged_params,
                    headers={"Accept": "application/json"},
                ) as resp:
                    if resp.status != 200:
                        text = await resp.text()
                        raise EspnClientError(
                            f"HTTP {resp.status} en {url}: {text[:200]}"
                        )
                    payload = await resp.json(content_type=None)
        except TimeoutError as err:
            raise EspnClientError(f"Timeout consultando {url}") from err
        except aiohttp.ClientError as err:
            raise EspnClientError(f"Error de red en {url}: {err}") from err
        except ValueError as err:
            raise EspnClientError(f"JSON inválido en {url}: {err}") from err

        if not isinstance(payload, dict):
            raise EspnClientError(f"Respuesta inesperada en {url}")
        return payload

    async def async_get_teams(self, league_slug: str) -> dict[str, Any]:
        """Obtiene el listado de clubes de una competencia."""
        url = f"{ESPN_SITE_BASE}/{league_slug}/teams"
        return await self._get_json(url, {"limit": 100})

    async def async_get_scoreboard(
        self, league_slug: str, date_yyyymmdd: str | None = None
    ) -> dict[str, Any]:
        """Obtiene partidos de hoy o de una fecha específica (YYYYMMDD)."""
        url = f"{ESPN_SITE_BASE}/{league_slug}/scoreboard"
        params = {"dates": date_yyyymmdd} if date_yyyymmdd else None
        return await self._get_json(url, params)

    async def async_get_standings(
        self,
        league_slug: str,
        season: int | None = None,
        seasontype: int | None = None,
    ) -> dict[str, Any]:
        """Obtiene la tabla de posiciones actual o de una temporada histórica."""
        url = f"{ESPN_STANDINGS_BASE}/{league_slug}/standings"
        params: dict[str, Any] = {}
        if season is not None:
            params["season"] = season
        if seasontype is not None:
            params["seasontype"] = seasontype
        return await self._get_json(url, params)

    async def async_get_team_schedule(
        self,
        league_slug: str,
        team_id: str,
        upcoming_only: bool = False,
    ) -> dict[str, Any]:
        """Obtiene el fixture histórico o próximo de un club."""
        url = f"{ESPN_SITE_BASE}/{league_slug}/teams/{team_id}/schedule"
        params = {"fixture": "true"} if upcoming_only else None
        return await self._get_json(url, params)

    async def async_download_bytes(self, url: str) -> bytes | None:
        """Descarga binarios (escudos PNG) de forma asíncrona sin bloquear."""
        try:
            async with asyncio.timeout(REQUEST_TIMEOUT_SECONDS):
                async with self._session.get(url) as resp:
                    if resp.status != 200:
                        return None
                    data = await resp.read()
                    return data if data else None
        except (TimeoutError, aiohttp.ClientError):
            return None
