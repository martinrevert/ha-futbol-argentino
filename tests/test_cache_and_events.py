"""Pruebas para caché persistente por endpoint y emisión de eventos de gol."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from custom_components.futbol_argentino import (
    _async_cleanup_stale_devices,
    _async_register_services,
    _get_loaded_entries,
    async_remove_config_entry_device,
)
from custom_components.futbol_argentino.cache import PersistentEndpointCache
from custom_components.futbol_argentino.calendar import _select_active_or_next_match
from custom_components.futbol_argentino.const import (
    DOMAIN,
    EVENT_FULLTIME,
    EVENT_GOAL,
    EVENT_KICKOFF,
    EVENT_RED_CARD,
    SERVICE_SET_ENDPOINT_TTL,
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


def test_smart_live_polling_interval_and_wake_schedule() -> None:
    hass = MagicMock()
    entry = SimpleNamespace(
        entry_id="smart_poll",
        options={},
        data={"ttl_scoreboard_live": 86400},
    )
    coord = FutbolArgentinoCoordinator(hass, entry, MagicMock(), Path("crests"))

    def _m(mid: str, dt_iso: str, state: str) -> MatchInfo:
        return MatchInfo(
            match_id=mid,
            league_slug="arg.1",
            league_name="Liga Profesional",
            date_utc=dt_iso,
            state=state,
            status_name="STATUS_IN_PROGRESS" if state == "in" else ("STATUS_FULL_TIME" if state == "post" else "STATUS_SCHEDULED"),
            status_detail="",
            clock_display="",
            home_team_id="17",
            home_team_name="Rosario Central",
            home_team_short="Central",
            home_abbr="ROS",
            home_logo=None,
            home_color=None,
            home_score=2 if state == "in" else None,
            home_form=None,
            away_team_id="5",
            away_team_name="Boca Juniors",
            away_team_short="Boca",
            away_abbr="CABJ",
            away_logo=None,
            away_color=None,
            away_score=0 if state == "in" else None,
            away_form=None,
        )

    # 1. Partido en vivo: debe bajar automáticamente a 60s aunque el TTL configurado sea 86400s
    now = datetime(2026, 12, 7, 1, 30, tzinfo=timezone.utc)
    live_data = CoordinatorData(
        leagues={"arg.1": LeagueData("arg.1", "LPF", "LPF", "2026", week_matches=[_m("1", "2026-12-07T01:00:00+00:00", "in")])}
    )
    coord._update_smart_interval(live_data, now)
    assert coord.update_interval == timedelta(seconds=60)

    # 2. Partido programado en 2 horas: debe dormir hasta 5 min antes del inicio (115 min = 6900s)
    now_before = datetime(2026, 12, 6, 23, 0, tzinfo=timezone.utc)
    upcoming_data = CoordinatorData(
        leagues={"arg.1": LeagueData("arg.1", "LPF", "LPF", "2026", week_matches=[_m("1", "2026-12-07T01:00:00+00:00", "pre")])}
    )
    coord._update_smart_interval(upcoming_data, now_before)
    assert coord.update_interval == timedelta(seconds=6900)

    # 3. Sin partidos pendientes: vuelve al TTL de reposo configurado (86400s)
    finished_data = CoordinatorData(
        leagues={"arg.1": LeagueData("arg.1", "LPF", "LPF", "2026", week_matches=[_m("1", "2026-12-06T22:00:00+00:00", "post")])}
    )
    coord._update_smart_interval(finished_data, now)
    assert coord.update_interval == timedelta(seconds=86400)


def test_live_scoreboard_never_overwritten_by_stale_week_cache() -> None:
    hass = MagicMock()
    entry = SimpleNamespace(
        entry_id="no_overwrite",
        options={},
        data={"leagues": ["arg.1"], "teams": []},
    )
    live_event = {
        "id": "401937487",
        "date": "2026-12-07T01:00Z",
        "competitions": [
            {
                "id": "401937487",
                "date": "2026-12-07T01:00Z",
                "status": {"type": {"state": "in", "name": "STATUS_SECOND_HALF", "shortDetail": "85'"}, "displayClock": "85'"},
                "competitors": [
                    {"homeAway": "home", "score": "2", "team": {"id": "17", "displayName": "Rosario Central", "shortDisplayName": "Central", "abbreviation": "ROS"}},
                    {"homeAway": "away", "score": "0", "team": {"id": "5", "displayName": "Boca Juniors", "shortDisplayName": "Boca", "abbreviation": "CABJ"}},
                ],
            }
        ],
    }
    stale_week_event = {
        "id": "401937487",
        "date": "2026-12-07T01:00Z",
        "competitions": [
            {
                "id": "401937487",
                "date": "2026-12-07T01:00Z",
                "status": {"type": {"state": "pre", "name": "STATUS_SCHEDULED", "shortDetail": "22:00"}, "displayClock": "0'"},
                "competitors": [
                    {"homeAway": "home", "score": "0", "team": {"id": "17", "displayName": "Rosario Central", "shortDisplayName": "Central", "abbreviation": "ROS"}},
                    {"homeAway": "away", "score": "0", "team": {"id": "5", "displayName": "Boca Juniors", "shortDisplayName": "Boca", "abbreviation": "CABJ"}},
                ],
            }
        ],
    }

    client = MagicMock()
    client.async_get_scoreboard = AsyncMock(
        return_value={
            "leagues": [{"calendar": ["2026-12-06T08:00Z", "2026-12-07T08:00Z"]}],
            "events": [live_event],
        }
    )
    client.async_get_standings = AsyncMock(return_value={})
    coord = FutbolArgentinoCoordinator(hass, entry, client, Path("crests"))
    _run(coord.cache.async_load())
    # Precargar caché semanal viejo (pre 0-0) para 20261207
    coord.cache.set("scoreboard_week:arg.1:20261207", {"events": [stale_week_event]}, 86400)

    ldata = _run(
        coord._async_fetch_league_data(
            slug="arg.1",
            now_utc=datetime(2026, 12, 7, 2, 30, tzinfo=timezone.utc),
            now_ar_year=2026,
            today_ar_str="2026-12-06",
            yesterday_ar_str="2026-12-05",
            week_start="2026-12-05",
            week_end="2026-12-12",
            ttl_live=55,
            live_poll_ttl=55,
            ttl_week=86400,
            ttl_standings=86400,
            filter_arg_cups=True,
            enable_promedios=False,
            argentine_team_ids={"17", "5"},
            crest_map={},
            counters={"ok": 0, "failed": 0},
        )
    )
    match = next(m for m in ldata.week_matches if m.match_id == "401937487")
    assert match.is_live is True
    assert match.home_score == 2
    assert match.away_score == 0


def test_calendar_advances_past_finished_and_expired_matches() -> None:
    def _mk(mid: str, dt_iso: str, state: str, home: str, away: str) -> MatchInfo:
        return MatchInfo(
            match_id=mid,
            league_slug="arg.1",
            league_name="Liga Profesional",
            date_utc=dt_iso,
            state=state,
            status_name="STATUS_FULL_TIME" if state == "post" else "STATUS_SCHEDULED",
            status_detail="",
            clock_display="",
            home_team_id="1",
            home_team_name=home,
            home_team_short=home,
            home_abbr="H",
            home_logo=None,
            home_color=None,
            home_score=None,
            home_form=None,
            away_team_id="2",
            away_team_name=away,
            away_team_short=away,
            away_abbr="A",
            away_logo=None,
            away_color=None,
            away_score=None,
            away_form=None,
        )

    # River 22:00Z (19:00 ART) aunque siguiera en 'pre' tras 2h ya venció a las 00:45Z (21:45 ART)
    m_river_stale = _mk("1", "2026-12-06T22:00:00+00:00", "pre", "River", "Independiente")
    m_boca = _mk("2", "2026-12-07T01:00:00+00:00", "pre", "Rosario Central", "Boca")

    # A las 21:45Z (18:45 ART) debe elegir River
    chosen_river = _select_active_or_next_match(
        [m_river_stale, m_boca], datetime(2026, 12, 6, 21, 45, tzinfo=timezone.utc)
    )
    assert chosen_river is not None and chosen_river.match_id == "1"

    # A las 00:45Z (21:45 ART) debe avanzar automáticamente a Rosario Central vs Boca
    chosen_boca = _select_active_or_next_match(
        [m_river_stale, m_boca], datetime(2026, 12, 7, 0, 45, tzinfo=timezone.utc)
    )
    assert chosen_boca is not None and chosen_boca.match_id == "2"


def test_set_endpoint_ttl_uses_admin_service_registration() -> None:
    hass = MagicMock()
    with patch(
        "custom_components.futbol_argentino.async_register_admin_service"
    ) as mock_admin_reg:
        _async_register_services(hass)

    mock_admin_reg.assert_called_once()
    args = mock_admin_reg.call_args.args
    assert args[0] is hass
    assert args[1] == DOMAIN
    assert args[2] == SERVICE_SET_ENDPOINT_TTL

    non_admin_services = [
        call.args[1] for call in hass.services.async_register.call_args_list
    ]
    assert SERVICE_SET_ENDPOINT_TTL not in non_admin_services


def test_cache_prunes_past_date_entries_automatically() -> None:
    hass = MagicMock()
    cache = PersistentEndpointCache(hass, "entry_prune")
    _run(cache.async_load())

    # Insertar claves de fechas viejas (hace semanas) + una actual/futura
    cache._entries["scoreboard_week:arg.1:20261120"] = {
        "fetched_at": 1796000000.0,
        "ttl": 86400,
        "data": {"old": True},
    }
    cache._entries["scoreboard_finished_day:arg.1:20261121"] = {
        "fetched_at": 1796000000.0,
        "ttl": 2592000,
        "data": {"old_finished": True},
    }
    future_day = (datetime.now(timezone.utc) + timedelta(days=1)).strftime("%Y%m%d")
    cache.set(f"scoreboard_week:arg.1:{future_day}", {"fresh": True}, 86400)

    assert "scoreboard_week:arg.1:20261120" not in cache._entries
    assert "scoreboard_finished_day:arg.1:20261121" not in cache._entries
    assert f"scoreboard_week:arg.1:{future_day}" in cache._entries


def test_cards_js_sanitizes_html_numbers_and_colors() -> None:
    cards_path = (
        Path(__file__).resolve().parent.parent
        / "custom_components"
        / "futbol_argentino"
        / "frontend"
        / "futbol-argentino-cards.js"
    )
    src = cards_path.read_text(encoding="utf-8")

    assert "function sanitizeHexColor(" in src
    assert "function safeNum(" in src
    assert "function sanitizeImageUrl(" in src

    forbidden_raw_patterns = [
        r"\$\{\s*(?:pos|annual|prom|e)\.(?:rank|points|played|won|drawn|lost|goal_diff)\s*\}",
        r"\$\{\s*m\.(?:home_score|away_score)",
        r"\$\{\s*escapeHtml\(\s*(?:accent|zColor)\s*\)",
        r'src="\$\{\s*escapeHtml\(',
    ]
    for pat in forbidden_raw_patterns:
        assert re.search(pat, src) is None, f"Patrón inseguro encontrado: {pat}"

