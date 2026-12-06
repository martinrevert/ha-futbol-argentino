"""Gestor de caché local de escudos de clubes en frontend/crests/."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path

from homeassistant.core import HomeAssistant

from .const import CRESTS_BASE_URL
from .espn_client import EspnClient
from .models import TeamInfo

_LOGGER = logging.getLogger(__name__)


class CrestCacheManager:
    """Descarga escudos una única vez y los sirve localmente desde Home Assistant."""

    def __init__(
        self, hass: HomeAssistant, client: EspnClient, crests_dir: Path
    ) -> None:
        self._hass = hass
        self._client = client
        self._crests_dir = crests_dir
        self._known_files: set[str] | None = None
        self._semaphore = asyncio.Semaphore(4)

    async def _ensure_dir_indexed(self) -> set[str]:
        if self._known_files is not None:
            return self._known_files

        def _scan() -> set[str]:
            self._crests_dir.mkdir(parents=True, exist_ok=True)
            return {p.name for p in self._crests_dir.iterdir() if p.is_file()}

        self._known_files = await self._hass.async_add_executor_job(_scan)
        return self._known_files

    async def async_ensure_crests(
        self, teams: dict[str, TeamInfo], enabled: bool = True
    ) -> dict[str, str]:
        """Asegura copia local de escudos y devuelve mapa team_id -> URL local."""
        if not enabled or not teams:
            return {}

        existing = await self._ensure_dir_indexed()
        crest_map: dict[str, str] = {}
        missing: list[TeamInfo] = []

        for team_id, info in teams.items():
            filename = f"{team_id}.png"
            if filename in existing:
                local_url = f"{CRESTS_BASE_URL}/{filename}"
                info.local_logo_url = local_url
                crest_map[team_id] = local_url
            elif info.logo_url:
                missing.append(info)

        if missing:
            await asyncio.gather(
                *(self._download_one(info, existing, crest_map) for info in missing)
            )

        return crest_map

    async def _download_one(
        self, info: TeamInfo, existing: set[str], crest_map: dict[str, str]
    ) -> None:
        if not info.logo_url:
            return
        filename = f"{info.team_id}.png"
        target_path = self._crests_dir / filename
        async with self._semaphore:
            data = await self._client.async_download_bytes(info.logo_url)
        if not data:
            return

        def _write() -> None:
            self._crests_dir.mkdir(parents=True, exist_ok=True)
            target_path.write_bytes(data)

        try:
            await self._hass.async_add_executor_job(_write)
        except OSError as err:
            _LOGGER.debug("No se pudo guardar escudo %s: %s", filename, err)
            return

        existing.add(filename)
        local_url = f"{CRESTS_BASE_URL}/{filename}"
        info.local_logo_url = local_url
        crest_map[info.team_id] = local_url
