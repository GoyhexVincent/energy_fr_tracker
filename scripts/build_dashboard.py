#!/usr/bin/env python3
"""Génère grafana/dashboard_energy.json.

Le JSON Grafana est volumineux et fragile à la main. Ce script construit les
panneaux à partir de briques réutilisables, puis écrit le fichier versionné.

    python scripts/build_dashboard.py
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "grafana" / "dashboard_energy.json"

DS = {"type": "postgres", "uid": "${DS_POSTGRESQL}"}


def target(sql: str, fmt: str = "table", ref: str = "A") -> dict:
    return {"datasource": DS, "format": fmt, "rawSql": sql.strip(), "refId": ref}


def stat_panel(
    panel_id: int,
    title: str,
    sql: str,
    grid: dict,
    *,
    unit: str = "none",
    decimals: int = 2,
    description: str = "",
    color: str = "text",
) -> dict:
    return {
        "id": panel_id,
        "title": title,
        "type": "stat",
        "gridPos": grid,
        "datasource": DS,
        "targets": [target(sql)],
        "options": {
            "colorMode": "value",
            "graphMode": "none",
            "justifyMode": "center",
            "orientation": "auto",
            "reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
            "textMode": "auto",
        },
        "fieldConfig": {
            "defaults": {
                "color": {"mode": "fixed", "fixedColor": color},
                "decimals": decimals,
                "mappings": [],
                "noValue": "—",
                "thresholds": {"mode": "absolute", "steps": [{"color": color, "value": None}]},
                "unit": unit,
            },
            "overrides": [],
        },
        "description": description,
    }


def timeseries_panel(
    panel_id: int,
    title: str,
    sql: str,
    grid: dict,
    *,
    unit: str = "none",
    decimals: int = 2,
    description: str = "",
    stacking: bool = False,
    fill: int = 8,
    line_width: int = 2,
) -> dict:
    return {
        "id": panel_id,
        "title": title,
        "type": "timeseries",
        "gridPos": grid,
        "datasource": DS,
        "targets": [target(sql, "time_series")],
        "options": {
            "legend": {"displayMode": "list", "placement": "bottom", "calcs": ["lastNotNull"]},
            "tooltip": {"mode": "multi", "sort": "none"},
        },
        "fieldConfig": {
            "defaults": {
                "custom": {
                    "drawStyle": "line",
                    "lineInterpolation": "linear",
                    "lineWidth": line_width,
                    "pointSize": 2,
                    "showPoints": "never",
                    "spanNulls": 86400000,
                    "fillOpacity": fill,
                    "gradientMode": "none",
                    "stacking": {"mode": "normal" if stacking else "none", "group": "A"},
                    "axisPlacement": "auto",
                    "axisLabel": "",
                    "scaleDistribution": {"type": "linear"},
                    "hideFrom": {"legend": False, "tooltip": False, "viz": False},
                },
                "decimals": decimals,
                "mappings": [],
                "noValue": "—",
                "thresholds": {"mode": "absolute", "steps": [{"color": "green", "value": None}]},
                "unit": unit,
            },
            "overrides": [],
        },
        "description": description,
    }


def table_panel(
    panel_id: int,
    title: str,
    sql: str,
    grid: dict,
    *,
    description: str = "",
    decimals: int = 2,
    unit: str = "none",
    sort_by: str | None = None,
) -> dict:
    panel = {
        "id": panel_id,
        "title": title,
        "type": "table",
        "gridPos": grid,
        "datasource": DS,
        "targets": [target(sql)],
        "options": {"showHeader": True, "cellHeight": "sm"},
        "fieldConfig": {
            "defaults": {
                "custom": {
                    "align": "auto",
                    "displayMode": "auto",
                    "inspect": False,
                    "wrapHeaderText": True,
                },
                "decimals": decimals,
                "mappings": [],
                "noValue": "—",
                "unit": unit,
            },
            "overrides": [],
        },
        "description": description,
    }
    if sort_by:
        panel["options"]["sortBy"] = [{"displayName": sort_by, "desc": False}]
    return panel


def pie_panel(
    panel_id: int,
    title: str,
    sql: str,
    grid: dict,
    *,
    unit: str = "none",
    description: str = "",
) -> dict:
    return {
        "id": panel_id,
        "title": title,
        "type": "piechart",
        "gridPos": grid,
        "datasource": DS,
        "targets": [target(sql)],
        "options": {
            "pieType": "donut",
            "displayLabels": ["name", "percent"],
            "legend": {"displayMode": "table", "placement": "right", "values": ["value", "percent"]},
            "tooltip": {"mode": "single", "sort": "none"},
            "reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
        },
        "fieldConfig": {
            "defaults": {
                "decimals": 1,
                "mappings": [],
                "noValue": "—",
                "unit": unit,
            },
            "overrides": [],
        },
        "description": description,
    }


def bargauge_panel(
    panel_id: int,
    title: str,
    sql: str,
    grid: dict,
    *,
    unit: str = "percent",
    description: str = "",
) -> dict:
    return {
        "id": panel_id,
        "title": title,
        "type": "bargauge",
        "gridPos": grid,
        "datasource": DS,
        "targets": [target(sql)],
        "options": {
            "orientation": "horizontal",
            "displayMode": "gradient",
            "showUnfilled": True,
            "valueMode": "color",
            "namePlacement": "left",
            "sizing": "auto",
            "minVizWidth": 8,
            "minVizHeight": 16,
        },
        "fieldConfig": {
            "defaults": {
                "decimals": 1,
                "mappings": [],
                "noValue": "—",
                "thresholds": {
                    "mode": "absolute",
                    "steps": [
                        {"color": "green", "value": None},
                        {"color": "yellow", "value": 20},
                        {"color": "orange", "value": 40},
                    ],
                },
                "unit": unit,
            },
            "overrides": [],
        },
        "description": description,
    }


def text_panel(panel_id: int, title: str, content: str, grid: dict) -> dict:
    return {
        "id": panel_id,
        "title": title,
        "type": "text",
        "gridPos": grid,
        "options": {
            "mode": "markdown",
            "content": content,
            "code": {"language": "plaintext", "showLineNumbers": False},
        },
        "targets": [],
        "fieldConfig": {"defaults": {}, "overrides": []},
        "description": "",
    }


def row_panel(panel_id: int, title: str, y: int) -> dict:
    return {
        "id": panel_id,
        "title": title,
        "type": "row",
        "gridPos": {"h": 1, "w": 24, "x": 0, "y": y},
        "collapsed": False,
        "panels": [],
    }


def build() -> dict:
    panels: list[dict] = []
    next_id = 1

    def add(panel: dict) -> None:
        nonlocal next_id
        panel["id"] = next_id
        next_id += 1
        panels.append(panel)

    add(row_panel(0, "Synthèse du jour", 0))

    # ── Cartouches ────────────────────────────────────────────────────────
    cards = [
        ("Fioul national", "SELECT fuel_oil_national_eur_l AS value FROM energy.v_energy_overview", "currencyEUR", 3, "Prix indicatif du fioul domestique ordinaire, moyenne nationale (€/L)."),
        ("Fioul — Val-de-Marne (94)", "SELECT fuel_oil_94_eur_l AS value FROM energy.v_energy_overview", "currencyEUR", 3, "Prix indicatif du fioul domestique ordinaire dans le 94 (€/L)."),
        ("Électricité day-ahead", "SELECT power_fr_eur_mwh AS value FROM energy.v_energy_overview", "currencyEUR", 2, "Moyenne journalière des prix spot France (€/MWh)."),
        ("Brent", "SELECT brent_usd_bbl AS value FROM energy.v_energy_overview", "currencyUSD", 2, "Dernier contrat Brent (USD/baril)."),
        ("Gazole — national", "SELECT gazole_national_eur_l AS value FROM energy.v_energy_overview", "currencyEUR", 3, "Médiane des prix à la pompe des stations françaises (€/L)."),
        ("Essence — national", "SELECT essence_national_eur_l AS value FROM energy.v_energy_overview", "currencyEUR", 3, "Essence E10, proxy SP95 si absente (€/L)."),
        ("Gaz TTF", "SELECT ttf_eur_mwh AS value FROM energy.v_energy_overview", "currencyEUR", 2, "Dernier contrat TTF (€/MWh)."),
        ("Nucléaire en service", "SELECT nuclear_gw AS value FROM energy.v_nuclear_summary", "none", 2, "Puissance nucléaire produite au dernier point éCO2mix (GW)."),
        ("Centrales nucléaires", "SELECT plants AS value FROM energy.v_nuclear_summary", "none", 0, "Centrales du parc EDF en service (référentiel statique)."),
        ("Réacteurs raccordés", "SELECT units AS value FROM energy.v_nuclear_summary", "none", 0, "Tranches du parc EDF en service (référentiel statique)."),
        ("Taux de charge nucléaire", "SELECT load_factor_pct AS value FROM energy.v_nuclear_summary", "percent", 1, "Puissance nucléaire observée / capacité du parc (%)."),
        ("Production électrique du jour", "SELECT ROUND(production_gwh, 1) AS value FROM energy.electricity_daily ORDER BY day DESC LIMIT 1", "none", 1, "Production nette agrégée du dernier jour disponible (GWh)."),
    ]
    positions = [(0, 1), (6, 1), (12, 1), (18, 1), (0, 5), (6, 5), (12, 5), (18, 5), (0, 9), (6, 9), (12, 9), (18, 9)]
    for (title, sql, unit, decimals, desc), (x, y) in zip(cards, positions):
        add(stat_panel(0, title, sql, {"h": 4, "w": 6, "x": x, "y": y}, unit=unit, decimals=decimals, description=desc))

    # ── Fioul ─────────────────────────────────────────────────────────────
    add(row_panel(0, "Fioul domestique — national et Val-de-Marne", 13))
    add(timeseries_panel(
        0,
        "Prix du fioul domestique (€/L)",
        """
        SELECT price_date::timestamptz AS time,
               CASE scope WHEN 'national' THEN 'National' ELSE 'Val-de-Marne (94)' END AS metric,
               price_eur_l AS value
        FROM energy.v_fuel_oil_daily
        WHERE $__timeFilter(price_date)
        ORDER BY 1
        """,
        {"h": 9, "w": 24, "x": 0, "y": 14},
        unit="currencyEUR",
        decimals=3,
        description="Prix indicatif Fioulmarket pour 1 000 L, ramené au litre. Point quotidien prioritaire ; série hebdomadaire en historique.",
    ))

    # ── Marchés ───────────────────────────────────────────────────────────
    add(row_panel(0, "Marchés de l'énergie — électricité, pétrole, gaz", 23))
    add(timeseries_panel(
        0,
        "Évolution comparée — base 100 sur la période",
        """
        WITH filtered AS (
            SELECT price_date, symbol, price
            FROM energy.commodity_prices
            WHERE symbol IN ('POWER_FR', 'BRENT', 'TTF')
              AND $__timeFilter(price_date)
        ), base AS (
            SELECT price_date, symbol, price,
                   first_value(price) OVER (PARTITION BY symbol ORDER BY price_date) AS first_price
            FROM filtered
        )
        SELECT price_date::timestamptz AS time,
               CASE symbol
                   WHEN 'POWER_FR' THEN 'Électricité France (day-ahead)'
                   WHEN 'BRENT' THEN 'Brent'
                   WHEN 'TTF' THEN 'Gaz TTF'
                   ELSE symbol
               END AS metric,
               100.0 * price / NULLIF(first_price, 0) AS value
        FROM base
        ORDER BY 1
        """,
        {"h": 10, "w": 16, "x": 0, "y": 24},
        unit="none",
        decimals=1,
        description="Indices base 100 : les trois marchés n'ont pas la même unité (€/MWh, USD/baril). Le tableau voisin donne les niveaux bruts.",
    ))
    add(table_panel(
        0,
        "Derniers niveaux et variation 7 jours",
        """
        WITH latest AS (
            SELECT DISTINCT ON (symbol) symbol, name, price, unit, currency, price_date
            FROM energy.commodity_prices
            ORDER BY symbol, price_date DESC
        )
        SELECT l.symbol, l.name, l.price, l.unit, l.price_date,
               ROUND(100 * (l.price / NULLIF(p.price, 0) - 1), 2) AS variation_7j_pct
        FROM latest l
        LEFT JOIN LATERAL (
            SELECT price FROM energy.commodity_prices q
            WHERE q.symbol = l.symbol AND q.price_date <= l.price_date - INTERVAL '7 days'
            ORDER BY q.price_date DESC LIMIT 1
        ) p ON TRUE
        ORDER BY l.symbol
        """,
        {"h": 10, "w": 8, "x": 16, "y": 24},
        decimals=2,
        description="Dernière valeur disponible et variation par rapport au dernier point connu sept jours plus tôt.",
    ))

    # ── Pompes ────────────────────────────────────────────────────────────
    add(row_panel(0, "Prix à la pompe — gazole et essence", 34))
    add(timeseries_panel(
        0,
        "Prix médian à la pompe (€/L)",
        """
        SELECT price_date::timestamptz AS time,
               CASE
                   WHEN scope = 'national' AND fuel = 'gazole' THEN 'Gazole — national'
                   WHEN scope = 'national' AND fuel = 'essence' THEN 'Essence — national'
                   WHEN scope = 'department_94' AND fuel = 'gazole' THEN 'Gazole — 94'
                   ELSE 'Essence — 94'
               END AS metric,
               price_eur_l AS value
        FROM energy.fuel_prices_daily
        WHERE $__timeFilter(price_date)
        ORDER BY 1
        """,
        {"h": 9, "w": 24, "x": 0, "y": 35},
        unit="currencyEUR",
        decimals=3,
        description="Médiane des prix des stations, pondération nulle (chaque station compte pour une). Essence = E10, sinon SP95.",
    ))

    # ── Parc électrique ───────────────────────────────────────────────────
    add(row_panel(0, "Parc électrique français", 44))
    add(pie_panel(
        0,
        "Mix de production au dernier point",
        """
        SELECT source AS metric, power_mw AS value
        FROM energy.v_power_mix_latest
        WHERE power_mw > 0
        ORDER BY value DESC
        """,
        {"h": 8, "w": 8, "x": 0, "y": 45},
        unit="none",
        description="Dernière télémesure éCO2mix disponible, en MW. Le solde des échanges et le pompage sont traités à part.",
    ))
    add(timeseries_panel(
        0,
        "Production quotidienne par filière (GWh)",
        """
        SELECT time, metric, value
        FROM energy.v_power_mix_daily
        WHERE $__timeFilter(time)
        ORDER BY 1
        """,
        {"h": 8, "w": 16, "x": 8, "y": 45},
        stacking=True,
        fill=55,
        decimals=1,
        description="Somme des puissances quart-horaires × 0,25 h / 1000, par jour Europe/Paris. Le dernier jour peut être partiel.",
    ))
    add(table_panel(
        0,
        "Échanges physiques aux frontières — dernier point",
        """
        SELECT border, direction, flow_mw
        FROM energy.v_cross_border_latest
        ORDER BY flow_mw DESC
        """,
        {"h": 8, "w": 9, "x": 0, "y": 53},
        decimals=0,
        description="Convention : positif = import vers la France, négatif = export. Allemagne et Belgique sont agrégées par RTE.",
    ))
    add(timeseries_panel(
        0,
        "Solde des échanges par frontière (MW)",
        """
        SELECT date_trunc('day', observed_at AT TIME ZONE 'Europe/Paris')::timestamptz AS time,
               border AS metric,
               AVG(flow_mw) AS value
        FROM energy.cross_border_flows
        WHERE $__timeFilter(observed_at)
        GROUP BY 1, 2
        ORDER BY 1
        """,
        {"h": 8, "w": 15, "x": 9, "y": 53},
        decimals=0,
        description="Moyenne journalière des échanges physiques. Une valeur positive est un import.",
    ))

    # ── Bourse ────────────────────────────────────────────────────────────
    add(row_panel(0, "Bourse — énergie française et européenne", 61))
    add(timeseries_panel(
        0,
        "Performance relative des entreprises énergétiques — base 100",
        """
        WITH filtered AS (
            SELECT p.trade_date, p.ticker, p.adj_close
            FROM energy.equity_prices_daily p
            JOIN energy.equity_assets a USING (ticker)
            WHERE a.is_listed
              AND $__timeFilter(p.trade_date)
        ), base AS (
            SELECT trade_date, ticker, adj_close,
                   first_value(adj_close) OVER (PARTITION BY ticker ORDER BY trade_date) AS first_price
            FROM filtered
        )
        SELECT trade_date::timestamptz AS time,
               ticker AS metric,
               100.0 * adj_close / NULLIF(first_price, 0) AS value
        FROM base
        ORDER BY 1
        """,
        {"h": 10, "w": 16, "x": 0, "y": 62},
        decimals=1,
        description="Cours ajustés (dividendes/splits), base 100 sur la période sélectionnée. EDF n'est pas coté depuis 2023.",
    ))
    add(table_panel(
        0,
        "Derniers cours et variation 30 jours",
        """
        WITH latest AS (
            SELECT DISTINCT ON (ticker) ticker, trade_date, close, currency
            FROM energy.equity_prices_daily
            ORDER BY ticker, trade_date DESC
        )
        SELECT a.ticker, a.name, a.country, l.trade_date, l.close, l.currency,
               CASE WHEN a.is_listed THEN 'Coté' ELSE 'Non coté depuis juin 2023' END AS statut,
               ROUND(100 * (l.close / NULLIF(p.close, 0) - 1), 2) AS variation_30j_pct
        FROM energy.equity_assets a
        LEFT JOIN latest l USING (ticker)
        LEFT JOIN LATERAL (
            SELECT close FROM energy.equity_prices_daily q
            WHERE q.ticker = a.ticker AND l.trade_date IS NOT NULL
              AND q.trade_date <= l.trade_date - INTERVAL '30 days'
            ORDER BY q.trade_date DESC LIMIT 1
        ) p ON TRUE
        ORDER BY a.display_order
        """,
        {"h": 10, "w": 8, "x": 16, "y": 62},
        decimals=2,
        description="Variation en devise locale. EDF est présent pour mémoire mais retiré de la cote en juin 2023. Shell et BP sont cotés en pence (GBp), Equinor en NOK, Ørsted en DKK.",
    ))

    # ── Imports ───────────────────────────────────────────────────────────
    add(row_panel(0, "Imports par pays — gaz et pétrole (annuel)", 72))
    imports_sql = """
        WITH ranked AS (
            SELECT partner_name, quantity, share_pct,
                   row_number() OVER (ORDER BY quantity DESC) AS rn,
                   sum(quantity) OVER () AS total_quantity
            FROM energy.v_imports_share
            WHERE product = '{product}'
              AND year = (SELECT max(year) FROM energy.imports_annual)
        )
        SELECT CASE WHEN rn <= 10 THEN partner_name ELSE 'Autres' END AS metric,
               ROUND(100.0 * sum(quantity) / NULLIF(max(total_quantity), 0), 1) AS value
        FROM ranked
        GROUP BY 1
        ORDER BY value DESC
    """
    add(bargauge_panel(
        0,
        "Gaz naturel — origines (dernière année disponible)",
        imports_sql.format(product="gas"),
        {"h": 9, "w": 12, "x": 0, "y": 73},
        description="Eurostat, dernière année disponible. Les parts sont calculées hors lignes TOTAL / non spécifiées.",
    ))
    add(bargauge_panel(
        0,
        "Produits pétroliers — origines (dernière année disponible)",
        imports_sql.format(product="oil_total"),
        {"h": 9, "w": 12, "x": 12, "y": 73},
        description="Eurostat, dernière année disponible, produits pétroliers totaux (O4000). Les réexports et mélanges peuvent fausser l'origine physique.",
    ))
    add(text_panel(
        0,
        "Ce que l'on peut suivre en temps réel… et ce qui reste annuel",
        """
