"""Accès PostgreSQL : schéma, upserts, agrégations et journal d'exécution."""

from __future__ import annotations

import logging
from datetime import date
from typing import Any, Iterable

import psycopg2
from psycopg2 import sql
from psycopg2.extras import Json, RealDictCursor, execute_values

from . import config

logger = logging.getLogger(__name__)


def connect():
    kwargs = dict(config.DB_CONFIG)
    kwargs["application_name"] = "energy_fr_tracker"
    kwargs["connect_timeout"] = 10
    return psycopg2.connect(**kwargs)


def init_schema(conn) -> None:
    ddl = config.SCHEMA_FILE.read_text(encoding="utf-8")
    try:
        with conn.cursor() as cur:
            cur.execute(ddl)
        conn.commit()
    except psycopg2.Error:
        conn.rollback()
        raise
    logger.info("Schéma %s vérifié (%s)", config.SCHEMA, config.SCHEMA_FILE.name)


def advisory_lock(conn) -> None:
    with conn.cursor() as cur:
        cur.execute("SELECT pg_advisory_xact_lock(hashtext('energy_fr_tracker_etl'))")


# ───────────────────────────── Journal ─────────────────────────────
def start_run(conn, datasets_requested: int) -> int:
    with conn.cursor() as cur:
        cur.execute(
            sql.SQL(
                "INSERT INTO {}.ingestion_runs (datasets_requested) "
                "VALUES (%s) RETURNING run_id"
            ).format(sql.Identifier(config.SCHEMA)),
            (datasets_requested,),
        )
        run_id = cur.fetchone()[0]
    conn.commit()
    return run_id


def finish_run(
    conn,
    run_id: int,
    status: str,
    datasets_ok: int,
    rows_upserted: int,
    message: str | None = None,
) -> None:
    with conn.cursor() as cur:
        cur.execute(
            sql.SQL(
                "UPDATE {}.ingestion_runs SET finished_at = NOW(), status = %s, "
                "datasets_ok = %s, rows_upserted = %s, message = %s WHERE run_id = %s"
            ).format(sql.Identifier(config.SCHEMA)),
            (status, datasets_ok, rows_upserted, message, run_id),
        )
    conn.commit()


def last_successful_run_age_hours(conn) -> float | None:
    with conn.cursor() as cur:
        cur.execute(
            sql.SQL(
                "SELECT EXTRACT(EPOCH FROM (NOW() - MAX(finished_at))) / 3600.0 "
                "FROM {}.ingestion_runs WHERE status IN ('success', 'partial')"
            ).format(sql.Identifier(config.SCHEMA))
        )
        value = cur.fetchone()[0]
    return None if value is None else float(value)


# ───────────────────────────── Référentiels ─────────────────────────────
def upsert_equity_assets(conn, rows: list[dict]) -> int:
    if not rows:
        return 0
    values = [
        (
            row["ticker"],
            row["yahoo_symbol"],
            row["name"],
            row["country"],
            row["segment"],
            row["currency"],
            row["is_listed"],
            row["display_order"],
            Json(row.get("metadata") or {}),
        )
        for row in rows
    ]
    statement = sql.SQL(
        """
        INSERT INTO {}.equity_assets
            (ticker, yahoo_symbol, name, country, segment, currency,
             is_listed, display_order, metadata)
        VALUES %s
        ON CONFLICT (ticker) DO UPDATE SET
            yahoo_symbol = EXCLUDED.yahoo_symbol,
            name = EXCLUDED.name,
            country = EXCLUDED.country,
            segment = EXCLUDED.segment,
            currency = EXCLUDED.currency,
            is_listed = EXCLUDED.is_listed,
            display_order = EXCLUDED.display_order,
            metadata = EXCLUDED.metadata,
            updated_at = NOW()
        """
    ).format(sql.Identifier(config.SCHEMA))
    with conn.cursor() as cur:
        execute_values(cur, statement.as_string(conn), values, page_size=100)
    return len(values)


# ───────────────────────────── Prix ─────────────────────────────
def prune_future_fuel_prices(conn, today: date) -> int:
    """Supprime d'éventuelles lignes futures (archives avec report de prix)."""
    with conn.cursor() as cur:
        cur.execute(
            sql.SQL("DELETE FROM {}.fuel_prices_daily WHERE price_date > %s").format(
                sql.Identifier(config.SCHEMA)
            ),
            (today,),
        )
        return cur.rowcount


