"""Caché persistente por endpoint con TTL configurable para Fútbol Argentino."""

from __future__ import annotations

from datetime import timedelta
import logging
import re
import time
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)
STORAGE_VERSION = 1
_DATE_KEY_RE = re.compile(
    r"^(?:scoreboard_week|scoreboard_finished_day):[^:]+:(\d{8})$"
)
_MIN_STALE_RETENTION_SECONDS = 7 * 86400


class PersistentEndpointCache:
    """Almacena respuestas crudas por endpoint en disco para sobrevivir reinicios."""

    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        self._hass = hass
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}_cache_{entry_id}"
        )
        self._entries: dict[str, dict[str, Any]] = {}
        self._loaded = False
        self.session_hits = 0
        self.session_misses = 0

    async def async_load(self) -> None:
        """Carga el caché persistido desde .storage una única vez."""
        if self._loaded:
            return
        raw = await self._store.async_load()
        if isinstance(raw, dict) and isinstance(raw.get("entries"), dict):
            self._entries = raw["entries"]
        else:
            self._entries = {}
        self._loaded = True
        pruned = self.prune_stale()
        if pruned:
            self._store.async_delay_save(self._serialize, 2.0)
        _LOGGER.debug(
            "Caché persistente cargado (%d endpoints almacenados, %d antiguos depurados)",
            len(self._entries),
            pruned,
        )

    def get_fresh(self, key: str, ttl_seconds: int) -> Any | None:
        """Devuelve datos cacheados si la antigüedad es menor al TTL configurado."""
        record = self._entries.get(key)
        if not isinstance(record, dict):
            self.session_misses += 1
            return None
        fetched_at = record.get("fetched_at")
        if not isinstance(fetched_at, (int, float)):
            self.session_misses += 1
            return None
        effective_ttl = max(0, int(ttl_seconds))
        age = time.time() - float(fetched_at)
        if age < effective_ttl:
            self.session_hits += 1
            return record.get("data")
        self.session_misses += 1
        return None

    def get_stale(self, key: str) -> Any | None:
        """Devuelve datos aunque estén vencidos (fallback ante fallo de red)."""
        record = self._entries.get(key)
        if isinstance(record, dict):
            return record.get("data")
        return None

    def prune_stale(self, min_date_yyyymmdd: str | None = None) -> int:
        """Elimina entradas de fechas pasadas y claves expiradas fuera de retención."""
        cutoff_date = min_date_yyyymmdd or (
            dt_util.utcnow() - timedelta(days=2)
        ).strftime("%Y%m%d")
        now = time.time()
        to_delete: list[str] = []

        for key, record in self._entries.items():
            match = _DATE_KEY_RE.match(key)
            if match and match.group(1) < cutoff_date:
                to_delete.append(key)
                continue
            if not isinstance(record, dict):
                to_delete.append(key)
                continue
            fetched_at = record.get("fetched_at")
            if not isinstance(fetched_at, (int, float)):
                to_delete.append(key)
                continue
            stored_ttl = max(0, int(record.get("ttl", 0)))
            max_retention = max(stored_ttl * 2, _MIN_STALE_RETENTION_SECONDS)
            if (now - float(fetched_at)) > max_retention:
                to_delete.append(key)

        for key in to_delete:
            del self._entries[key]
        return len(to_delete)

    def set(self, key: str, data: Any, ttl_seconds: int) -> None:
        """Guarda respuesta en memoria, depura fechas viejas y difiere guardado."""
        self.prune_stale()
        self._entries[key] = {
            "fetched_at": time.time(),
            "ttl": max(0, int(ttl_seconds)),
            "data": data,
        }
        self._store.async_delay_save(self._serialize, 2.0)

    def invalidate(self, prefix: str | None = None) -> int:
        """Invalida claves exactas o por prefijo; si prefix es None, limpia todo."""
        if prefix is None:
            removed = len(self._entries)
            self._entries.clear()
        else:
            keys = [k for k in self._entries if k.startswith(prefix)]
            removed = len(keys)
            for k in keys:
                del self._entries[k]
        self._store.async_delay_save(self._serialize, 0.5)
        return removed

    async def async_flush(self) -> None:
        """Fuerza escritura inmediata en disco."""
        if self._loaded:
            await self._store.async_save(self._serialize())

    async def async_remove(self) -> None:
        """Elimina el archivo de caché en disco al remover la entrada."""
        self._entries.clear()
        self._loaded = False
        await self._store.async_remove()

    def _serialize(self) -> dict[str, Any]:
        self.prune_stale()
        return {"entries": self._entries}

    def stats(self, ttl_overrides: dict[str, int] | None = None) -> dict[str, Any]:
        """Devuelve métricas resumidas de salud y expiración de caché."""
        now = time.time()
        endpoints: dict[str, dict[str, Any]] = {}
        for key, record in sorted(self._entries.items()):
            fetched = float(record.get("fetched_at", 0.0))
            stored_ttl = int(record.get("ttl", 0))
            ttl = stored_ttl
            if ttl_overrides:
                for prefix, override in ttl_overrides.items():
                    if key.startswith(prefix):
                        ttl = override
                        break
            remaining = max(0, int((fetched + ttl) - now))
            endpoints[key] = {
                "age_seconds": max(0, int(now - fetched)),
                "ttl_seconds": ttl,
                "remaining_seconds": remaining,
                "fresh": remaining > 0,
            }
        return {
            "cached_count": len(self._entries),
            "session_hits": self.session_hits,
            "session_misses": self.session_misses,
            "endpoints": endpoints,
        }
