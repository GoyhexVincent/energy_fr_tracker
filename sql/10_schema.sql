-- ═══════════════════════════════════════════════════════════════════════════
--  Energy FR Tracker — schéma de données, vues et contraintes
--
--  Base   : energy_db (production) / finance (développement local)
--  Schéma : energy
--  Rôle   : energy (propriétaire en production)
--
--  Le script est idempotent et rejoué par l'ETL à chaque exécution.
--  Il ne contient aucun mot de passe et ne crée pas le rôle Grafana :
--  voir sql/00_bootstrap.sql et sql/20_grafana_readonly.sql.
-- ═══════════════════════════════════════════════════════════════════════════

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_namespace WHERE nspname = 'energy') THEN
        EXECUTE 'CREATE SCHEMA energy';
    END IF;
END $$;

SET search_path TO energy, public;

-- ───────────────────────────────────────────────────────────────────────────
--  1. Journal des imports
-- ───────────────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS energy.ingestion_runs (
    run_id              BIGSERIAL PRIMARY KEY,
    started_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    finished_at         TIMESTAMPTZ,
    status              TEXT NOT NULL DEFAULT 'running'
                        CHECK (status IN ('running', 'success', 'partial', 'failed')),
    datasets_requested  INTEGER NOT NULL DEFAULT 0,
    datasets_ok         INTEGER NOT NULL DEFAULT 0,
    rows_upserted       INTEGER NOT NULL DEFAULT 0,
    message             TEXT
);

CREATE INDEX IF NOT EXISTS idx_energy_runs_finished
    ON energy.ingestion_runs (finished_at DESC);

COMMENT ON TABLE energy.ingestion_runs IS
    'Traçabilité de chaque exécution ETL : statut, couverture, volume, erreurs.';

-- ───────────────────────────────────────────────────────────────────────────
--  2. Prix à la pompe (national + département)
-- ───────────────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS energy.fuel_prices_daily (
    price_date      DATE NOT NULL,
    scope           TEXT NOT NULL CHECK (scope IN ('national', 'department_94')),
    fuel            TEXT NOT NULL CHECK (fuel IN ('gazole', 'essence')),
    price_eur_l     NUMERIC(9, 4) NOT NULL CHECK (price_eur_l > 0),
    stations_count  INTEGER NOT NULL CHECK (stations_count > 0),
    p25_eur_l       NUMERIC(9, 4),
    p75_eur_l       NUMERIC(9, 4),
    min_eur_l       NUMERIC(9, 4),
    max_eur_l       NUMERIC(9, 4),
    source          TEXT NOT NULL DEFAULT 'prix-carburants.gouv.fr',
    granularity     TEXT NOT NULL DEFAULT 'daily',
    ingested_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (price_date, scope, fuel)
);

CREATE INDEX IF NOT EXISTS idx_fuel_prices_date
    ON energy.fuel_prices_daily (price_date DESC);

COMMENT ON TABLE energy.fuel_prices_daily IS
    'Prix médian à la pompe par jour, national et Val-de-Marne (94), gazole et essence (E10, proxy SP95).';
COMMENT ON COLUMN energy.fuel_prices_daily.price_eur_l IS
    'Médiane des prix des stations ayant un prix actif, en euros par litre.';

-- ───────────────────────────────────────────────────────────────────────────
--  3. Fioul domestique
-- ───────────────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS energy.fuel_oil_prices (
    price_date      DATE NOT NULL,
    scope           TEXT NOT NULL CHECK (scope IN ('national', 'department_94')),
    price_eur_l     NUMERIC(9, 4) NOT NULL CHECK (price_eur_l > 0),
    granularity     TEXT NOT NULL CHECK (granularity IN ('daily', 'weekly')),
    source          TEXT NOT NULL DEFAULT 'fioulmarket.fr',
    observed_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (price_date, scope, granularity)
);

CREATE INDEX IF NOT EXISTS idx_fuel_oil_date
    ON energy.fuel_oil_prices (price_date DESC);

