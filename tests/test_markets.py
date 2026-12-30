from __future__ import annotations

from datetime import date, datetime, timezone

from energy_fr_tracker.sources.commodities import (
    parse_energy_charts_prices,
    parse_energy_charts_static_prices,
    parse_yahoo_chart,
)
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


def test_energy_charts_static_daily_average():
    # Journée du 1er janvier 2025 en heure de Paris (UTC+1).
    start = int(datetime(2024, 12, 31, 23, tzinfo=timezone.utc).timestamp() * 1000)
    stamps = [start + 3600 * 1000 * i for i in range(25)]
    payload = [
        {"name": "Load", "xAxisValues": stamps, "data": [1.0] * 25},
        {
            "name": [{"en": "Day Ahead Auction (FR)", "fr": "Day Ahead Auction (FR)"}],
            "data": [10.0] * 24 + [None],
        },
    ]
    rows = parse_energy_charts_static_prices(payload)
    assert len(rows) == 1
    assert rows[0]["price_date"].isoformat() == "2025-01-01"
    assert rows[0]["price"] == 10.0
    assert rows[0]["symbol"] == "POWER_FR"


def test_energy_charts_static_ignores_incomplete_days_and_range():
    start = int(datetime(2025, 1, 1, 0, tzinfo=timezone.utc).timestamp() * 1000)
    payload = [
        {
            "name": "Day Ahead Auction (FR)",
            "xAxisValues": [start + 3600 * 1000 * i for i in range(24)],
            "data": [10.0] * 24,
        }
    ]
    assert parse_energy_charts_static_prices(payload, start=date(2025, 1, 2)) == []
    short = [
        {
            "name": "Day Ahead Auction (FR)",
            "xAxisValues": [start + 3600 * 1000 * i for i in range(11)],
            "data": [10.0] * 11,
        }
    ]
    assert parse_energy_charts_static_prices(short) == []


def test_commodities_detailed_propagates_partial_failure(monkeypatch):
    from energy_fr_tracker.sources import commodities

    sample = [
        {
            "price_date": date(2025, 1, 1),
            "symbol": "BRENT",
            "name": "Brent",
            "price": 70.0,
            "unit": "USD/bbl",
            "currency": "USD",
            "source": "Yahoo Finance",
        }
    ]
    monkeypatch.setattr(commodities, "fetch_commodities", lambda years=None: sample)

    def fail_power(years=None):
        raise RuntimeError("503")

    monkeypatch.setattr(commodities, "fetch_power_prices", fail_power)
    rows, failures = commodities.fetch_all_commodities_detailed(1)
    assert rows == sample
    assert failures == ["503"]
    assert commodities.fetch_all_commodities(1) == sample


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