def upsert_fuel_prices(conn, rows: list[dict]) -> int:
    if not rows:
        return 0
    values = [
        (
            row["price_date"],
            row["scope"],
            row["fuel"],
            row["price_eur_l"],
            row["stations_count"],
            row.get("p25_eur_l"),
            row.get("p75_eur_l"),
            row.get("min_eur_l"),
            row.get("max_eur_l"),
            row.get("source", "prix-carburants.gouv.fr"),
            row.get("granularity", "daily"),
        )
        for row in rows
    ]
    statement = sql.SQL(
        """
        INSERT INTO {}.fuel_prices_daily
            (price_date, scope, fuel, price_eur_l, stations_count,
             p25_eur_l, p75_eur_l, min_eur_l, max_eur_l, source, granularity)
        VALUES %s
        ON CONFLICT (price_date, scope, fuel) DO UPDATE SET
            price_eur_l = EXCLUDED.price_eur_l,
            stations_count = EXCLUDED.stations_count,
            p25_eur_l = EXCLUDED.p25_eur_l,
            p75_eur_l = EXCLUDED.p75_eur_l,
            min_eur_l = EXCLUDED.min_eur_l,
            max_eur_l = EXCLUDED.max_eur_l,
            source = EXCLUDED.source,
            granularity = EXCLUDED.granularity,
            ingested_at = NOW()
        """
    ).format(sql.Identifier(config.SCHEMA))
    with conn.cursor() as cur:
        execute_values(cur, statement.as_string(conn), values, page_size=500)
    return len(values)


def upsert_fuel_oil(conn, rows: list[dict]) -> int:
    if not rows:
        return 0
    values = [
        (
            row["price_date"],
            row["scope"],
            row["price_eur_l"],
            row["granularity"],
            row.get("source", "fioulmarket.fr"),
        )
        for row in rows
    ]
    statement = sql.SQL(
        """
        INSERT INTO {}.fuel_oil_prices
            (price_date, scope, price_eur_l, granularity, source)
        VALUES %s
        ON CONFLICT (price_date, scope, granularity) DO UPDATE SET
            price_eur_l = EXCLUDED.price_eur_l,
            source = EXCLUDED.source,
            observed_at = NOW()
        """
    ).format(sql.Identifier(config.SCHEMA))
    with conn.cursor() as cur:
        execute_values(cur, statement.as_string(conn), values, page_size=500)
    return len(values)


def upsert_commodities(conn, rows: list[dict]) -> int:
    if not rows:
        return 0
    values = [
        (
            row["price_date"],
            row["symbol"],
            row["name"],
            round(float(row["price"]), 4),
            row["unit"],
            row["currency"],
            row["source"],
        )
        for row in rows
    ]
    statement = sql.SQL(
        """
        INSERT INTO {}.commodity_prices
            (price_date, symbol, name, price, unit, currency, source)
        VALUES %s
        ON CONFLICT (price_date, symbol) DO UPDATE SET
            name = EXCLUDED.name,
            price = EXCLUDED.price,
            unit = EXCLUDED.unit,
            currency = EXCLUDED.currency,
            source = EXCLUDED.source,
            ingested_at = NOW()
        """
    ).format(sql.Identifier(config.SCHEMA))
    with conn.cursor() as cur:
        execute_values(cur, statement.as_string(conn), values, page_size=1000)
    return len(values)


def replace_equity_prices(conn, ticker: str, rows: list[dict]) -> int:
    if not rows:
        return 0
    values = [
        (
            ticker,
            row["trade_date"],
            row["close"],
            row["adj_close"],
            row.get("volume"),
            row["currency"],
        )
        for row in rows
    ]
    table = sql.SQL("{}.equity_prices_daily").format(sql.Identifier(config.SCHEMA))
    with conn.cursor() as cur:
        cur.execute(sql.SQL("DELETE FROM {} WHERE ticker = %s").format(table), (ticker,))
        execute_values(
            cur,
            sql.SQL(
                "INSERT INTO {} (ticker, trade_date, close, adj_close, volume, currency) "
                "VALUES %s"
            ).format(table).as_string(conn),
            values,
            page_size=1000,
        )
    return len(values)


