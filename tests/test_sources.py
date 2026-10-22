from __future__ import annotations

import io
import json
import zipfile
from datetime import date
from pathlib import Path

from energy_fr_tracker.sources import fuel, fuel_oil, imports

ROOT = Path(__file__).resolve().parent


def _fuel_zip(tmp_path: Path) -> Path:
    xml = (ROOT / "fixtures" / "fuel_sample.xml").read_bytes()
    destination = tmp_path / "fuel.zip"
    with zipfile.ZipFile(destination, "w") as archive:
        archive.writestr("PrixCarburants.xml", xml)
    return destination


def test_department_from_postal_code():
    assert fuel.department_from_postal_code("94000") == "94"
    assert fuel.department_from_postal_code("2A000") == "2A"
    assert fuel.department_from_postal_code("97100") == "971"
    assert fuel.department_from_postal_code(None) is None


def test_daily_snapshot_aggregates_national_and_94(tmp_path):
    path = _fuel_zip(tmp_path)
    rows = fuel.aggregate_daily_snapshot(
        path,
        snapshot_date=date(2025, 1, 3),
        min_stations=1,
    )
    keyed = {(row["scope"], row["fuel"]): row for row in rows}
    assert keyed[("national", "gazole")]["stations_count"] == 3
    assert keyed[("department_94", "gazole")]["stations_count"] == 2
    # médiane de 1,72 et 1,74
    assert keyed[("department_94", "gazole")]["price_eur_l"] == 1.73
    # E10 prioritaire, sinon SP95
    assert keyed[("department_94", "essence")]["price_eur_l"] == 1.825


def test_annual_archive_forward_fills_station_prices(tmp_path):
    path = _fuel_zip(tmp_path)
    rows = fuel.aggregate_daily_archive(
        path,
        year=2025,
        min_stations=1,
        max_age_days=2,
    )
    national = [row for row in rows if row["scope"] == "national" and row["fuel"] == "gazole"]
    assert national[0]["price_date"] == date(2025, 1, 1)
    assert national[-1]["price_date"] == date(2025, 1, 5)
    assert all(row["stations_count"] >= 1 for row in national)


def test_fuel_oil_chart_and_current_price():
    payload = json.loads((ROOT / "fixtures" / "fioul_chart.json").read_text())
    rows = fuel_oil.parse_chart_payload(payload, "national")
    assert len(rows) == 2
    assert rows[0]["price_eur_l"] == 1.2
    assert rows[0]["granularity"] == "weekly"
    html = '<span class="current-price" data-orig="1918" type="hidden" value="">'
    assert fuel_oil.parse_current_price(html) == 1918
    assert fuel_oil.parse_current_price("de <strong>1 890 euros</strong> les 1000 litres") == 1890


def test_eurostat_jsonstat_decode_and_normalization():
    document = {
        "id": ["freq", "siec", "partner", "unit", "geo", "time"],
        "size": [1, 1, 2, 1, 1, 1],
        "dimension": {
            "freq": {"category": {"index": {"A": 0}}},
            "siec": {"category": {"index": {"G3000": 0}}},
            "partner": {
                "category": {
                    "index": {"NO": 0, "RU": 1},
                    "label": {"NO": "Norway", "RU": "Russia"},
                }
            },
            "unit": {"category": {"index": {"TJ_GCV": 0}}},
            "geo": {"category": {"index": {"FR": 0}}},
            "time": {"category": {"index": {"2024": 0}}},
        },
        "value": {"0": 3600, "1": 7200},
    }
    rows = imports.parse_imports(document, "gas")
    assert len(rows) == 2
    assert {row["partner_name"] for row in rows} == {"Norvège", "Russie"}
    assert rows[0]["quantity"] == 1.0
    assert rows[1]["quantity"] == 2.0
    assert rows[0]["unit"] == "TWh"


def test_imports_parse_oil_unit():
    document = {
        "id": ["freq", "siec", "partner", "unit", "geo", "time"],
        "size": [1, 1, 1, 1, 1, 1],
        "dimension": {
            "freq": {"category": {"index": {"A": 0}}},
            "siec": {"category": {"index": {"O4000": 0}}},
            "partner": {"category": {"index": {"US": 0}, "label": {"US": "United States"}}},
            "unit": {"category": {"index": {"THS_T": 0}}},
            "geo": {"category": {"index": {"FR": 0}}},
            "time": {"category": {"index": {"2024": 0}}},
        },
        "value": {"0": 14734.252},
    }
    rows = imports.parse_imports(document, "oil_total")
    assert len(rows) == 1
    assert rows[0]["quantity"] == 14.7343
    assert rows[0]["unit"] == "Mt"
