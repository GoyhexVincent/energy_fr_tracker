"""Prix à la pompe — flux officiel prix-carburants.gouv.fr.

Deux formats sont utilisés :

* le flux quotidien (J-1) : un XML de toutes les stations, avec le dernier prix
  connu par carburant ;
* les archives annuelles : un XML beaucoup plus volumineux contenant l'historique
  des changements de prix station par station.

Pour construire une série quotidienne comparable, on reporte le dernier prix
connu de chaque station sur les jours suivants (au maximum
``FUEL_PRICE_MAX_AGE_DAYS`` jours), puis on calcule la médiane des stations.
C'est plus robuste qu'une moyenne des seules stations ayant changé de prix le
jour même.
"""

from __future__ import annotations

import logging
import re
import statistics
import xml.etree.ElementTree as ET
import zipfile
from array import array
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Iterable, Iterator

from .. import config

logger = logging.getLogger(__name__)

GAZOL = "Gazole"
ESSENCE_E10 = "E10"
ESSENCE_SP95 = "SP95"


def department_from_postal_code(cp: str | None) -> str | None:
    """Département français à partir du code postal (gère 2A/2B et outre-mer)."""
    if not cp:
        return None
    cp = str(cp).strip()
    if len(cp) < 2:
        return None
    if cp[:2].upper() in ("2A", "2B"):
        return cp[:2].upper()
    if not cp[:2].isdigit():
        return None
    if cp.startswith(("97", "98")):
        return cp[:3]
    return cp[:2]


def _parse_date(raw: str | None) -> date | None:
    if not raw:
        return None
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00")).date()
    except ValueError:
        try:
            return datetime.strptime(raw[:10], "%Y-%m-%d").date()
        except ValueError:
            return None


def _parse_price(raw: str | None) -> float | None:
    if raw is None:
        return None
    try:
        value = float(str(raw).replace(",", "."))
    except ValueError:
        return None
    return value if 0.5 <= value <= 5.0 else None


def _iter_stations_from_zip(path: Path) -> Iterator[tuple[str | None, dict[str, list[tuple[date, float]]]]]:
    """Itère sur les stations d'une archive XML sans charger tout le fichier."""
    with zipfile.ZipFile(path) as archive:
        names = [n for n in archive.namelist() if n.lower().endswith(".xml")]
        if not names:
            raise ValueError(f"Aucun XML dans {path}")
        with archive.open(names[0]) as handle:
            current_cp: str | None = None
            events: dict[str, list[tuple[date, float]]] = defaultdict(list)
            for event, elem in ET.iterparse(handle, events=("start", "end")):
                tag = elem.tag.rsplit("}", 1)[-1]
                if event == "start":
                    if tag == "pdv":
                        current_cp = elem.get("cp")
                        events = defaultdict(list)
                    continue
                if tag == "pdv":
                    yield current_cp, dict(events)
                    elem.clear()
                    current_cp = None
                    events = defaultdict(list)
                elif tag == "prix":
                    name = elem.get("nom")
                    price = _parse_price(elem.get("valeur"))
                    day = _parse_date(elem.get("maj"))
                    if name and price is not None and day is not None:
                        events[name].append((day, price))
                    elem.clear()


def _latest_by_day(events: Iterable[tuple[date, float]]) -> list[tuple[date, float]]:
    """Dédoublonne les changements d'un même jour, en gardant le dernier."""
    by_day: dict[date, float] = {}
    for day, price in events:
        by_day[day] = price
    return sorted(by_day.items())


def _summarize(values: list[float] | array) -> dict[str, float | int]:
    ordered = sorted(values)
    n = len(ordered)
    if not n:
        return {"count": 0}
    median = statistics.median(ordered)
    p25 = ordered[int((n - 1) * 0.25)]
    p75 = ordered[int((n - 1) * 0.75)]
    return {
        "count": n,
        "median": median,
        "p25": p25,
        "p75": p75,
        "min": ordered[0],
        "max": ordered[-1],
    }


def _finish_rows(
    buckets: dict[tuple[date, str, str], array],
    *,
    min_stations: int,
    source: str,
    granularity: str,
) -> list[dict]:
    rows: list[dict] = []
    for (day, scope, fuel), values in sorted(buckets.items()):
        stats = _summarize(values)
        count = int(stats.get("count", 0))
        if count < min_stations:
            continue
        rows.append(
            {
                "price_date": day,
                "scope": scope,
                "fuel": fuel,
                "price_eur_l": round(float(stats["median"]), 4),
                "stations_count": count,
                "p25_eur_l": round(float(stats["p25"]), 4),
                "p75_eur_l": round(float(stats["p75"]), 4),
                "min_eur_l": round(float(stats["min"]), 4),
                "max_eur_l": round(float(stats["max"]), 4),
                "source": source,
                "granularity": granularity,
            }
        )
    return rows


def _append_station_day(
    buckets: dict[tuple[date, str, str], array],
    day: date,
    dept: str | None,
    gazole: float | None,
    essence: float | None,
    target_department: str,
) -> None:
    if gazole is not None:
        buckets[(day, "national", "gazole")].append(gazole)
        if dept == target_department:
            buckets[(day, "department_94", "gazole")].append(gazole)
    if essence is not None:
        buckets[(day, "national", "essence")].append(essence)
        if dept == target_department:
            buckets[(day, "department_94", "essence")].append(essence)