def replace_nuclear_units(conn, rows: list[dict]) -> int:
    if not rows:
        return 0
    values = [
        (
            row["unit_id"],
            row["plant"],
            row["capacity_mw"],
            row.get("commissioning_date"),
            row.get("department_code"),
            row.get("department"),
            row.get("region"),
            row.get("latitude"),
            row.get("longitude"),
            row.get("source", "EDF open data"),
        )
        for row in rows
    ]
    table = sql.SQL("{}.nuclear_units").format(sql.Identifier(config.SCHEMA))
    with conn.cursor() as cur:
        cur.execute(sql.SQL("DELETE FROM {}").format(table))
        execute_values(
            cur,
            sql.SQL(
                "INSERT INTO {} (unit_id, plant, capacity_mw, commissioning_date, "
                "department_code, department, region, latitude, longitude, source) "
                "VALUES %s"
            ).format(table).as_string(conn),
            values,
            page_size=200,
        )
    return len(values)


# ───────────────────────────── Électricité ─────────────────────────────
def upsert_power_snapshots(conn, rows: list[dict]) -> int:
    if not rows:
        return 0
    values = [
        (
            row["observed_at"],
            row.get("consumption_mw"),
            row.get("production_total_mw"),
            row.get("nuclear_mw"),
            row.get("gas_mw"),
            row.get("coal_mw"),
            row.get("fuel_oil_mw"),
            row.get("hydro_mw"),
            row.get("wind_mw"),
            row.get("solar_mw"),
            row.get("bioenergy_mw"),
            row.get("pumping_mw"),
            row.get("battery_charge_mw"),
            row.get("battery_discharge_mw"),
            row.get("net_imports_mw"),
            row.get("co2_g_per_kwh"),
        )
        for row in rows
    ]
    statement = sql.SQL(
        """
        INSERT INTO {}.electricity_snapshots
            (observed_at, consumption_mw, production_total_mw, nuclear_mw, gas_mw,
             coal_mw, fuel_oil_mw, hydro_mw, wind_mw, solar_mw, bioenergy_mw,
             pumping_mw, battery_charge_mw, battery_discharge_mw, net_imports_mw,
             co2_g_per_kwh)
        VALUES %s
        ON CONFLICT (observed_at) DO UPDATE SET
            consumption_mw = EXCLUDED.consumption_mw,
            production_total_mw = EXCLUDED.production_total_mw,
            nuclear_mw = EXCLUDED.nuclear_mw,
            gas_mw = EXCLUDED.gas_mw,
            coal_mw = EXCLUDED.coal_mw,
            fuel_oil_mw = EXCLUDED.fuel_oil_mw,
            hydro_mw = EXCLUDED.hydro_mw,
            wind_mw = EXCLUDED.wind_mw,
            solar_mw = EXCLUDED.solar_mw,
            bioenergy_mw = EXCLUDED.bioenergy_mw,
            pumping_mw = EXCLUDED.pumping_mw,
            battery_charge_mw = EXCLUDED.battery_charge_mw,
            battery_discharge_mw = EXCLUDED.battery_discharge_mw,
            net_imports_mw = EXCLUDED.net_imports_mw,
            co2_g_per_kwh = EXCLUDED.co2_g_per_kwh,
            ingested_at = NOW()
        """
    ).format(sql.Identifier(config.SCHEMA))
    with conn.cursor() as cur:
        execute_values(cur, statement.as_string(conn), values, page_size=500)
    return len(values)


def upsert_cross_border_flows(conn, rows: list[dict]) -> int:
    if not rows:
        return 0
    values = [(row["observed_at"], row["border"], row["flow_mw"]) for row in rows]
    statement = sql.SQL(
        """
        INSERT INTO {}.cross_border_flows (observed_at, border, flow_mw)
        VALUES %s
        ON CONFLICT (observed_at, border) DO UPDATE SET
            flow_mw = EXCLUDED.flow_mw
        """
    ).format(sql.Identifier(config.SCHEMA))
    with conn.cursor() as cur:
        execute_values(cur, statement.as_string(conn), values, page_size=500)
    return len(values)


