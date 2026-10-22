-- ═══════════════════════════════════════════════════════════════════════════
--  Energy FR Tracker — rôle Grafana en lecture seule
--
--  À exécuter par un superutilisateur (postgres), après sql/10_schema.sql.
--  Idempotent : crée le rôle s'il manque, met à jour son mot de passe et
--  répare les droits.
--
--      psql -U postgres -d postgres \
--           -v grafana_password='...' \
--           -v dbname='energy_db' \
--           -f sql/20_grafana_readonly.sql
-- ═══════════════════════════════════════════════════════════════════════════

\set ON_ERROR_STOP on

\if :{?dbname}
\else
  \set dbname energy_db
\endif

\if :{?grafana_password}
\else
  \echo 'ERREUR : fournir -v grafana_password=...'
  \quit 1
\endif

SELECT format('CREATE ROLE grafana LOGIN PASSWORD %L', :'grafana_password')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grafana')
\gexec

ALTER ROLE grafana LOGIN PASSWORD :'grafana_password'
    NOSUPERUSER NOCREATEDB NOCREATEROLE;

-- Même un GRANT d'écriture accidentel échouera.
ALTER ROLE grafana SET default_transaction_read_only = on;

\connect :dbname

GRANT CONNECT ON DATABASE :dbname TO grafana;
GRANT USAGE ON SCHEMA energy TO grafana;
REVOKE CREATE ON SCHEMA energy FROM grafana;

GRANT SELECT ON ALL TABLES IN SCHEMA energy TO grafana;
GRANT SELECT ON ALL SEQUENCES IN SCHEMA energy TO grafana;

REVOKE INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER
    ON ALL TABLES IN SCHEMA energy FROM grafana;

ALTER DEFAULT PRIVILEGES FOR ROLE energy IN SCHEMA energy
    GRANT SELECT ON TABLES TO grafana;
ALTER DEFAULT PRIVILEGES FOR ROLE energy IN SCHEMA energy
    GRANT SELECT ON SEQUENCES TO grafana;

\echo 'Droits effectifs du rôle grafana :'

SELECT
    has_database_privilege('grafana', current_database(), 'CONNECT') AS can_connect,
    has_schema_privilege('grafana', 'energy', 'USAGE') AS can_use_schema,
    has_schema_privilege('grafana', 'energy', 'CREATE') AS can_create_in_schema,
    has_table_privilege('grafana', 'energy.fuel_prices_daily', 'SELECT') AS can_read_fuel,
    has_table_privilege('grafana', 'energy.fuel_prices_daily', 'INSERT') AS can_write_fuel;

\echo 'Attendu : can_connect=t, can_use_schema=t, can_create_in_schema=f,'
\echo '          can_read_fuel=t, can_write_fuel=f'