def aggregate_daily_archive(
    path: Path,
    *,
    year: int,
    target_department: str | None = None,
    max_age_days: int | None = None,
    min_stations: int | None = None,
    source: str = "prix-carburants.gouv.fr (archive annuelle)",
) -> list[dict]:
    """Agrège une archive annuelle en séries quotidiennes nationales + 94.

    La série d'une station commence à son premier prix et se termine
    ``max_age_days`` après son dernier prix. Les valeurs sont reportées jour
    après jour, ce qui évite qu'une station absente un jour fasse varier
    artificiellement la médiane.
    """
    target_department = target_department or config.FUEL_DEPARTMENT
    max_age_days = max_age_days or config.FUEL_PRICE_MAX_AGE_DAYS
    min_stations = min_stations or config.FUEL_STATION_MIN
    year_start = date(year, 1, 1)
    year_end = min(date(year, 12, 31), date.today())
    buckets: dict[tuple[date, str, str], array] = defaultdict(lambda: array("f"))
    stations = 0

    for cp, raw_events in _iter_stations_from_zip(path):
        if not raw_events:
            continue
        stations += 1
        dept = department_from_postal_code(cp)
        series = {
            name: _latest_by_day(events)
            for name, events in raw_events.items()
            if name in (GAZOL, ESSENCE_E10, ESSENCE_SP95)
        }
        if not series:
            continue
        all_dates = [d for values in series.values() for d, _ in values]
        if not all_dates:
            continue
        first_day = max(year_start, min(all_dates))
        last_day = min(year_end, max(all_dates) + timedelta(days=max_age_days))
        if first_day > last_day:
            continue

        pointers = {name: 0 for name in series}
        current = {name: None for name in series}
        day = first_day
        while day <= last_day:
            for name, values in series.items():
                index = pointers[name]
                while index < len(values) and values[index][0] <= day:
                    current[name] = values[index][1]
                    index += 1
                pointers[name] = index
            gazole = current.get(GAZOL)
            essence = current.get(ESSENCE_E10) or current.get(ESSENCE_SP95)
            _append_station_day(buckets, day, dept, gazole, essence, target_department)
            day += timedelta(days=1)

    logger.info(
        "Archive carburants %s : %s stations, %s jours agrégés",
        year,
        stations,
        len({key[0] for key in buckets}),
    )
    return _finish_rows(
        buckets,
        min_stations=min_stations,
        source=source,
        granularity="daily",
    )


def aggregate_daily_snapshot(
    path: Path,
    *,
    snapshot_date: date,
    target_department: str | None = None,
    min_stations: int | None = None,
    source: str = "prix-carburants.gouv.fr (flux J-1)",
) -> list[dict]:
    """Agrège le flux quotidien J-1 : un prix courant par station."""
    target_department = target_department or config.FUEL_DEPARTMENT
    min_stations = min_stations or config.FUEL_STATION_MIN
    buckets: dict[tuple[date, str, str], array] = defaultdict(lambda: array("f"))
    stations = 0

    for cp, raw_events in _iter_stations_from_zip(path):
        stations += 1
        dept = department_from_postal_code(cp)
        latest: dict[str, float] = {}
        for name in (GAZOL, ESSENCE_E10, ESSENCE_SP95):
            events = _latest_by_day(raw_events.get(name, []))
            if events:
                latest[name] = events[-1][1]
        _append_station_day(
            buckets,
            snapshot_date,
            dept,
            latest.get(GAZOL),
            latest.get(ESSENCE_E10) or latest.get(ESSENCE_SP95),
            target_department,
        )

    logger.info("Flux carburants : %s stations lues pour le %s", stations, snapshot_date)
    return _finish_rows(
        buckets,
        min_stations=min_stations,
        source=source,
        granularity="daily",
    )


def snapshot_date_from_archive(path: Path) -> date | None:
    """Extrait la date du nom de fichier interne (PrixCarburants_quotidien_AAAAMMJJ)."""
    try:
        with zipfile.ZipFile(path) as archive:
            for name in archive.namelist():
                match = re.search(r"(20\d{6})", name)
                if match:
                    return datetime.strptime(match.group(1), "%Y%m%d").date()
    except (OSError, zipfile.BadZipFile):
        return None
    return None


def download_daily_snapshot(destination: Path) -> date:
    """Télécharge le flux J-1 et renvoie la date réelle du fichier."""
    from .. import http

    http.download(
        config.FUEL_DAILY_URL,
        destination,
        max_age_hours=config.FUEL_DAILY_CACHE_HOURS,
    )
    return snapshot_date_from_archive(destination) or (date.today() - timedelta(days=1))


def download_annual_archive(year: int, destination: Path) -> Path:
    from .. import http

    url = config.FUEL_ANNUAL_URL.format(year=year)
    # Une archive d'année révolue ne change qu'exceptionnellement ; l'année en
    # cours est rafraîchie plus souvent.
    max_age = config.FUEL_ARCHIVE_CACHE_HOURS if year >= date.today().year else 24 * 30
    return http.download(url, destination, max_age_hours=max_age)
