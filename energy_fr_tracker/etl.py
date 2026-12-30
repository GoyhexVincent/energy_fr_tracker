"""ETL du Energy FR Tracker.

Exemples :
    python -m energy_fr_tracker.etl
    python -m energy_fr_tracker.etl --fuel-backfill 2024,2025,2026
    python -m energy_fr_tracker.etl --power-days 30 --force
    python -m energy_fr_tracker.etl --dry-run

Chaque source est indépendante : l'échec de Yahoo ne doit pas empêcher
l'import des prix à la pompe ou du mix électrique. Le journal
``energy.ingestion_runs`` conserve le statut et les erreurs.
"""

from __future__ import annotations

import argparse
import logging
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

from . import config, db
from .sources import commodities, electricity, equities, fuel, fuel_oil, imports

logger = logging.getLogger("energy_fr_tracker.etl")


def _parse_backfill(raw: str | None) -> list[int]:
    if not raw or not raw.strip() or raw.strip().lower() in ("none", "0", "non"):
        return []
    if raw.strip().lower() == "auto":
        return list(range(2022, date.today().year + 1))
    years: list[int] = []
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            year = int(part)
        except ValueError as exc:
            raise SystemExit(f"ERROR : année de backfill invalide : {part!r}") from exc
        if year < 2000 or year > date.today().year:
            raise SystemExit(f"ERROR : année de backfill hors bornes : {year}")
        years.append(year)
    return sorted(set(years))


def _fuel(conn, backfill_years: list[int]) -> tuple[int, list[str]]:
    cache = config.ensure_cache_dir()
    failures: list[str] = []
    rows: list[dict] = []
    snapshot_path = cache / "fuel_latest.zip"
    try:
        snapshot_date = fuel.download_daily_snapshot(snapshot_path)
        rows.extend(
            fuel.aggregate_daily_snapshot(
                snapshot_path,
                snapshot_date=snapshot_date,
            )
        )
    except Exception as exc:
        logger.exception("Flux carburants quotidien en échec")
        failures.append(f"carburants J-1: {exc}")

    for year in backfill_years:
        path = cache / f"fuel_{year}.zip"
        try:
            fuel.download_annual_archive(year, path)
            rows.extend(fuel.aggregate_daily_archive(path, year=year))
        except Exception as exc:
            logger.exception("Archive carburants %s en échec", year)
            failures.append(f"carburants {year}: {exc}")

    db.prune_future_fuel_prices(conn, date.today())
    loaded = db.upsert_fuel_prices(conn, rows) if rows else 0
    return loaded, failures


def _fuel_oil(conn) -> tuple[int, list[str]]:
    if not config.FIOULMARKET_ENABLED:
        logger.info("Fioulmarket désactivé (ENERGY_FIOULMARKET_ENABLED=0)")
        return 0, []
    try:
        rows = fuel_oil.fetch_all()
        return db.upsert_fuel_oil(conn, rows), []
    except Exception as exc:
        conn.rollback()
        logger.exception("Fioul domestique en échec")
        return 0, [f"fioul: {exc}"]


def _power(conn, days: int) -> tuple[int, list[str]]:
    failures: list[str] = []
    loaded = 0
    snapshots: list[dict] = []
    flows: list[dict] = []
    try:
        snapshots, flows = electricity.fetch_snapshots(days)
        loaded += db.upsert_power_snapshots(conn, snapshots)
        loaded += db.upsert_cross_border_flows(conn, flows)
    except Exception as exc:
        conn.rollback()
        logger.exception("Mix électrique en échec")
        failures.append(f"mix électrique: {exc}")

    try:
        fleet = electricity.fetch_nuclear_fleet()
        loaded += db.replace_nuclear_units(conn, fleet)
    except Exception as exc:
        conn.rollback()
        logger.exception("Référentiel nucléaire en échec")
        failures.append(f"parc nucléaire: {exc}")

    if snapshots:
        try:
            start_day = min(row["observed_at"] for row in snapshots).date() - timedelta(days=1)
            db.aggregate_power_daily(conn, start_day)
        except Exception as exc:
            conn.rollback()
            logger.exception("Agrégation journalière du mix en échec")
            failures.append(f"agrégation électricité: {exc}")
    return loaded, failures


