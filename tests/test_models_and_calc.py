"""Pruebas unitarias para modelos ESPN, clásicos, Tabla Anual y Promedios."""

from __future__ import annotations

from custom_components.futbol_argentino.models import (
    StandingEntry,
    StandingsGroup,
    detect_derby,
    extract_calendar_dates,
    extract_score,
    parse_espn_match,
    parse_espn_standings,
    parse_espn_teams,
)
from custom_components.futbol_argentino.standings_calc import (
    compute_annual_table,
    compute_promedios,
)


def test_detect_argentine_derbies_by_id() -> None:
    assert detect_derby("5", "16") == "Superclásico"
    assert detect_derby("16", "5") == "Superclásico"
    assert detect_derby("11", "15") == "Clásico de Avellaneda"
    assert detect_derby("17", "14") == "Clásico Rosarino"
    # Boca vs Independiente Rivadavia no es clásico ni choca abreviatura RIV
    assert detect_derby("5", "9744") is None


def test_extract_score_variants() -> None:
    assert extract_score("2") == 2
    assert extract_score(0) == 0
    assert extract_score({"value": 3.0, "displayValue": "3"}) == 3
    assert extract_score({"displayValue": "1"}) == 1
    assert extract_score("") is None
    assert extract_score(None) is None


def test_parse_espn_teams_and_match_with_details() -> None:
    teams_payload = {
        "sports": [
            {
                "leagues": [
                    {
                        "teams": [
                            {
                                "team": {
                                    "id": "5",
                                    "displayName": "Boca Juniors",
                                    "shortDisplayName": "Boca",
                                    "abbreviation": "CABJ",
                                    "color": "00338d",
                                    "logos": [{"href": "https://cdn.example/5.png"}],
                                }
                            },
                            {
                                "team": {
                                    "id": "16",
                                    "displayName": "River Plate",
                                    "shortDisplayName": "River",
                                    "abbreviation": "RIV",
                                    "color": "c8102e",
                                    "logos": [{"href": "https://cdn.example/16.png"}],
                                }
                            },
                        ]
                    }
                ]
            }
        ]
    }
    catalog = parse_espn_teams(teams_payload, "arg.1")
    assert set(catalog.keys()) == {"5", "16"}
    assert catalog["5"].color == "#00338d"
    assert catalog["5"].logo_url == "https://cdn.example/5.png"

    match_event = {
        "id": "999001",
        "date": "2026-11-01T18:00Z",
        "season": {"displayName": "2026 Liga Profesional de Fútbol", "type": {"name": "Clausura"}},
        "competitions": [
            {
                "date": "2026-11-01T18:00Z",
                "status": {
                    "clock": 5400.0,
                    "displayClock": "90'+2'",
                    "type": {
                        "name": "STATUS_FINAL_AET",
                        "state": "post",
                        "shortDetail": "Finalizado",
                    },
                },
                "venue": {"fullName": "La Bombonera", "address": {"city": "Buenos Aires"}},
                "competitors": [
                    {
                        "homeAway": "away",
                        "score": "0",
                        "form": "WWLDW",
                        "team": {"id": "16", "displayName": "River Plate", "shortDisplayName": "River", "abbreviation": "RIV"},
                    },
                    {
                        "homeAway": "home",
                        "score": "1",
                        "form": "WWWWW",
                        "team": {"id": "5", "displayName": "Boca Juniors", "shortDisplayName": "Boca", "abbreviation": "CABJ"},
                    },
                ],
                "details": [
                    {
                        "type": {"id": "70", "text": "Gol"},
                        "clock": {"value": 2433.0, "displayValue": "41'"},
                        "team": {"id": "5"},
                        "scoringPlay": True,
                        "redCard": False,
                        "yellowCard": False,
                        "athletesInvolved": [{"displayName": "Edinson Cavani"}],
                    },
                    {
                        "type": {"id": "93", "text": "Tarjeta roja"},
                        "clock": {"value": 4800.0, "displayValue": "80'"},
                        "team": {"id": "16"},
                        "scoringPlay": False,
                        "redCard": True,
                        "yellowCard": False,
                        "athletesInvolved": [{"displayName": "Defensor"}],
                    },
                ],
            }
        ],
    }

    parsed = parse_espn_match(
        match_event,
        "arg.1",
        argentine_team_ids={"5", "16"},
        crest_map={"5": "/futbol_argentino/crests/5.png"},
    )
    assert parsed is not None
    # Valida que homeAway ordena correctamente aunque away venga primero en el array
    assert parsed.home_team_id == "5"
    assert parsed.away_team_id == "16"
    assert parsed.home_score == 1
    assert parsed.away_score == 0
    assert parsed.home_logo == "/futbol_argentino/crests/5.png"
    assert parsed.derby_name == "Superclásico"
    assert parsed.normalized_phase() == "FT"
    assert len(parsed.events) == 2
    assert parsed.events[0].is_scoring is True
    assert parsed.events[0].player_name == "Edinson Cavani"
    assert parsed.events[1].is_red_card is True


