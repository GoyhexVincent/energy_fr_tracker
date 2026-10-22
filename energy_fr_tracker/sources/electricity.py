"""Parc électrique français — RTE éCO2mix et référentiel nucléaire EDF."""

from __future__ import annotations

import csv
import io
import logging
from datetime import date, datetime, timedelta, timezone
from typing import Any

from .. import config, http

logger = logging.getLogger(__name__)

BORDER_FIELDS = {
    "ech_comm_angleterre": "Royaume-Uni",
    "ech_comm_espagne": "Espagne",
    "ech_comm_italie": "Italie",
    "ech_comm_suisse": "Suisse",
    "ech_comm_allemagne_belgique": "Allemagne + Belgique",
}

NUMERIC_FIELDS = (
    "consommation",
    "nucleaire",
    "gaz",
    "charbon",
    "fioul",
    "hydraulique",
    "eolien",
    "solaire",
    "bioenergies",
    "pompage",
    "stockage_batterie",
    "destockage_batterie",
    "ech_physiques",
    "taux_co2",
)


def _num(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _timestamp(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def fetch_snapshots(days: int | None = None) -> tuple[list[dict], list[dict]]:
    """Récupère les snapshots quart-horaires et les flux par frontière.

    Renvoie ``(snapshots, flows)``. Les enregistrements futurs sans mesure
    (consommation NULL) sont ignorés.
    """
    days = days or config.POWER_DAYS
    since = datetime.now(timezone.utc) - timedelta(days=days)
    where = f'consommation is not null and date_heure >= "{since.isoformat()}"'
    snapshots: list[dict] = []
    flows: list[dict] = []
    offset = 0
    page_size = 100
    total = None

    while True:
        payload = http.get_json(
            config.ECO2MIX_URL,
            params={
                "where": where,
                "order_by": "date_heure desc",
                "limit": page_size,
                "offset": offset,
            },
        )
        results = payload.get("results", [])
        if total is None:
            total = int(payload.get("total_count") or 0)
        if not results:
            break
        for item in results:
            observed_at = _timestamp(item.get("date_heure") or item.get("date"))
            if observed_at is None:
                continue
            values = {key: _num(item.get(key)) for key in NUMERIC_FIELDS}
            production_parts = [
                values.get("nucleaire"),
                values.get("gaz"),
                values.get("charbon"),
                values.get("fioul"),
                values.get("hydraulique"),
                values.get("eolien"),
                values.get("solaire"),
                values.get("bioenergies"),
            ]
            production = sum(v for v in production_parts if v is not None) if any(
                v is not None for v in production_parts
            ) else None
            snapshots.append(
                {
                    "observed_at": observed_at,
                    "consumption_mw": values["consommation"],
                    "production_total_mw": production,
                    "nuclear_mw": values["nucleaire"],
                    "gas_mw": values["gaz"],
                    "coal_mw": values["charbon"],
                    "fuel_oil_mw": values["fioul"],
                    "hydro_mw": values["hydraulique"],
                    "wind_mw": values["eolien"],
                    "solar_mw": values["solaire"],
                    "bioenergy_mw": values["bioenergies"],
                    "pumping_mw": values["pompage"],
                    "battery_charge_mw": values["stockage_batterie"],
                    "battery_discharge_mw": values["destockage_batterie"],
                    "net_imports_mw": values["ech_physiques"],
                    "co2_g_per_kwh": values["taux_co2"],
                }
            )
            for field, label in BORDER_FIELDS.items():
                flow = _num(item.get(field))
                if flow is not None:
                    flows.append(
                        {
                            "observed_at": observed_at,
                            "border": label,
                            "flow_mw": flow,
                        }
                    )
        offset += len(results)
        if len(results) < page_size or (total is not None and offset >= total):
            break

    snapshots.sort(key=lambda row: row["observed_at"])
    flows.sort(key=lambda row: (row["observed_at"], row["border"]))
    logger.info("éCO2mix : %s snapshots, %s flux frontières", len(snapshots), len(flows))
    return snapshots, flows


def parse_nuclear_fleet_csv(raw: str | bytes) -> list[dict]:
    """Parse le CSV EDF des centrales et tranches nucléaires."""
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(raw))
    rows: list[dict] = []
    for item in reader:
        plant = (item.get("Centrale") or "").strip()
        unit = (item.get("Tranche") or "").strip()
        if not plant or not unit:
            continue
        try:
            capacity = float((item.get("Puissance installée ") or "0").replace(",", "."))
        except ValueError:
            continue
        if capacity <= 0:
            continue
        commissioning = None
        raw_date = (item.get("Date de mise en service industrielle") or "").strip()
        if raw_date:
            try:
                commissioning = date.fromisoformat(raw_date[:10])
            except ValueError:
                commissioning = None
        lat = lon = None
        gps = (item.get("Point gps (wsg84)") or "").strip()
        if "," in gps:
            try:
                lat, lon = [float(part.strip()) for part in gps.split(",", 1)]
            except ValueError:
                lat = lon = None
        rows.append(
            {
                "unit_id": unit,
                "plant": plant,
                "capacity_mw": capacity,
                "commissioning_date": commissioning,
                "department_code": (item.get("Code Insee département") or "").strip() or None,
                "department": (item.get("Département") or "").strip() or None,
                "region": (item.get("Région") or "").strip() or None,
                "latitude": lat,
                "longitude": lon,
                "source": "EDF open data",
            }
        )
    return rows


def fetch_nuclear_fleet() -> list[dict]:
    response = http.get(config.NUCLEAR_FLEET_URL, timeout=120)
    rows = parse_nuclear_fleet_csv(response.content)
    logger.info("Parc nucléaire : %s tranches, %s centrales", len(rows), len({r["plant"] for r in rows}))
    return rows