def _market(conn, years: int) -> tuple[int, list[str]]:
    try:
        rows, failures = commodities.fetch_all_commodities_detailed(years)
        loaded = db.upsert_commodities(conn, rows) if rows else 0
        return loaded, [f"marchés: {failure}" for failure in failures]
    except Exception as exc:
        conn.rollback()
        logger.exception("Marchés de l'énergie en échec")
        return 0, [f"marchés: {exc}"]


def _equities(conn, years: int) -> tuple[int, list[str]]:
    failures: list[str] = []
    loaded = db.upsert_equity_assets(conn, equities.fetch_equity_assets())
    try:
        rows = equities.fetch_equity_prices(years)
    except Exception as exc:
        logger.exception("Actions énergie en échec")
        return loaded, [f"actions: {exc}"]

    grouped: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        grouped[row["ticker"]].append(row)
    for ticker, ticker_rows in grouped.items():
        try:
            loaded += db.replace_equity_prices(conn, ticker, ticker_rows)
        except Exception as exc:
            conn.rollback()
            logger.exception("Chargement des actions %s en échec", ticker)
            failures.append(f"actions {ticker}: {exc}")
    return loaded, failures


def _imports(conn) -> tuple[int, list[str]]:
    try:
        rows = imports.fetch_imports()
        return db.replace_imports(conn, rows), []
    except Exception as exc:
        conn.rollback()
        logger.exception("Imports annuels en échec")
        return 0, [f"imports: {exc}"]


def _stale_datasets(conn) -> list[str]:
    """Liste les jeux de données dépassant leur seuil de fraîcheur."""
    stale: list[str] = []
    now = datetime.now(timezone.utc)
    for row in db.fetch_freshness(conn):
        name = row["dataset"]
        if name == "Imports gaz / pétrole":
            continue
        threshold = config.FRESHNESS_THRESHOLDS.get(name, 30.0)
        last = row["last_observation"]
        if last is None:
            stale.append(name)
            continue
        if isinstance(last, datetime):
            if last.tzinfo is None:
                last = last.replace(tzinfo=timezone.utc)
            age_days = (now - last.astimezone(timezone.utc)).total_seconds() / 86400.0
            if age_days > threshold:
                stale.append(name)
    return stale


def _dataset_count(args) -> int:
    flags = (
        args.skip_fuel,
        args.skip_fuel_oil,
        args.skip_power,
        args.skip_market,
        args.skip_equities,
        args.skip_imports,
    )
    return sum(1 for skipped in flags if not skipped)


def _run_pipeline(conn, args) -> tuple[int, int, list[str]]:
    """Exécute les sources demandées, renvoie (ok, lignes, erreurs)."""
    requested = 0
    ok = 0
    total_rows = 0
    failures: list[str] = []

    steps = []
    if not args.skip_fuel:
        backfill = _parse_backfill(args.fuel_backfill)
        steps.append(("carburants", lambda: _fuel(conn, backfill)))
    if not args.skip_fuel_oil:
        steps.append(("fioul", lambda: _fuel_oil(conn)))
    if not args.skip_power:
        steps.append(("électricité", lambda: _power(conn, args.power_days)))
    if not args.skip_market:
        steps.append(("marchés", lambda: _market(conn, args.years)))
    if not args.skip_equities:
        steps.append(("actions", lambda: _equities(conn, args.years)))
    if not args.skip_imports:
        steps.append(("imports", lambda: _imports(conn)))

    requested = len(steps)
    for name, step in steps:
        logger.info("── %s ─────────────────────────────────────", name)
        try:
            rows, step_failures = step()
            # Commit par source : si une source suivante échoue, les données
            # déjà chargées ne sont pas perdues et la transaction n'est pas
            # laissée en état « aborted ».
            conn.commit()
            total_rows += rows
            failures.extend(step_failures)
            if not step_failures:
                ok += 1
            logger.info("%s : %s lignes chargées", name, rows)
        except Exception as exc:
            conn.rollback()
            logger.exception("%s en échec", name)
            failures.append(f"{name}: {exc}")
    return ok, total_rows, failures


