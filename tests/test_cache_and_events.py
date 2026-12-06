"""Pruebas para caché persistente por endpoint y emisión de eventos de gol."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import re
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from custom_components.futbol_argentino import (
    _async_cleanup_stale_devices,
    _get_loaded_entries,
    async_remove_config_entry_device,
)
from custom_components.futbol_argentino.cache import PersistentEndpointCache
from custom_components.futbol_argentino.const import (
    DOMAIN,
    EVENT_FULLTIME,
    EVENT_GOAL,
    EVENT_KICKOFF,
    EVENT_RED_CARD,
)
from custom_components.futbol_argentino.coordinator import FutbolArgentinoCoordinator
from custom_components.futbol_argentino.entity import (
    build_hub_device_info,
    build_league_device_info,
    build_team_device_info,
)
from custom_components.futbol_argentino.espn_client import EspnClientError
from custom_components.futbol_argentino.models import (
    CoordinatorData,
    LeagueData,
    MatchEvent,
    MatchInfo,
    TeamData,
    TeamInfo,
)
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.update_coordinator import UpdateFailed


def _run(coro):
    return asyncio.run(coro)


def test_persistent_cache_ttl_and_invalidate() -> None:
    hass = MagicMock()
    cache = PersistentEndpointCache(hass, "entry_test")
    _run(cache.async_load())

    assert cache.get_fresh("scoreboard_live:arg.1", 86400) is None
    cache.set("scoreboard_live:arg.1", {"ok": True}, 86400)
    assert cache.get_fresh("scoreboard_live:arg.1", 86400) == {"ok": True}
    # Si el usuario ajusta el TTL a 0s en caliente, deja de considerarse fresco
    assert cache.get_fresh("scoreboard_live:arg.1", 0) is None
    # Pero get_stale sigue sirviendo como fallback ante error de red
    assert cache.get_stale("scoreboard_live:arg.1") == {"ok": True}

    removed = cache.invalidate("scoreboard_live:")
    assert removed == 1
    assert cache.get_stale("scoreboard_live:arg.1") is None


def test_emit_match_events_goal_kickoff_fulltime_red_card() -> None:
    hass = MagicMock()
    hass.bus = MagicMock()
    hass.bus.async_fire = MagicMock()

    entry = MagicMock()
    entry.entry_id = "test"
    entry.options = {}
    entry.data = {}
    client = MagicMock()

    coord = FutbolArgentinoCoordinator(hass, entry, client, Path("crests"))

    def _make_match(state: str, h_score: int | None, a_score: int | None, events=None) -> MatchInfo:
        return MatchInfo(
            match_id="100",
            league_slug="arg.1",
            league_name="Liga Profesional",
            date_utc="2026-11-20T23:00:00+00:00",
            state=state,
            status_name="STATUS_IN_PROGRESS" if state == "in" else ("STATUS_FULL_TIME" if state == "post" else "STATUS_SCHEDULED"),
            status_detail="En juego",
            clock_display="45'",
            home_team_id="5",
            home_team_name="Boca Juniors",
            home_team_short="Boca",
            home_abbr="CABJ",
            home_logo="/futbol_argentino/crests/5.png",
            home_color="#00338d",
            home_score=h_score,
            home_form=None,
            away_team_id="16",
            away_team_name="River Plate",
            away_team_short="River",
            away_abbr="RIV",
            away_logo="/futbol_argentino/crests/16.png",
            away_color="#c8102e",
            away_score=a_score,
            away_form=None,
            derby_name="Superclásico",
            events=events or [],
        )

    snap_pre = CoordinatorData(
        leagues={"arg.1": LeagueData("arg.1", "LPF", "LPF", "2026", week_matches=[_make_match("pre", 0, 0)])}
    )
    snap_goal = CoordinatorData(
        leagues={
            "arg.1": LeagueData(
                "arg.1",
                "LPF",
                "LPF",
                "2026",
                week_matches=[
                    _make_match(
                        "in",
                        1,
                        0,
                        [
                            MatchEvent("23'", 1380.0, "goal", "Gol", "5", "M. Merentiel", is_scoring=True),
                            MatchEvent("40'", 2400.0, "red_card", "Roja", "16", "Jugador", is_red_card=True),
                        ],
                    )
                ],
            )
        }
    )
    snap_ft = CoordinatorData(
        leagues={"arg.1": LeagueData("arg.1", "LPF", "LPF", "2026", week_matches=[_make_match("post", 1, 0)])}
    )

    coord._emit_match_events(snap_pre, snap_goal, {"5"})
    fired_types = [call.args[0] for call in hass.bus.async_fire.call_args_list]
    assert EVENT_KICKOFF in fired_types
    assert EVENT_GOAL in fired_types
    assert EVENT_RED_CARD in fired_types

    goal_payload = next(
        call.args[1] for call in hass.bus.async_fire.call_args_list if call.args[0] == EVENT_GOAL
    )
    assert goal_payload["scoring_team_name"] == "Boca Juniors"
    assert goal_payload["scorer"] == "M. Merentiel"
    assert goal_payload["is_followed_team"] is True
    assert goal_payload["is_derby"] is True

    hass.bus.async_fire.reset_mock()
    coord._emit_match_events(snap_goal, snap_ft, {"5"})
    fired_ft = [call.args[0] for call in hass.bus.async_fire.call_args_list]
    assert fired_ft == [EVENT_FULLTIME]


def test_device_info_uses_via_device_id_not_via_device() -> None:
    entry = SimpleNamespace(entry_id="entry_123")
    hub_info = build_hub_device_info(entry)
    assert hub_info["identifiers"] == {(DOMAIN, "entry_123_hub")}
    assert "via_device" not in hub_info

    team_info = build_team_device_info(entry, "5", "Boca Juniors", "hub_reg_id_1")
    assert team_info["via_device_id"] == "hub_reg_id_1"
    assert "via_device" not in team_info

    league_info = build_league_device_info(entry, "arg.1", "Liga Profesional", "hub_reg_id_1")
    assert league_info["via_device_id"] == "hub_reg_id_1"
    assert "via_device" not in league_info

    team_no_parent = build_team_device_info(entry, "16", "River Plate", None)
    assert "via_device" not in team_no_parent
    assert "via_device_id" not in team_no_parent


def test_stale_device_cleanup_and_manual_removal() -> None:
    hass = MagicMock()
    entry = SimpleNamespace(entry_id="entry_1", runtime_data=None)
    coord = SimpleNamespace(
        data=CoordinatorData(
            leagues={"arg.1": LeagueData("arg.1", "LPF", "LPF", "2026")},
            teams={"5": TeamData(team=TeamInfo("5", "Boca Juniors", "Boca", "CABJ"))},
        )
    )
    entry.runtime_data = coord

    dev_hub = SimpleNamespace(id="dev_hub", identifiers={(DOMAIN, "entry_1_hub")})
    dev_active_team = SimpleNamespace(
        id="dev_boca", identifiers={(DOMAIN, "entry_1_team_5")}
    )
    dev_stale_team = SimpleNamespace(
        id="dev_old", identifiers={(DOMAIN, "entry_1_team_16")}
    )

    fake_reg = MagicMock()
    with (
        patch("custom_components.futbol_argentino.dr.async_get", return_value=fake_reg),
        patch(
            "custom_components.futbol_argentino.dr.async_entries_for_config_entry",
            return_value=[dev_hub, dev_active_team, dev_stale_team],
        ),
    ):
        _async_cleanup_stale_devices(hass, entry, coord)

    fake_reg.async_update_device.assert_called_once_with(
        "dev_old", remove_config_entry_id="entry_1"
    )

    assert _run(async_remove_config_entry_device(hass, entry, dev_hub)) is False
    assert _run(async_remove_config_entry_device(hass, entry, dev_active_team)) is False
    assert _run(async_remove_config_entry_device(hass, entry, dev_stale_team)) is True


def test_translatable_exceptions_update_failed_and_no_loaded_entries() -> None:
    hass = MagicMock()
    hass.config_entries.async_entries.return_value = []
    try:
        _get_loaded_entries(hass)
        raise AssertionError("Debe lanzar ServiceValidationError")
    except ServiceValidationError as err:
        assert err.translation_domain == DOMAIN
        assert err.translation_key == "no_loaded_entries"
        assert err.args == ()

    entry = SimpleNamespace(
        entry_id="entry_fail",
        options={},
        data={"leagues": ["arg.1"], "teams": []},
    )
    client = MagicMock()
    client.async_get_teams = AsyncMock(side_effect=EspnClientError("offline"))
    client.async_get_scoreboard = AsyncMock(side_effect=EspnClientError("offline"))
    client.async_get_standings = AsyncMock(side_effect=EspnClientError("offline"))
    client.requests_session = 0

    coord = FutbolArgentinoCoordinator(hass, entry, client, Path("crests"))
    try:
        _run(coord._async_update_data())
        raise AssertionError("Debe lanzar UpdateFailed cuando fallan todos los endpoints")
    except UpdateFailed as err:
        assert err.translation_domain == DOMAIN
        assert err.translation_key == "update_failed"
        assert err.args == ()


def test_translations_and_icons_consistency() -> None:
    base = Path(__file__).resolve().parent.parent / "custom_components" / "futbol_argentino"
    strings = json.loads((base / "strings.json").read_text(encoding="utf-8"))
    en = json.loads((base / "translations" / "en.json").read_text(encoding="utf-8"))
    es = json.loads((base / "translations" / "es.json").read_text(encoding="utf-8"))
    icons = json.loads((base / "icons.json").read_text(encoding="utf-8"))

    assert strings == en

    def _keys(obj: dict, prefix: str = "") -> set[str]:
        out: set[str] = set()
        for k, v in obj.items():
            full = f"{prefix}.{k}" if prefix else k
            if isinstance(v, dict):
                out.update(_keys(v, full))
            else:
                out.add(full)
        return out

    assert _keys(strings) == _keys(es)

    for platform, entities in icons["entity"].items():
        for key, spec in entities.items():
            assert spec["default"].startswith("mdi:"), f"{platform}.{key} default icon"
            for st_key, st_icon in spec.get("state", {}).items():
                assert st_icon.startswith("mdi:"), f"{platform}.{key}.{st_key}"
                assert st_icon != spec["default"], f"{platform}.{key}.{st_key} duplicates default"

    for svc_name, svc_spec in icons["services"].items():
        assert "service" in svc_spec and svc_spec["service"].startswith("mdi:"), svc_name
        assert "icon" not in svc_spec, f"services.{svc_name} must use 'service' key"


def test_version_files_are_in_sync() -> None:
    root = Path(__file__).resolve().parent.parent
    manifest = json.loads(
        (root / "custom_components" / "futbol_argentino" / "manifest.json").read_text(
            encoding="utf-8"
        )
    )
    rp_manifest = json.loads(
        (root / ".release-please-manifest.json").read_text(encoding="utf-8")
    )
    const_text = (
        root / "custom_components" / "futbol_argentino" / "const.py"
    ).read_text(encoding="utf-8")
    cards_text = (
        root
        / "custom_components"
        / "futbol_argentino"
        / "frontend"
        / "futbol-argentino-cards.js"
    ).read_text(encoding="utf-8")

    expected = manifest["version"]
    assert rp_manifest["."] == expected

    const_match = re.search(
        r'VERSION\s*=\s*"([^"]+)"\s*#\s*x-release-please-version', const_text
    )
    assert const_match is not None and const_match.group(1) == expected

    cards_match = re.search(
        r'const CARD_VERSION\s*=\s*"([^"]+)";\s*//\s*x-release-please-version',
        cards_text,
    )
    assert cards_match is not None and cards_match.group(1) == expected

