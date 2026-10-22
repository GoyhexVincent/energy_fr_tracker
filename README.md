# Energy FR Tracker

Suivi quotidien du marché de l’énergie français : carburants, fioul domestique,
électricité, pétrole, gaz, parc électrique, bourse et imports par pays.

Le projet reprend l’architecture de `Agentic_finance`, `DVF_tracker` et
`NDBC_tracker` : sources ouvertes → ETL Python → PostgreSQL → Grafana, avec un
dashboard versionné et un rôle PostgreSQL `grafana` en lecture seule.

> **État** : v0.1 fonctionnelle. Schéma, ETL, vues, dashboard, scripts de
> bootstrap, tests et Jenkinsfile sont en place. Le dashboard a été chargé et
> ses requêtes exécutées dans Grafana 12.2.

---

## 1. Ce que montre le dashboard

| Section | Contenu |
|---|---|
| Synthèse | Fioul national et 94, électricité day-ahead, Brent, gazole, essence, TTF, nucléaire |
| Fioul | Évolution du prix du fioul domestique, national et Val-de-Marne (94) |
| Marchés | Électricité France, Brent et TTF en base 100 + niveaux bruts et variation 7 j |
| Pompes | Prix médian du gazole et de l’essence (E10, proxy SP95) au national et dans le 94 |
| Parc électrique | Mix de production, production quotidienne par filière, centrales/réacteurs, échanges par frontière |
| Bourse | Engie, TotalEnergies, Veolia, Enel, Iberdrola, RWE, E.ON, Shell, BP, Equinor, Ørsted, CAC 40 |
| Imports | Part des imports de gaz et de produits pétroliers par pays (annuel) |
| Méthodologie | Sources, définitions, limites, fraîcheur |

Le dashboard est accessible sur **`/d/energy-fr-tracker`** (UID
`energy-fr-tracker`).

---

## 2. Sources

| Donnée | Source | Fréquence | Remarque |
|---|---|---|---|
| Prix à la pompe | `prix-carburants.gouv.fr` (DGCCRF) | quotidienne J-1 | flux officiel + archives annuelles |
| Fioul domestique | Fioulmarket | quotidienne / hebdomadaire | prix commerciaux indicatifs, non officiels |
| Électricité day-ahead | Energy-Charts / Bundesnetzagentur | horaire agrégée au jour | prix spot France |
| Brent, WTI, TTF, Henry Hub | Yahoo Finance | quotidienne | derniers contrats à terme |
| Mix électrique | RTE éCO2mix | quart d’heure | télémesures, puis consolidation |
| Parc nucléaire | EDF open data | statique | 18 centrales, 57 tranches |
| Actions | Yahoo Finance | quotidienne | cours ajustés |
| Imports gaz/pétrole | Eurostat `nrg_ti_gas` / `nrg_ti_oil` | annuelle | pays d’origine, décalage de publication |

Les endpoints sont sans clé API pour les sources publiques. Aucun secret n’est
présent dans le dépôt.

---

## 3. Architecture

```text
Sources publiques
  ├─ prix-carburants.gouv.fr ─┐
  ├─ Fioulmarket ─────────────┤
  ├─ RTE éCO2mix ─────────────┤
  ├─ Energy-Charts ───────────┤
  ├─ Yahoo Finance ───────────┤
  ├─ EDF open data ───────────┤
  └─ Eurostat ────────────────┘
              │ HTTPS
              ▼
        ETL Python (energy_fr_tracker)
        requests + psycopg2
              │
              ▼
        PostgreSQL 17
        base energy_db · schéma energy
              │ lecture seule
              ▼
        Grafana 12
        datasource energy-postgresql
        dashboard energy-fr-tracker
              ▲
              │ cron quotidien 07:00
        Jenkins
```

---

## 4. Démarrage rapide — production

### 4.1 Base et rôle applicatif

```bash
sudo -u postgres bash scripts/bootstrap_energy_db.sh energy_db
```

Le script crée la base `energy_db`, le rôle `energy`, le schéma `energy` et
accorde la lecture au rôle `grafana` s’il existe. Il est idempotent.

Équivalent manuel :

```bash
read -rsp 'Mot de passe energy : ' ENERGY_PASSWORD; echo
sudo -u postgres psql -U postgres -d postgres \
  -v energy_password="$ENERGY_PASSWORD" \
  -v dbname=energy_db \
  -f sql/00_bootstrap.sql
unset ENERGY_PASSWORD
```

### 4.2 Configuration

```bash
cp .env.example .env
# Renseigner PGPASSWORD, éventuellement PGHOST/PGUSER
```

Variables principales :

```dotenv
PGHOST=localhost
PGPORT=5432
PGDATABASE=energy_db
PGUSER=energy
PGPASSWORD=...
ENERGY_SCHEMA=energy
ENERGY_FUEL_HISTORY_YEARS=2024,2025,2026
ENERGY_MIN_IMPORT_INTERVAL_HOURS=6
```

### 4.3 Dépendances et premier import

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt

