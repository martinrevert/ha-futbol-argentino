"""Cálculo de Tabla Anual y Tabla de Promedios del Fútbol Argentino."""

from __future__ import annotations

from dataclasses import replace

from .models import StandingEntry, StandingsGroup


def compute_annual_table(
    tournaments: list[list[StandingsGroup]],
    libertadores_spots: int = 3,
    sudamericana_spots: int = 6,
) -> list[StandingEntry]:
    """Consolida la Tabla Anual sumando Apertura + Clausura del mismo año calendario.

    Asigna zonas orientativas de clasificación internacional (Libertadores / Sudamericana)
    y descenso anual al último puesto de la tabla general.
    """
    agg: dict[str, StandingEntry] = {}

    for groups in tournaments:
        for group in groups:
            for entry in group.entries:
                existing = agg.get(entry.team_id)
                if existing is None:
                    agg[entry.team_id] = replace(
                        entry,
                        rank=0,
                        zone=None,
                        zone_color=None,
                        note=None,
                        season_breakdown={},
                    )
                else:
                    existing.played += entry.played
                    existing.won += entry.won
                    existing.drawn += entry.drawn
                    existing.lost += entry.lost
                    existing.goals_for += entry.goals_for
                    existing.goals_against += entry.goals_against
                    existing.goal_diff += entry.goal_diff
                    existing.points += entry.points
                    existing.deductions += entry.deductions
                    if not existing.logo_url and entry.logo_url:
                        existing.logo_url = entry.logo_url

    rows = list(agg.values())
    if not rows:
        return []

    rows.sort(
        key=lambda e: (-e.points, -e.goal_diff, -e.goals_for, e.team_name.lower())
    )

    total = len(rows)
    for idx, entry in enumerate(rows, start=1):
        entry.rank = idx
        entry.ppg = round(entry.points / entry.played, 3) if entry.played > 0 else 0.0
        if idx <= libertadores_spots:
            entry.zone = "Copa Libertadores"
            entry.zone_color = "#2e7d32"
        elif idx <= libertadores_spots + sudamericana_spots:
            entry.zone = "Copa Sudamericana"
            entry.zone_color = "#1565c0"
        elif idx == total and total >= 20:
            entry.zone = "Zona Descenso (Anual)"
            entry.zone_color = "#c62828"
        else:
            entry.zone = None
            entry.zone_color = None

    return rows


def compute_promedios(
    season_tournaments: dict[int, list[list[StandingsGroup]]],
    active_team_ids: set[str] | None = None,
    relegation_spots: int = 1,
) -> list[StandingEntry]:
    """Calcula la tabla de Promedios AFA (últimas 3 temporadas en Primera División).

    `season_tournaments` mapea año (ej. 2024, 2025, 2026) a las listas de StandingsGroup
    de los torneos regulares disputados ese año (ej. Copa LPF + LPF en 2024;
    Apertura + Clausura en 2025 y 2026).
    """
    per_team_meta: dict[str, StandingEntry] = {}
    per_team_year_totals: dict[str, dict[int, tuple[int, int]]] = {}

    for year, tournament_list in sorted(season_tournaments.items()):
        for groups in tournament_list:
            for group in groups:
                for entry in group.entries:
                    tid = entry.team_id
                    if active_team_ids and tid not in active_team_ids:
                        continue
                    if tid not in per_team_meta:
                        per_team_meta[tid] = replace(
                            entry,
                            rank=0,
                            played=0,
                            won=0,
                            drawn=0,
                            lost=0,
                            goals_for=0,
                            goals_against=0,
                            goal_diff=0,
                            points=0,
                            ppg=0.0,
                            zone=None,
                            zone_color=None,
                            note=None,
                            season_breakdown={},
                        )
                    elif not per_team_meta[tid].logo_url and entry.logo_url:
                        per_team_meta[tid].logo_url = entry.logo_url

                    year_map = per_team_year_totals.setdefault(tid, {})
                    prev_pts, prev_pj = year_map.get(year, (0, 0))
                    year_map[year] = (prev_pts + entry.points, prev_pj + entry.played)

                    acc = per_team_meta[tid]
                    acc.played += entry.played
                    acc.won += entry.won
                    acc.drawn += entry.drawn
                    acc.lost += entry.lost
                    acc.goals_for += entry.goals_for
                    acc.goals_against += entry.goals_against
                    acc.goal_diff += entry.goal_diff
                    acc.points += entry.points

    rows: list[StandingEntry] = []
    years_sorted = sorted(season_tournaments.keys())
    for tid, acc in per_team_meta.items():
        if acc.played <= 0:
            continue
        acc.ppg = round(acc.points / acc.played, 3)
        year_map = per_team_year_totals.get(tid, {})
        acc.season_breakdown = {
            str(y): f"{year_map[y][0]}/{year_map[y][1]}" if y in year_map else "-"
            for y in years_sorted
        }
        rows.append(acc)

    if not rows:
        return []

    rows.sort(key=lambda e: (-e.ppg, -e.points, -e.goal_diff, e.team_name.lower()))
    total = len(rows)
    for idx, entry in enumerate(rows, start=1):
        entry.rank = idx
        if relegation_spots > 0 and idx > total - relegation_spots and total >= 20:
            entry.zone = "Zona Descenso (Promedios)"
            entry.zone_color = "#c62828"
        else:
            entry.zone = None
            entry.zone_color = None

    return rows
