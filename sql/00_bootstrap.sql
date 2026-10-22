-- ═══════════════════════════════════════════════════════════════════════════
--  Energy FR Tracker — bootstrap PostgreSQL
--
--  À exécuter UNE FOIS par un superutilisateur (rôle postgres), depuis la
--  base postgres. Le script est idempotent.
--
--  Exemple :
--      psql -U postgres -d postgres \
--           -v energy_password='un_mot_de_passe_solide' \
--           -v dbname='energy_db' \
--           -f sql/00_bootstrap.sql
--
--  Résultat :
--    * rôle propriétaire "energy" (LOGIN, sans SUPERUSER) ;
--    * base "energy_db" créée si besoin ;
--    * schéma "energy" appartenant à "energy" ;
--    * droit de lecture pour le rôle "grafana" s'il existe, y compris pour
--      les objets créés plus tard.
-- ═══════════════════════════════════════════════════════════════════════════

\set ON_ERROR_STOP on

\if :{?dbname}
\else
  \set dbname energy_db
\endif

\if :{?energy_password}
\else
  \echo 'ERREUR : fournir -v energy_password=...'
  \quit 1
\endif

-- ───────────────────────────── Rôle applicatif ─────────────────────────────
SELECT format('CREATE ROLE energy LOGIN PASSWORD %L', :'energy_password')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'energy')
\gexec

ALTER ROLE energy LOGIN PASSWORD :'energy_password' NOSUPERUSER NOCREATEDB NOCREATEROLE;

-- ───────────────────────────── Base cible ─────────────────────────────
SELECT format('CREATE DATABASE %I OWNER postgres', :'dbname')
WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = :'dbname')
\gexec

\connect :dbname

GRANT CONNECT ON DATABASE :dbname TO energy;

-- ───────────────────────────── Schéma dédié ─────────────────────────────
CREATE SCHEMA IF NOT EXISTS energy AUTHORIZATION energy;
ALTER SCHEMA energy OWNER TO energy;
REVOKE ALL ON SCHEMA energy FROM PUBLIC;
GRANT USAGE, CREATE ON SCHEMA energy TO energy;

-- ───────────────────────────── Lecture Grafana ─────────────────────────────
-- Le rôle grafana est probablement déjà créé pour les autres trackers.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grafana') THEN
        RAISE NOTICE 'Rôle "grafana" absent : droits de lecture non posés.';
        RETURN;
    END IF;

    EXECUTE format('GRANT CONNECT ON DATABASE %I TO grafana', current_database());
    EXECUTE 'GRANT USAGE ON SCHEMA energy TO grafana';
    EXECUTE 'GRANT SELECT ON ALL TABLES IN SCHEMA energy TO grafana';
    EXECUTE 'GRANT SELECT ON ALL SEQUENCES IN SCHEMA energy TO grafana';
    EXECUTE 'ALTER DEFAULT PRIVILEGES FOR ROLE energy IN SCHEMA energy '
            'GRANT SELECT ON TABLES TO grafana';
    RAISE NOTICE 'Droits de lecture accordés à "grafana" sur le schéma energy.';
EXCEPTION WHEN OTHERS THEN
    RAISE NOTICE 'Droits Grafana non posés : %', SQLERRM;
END $$;

\echo 'Bootstrap terminé.'
\echo '  Base    :' :dbname
\echo '  Schéma  : energy (propriétaire : energy)'
\echo '  Lecture : grafana (si le rôle existe)'