COMMENT ON TABLE energy.fuel_oil_prices IS
    'Prix indicatif du fioul domestique ordinaire, moyenne nationale et Val-de-Marne (94).';
COMMENT ON COLUMN energy.fuel_oil_prices.granularity IS
    'daily = point du jour relevé sur la page ; weekly = série hebdomadaire de la courbe Fioulmarket.';

-- ───────────────────────────────────────────────────────────────────────────
--  4. Marchés de l'énergie (électricité, pétrole, gaz)
-- ───────────────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS energy.commodity_prices (
    price_date  DATE NOT NULL,
    symbol      TEXT NOT NULL,
    name        TEXT NOT NULL,
    price       NUMERIC(14, 4) NOT NULL CHECK (price > 0),
    unit        TEXT NOT NULL,
    currency    TEXT NOT NULL,
    source      TEXT NOT NULL,
    ingested_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (price_date, symbol)
);

CREATE INDEX IF NOT EXISTS idx_commodity_date
    ON energy.commodity_prices (price_date DESC);

COMMENT ON TABLE energy.commodity_prices IS
    'Prix quotidien de l''électricité day-ahead France, du Brent, du WTI et du gaz TTF / Henry Hub.';

-- ───────────────────────────────────────────────────────────────────────────
--  5. Actions énergie
-- ───────────────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS energy.equity_assets (
    ticker         TEXT PRIMARY KEY,
    yahoo_symbol   TEXT NOT NULL UNIQUE,
    name           TEXT NOT NULL,
    country        TEXT NOT NULL,
    segment        TEXT NOT NULL,
    currency       CHAR(3) NOT NULL,
    is_listed      BOOLEAN NOT NULL DEFAULT TRUE,
    display_order  SMALLINT NOT NULL DEFAULT 1000,
    metadata       JSONB NOT NULL DEFAULT '{}'::jsonb,
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

COMMENT ON TABLE energy.equity_assets IS
    'Référentiel des entreprises énergétiques suivies. EDF reste présent avec is_listed=false.';

CREATE TABLE IF NOT EXISTS energy.equity_prices_daily (
    ticker      TEXT NOT NULL REFERENCES energy.equity_assets (ticker) ON DELETE CASCADE,
    trade_date  DATE NOT NULL,
    close       NUMERIC(16, 6) NOT NULL CHECK (close > 0),
    adj_close   NUMERIC(16, 6) NOT NULL CHECK (adj_close > 0),
    volume      BIGINT,
    currency    CHAR(3) NOT NULL,
    source      TEXT NOT NULL DEFAULT 'yahoo',
    ingested_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (ticker, trade_date)
);

CREATE INDEX IF NOT EXISTS idx_equity_prices_date
    ON energy.equity_prices_daily (trade_date DESC);

-- ───────────────────────────────────────────────────────────────────────────
--  6. Parc électrique et échanges transfrontaliers
-- ───────────────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS energy.electricity_snapshots (
    observed_at          TIMESTAMPTZ PRIMARY KEY,
    consumption_mw       NUMERIC(12, 2),
    production_total_mw  NUMERIC(12, 2),
    nuclear_mw           NUMERIC(12, 2),
    gas_mw               NUMERIC(12, 2),
    coal_mw              NUMERIC(12, 2),
    fuel_oil_mw          NUMERIC(12, 2),
    hydro_mw             NUMERIC(12, 2),
    wind_mw              NUMERIC(12, 2),
    solar_mw             NUMERIC(12, 2),
    bioenergy_mw         NUMERIC(12, 2),
    pumping_mw           NUMERIC(12, 2),
    battery_charge_mw    NUMERIC(12, 2),
    battery_discharge_mw NUMERIC(12, 2),
    net_imports_mw       NUMERIC(12, 2),
    co2_g_per_kwh        NUMERIC(10, 2),
    source               TEXT NOT NULL DEFAULT 'RTE éCO2mix',
    ingested_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_power_snapshots_date
    ON energy.electricity_snapshots (observed_at DESC);

COMMENT ON TABLE energy.electricity_snapshots IS
    'Télémesures éCO2mix au quart d''heure. Les MW sont des puissances moyennes sur le pas de temps.';

CREATE TABLE IF NOT EXISTS energy.cross_border_flows (
    observed_at TIMESTAMPTZ NOT NULL,
    border      TEXT NOT NULL,
    flow_mw     NUMERIC(12, 2) NOT NULL,
    source      TEXT NOT NULL DEFAULT 'RTE éCO2mix',
    PRIMARY KEY (observed_at, border)
);

CREATE INDEX IF NOT EXISTS idx_cross_border_date
    ON energy.cross_border_flows (observed_at DESC, border);

COMMENT ON TABLE energy.cross_border_flows IS
    'Échanges physiques par frontière. Convention : flow_mw > 0 = import vers la France.';

CREATE TABLE IF NOT EXISTS energy.electricity_daily (
    day                 DATE PRIMARY KEY,
    consumption_gwh     NUMERIC(14, 3),
    production_gwh      NUMERIC(14, 3),
    nuclear_gwh         NUMERIC(14, 3),
    gas_gwh             NUMERIC(14, 3),
    coal_gwh            NUMERIC(14, 3),
    fuel_oil_gwh        NUMERIC(14, 3),
    hydro_gwh           NUMERIC(14, 3),
    wind_gwh            NUMERIC(14, 3),
    solar_gwh           NUMERIC(14, 3),
    bioenergy_gwh       NUMERIC(14, 3),
    pumping_gwh         NUMERIC(14, 3),
    net_imports_gwh     NUMERIC(14, 3),
    co2_kg_per_mwh      NUMERIC(14, 3),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

COMMENT ON TABLE energy.electricity_daily IS
    'Agrégation journalière des télémesures quart-horaires (GWh, jour Europe/Paris).';

CREATE TABLE IF NOT EXISTS energy.nuclear_units (
    unit_id            TEXT PRIMARY KEY,
    plant              TEXT NOT NULL,
    capacity_mw        NUMERIC(10, 2) NOT NULL CHECK (capacity_mw > 0),
    commissioning_date DATE,
    department_code    TEXT,
    department         TEXT,
    region             TEXT,
    latitude           NUMERIC(10, 6),
    longitude          NUMERIC(10, 6),
    source             TEXT NOT NULL DEFAULT 'EDF open data',
    updated_at         TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

COMMENT ON TABLE energy.nuclear_units IS
    'Parc nucléaire EDF en service : 18 centrales, 57 tranches (référentiel statique EDF).';

-- ───────────────────────────────────────────────────────────────────────────
--  7. Imports annuels gaz / pétrole par pays d'origine
-- ───────────────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS energy.imports_annual (
    year          INTEGER NOT NULL,
    product       TEXT NOT NULL CHECK (product IN ('gas', 'oil_total')),
    partner_code  TEXT NOT NULL,
    partner_name  TEXT NOT NULL,
    quantity      NUMERIC(18, 4) NOT NULL CHECK (quantity >= 0),
    unit          TEXT NOT NULL,
    source        TEXT NOT NULL DEFAULT 'Eurostat nrg_ti_gas / nrg_ti_oil',
    ingested_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (year, product, partner_code)
);

CREATE INDEX IF NOT EXISTS idx_imports_year_product
    ON energy.imports_annual (year DESC, product);

COMMENT ON TABLE energy.imports_annual IS
    'Imports annuels français de gaz naturel et de produits pétroliers par partenaire (Eurostat).';
COMMENT ON COLUMN energy.imports_annual.partner_code IS
    'Code Eurostat ; TOTAL, NSP et agrégats sont conservés pour audit mais exclus des parts pays.';

-- ───────────────────────────────────────────────────────────────────────────
--  8. Vues de lecture
-- ───────────────────────────────────────────────────────────────────────────
CREATE OR REPLACE VIEW energy.v_fuel_oil_daily AS
SELECT DISTINCT ON (price_date, scope)
       price_date,
       scope,
       price_eur_l,
       granularity,
       source,
       observed_at
FROM energy.fuel_oil_prices
ORDER BY price_date, scope,
         CASE granularity WHEN 'daily' THEN 0 ELSE 1 END,
         observed_at DESC;

COMMENT ON VIEW energy.v_fuel_oil_daily IS
    'Une ligne par jour et par périmètre : point quotidien prioritaire, sinon point hebdomadaire.';

CREATE OR REPLACE VIEW energy.v_power_mix_latest AS
WITH latest AS (
    SELECT *
    FROM energy.electricity_snapshots
    WHERE production_total_mw IS NOT NULL
    ORDER BY observed_at DESC
    LIMIT 1
)
SELECT 'Nucléaire'::text AS source, nuclear_mw AS power_mw, 'nuclear'::text AS source_key FROM latest
UNION ALL SELECT 'Gaz', gas_mw, 'gas' FROM latest
UNION ALL SELECT 'Charbon', coal_mw, 'coal' FROM latest
UNION ALL SELECT 'Fioul', fuel_oil_mw, 'fuel_oil' FROM latest
UNION ALL SELECT 'Hydraulique', hydro_mw, 'hydro' FROM latest
UNION ALL SELECT 'Éolien', wind_mw, 'wind' FROM latest
UNION ALL SELECT 'Solaire', solar_mw, 'solar' FROM latest
UNION ALL SELECT 'Bioénergies', bioenergy_mw, 'bioenergy' FROM latest;

CREATE OR REPLACE VIEW energy.v_power_mix_daily AS
SELECT day::timestamptz AS time, 'Nucléaire'::text AS metric, nuclear_gwh AS value
FROM energy.electricity_daily
UNION ALL SELECT day::timestamptz, 'Gaz', gas_gwh FROM energy.electricity_daily
UNION ALL SELECT day::timestamptz, 'Charbon', coal_gwh FROM energy.electricity_daily
UNION ALL SELECT day::timestamptz, 'Fioul', fuel_oil_gwh FROM energy.electricity_daily
UNION ALL SELECT day::timestamptz, 'Hydraulique', hydro_gwh FROM energy.electricity_daily
UNION ALL SELECT day::timestamptz, 'Éolien', wind_gwh FROM energy.electricity_daily
UNION ALL SELECT day::timestamptz, 'Solaire', solar_gwh FROM energy.electricity_daily
UNION ALL SELECT day::timestamptz, 'Bioénergies', bioenergy_gwh FROM energy.electricity_daily;

CREATE OR REPLACE VIEW energy.v_cross_border_latest AS
WITH latest AS (
    SELECT max(observed_at) AS observed_at
    FROM energy.cross_border_flows
)
SELECT f.observed_at,
       f.border,
       f.flow_mw,
       CASE
           WHEN f.flow_mw > 0 THEN 'Import'
           WHEN f.flow_mw < 0 THEN 'Export'
           ELSE 'Nul'
       END AS direction
FROM energy.cross_border_flows f
JOIN latest l USING (observed_at)
ORDER BY f.flow_mw DESC;

CREATE OR REPLACE VIEW energy.v_nuclear_summary AS
WITH fleet AS (
    SELECT count(DISTINCT plant) AS plants,
           count(*) AS units,
           sum(capacity_mw) AS capacity_mw
    FROM energy.nuclear_units
), latest AS (
    SELECT nuclear_mw, observed_at
    FROM energy.electricity_snapshots
    WHERE nuclear_mw IS NOT NULL
    ORDER BY observed_at DESC
    LIMIT 1
)
SELECT f.plants,
       f.units,
       f.capacity_mw,
       l.nuclear_mw,
       l.observed_at,
       ROUND(100 * l.nuclear_mw / NULLIF(f.capacity_mw, 0), 1) AS load_factor_pct,
       ROUND(l.nuclear_mw / 1000.0, 2) AS nuclear_gw,
       ROUND(f.capacity_mw / 1000.0, 2) AS capacity_gw
FROM fleet f
LEFT JOIN latest l ON TRUE;

CREATE OR REPLACE VIEW energy.v_imports_share AS
SELECT year,
       product,
       partner_code,
       partner_name,
       quantity,
       unit,
       ROUND(100 * quantity / NULLIF(sum(quantity) OVER (PARTITION BY year, product), 0), 2) AS share_pct
FROM energy.imports_annual
WHERE partner_code NOT IN ('TOTAL', 'NSP', 'EUR_OTH', 'EX_SU_OTH')
  AND quantity > 0;

CREATE OR REPLACE VIEW energy.v_imports_latest_year AS
SELECT max(year) AS year FROM energy.imports_annual;

CREATE OR REPLACE VIEW energy.v_freshness AS
SELECT 'Prix carburants'::text AS dataset, max(price_date)::timestamptz AS last_observation, 'quotidien'::text AS frequency
FROM energy.fuel_prices_daily
UNION ALL
SELECT 'Fioul domestique', max(price_date)::timestamptz, 'quotidien / hebdo'
FROM energy.fuel_oil_prices
UNION ALL
SELECT 'Électricité day-ahead', max(price_date)::timestamptz, 'quotidien'
FROM energy.commodity_prices WHERE symbol = 'POWER_FR'
UNION ALL
SELECT 'Brent / TTF', max(price_date)::timestamptz, 'quotidien'
FROM energy.commodity_prices WHERE symbol IN ('BRENT', 'TTF')
UNION ALL
SELECT 'Actions énergie', max(trade_date)::timestamptz, 'quotidien'
FROM energy.equity_prices_daily
UNION ALL
SELECT 'Mix électrique', max(observed_at), 'quart d''heure'
FROM energy.electricity_snapshots
UNION ALL
SELECT 'Imports gaz / pétrole', make_date(max(year), 12, 31)::timestamptz, 'annuel'
FROM energy.imports_annual;

CREATE OR REPLACE VIEW energy.v_energy_overview AS
SELECT
    (SELECT price_eur_l FROM energy.v_fuel_oil_daily
      WHERE scope = 'national' ORDER BY price_date DESC LIMIT 1) AS fuel_oil_national_eur_l,
    (SELECT price_eur_l FROM energy.v_fuel_oil_daily
      WHERE scope = 'department_94' ORDER BY price_date DESC LIMIT 1) AS fuel_oil_94_eur_l,
    (SELECT price_eur_l FROM energy.fuel_prices_daily
      WHERE scope = 'national' AND fuel = 'gazole' ORDER BY price_date DESC LIMIT 1) AS gazole_national_eur_l,
    (SELECT price_eur_l FROM energy.fuel_prices_daily
      WHERE scope = 'national' AND fuel = 'essence' ORDER BY price_date DESC LIMIT 1) AS essence_national_eur_l,
    (SELECT price FROM energy.commodity_prices
      WHERE symbol = 'POWER_FR' ORDER BY price_date DESC LIMIT 1) AS power_fr_eur_mwh,
    (SELECT price FROM energy.commodity_prices
      WHERE symbol = 'BRENT' ORDER BY price_date DESC LIMIT 1) AS brent_usd_bbl,
    (SELECT price FROM energy.commodity_prices
      WHERE symbol = 'TTF' ORDER BY price_date DESC LIMIT 1) AS ttf_eur_mwh,
    (SELECT nuclear_gw FROM energy.v_nuclear_summary) AS nuclear_gw,
    (SELECT load_factor_pct FROM energy.v_nuclear_summary) AS nuclear_load_factor_pct,
    (SELECT plants FROM energy.v_nuclear_summary) AS nuclear_plants,
    (SELECT units FROM energy.v_nuclear_summary) AS nuclear_units;

COMMENT ON VIEW energy.v_energy_overview IS
    'Dernières valeurs utiles aux cartouches de synthèse du dashboard.';