def _dry_run(args) -> int:
    """Teste les téléchargements sans écrire dans PostgreSQL."""
    print("Mode dry-run : aucun chargement en base.")
    backfill = _parse_backfill(args.fuel_backfill)
    counts: dict[str, int] = {}
    if not args.skip_fuel:
        cache = config.ensure_cache_dir()
        path = cache / "fuel_latest.zip"
        snapshot_date = fuel.download_daily_snapshot(path)
        counts["carburants J-1"] = len(
            fuel.aggregate_daily_snapshot(path, snapshot_date=snapshot_date)
        )
        for year in backfill:
            annual = cache / f"fuel_{year}.zip"
            fuel.download_annual_archive(year, annual)
            counts[f"carburants {year}"] = len(fuel.aggregate_daily_archive(annual, year=year))
    if not args.skip_fuel_oil:
        counts["fioul"] = len(fuel_oil.fetch_all())
    if not args.skip_power:
        snapshots, flows = electricity.fetch_snapshots(args.power_days)
        counts["mix électrique"] = len(snapshots) + len(flows)
        counts["parc nucléaire"] = len(electricity.fetch_nuclear_fleet())
    if not args.skip_market:
        counts["marchés"] = len(commodities.fetch_all_commodities(args.years))
    if not args.skip_equities:
        counts["actions"] = len(equities.fetch_equity_prices(args.years))
    if not args.skip_imports:
        counts["imports"] = len(imports.fetch_imports())
    for name, count in counts.items():
        print(f"{name:<24} : {count} lignes")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Energy FR Tracker — ETL des marchés de l'énergie français.")
    parser.add_argument("--fuel-backfill", default=config.FUEL_HISTORY_YEARS,
                        help="Années d'archives carburants à agréger (ex. 2024,2025,2026), ou 'auto'.")
    parser.add_argument("--power-days", type=int, default=config.POWER_DAYS,
                        help="Nombre de jours de télémesures éCO2mix à récupérer.")
    parser.add_argument("--years", type=int, default=config.COMMODITY_YEARS,
                        help="Profondeur historique des marchés et actions.")
    parser.add_argument("--skip-fuel", action="store_true")
    parser.add_argument("--skip-fuel-oil", action="store_true")
    parser.add_argument("--skip-power", action="store_true")
    parser.add_argument("--skip-market", action="store_true")
    parser.add_argument("--skip-equities", action="store_true")
    parser.add_argument("--skip-imports", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--force", action="store_true", help="Ignore le garde-fou de fréquence.")
    parser.add_argument("--log-level", default=config.LOG_LEVEL)
    args = parser.parse_args(argv)

    logging.basicConfig(level=args.log_level, format="%(asctime)s [%(levelname)s] %(message)s")
    if args.power_days < 1 or args.years < 1:
        raise SystemExit("ERROR : --power-days et --years doivent être positifs.")
    if args.dry_run:
        return _dry_run(args)

    config.require_remote_password()
    conn = db.connect()
    run_id = None
    try:
        db.init_schema(conn)

        if not (args.force or config.FORCE_IMPORT) and config.MIN_IMPORT_INTERVAL_HOURS > 0:
            age = db.last_successful_run_age_hours(conn)
            if age is not None and age < config.MIN_IMPORT_INTERVAL_HOURS:
                stale = _stale_datasets(conn)
                if not stale:
                    logger.info(
                        "Import récent (%.1f h < %.1f h) : rien à faire. "
                        "Utiliser --force pour passer outre.",
                        age,
                        config.MIN_IMPORT_INTERVAL_HOURS,
                    )
                    return 0
                logger.info(
                    "Import récent (%.1f h) mais données périmées (%s) : réimport.",
                    age,
                    ", ".join(stale),
                )

        requested = _dataset_count(args)
        run_id = db.start_run(conn, requested)
        ok, rows, failures = _run_pipeline(conn, args)
        db.analyze(conn)
        status = "success" if not failures else ("partial" if ok else "failed")
        message = None if not failures else "; ".join(failures)[:4000]
        db.finish_run(conn, run_id, status, ok, rows, message)
        logger.info("Import terminé : statut %s, %s/%s sources, %s lignes.", status, ok, requested, rows)
        if failures:
            for failure in failures:
                logger.warning("Échec partiel : %s", failure)
            return 1 if status == "failed" else 0
        return 0
    except Exception as exc:
        logger.exception("Échec de l'ETL : %s", exc)
        if run_id is not None:
            try:
                db.finish_run(conn, run_id, "failed", 0, 0, str(exc)[:4000])
            except Exception:
                logger.exception("Impossible de finaliser le journal.")
        return 1
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