**Électricité** : les échanges physiques par frontière sont disponibles au quart d'heure
via RTE éCO2mix. Le champ RTE agrège l'Allemagne et la Belgique ; les autres
frontières sont distinctes.

**Gaz et pétrole** : l'origine pays est publiée par Eurostat à un rythme **annuel**
(dernière année généralement disponible avec 6 à 12 mois de décalage). Il n'existe
pas de série ouverte gratuite, quotidienne et fiable, donnant l'origine des
cargaisons de GNL ou du pétrole brut. Les flux physiques de gaz (ENTSOG) donnent
des points d'entrée, pas le pays d'origine ; le suivi des cargaisons (Kpler,
Vortexa, ICIS) est commercial.

Cette partie est donc volontairement séparée : elle répond à la question
« d'où viennent nos imports ? » à l'échelle annuelle, sans prétendre à du temps réel.
        """,
        {"h": 5, "w": 24, "x": 0, "y": 82},
    ))

    # ── Méthodologie ──────────────────────────────────────────────────────
    add(row_panel(0, "Méthodologie, sources et limites", 87))
    add(text_panel(
        0,
        "Méthodologie",
        """
### Sources

| Donnée | Source | Fréquence | Remarque |
|---|---|---|---|
| Prix à la pompe | `prix-carburants.gouv.fr` (DGCCRF) | quotidienne J-1 | archives annuelles pour l'historique |
| Fioul domestique | Fioulmarket | quotidienne / hebdomadaire | prix commerciaux indicatifs, non officiels |
| Électricité day-ahead | Energy-Charts / Bundesnetzagentur | horaire agrégée jour | prix spot France |
| Brent, WTI, TTF, Henry Hub | Yahoo Finance | quotidienne | derniers contrats à terme |
| Mix électrique et échanges | RTE éCO2mix | quart d'heure | télémesures, consolidées ensuite |
| Parc nucléaire | EDF open data | statique | 18 centrales, 57 tranches |
| Actions | Yahoo Finance | quotidienne | cours ajustés |
| Imports gaz/pétrole | Eurostat `nrg_ti_gas` / `nrg_ti_oil` | annuelle | pays d'origine, décalage de publication |

