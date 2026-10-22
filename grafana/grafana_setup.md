# Guide Grafana — Energy FR Tracker

> Dashboard : `grafana/dashboard_energy.json`
> Datasource : `Energy-France-PostgreSQL` (uid `energy-postgresql`)
> Rôle PostgreSQL : `grafana`, en lecture seule
> URL : `/d/energy-fr-tracker`

Le déploiement est **provisionné** : la datasource et le dashboard sont des
fichiers versionnés, copiés sur la machine Grafana. Aucune saisie manuelle.

| Fichier | Rôle |
|---|---|
| `grafana/provisioning/datasources/energy-postgres.yaml` | datasource `Energy-France-PostgreSQL` |
| `grafana/provisioning/dashboards/energy.yaml` | provider du dossier « Énergie France » |
| `grafana/dashboard_energy.json` | dashboard (généré par `scripts/build_dashboard.py`) |
| `grafana/energy.env.example` | variables d’environnement Grafana |
| `sql/20_grafana_readonly.sql` | rôle `grafana` + droits SELECT |
| `scripts/bootstrap_grafana.sh` | applique le SQL |
| `scripts/install_grafana_provisioning.sh` | copie les fichiers et configure systemd |

---

## 1. Créer le rôle de lecture

```bash
bash scripts/bootstrap_grafana.sh energy_db
```

Le script demande deux fois le mot de passe et exécute
`sql/20_grafana_readonly.sql`. Le rôle est `grafana`, avec :

```sql
GRANT CONNECT ON DATABASE energy_db TO grafana;
GRANT USAGE ON SCHEMA energy TO grafana;
GRANT SELECT ON ALL TABLES IN SCHEMA energy TO grafana;
ALTER DEFAULT PRIVILEGES FOR ROLE energy IN SCHEMA energy
  GRANT SELECT ON TABLES TO grafana;
ALTER ROLE grafana SET default_transaction_read_only = on;
```

Vérification :

```bash
sudo -u postgres psql -U postgres -d energy_db -c '\dp energy.*'
```

---

## 2. Configurer l’environnement Grafana

```bash
sudo install -m 640 -o root -g grafana \
  grafana/energy.env.example /etc/grafana/energy.env
sudo editor /etc/grafana/energy.env
```

Renseigner :

```dotenv
GF_PG_HOST=localhost
GF_PG_PORT=5432
GF_PG_DATABASE=energy_db
GF_PG_USER=grafana
GF_PG_PASSWORD='mot_de_passe_du_role_grafana'
GF_ENERGY_DASHBOARDS_PATH=/var/lib/grafana/dashboards
```

Le fichier contient un secret : rester en `640 root:grafana`.

---

## 3. Installer le provisioning

```bash
sudo bash scripts/install_grafana_provisioning.sh
```

Le script copie la datasource et le provider, copie
`dashboard_energy.json`, crée `/etc/grafana/energy.env` si absent, ajoute le
drop-in systemd et redémarre Grafana. Idempotent.

---

## 4. Vérifier

```bash
curl -u admin:VOTRE_MOT_DE_PASSE \
  http://127.0.0.1:3000/api/datasources/uid/energy-postgresql/health
```

Attendu :

```json
{"message":"Database Connection OK","status":"OK"}
```

Puis ouvrir <http://127.0.0.1:3000/d/energy-fr-tracker>.

Contrôles SQL :

```sql
SELECT count(*) FROM energy.nuclear_units;          -- 57
SELECT count(*) FROM energy.fuel_prices_daily;      -- > 0
SELECT * FROM energy.v_energy_overview;
SELECT * FROM energy.v_imports_latest_year;         -- 2024 au moment de la v0.1
```

---

## 5. Actualisation

- `refresh: 1h` dans le dashboard ;
- ETL quotidien Jenkins à 07:00 Europe/Paris ;
- le provider relit le dossier toutes les 30 s après un `make dashboard`.

---

## 6. Variables

| Variable | Type | Rôle |
|---|---|---|
| `DS_POSTGRESQL` | datasource | datasource PostgreSQL, défaut `energy-postgresql` |

Aucune variable SQL n’est nécessaire : les panneaux « imports » utilisent
automatiquement la dernière année disponible.

---

## 7. Panneaux et unités

| Panneau | Unité |
|---|---|
| Fioul / pompes | €/L (3 décimales) |
| Électricité day-ahead / TTF | €/MWh |
| Brent | USD/baril |
| Mix et échanges | MW / GWh |
| Nucléaire | GW, %, nombre de centrales/tranches |
| Actions | devise locale, base 100 pour la comparaison |
| Imports | % de part, TWh ou Mt selon le produit |

---

## 8. Dépannage

| Problème | Solution |
|---|---|
| `permission denied for schema energy` | relancer `sql/20_grafana_readonly.sql` |
| Datasource en erreur | vérifier `GF_PG_PASSWORD`, redémarrer Grafana |
| Dashboard absent | vérifier `GF_ENERGY_DASHBOARDS_PATH` et les logs |
| `Dashboard cannot be changed to a folder` | l’UID du dashboard ne doit pas être identique à celui d’un dossier ; ici dossier `energy-fr`, dashboard `energy-fr-tracker` |
| Variables vides | schéma non chargé ou droits SELECT manquants |
| Imports vides | relancer l’ETL ; Eurostat peut être temporairement indisponible |

Journaux :

```bash
journalctl -u grafana-server -n 100 --no-pager
```
