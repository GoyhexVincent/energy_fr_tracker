#!/usr/bin/env python3
"""Contrôle de fraîcheur du Energy FR Tracker.

À lancer après l'ETL. Sort en code 1 si une famille de données est absente,
trop ancienne, ou si le dernier import réussi est trop vieux.
"""

from __future__ import annotations

import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from energy_fr_tracker import config, db


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return float(raw)
    except ValueError:
        print(f"ERROR : {name} doit être un nombre (reçu : {raw!r}).")
        raise SystemExit(1)


THRESHOLDS = {
    "Prix carburants": _env_float("MAX_FUEL_AGE_DAYS", 5),
    "Fioul domestique": _env_float("MAX_FUEL_OIL_AGE_DAYS", 10),
    "Électricité day-ahead": _env_float("MAX_MARKET_AGE_DAYS", 7),
    "Brent / TTF": _env_float("MAX_MARKET_AGE_DAYS", 7),
    "Actions énergie": _env_float("MAX_MARKET_AGE_DAYS", 7),
    "Mix électrique": _env_float("MAX_POWER_AGE_DAYS", 2),
    "Imports gaz / pétrole": 1200,
}


def _hours_since(value: datetime | None) -> float | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - value.astimezone(timezone.utc)).total_seconds() / 3600.0


def main() -> int:
    max_import_age = _env_float("MAX_IMPORT_AGE_HOURS", 36)
    config.require_remote_password()
    failures: list[str] = []
    conn = db.connect()
    try:
        freshness = db.fetch_freshness(conn)
        with conn.cursor() as cur:
            cur.execute(f"SELECT count(*) FROM {config.SCHEMA}.nuclear_units;")
            n_units = cur.fetchone()[0]
            cur.execute(f"SELECT count(*) FROM {config.SCHEMA}.equity_assets WHERE is_listed;")
            n_equities = cur.fetchone()[0]
            cur.execute(f"SELECT count(*) FROM {config.SCHEMA}.imports_annual;")
            n_imports = cur.fetchone()[0]
            cur.execute(
                f"SELECT EXTRACT(EPOCH FROM (NOW() - MAX(finished_at))) / 3600.0 "
                f"FROM {config.SCHEMA}.ingestion_runs WHERE status IN ('success', 'partial');"
            )
            last_run_hours = cur.fetchone()[0]
    finally:
        conn.close()

    print(f"{'Jeu de données':<26} {'Dernière observation':<24} {'Âge (j)':>8} {'Seuil (j)':>9}")
    print("-" * 72)
    for row in freshness:
        name = row["dataset"]
        last = row["last_observation"]
        age_days = None
        if last is not None:
            age_days = _hours_since(last) / 24.0 if isinstance(last, datetime) else None
        threshold = THRESHOLDS.get(name, 30)
        shown_age = "—" if age_days is None else f"{age_days:.1f}"
        print(f"{name:<26} {str(last):<24} {shown_age:>8} {threshold:>9.0f}")
        if last is None:
            failures.append(f"{name} : aucune donnée.")
        elif name != "Imports gaz / pétrole" and age_days is not None and age_days > threshold:
            failures.append(f"{name} : {age_days:.1f} j (seuil {threshold:g} j).")

    print()
    print(f"Tranches nucléaires     : {n_units} (attendu 57)")
    print(f"Actions cotées          : {n_equities}")
    print(f"Lignes imports annuels  : {n_imports}")
    print(f"Dernier import réussi   : {last_run_hours if last_run_hours is None else f'{float(last_run_hours):.1f} h'}")

    if n_units != 57:
        failures.append(f"Parc nucléaire incomplet : {n_units} tranches (attendu 57).")
    if n_equities < 8:
        failures.append(f"Trop peu d'actions cotées : {n_equities}.")
    if n_imports == 0:
        failures.append("Aucune donnée d'imports annuels.")
    if last_run_hours is None:
        failures.append("Aucun import réussi enregistré.")
    elif float(last_run_hours) > max_import_age:
        failures.append(f"Dernier import trop ancien : {float(last_run_hours):.1f} h (seuil {max_import_age:g} h).")

    if failures:
        print()
        for failure in failures:
            print(f"ERROR : {failure}")
        return 1

    print()
    print("OK : données présentes et fraîches.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