### Définitions

- **Prix à la pompe** : médiane des stations ayant un prix actif, et non moyenne
  pondérée par les volumes (les volumes par station ne sont pas publics).
  L'essence correspond à l'E10, avec repli sur le SP95 lorsque l'E10 est absent.
- **Fioul** : prix pour 1 000 L ramené au litre. La série hebdomadaire est utilisée
  pour l'historique, le point du jour lorsqu'il est disponible.
- **Électricité** : moyenne des prix horaires day-ahead sur le jour civil Paris.
- **Mix** : les puissances éCO2mix sont des MW moyens sur le pas de 15 minutes ;
  les GWh journaliers sont obtenus par puissance × 0,25 h.
- **Nucléaire** : le nombre de réacteurs **effectivement couplés** n'est pas publié
  en open data temps réel. Le dashboard affiche le parc en service (57 tranches,
  18 centrales) et le taux de charge `production nucléaire / 63,3 GW`. Une estimation
  fiable du nombre de tranches à l'arrêt nécessiterait les publications unitaires
  EDF/REMIT ou une source commerciale.

### Limites

- Les prix du fioul sont des prix commerciaux, pas un indice statistique officiel.
- Les prix à terme sont des « derniers contrats » : le roulement de contrat peut
  créer un saut ponctuel.
