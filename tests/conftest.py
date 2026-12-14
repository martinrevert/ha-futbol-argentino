"""Configuración de pytest con stubs livianos de Home Assistant para ejecución offline."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone, tzinfo
from enum import StrEnum
import sys
from pathlib import Path
from types import ModuleType
from typing import Any
from unittest.mock import MagicMock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _ensure_ha_stubs() -> None:
    """Provee stubs mínimos solo si homeassistant no está instalado en el entorno."""
    try:
        import homeassistant  # noqa: F401
        return
    except ImportError:
        pass

    def _pkg(name: str) -> ModuleType:
        mod = ModuleType(name)
        mod.__path__ = []  # type: ignore[attr-defined]
        sys.modules[name] = mod
        return mod

    _pkg("homeassistant")
    core = _pkg("homeassistant.core")
    core.HomeAssistant = MagicMock
    core.CoreState = MagicMock()
    core.ServiceCall = MagicMock
    core.SupportsResponse = MagicMock()
    core.callback = lambda fn: fn

    const = _pkg("homeassistant.const")
    const.EVENT_HOMEASSISTANT_STARTED = "homeassistant_started"
    const.STATE_ON = "on"
    const.EntityCategory = MagicMock()

    class _Platform(StrEnum):
        SENSOR = "sensor"
        BINARY_SENSOR = "binary_sensor"
        CALENDAR = "calendar"
        SWITCH = "switch"
        BUTTON = "button"

    const.Platform = _Platform

    exc = _pkg("homeassistant.exceptions")

    class _TranslatableError(Exception):
        def __init__(
            self,
            *args: Any,
            translation_domain: str | None = None,
            translation_key: str | None = None,
            **kwargs: Any,
        ) -> None:
            super().__init__(*args)
            self.translation_domain = translation_domain
            self.translation_key = translation_key

    exc.ServiceValidationError = _TranslatableError

    ce = _pkg("homeassistant.config_entries")

    class _FakeConfigEntry:
        def __class_getitem__(cls, item: Any) -> type:
            return cls

    ce.ConfigEntry = _FakeConfigEntry
    ce.ConfigEntryState = MagicMock()
    ce.ConfigFlow = type(
        "ConfigFlow", (), {"__init_subclass__": classmethod(lambda cls, **kw: None)}
    )
    ce.OptionsFlow = type("OptionsFlow", (), {})
    ce.OptionsFlowWithReload = type("OptionsFlowWithReload", (), {})
    ce.ConfigFlowResult = dict

    util = _pkg("homeassistant.util")
    dt_mod = _pkg("homeassistant.util.dt")

    async def _async_get_time_zone(name: str) -> tzinfo:
        return timezone(timedelta(hours=-3))

    dt_mod.async_get_time_zone = _async_get_time_zone
    dt_mod.now = lambda tz=None: datetime.now(tz or timezone.utc)
    dt_mod.utcnow = lambda: datetime.now(timezone.utc)
    util.dt = dt_mod

    helpers = _pkg("homeassistant.helpers")
    cv = _pkg("homeassistant.helpers.config_validation")
    cv.config_entry_only_config_schema = lambda domain: MagicMock()
    helpers.config_validation = cv

    dr = _pkg("homeassistant.helpers.device_registry")
    dr.DeviceEntryType = MagicMock()
    dr.DeviceEntryType.SERVICE = "service"
    dr.DeviceEntry = MagicMock
    dr.DeviceInfo = lambda **kwargs: dict(kwargs)
    dr.async_get = MagicMock()
    dr.async_entries_for_config_entry = MagicMock(return_value=[])
    helpers.device_registry = dr

    typing_mod = _pkg("homeassistant.helpers.typing")
    typing_mod.ConfigType = dict

    svc_mod = _pkg("homeassistant.helpers.service")
    svc_mod.async_register_admin_service = MagicMock()
    helpers.service = svc_mod

    storage = _pkg("homeassistant.helpers.storage")

    class _FakeStore:
        def __init__(self, hass: Any, version: int, key: str) -> None:
            self.key = key
            self._data: Any = None

        async def async_load(self) -> Any:
            return self._data

        async def async_save(self, data: Any) -> None:
            self._data = data

        async def async_remove(self) -> None:
            self._data = None

        def async_delay_save(self, data_func: Any, delay: float) -> None:
            self._data = data_func()

    storage.Store = _FakeStore

    uc = _pkg("homeassistant.helpers.update_coordinator")

    class _FakeCoordinator:
        def __init__(
            self,
            hass: Any,
            logger: Any,
            *,
            name: str,
            update_interval: Any,
            config_entry: Any = None,
        ) -> None:
            self.hass = hass
            self.logger = logger
            self.name = name
            self.update_interval = update_interval
            self.config_entry = config_entry
            self.data: Any = None

        async def async_request_refresh(self) -> None:
            self.data = await self._async_update_data()

        def __class_getitem__(cls, item: Any) -> type:
            return cls

    class _FakeCoordinatorEntity:
        def __init__(self, coordinator: Any) -> None:
            self.coordinator = coordinator

        def __class_getitem__(cls, item: Any) -> type:
            return cls

    uc.DataUpdateCoordinator = _FakeCoordinator
    uc.CoordinatorEntity = _FakeCoordinatorEntity
    uc.UpdateFailed = _TranslatableError

    aio = _pkg("homeassistant.helpers.aiohttp_client")
    aio.async_get_clientsession = MagicMock()

    comp = _pkg("homeassistant.components")
    comp.frontend = _pkg("homeassistant.components.frontend")
    comp.frontend.add_extra_js_url = MagicMock()
    http_mod = _pkg("homeassistant.components.http")
    http_mod.StaticPathConfig = MagicMock
    comp.http = http_mod
    cal_mod = _pkg("homeassistant.components.calendar")
    cal_mod.CalendarEntity = type("CalendarEntity", (), {})
    cal_mod.CalendarEvent = MagicMock
    comp.calendar = cal_mod
    ep_mod = _pkg("homeassistant.helpers.entity_platform")
    ep_mod.AddEntitiesCallback = Any

    try:
        import aiohttp  # noqa: F401
    except ImportError:
        aiohttp_mod = _pkg("aiohttp")
        aiohttp_mod.ClientSession = MagicMock
        aiohttp_mod.ClientError = Exception

    try:
        import voluptuous  # noqa: F401
    except ImportError:
        vol_mod = _pkg("voluptuous")
        vol_mod.Schema = MagicMock()
        vol_mod.Required = MagicMock()
        vol_mod.Optional = MagicMock()
        vol_mod.In = MagicMock()
        vol_mod.All = MagicMock()
        vol_mod.Coerce = MagicMock()
        vol_mod.Range = MagicMock()


_ensure_ha_stubs()
