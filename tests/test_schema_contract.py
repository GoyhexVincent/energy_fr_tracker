from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = (ROOT / "sql" / "10_schema.sql").read_text(encoding="utf-8")
BOOTSTRAP = (ROOT / "sql" / "00_bootstrap.sql").read_text(encoding="utf-8")
READONLY = (ROOT / "sql" / "20_grafana_readonly.sql").read_text(encoding="utf-8")
DASHBOARD = json.loads((ROOT / "grafana" / "dashboard_energy.json").read_text(encoding="utf-8"))


def test_tables_and_views_exist():
    for table in (
        "fuel_prices_daily",
        "fuel_oil_prices",
        "commodity_prices",
        "equity_assets",
        "equity_prices_daily",
        "electricity_snapshots",
        "cross_border_flows",
        "electricity_daily",
        "nuclear_units",
        "imports_annual",
    ):
        assert f"CREATE TABLE IF NOT EXISTS energy.{table}" in SCHEMA
    for view in (
        "v_fuel_oil_daily",
        "v_power_mix_latest",
        "v_power_mix_daily",
        "v_cross_border_latest",
        "v_nuclear_summary",
        "v_imports_share",
        "v_energy_overview",
    ):
        assert f"CREATE OR REPLACE VIEW energy.{view}" in SCHEMA


def test_bootstrap_and_readonly_use_grafana_role():
    assert "CREATE ROLE energy" in BOOTSTRAP
    assert "CREATE ROLE grafana" in READONLY
    assert "GRANT SELECT ON ALL TABLES IN SCHEMA energy TO grafana" in READONLY
    assert "ALTER DEFAULT PRIVILEGES FOR ROLE energy" in READONLY
    assert "default_transaction_read_only" in READONLY
    assert "PASSWORD '" not in BOOTSTRAP


def test_dashboard_has_datasource_and_sections():
    assert DASHBOARD["uid"] == "energy-fr-tracker"
    variables = {item["name"] for item in DASHBOARD["templating"]["list"]}
    assert "DS_POSTGRESQL" in variables
    titles = " ".join(panel.get("title", "") for panel in DASHBOARD["panels"])
    for expected in ("Fioul", "Électricité", "pompe", "Parc électrique", "Bourse", "Imports"):
        assert expected.lower() in titles.lower()
    assert any(panel.get("type") == "piechart" for panel in DASHBOARD["panels"])
    assert any(panel.get("type") == "bargauge" for panel in DASHBOARD["panels"])