- Les échanges électriques sont des flux physiques, pas des échanges commerciaux.
- Les imports gaz/pétrole sont annuels et peuvent inclure des réexports.
- EDF a été retiré de la cote en juin 2023 : aucune série boursière actuelle n'est
  affichée pour EDF.

### Actualisation

ETL quotidien par Jenkins, dashboard rafraîchi toutes les heures. Les données
d'archive carburants se chargent avec `--fuel-backfill 2024,2025,2026`.
        """,
        {"h": 11, "w": 24, "x": 0, "y": 88},
    ))

    dashboard = {
        "annotations": {"list": []},
        "editable": False,
        "fiscalYearStartMonth": 1,
        "graphTooltip": 1,
        "id": None,
        "links": [],
        "panels": panels,
        "refresh": "1h",
        "schemaVersion": 39,
        "tags": ["énergie", "france", "marchés", "électricité"],
        "templating": {
            "list": [
                {
                    "current": {
                        "selected": True,
                        "text": "Energy-France-PostgreSQL",
                        "value": "energy-postgresql",
                    },
                    "hide": 0,
                    "includeAll": False,
                    "label": "Datasource",
                    "multi": False,
                    "name": "DS_POSTGRESQL",
                    "options": [],
                    "query": "grafana-postgresql-datasource",
                    "refresh": 1,
                    "regex": "",
                    "skipUrlSync": False,
                    "type": "datasource",
                }
            ]
        },
        "time": {"from": "now-2y", "to": "now"},
        "timepicker": {},
        "timezone": "Europe/Paris",
        "title": "Énergie France — marché et parc électrique",
        "uid": "energy-fr-tracker",
        "version": 1,
        "weekStart": "monday",
    }
    return dashboard


def main() -> None:
    dashboard = build()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(dashboard, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Écrit : {OUT} ({len(dashboard['panels'])} panneaux)")


if __name__ == "__main__":
    main()