def test_extract_calendar_dates_and_international_cup_filter() -> None:
    payload = {
        "leagues": [
            {
                "calendar": [
                    "2026-11-20T08:00Z",
                    "2026-11-20T22:00Z",
                    "2026-11-22T08:00Z",
                ]
            }
        ]
    }
    assert extract_calendar_dates(payload) == ["2026-11-20", "2026-11-22"]

    foreign_match = {
        "id": "888",
        "date": "2026-11-21T21:00Z",
        "competitions": [
            {
                "status": {"type": {"state": "pre", "name": "STATUS_SCHEDULED"}},
                "competitors": [
                    {"homeAway": "home", "team": {"id": "2029", "displayName": "Palmeiras"}},
                    {"homeAway": "away", "team": {"id": "7632", "displayName": "Atlético-MG"}},
                ],
            }
        ],
    }
    parsed = parse_espn_match(
        foreign_match, "conmebol.libertadores", argentine_team_ids={"5", "8"}
    )
    assert parsed is not None
    assert parsed.involves_argentine_club is False


def test_parse_standings_annual_and_promedios() -> None:
    def _entry(tid: str, name: str, pts: int, gp: int, dg: int) -> StandingEntry:
        return StandingEntry(
            team_id=tid,
            team_name=name,
            abbreviation=name[:3].upper(),
            logo_url=None,
            rank=1,
            played=gp,
            won=pts // 3,
            drawn=0,
            lost=gp - (pts // 3),
            goals_for=10 + dg,
            goals_against=10,
            goal_diff=dg,
            points=pts,
        )

    ap_2026 = [StandingsGroup("1", "Grupo A", [_entry("5", "Boca", 30, 16, 12), _entry("99", "Ascendido", 16, 16, 0)])]
    cl_2026 = [StandingsGroup("1", "Grupo A", [_entry("5", "Boca", 33, 16, 15), _entry("99", "Ascendido", 16, 16, 1)])]

    annual = compute_annual_table([ap_2026, cl_2026], libertadores_spots=1, sudamericana_spots=1)
    assert annual[0].team_id == "5"
    assert annual[0].points == 63
    assert annual[0].played == 32
    assert annual[0].zone == "Copa Libertadores"
    assert annual[1].team_id == "99"
    assert annual[1].points == 32
    assert annual[1].zone == "Copa Sudamericana"

    ap_2025 = [StandingsGroup("1", "Grupo A", [_entry("5", "Boca", 28, 16, 8)])]
    lpf_2024 = [StandingsGroup("1", "LPF 2024", [_entry("5", "Boca", 42, 27, 10)])]

    proms = compute_promedios(
        {
            2024: [lpf_2024],
            2025: [ap_2025],
            2026: [ap_2026, cl_2026],
        },
        active_team_ids={"5", "99"},
    )
    boca = next(p for p in proms if p.team_id == "5")
    asc = next(p for p in proms if p.team_id == "99")
    # Boca: (42 + 28 + 63) / (27 + 16 + 32) = 133 / 75 = 1.773
    assert boca.points == 133
    assert boca.played == 75
    assert boca.ppg == 1.773
    # Ascendido divide únicamente por sus 32 PJ en Primera (2026)
    assert asc.points == 32
    assert asc.played == 32
    assert asc.ppg == 1.0


def test_parse_espn_standings_payload() -> None:
    raw = {
        "name": "Liga Profesional",
        "children": [
            {
                "id": "1",
                "name": "Grupo A",
                "standings": {
                    "entries": [
                        {
                            "team": {
                                "id": "5",
                                "displayName": "Boca Juniors",
                                "abbreviation": "CABJ",
                                "logos": [{"href": "https://cdn/5.png"}],
                            },
                            "stats": [
                                {"name": "rank", "value": 1.0},
                                {"name": "gamesPlayed", "value": 16.0},
                                {"name": "wins", "value": 10.0},
                                {"name": "ties", "value": 3.0},
                                {"name": "losses", "value": 3.0},
                                {"name": "pointsFor", "value": 24.0},
                                {"name": "pointsAgainst", "value": 10.0},
                                {"name": "pointDifferential", "value": 14.0},
                                {"name": "points", "value": 33.0},
                            ],
                        }
                    ]
                },
            }
        ],
    }
    groups = parse_espn_standings(raw)
    assert len(groups) == 1
    assert groups[0].entries[0].points == 33
    assert groups[0].entries[0].ppg == 2.062
