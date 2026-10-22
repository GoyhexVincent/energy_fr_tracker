from __future__ import annotations

from datetime import datetime, timezone

from energy_fr_tracker.sources.commodities import parse_energy_charts_prices, parse_yahoo_chart
from energy_fr_tracker.sources.electricity import parse_nuclear_fleet_csv


def test_yahoo_chart_uses_adjusted_close():
    payload = {
        "chart": {
            "result": [
                {
                    "meta": {"currency": "EUR"},
                    "timestamp": [1735689600, 1735776000],
                    "indicators": {
                        "quote": [{"close": [10.0, None]}],
                        "adjclose": [{"adjclose": [9.5, 9.8]}],
                    },
                }
            ]
        }
    }
    rows = parse_yahoo_chart(payload, "ENGI")
    assert len(rows) == 1
    assert rows[0]["close"] == 10.0
    assert rows[0]["adj_close"] == 9.5
    assert rows[0]["currency"] == "EUR"


def test_energy_charts_daily_average():
    start = int(datetime(2025, 1, 1, 0, tzinfo=timezone.utc).timestamp())
    payload = {
        "unix_seconds": [start + 3600 * i for i in range(24)],
        "price": [10.0] * 24,
    }
    rows = parse_energy_charts_prices(payload, 1)
    assert len(rows) == 1
    assert rows[0]["price"] == 10.0
    assert rows[0]["symbol"] == "POWER_FR"


def test_nuclear_fleet_csv():
    raw = (
        "Centrale,Tranche,Puissance installée ,Date de mise en service industrielle,"
        "Code Insee département,Département,Région,Point gps (wsg84)\n"
        'GRAVELINES,GRAVELINES 1,910,1980-03-01,59,NORD,HAUTS-DE-FRANCE,"51.0, 2.1"\n'
    )
    rows = parse_nuclear_fleet_csv(raw)
    assert len(rows) == 1
    assert rows[0]["plant"] == "GRAVELINES"
    assert rows[0]["capacity_mw"] == 910
    assert rows[0]["latitude"] == 51.0
