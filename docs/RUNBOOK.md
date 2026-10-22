# Runbook d’exploitation

## Déploiement initial

```bash
git clone <repo> energy_fr_tracker
cd energy_fr_tracker
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt

sudo -u postgres bash scripts/bootstrap_energy_db.sh energy_db
cp .env.example .env
# Éditer .env : PGPASSWORD, PGUSER=energy, PGDATABASE=energy_db

python -m energy_fr_tracker.etl --fuel-backfill 2024,2025,2026 --force
python scripts/verify_freshness.py
```

## Jenkins

- Job **Pipeline script from SCM**, branche `main`, script `Jenkinsfile`.
- Credential **Secret text** : `pg-password-energy`.
- Cron : `H 7 * * *`, fuseau `Europe/Paris`.
- Le pipeline teste, importe, puis vérifie la fraîcheur.

Le premier build doit être lancé avec le paramètre `FUEL_BACKFILL=2024,2025,2026`
(ou lancé à la main une fois) pour constituer l’historique carburants.

## Grafana

```bash
bash scripts/bootstrap_grafana.sh energy_db
sudo install -m 640 -o root -g grafana \
  grafana/energy.env.example /etc/grafana/energy.env
sudo editor /etc/grafana/energy.env
sudo bash scripts/install_grafana_provisioning.sh
```

Rôle : `grafana`. Base : `energy_db`. Schéma : `energy`.
Dashboard : `/d/energy-fr-tracker`.

## Mise à jour du dashboard

```bash
python scripts/build_dashboard.py
sudo bash scripts/install_grafana_provisioning.sh
```

Le provider recharge le JSON toutes les 30 s. Un redémarrage n’est nécessaire
que pour la datasource ou le provider.

## Diagnostic

```bash
# Dernières exécutions
psql -d energy_db -c \
  "SELECT run_id, started_at, finished_at, status, datasets_ok, rows_upserted
   FROM energy.ingestion_runs ORDER BY run_id DESC LIMIT 5;"

# Fraîcheur
psql -d energy_db -c "SELECT * FROM energy.v_freshness ORDER BY dataset;"

# Vue de synthèse
psql -d energy_db -c "SELECT * FROM energy.v_energy_overview;"

# Logs Grafana
journalctl -u grafana-server -n 100 --no-pager
```

## Erreurs fréquentes

| Symptôme | Cause probable | Action |
|---|---|---|
| `permission denied for schema energy` | rôle Grafana sans droits | relancer `sql/20_grafana_readonly.sql` |
| Statuts `partial` répétés | Yahoo/Eurostat indisponible | consulter `message` dans `ingestion_runs` |
| Prix carburants figés | flux J-1 non publié ou archive trop vieille | vérifier `ENERGY_FUEL_DAILY_URL` et relancer |
| Dashboard vide | datasource ou variable | tester `/api/datasources/uid/energy-postgresql/health` |
| `Dashboard cannot be changed to a folder` | collision UID dossier/dashboard | garder dossier `energy-fr`, dashboard `energy-fr-tracker` |
| Fioul absent | page commerciale modifiée | vérifier `parse_current_price` et la structure HTML |

## Sauvegarde / restauration

```bash
pg_dump -Fc energy_db > energy_db_$(date +%F).dump
pg_restore -d energy_db energy_db_$(date +%F).dump
```

Les données sont reconstructibles depuis les sources, sauf l’historique
quotidien des prix à la pompe et du fioul, qui s’accumule au fil des imports.
Conserver une sauvegarde régulière de la base.