# Premier chargement : archives carburants + toutes les sources
python -m energy_fr_tracker.etl --fuel-backfill 2024,2025,2026 --force
```

Le backfill carburants télécharge les archives annuelles (plusieurs dizaines de
Mo) et peut prendre quelques minutes. Les jours suivants, l’ETL ne récupère que
le flux J-1.

### 4.4 Grafana

Créer le rôle de lecture :

```bash
bash scripts/bootstrap_grafana.sh energy_db
```

Puis installer le provisioning :

```bash
sudo install -m 640 -o root -g grafana \
  grafana/energy.env.example /etc/grafana/energy.env
sudo editor /etc/grafana/energy.env   # GF_PG_PASSWORD

sudo bash scripts/install_grafana_provisioning.sh
```

Le rôle PostgreSQL est **`grafana`**, la datasource **`energy-postgresql`**,
le dashboard **`energy-fr-tracker`**. Voir
[`grafana/grafana_setup.md`](grafana/grafana_setup.md).

---

## 5. Commandes utiles

```bash
make etl                 # import quotidien
make backfill            # archives 2024,2025,2026
make verify              # contrôle de fraîcheur
make test                # pytest
make dashboard           # régénère le JSON Grafana
make grafana-role        # rôle grafana en lecture seule
make grafana-install     # provisioning + redémarrage Grafana
```

Options ETL :

```bash
python -m energy_fr_tracker.etl --dry-run
python -m energy_fr_tracker.etl --skip-equities --skip-market
python -m energy_fr_tracker.etl --power-days 30 --years 5
python -m energy_fr_tracker.etl --fuel-backfill 2025,2026 --force
```

Chaque source est indépendante : un échec Yahoo ne bloque pas les prix à la
pompe ou le mix électrique. Le statut est enregistré dans
`energy.ingestion_runs`.

---

## 6. Modèle de données

| Table | Rôle |
|---|---|
| `energy.fuel_prices_daily` | médiane pompe par date, périmètre, carburant |
| `energy.fuel_oil_prices` | fioul national / 94, quotidien et hebdomadaire |
| `energy.commodity_prices` | électricité day-ahead, Brent, WTI, TTF, Henry Hub |
| `energy.equity_assets` / `equity_prices_daily` | entreprises et cours |
| `energy.electricity_snapshots` | télémesures éCO2mix quart-horaires |
| `energy.cross_border_flows` | échanges physiques par frontière |
| `energy.electricity_daily` | agrégats journaliers en GWh |
| `energy.nuclear_units` | 57 tranches, 18 centrales |
| `energy.imports_annual` | imports gaz/pétrole par pays et par an |
| `energy.ingestion_runs` | journal d’exécution |

Vues principales : `v_energy_overview`, `v_fuel_oil_daily`, `v_power_mix_latest`,
`v_power_mix_daily`, `v_cross_border_latest`, `v_nuclear_summary`,
`v_imports_share`, `v_freshness`.

---

## 7. Limites méthodologiques

- **Prix à la pompe** : médiane des stations, pas une moyenne pondérée par les
  volumes (les volumes par station ne sont pas publics). L’essence correspond à
  l’E10, avec repli sur le SP95.
- **Fioul** : Fioulmarket est une source commerciale indicative, pas un indice
  officiel. L’historique fin est hebdomadaire ; le point du jour est ajouté
  lorsque la page le publie.
- **Électricité** : moyenne des prix horaires day-ahead sur le jour civil Paris.
- **Parc nucléaire** : le nombre de réacteurs **effectivement couplés** n’est pas
  publié en open data temps réel. On affiche le parc en service (18 centrales,
  57 tranches, 63,3 GW) et le taux de charge. Voir `docs/METHODOLOGIE.md`.
- **EDF** : retiré de la cote en juin 2023 ; aucune série boursière actuelle
  n’est disponible. L’entreprise reste suivie via le parc nucléaire.
- **Imports** : électricité au quart d’heure par frontière ; gaz et pétrole
  annuels par pays. Voir [`docs/IMPORTS.md`](docs/IMPORTS.md) pour la
  faisabilité détaillée et les alternatives temps réel.

---

## 8. Tests

```bash
. .venv/bin/activate
pytest -q
```

Les tests couvrent les parseurs (carburants, fioul, JSON-stat Eurostat, Yahoo,
Energy-Charts, parc nucléaire), le contrat SQL et la présence des sections du
dashboard. Le dashboard a aussi été validé en exécutant chaque requête via
l’API Grafana.

---

## 9. Arborescence

```text
energy_fr_tracker/
  energy_fr_tracker/
    assets.py          référentiels actions / commodities
    config.py          configuration .env
    db.py              accès PostgreSQL
    etl.py             orchestration
    http.py            retries / téléchargements
    sources/           connecteurs
  sql/                 bootstrap, schéma, rôle Grafana
  grafana/             dashboard JSON + provisioning
  scripts/             bootstrap, dashboard, fraîcheur
  tests/
  docs/
```