def aggregate_power_daily(conn, start_day: date) -> int:
    """Recalcule les agrégats journaliers depuis les snapshots quart-horaires."""
    statement = sql.SQL(
        """
        INSERT INTO {schema}.electricity_daily
            (day, consumption_gwh, production_gwh, nuclear_gwh, gas_gwh, coal_gwh,
             fuel_oil_gwh, hydro_gwh, wind_gwh, solar_gwh, bioenergy_gwh,
             pumping_gwh, net_imports_gwh, co2_kg_per_mwh)
        SELECT (observed_at AT TIME ZONE 'Europe/Paris')::date AS day,
               SUM(consumption_mw) * 0.25 / 1000.0,
               SUM(production_total_mw) * 0.25 / 1000.0,
               SUM(nuclear_mw) * 0.25 / 1000.0,
               SUM(gas_mw) * 0.25 / 1000.0,
               SUM(coal_mw) * 0.25 / 1000.0,
               SUM(fuel_oil_mw) * 0.25 / 1000.0,
               SUM(hydro_mw) * 0.25 / 1000.0,
               SUM(wind_mw) * 0.25 / 1000.0,
               SUM(solar_mw) * 0.25 / 1000.0,
               SUM(bioenergy_mw) * 0.25 / 1000.0,
               SUM(pumping_mw) * 0.25 / 1000.0,
               SUM(net_imports_mw) * 0.25 / 1000.0,
               AVG(co2_g_per_kwh)
        FROM {schema}.electricity_snapshots
        WHERE observed_at >= %s
        GROUP BY 1
        ON CONFLICT (day) DO UPDATE SET
            consumption_gwh = EXCLUDED.consumption_gwh,
            production_gwh = EXCLUDED.production_gwh,
            nuclear_gwh = EXCLUDED.nuclear_gwh,
            gas_gwh = EXCLUDED.gas_gwh,
            coal_gwh = EXCLUDED.coal_gwh,
            fuel_oil_gwh = EXCLUDED.fuel_oil_gwh,
            hydro_gwh = EXCLUDED.hydro_gwh,
            wind_gwh = EXCLUDED.wind_gwh,
            solar_gwh = EXCLUDED.solar_gwh,
            bioenergy_gwh = EXCLUDED.bioenergy_gwh,
            pumping_gwh = EXCLUDED.pumping_gwh,
            net_imports_gwh = EXCLUDED.net_imports_gwh,
            co2_kg_per_mwh = EXCLUDED.co2_kg_per_mwh,
            updated_at = NOW()
        """
    ).format(schema=sql.Identifier(config.SCHEMA))
    with conn.cursor() as cur:
        cur.execute(statement, (start_day,))
        count = cur.rowcount
    return int(count or 0)


# ───────────────────────────── Imports ─────────────────────────────
def replace_imports(conn, rows: list[dict]) -> int:
    if not rows:
        return 0
    values = [
        (
            row["year"],
            row["product"],
            row["partner_code"],
            row["partner_name"],
            row["quantity"],
            row["unit"],
            row["source"],
        )
        for row in rows
    ]
    table = sql.SQL("{}.imports_annual").format(sql.Identifier(config.SCHEMA))
    products = sorted({row["product"] for row in rows})
    with conn.cursor() as cur:
        # On ne supprime que les produits effectivement retéléchargés : si
        # Eurostat ne répond que pour le gaz, le pétrole déjà en base reste.
        cur.execute(
            sql.SQL("DELETE FROM {} WHERE product = ANY(%s)").format(table),
            (products,),
        )
        execute_values(
            cur,
            sql.SQL(
                "INSERT INTO {} (year, product, partner_code, partner_name, "
                "quantity, unit, source) VALUES %s"
            ).format(table).as_string(conn),
            values,
            page_size=500,
        )
    return len(values)


# ───────────────────────────── Divers ─────────────────────────────
def analyze(conn) -> None:
    tables = [
        "fuel_prices_daily",
        "fuel_oil_prices",
        "commodity_prices",
        "equity_prices_daily",
        "electricity_snapshots",
        "cross_border_flows",
        "electricity_daily",
        "imports_annual",
    ]
    with conn.cursor() as cur:
        for table in tables:
            cur.execute(sql.SQL("ANALYZE {}.{}").format(sql.Identifier(config.SCHEMA), sql.Identifier(table)))


def fetch_freshness(conn) -> list[dict]:
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(sql.SQL("SELECT * FROM {}.v_freshness ORDER BY dataset").format(sql.Identifier(config.SCHEMA)))
        return [dict(row) for row in cur.fetchall()]
