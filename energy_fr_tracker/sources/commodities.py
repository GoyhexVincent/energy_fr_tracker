"""Marchés de l'énergie : day-ahead français et matières premières."""

from __future__ import annotations

import logging
import time
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from .. import assets, config, http

logger = logging.getLogger(__name__)

PARIS = ZoneInfo("Europe/Paris")


def _safe_float(value) -> float | None:
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def parse_yahoo_chart(payload: dict, ticker: str) -> list[dict]:
    """Transforme une réponse Yahoo chart en lignes quotidiennes."""
    result = (payload.get("chart") or {}).get("result") or []
    if not result:
        return []
    chart = result[0]
    timestamps = chart.get("timestamp") or []
    indicators = chart.get("indicators") or {}
    quotes = (indicators.get("quote") or [{}])[0]
    closes = quotes.get("close") or []
    adjusted = ((indicators.get("adjclose") or [{}])[0]).get("adjclose") or []
    currency = (chart.get("meta") or {}).get("currency") or "USD"
    rows: list[dict] = []
    for index, stamp in enumerate(timestamps):
        close = _safe_float(closes[index] if index < len(closes) else None)
        adj = _safe_float(adjusted[index] if index < len(adjusted) else None) or close
        if close is None or adj is None:
            continue
        try:
            day = datetime.fromtimestamp(int(stamp), tz=timezone.utc).date()
        except (ValueError, OSError):
            continue
        rows.append(
            {
                "ticker": ticker,
                "trade_date": day,
                "close": close,
                "adj_close": adj,
                "currency": currency,
            }
        )
    # Yahoo peut renvoyer plusieurs points pour une même séance (rare).
    by_day = {row["trade_date"]: row for row in rows}
    return [by_day[day] for day in sorted(by_day)]


def fetch_yahoo_series(symbol: str, *, range_: str = "5y") -> tuple[list[dict], dict]:
    last_error: Exception | None = None
    for base in (config.YAHOO_CHART_URL, config.YAHOO_CHART_FALLBACK_URL):
        url = base.format(symbol=symbol)
        try:
            payload = http.get_json(
                url,
                params={"range": range_, "interval": "1d", "events": "div,splits"},
                headers={"Accept": "application/json"},
            )
            result = (payload.get("chart") or {}).get("result") or []
            if not result:
                raise ValueError("réponse Yahoo vide")
            return parse_yahoo_chart(payload, symbol), result[0].get("meta") or {}
        except Exception as exc:
            last_error = exc
            logger.warning("Yahoo %s indisponible sur %s : %s", symbol, base, exc)
            time.sleep(config.HTTP_DELAY)
    raise RuntimeError(f"Yahoo {symbol} : {last_error}")


def fetch_commodities(years: int | None = None) -> list[dict]:
    years = years or config.COMMODITY_YEARS
    rows: list[dict] = []
    failures: list[str] = []
    for item in assets.COMMODITIES:
        try:
            series, _meta = fetch_yahoo_series(item.yahoo_symbol or "", range_=f"{years}y")
            for row in series:
                rows.append(
                    {
                        "price_date": row["trade_date"],
                        "symbol": item.symbol,
                        "name": item.name,
                        "price": row["close"],
                        "unit": item.unit,
                        "currency": item.currency,
                        "source": item.source,
                    }
                )
            logger.info("Marché %s : %s séances", item.symbol, len(series))
        except Exception as exc:
            logger.warning("Marché %s en échec : %s", item.symbol, exc)
            failures.append(f"{item.symbol}: {exc}")
        time.sleep(config.HTTP_DELAY)
    if failures and not rows:
        raise RuntimeError("; ".join(failures))
    return rows


def parse_energy_charts_prices(payload: dict, years: int) -> list[dict]:
    """Agrège les prix horaires day-ahead en moyenne journalière (heure de Paris)."""
    seconds = payload.get("unix_seconds") or []
    prices = payload.get("price") or []
    daily: dict[date, list[float]] = defaultdict(list)
    for stamp, value in zip(seconds, prices):
        price = _safe_float(value)
        if price is None:
            continue
        try:
            day = datetime.fromtimestamp(int(stamp), tz=timezone.utc).astimezone(PARIS).date()
        except (ValueError, OSError):
            continue
        daily[day].append(price)
    rows: list[dict] = []
    for day in sorted(daily):
        values = daily[day]
        if len(values) < 12:
            continue
        rows.append(
            {
                "price_date": day,
                "symbol": "POWER_FR",
                "name": "Électricité France day-ahead",
                "price": sum(values) / len(values),
                "unit": "EUR/MWh",
                "currency": "EUR",
                "source": "Energy-Charts / Bundesnetzagentur",
            }
        )
    return rows


def _series_label(series: dict) -> str:
    """Extrait un nom lisible depuis les différents formats Energy-Charts."""
    name = series.get("name")
    if isinstance(name, str):
        return name
    if isinstance(name, list) and name:
        name = name[0]
    if isinstance(name, dict):
        return str(name.get("en") or name.get("fr") or name.get("de") or "")
    return ""


def parse_energy_charts_static_prices(
    payload: list[dict],
    *,
    start: date | None = None,
    end: date | None = None,
) -> list[dict]:
    """Agrège les prix day-ahead des fichiers statiques Energy-Charts.

    Les fichiers annuels ``year_AAAA.json`` contiennent une série par marché et
    un axe temporel en millisecondes UTC. Les points futurs (``null``) sont
    ignorés.
    """
    if not isinstance(payload, list) or not payload:
        return []
    x_axis = next(
        (series.get("xAxisValues") for series in payload if series.get("xAxisValues")),
        None,
    )
    price_series = next(
        (
            series
            for series in payload
            if "day ahead" in _series_label(series).lower()
            and "(fr)" in _series_label(series).lower()
        ),
        None,
    )
    if not x_axis or price_series is None:
        return []
    prices = price_series.get("data") or []
    daily: dict[date, list[float]] = defaultdict(list)
    for stamp, value in zip(x_axis, prices):
        price = _safe_float(value)
        if price is None:
            continue
        try:
            day = datetime.fromtimestamp(int(stamp) / 1000, tz=timezone.utc).astimezone(PARIS).date()
        except (TypeError, ValueError, OSError):
            continue
        if start is not None and day < start:
            continue
        if end is not None and day > end:
            continue
        daily[day].append(price)
    rows: list[dict] = []
    for day in sorted(daily):
        values = daily[day]
        if len(values) < 12:
            continue
        rows.append(
            {
                "price_date": day,
                "symbol": "POWER_FR",
                "name": "Électricité France day-ahead",
                "price": sum(values) / len(values),
                "unit": "EUR/MWh",
                "currency": "EUR",
                "source": "Energy-Charts / Bundesnetzagentur",
            }
        )
    return rows


def fetch_power_prices_static(start: date, end: date) -> list[dict]:
    """Repli sur les fichiers annuels statiques quand l'API est indisponible."""
    rows: list[dict] = []
    failures: list[str] = []
    for year in range(start.year, end.year + 1):
        url = config.ENERGY_CHARTS_STATIC_PRICE_URL.format(year=year)
        try:
            payload = http.get_json(url)
            rows.extend(
                parse_energy_charts_static_prices(payload, start=start, end=end)
            )
        except Exception as exc:
            logger.warning("Fichier statique Energy-Charts %s indisponible : %s", year, exc)
            failures.append(f"{year}: {exc}")
    if failures and not rows:
        raise RuntimeError("; ".join(failures))
    return rows


def fetch_power_prices(years: int | None = None) -> list[dict]:
    years = years or config.COMMODITY_YEARS
    end = date.today()
    start = end - timedelta(days=365 * years + 10)
    try:
        payload = http.get_json(
            config.ENERGY_CHARTS_PRICE_URL,
            params={"bzn": "FR", "start": start.isoformat(), "end": end.isoformat()},
        )
        rows = parse_energy_charts_prices(payload, years)
        if rows:
            logger.info("Prix day-ahead France : %s jours", len(rows))
            return rows
    except Exception as exc:
        logger.warning(
            "API Energy-Charts indisponible (%s), repli sur les fichiers statiques", exc
        )
    rows = fetch_power_prices_static(start, end)
    if not rows:
        raise RuntimeError("Prix day-ahead France indisponible (API et fichiers statiques).")
    logger.info("Prix day-ahead France : %s jours (fichiers statiques)", len(rows))
    return rows


def fetch_all_commodities_detailed(
    years: int | None = None,
) -> tuple[list[dict], list[str]]:
    """Récupère les marchés et le day-ahead, et renvoie aussi les échecs."""
    rows: list[dict] = []
    failures: list[str] = []
    try:
        rows.extend(fetch_commodities(years))
    except Exception as exc:
        logger.warning("Matières premières indisponibles : %s", exc)
        failures.append(str(exc))
    try:
        rows.extend(fetch_power_prices(years))
    except Exception as exc:
        logger.warning("Prix day-ahead indisponible : %s", exc)
        failures.append(str(exc))
    return rows, failures


def fetch_all_commodities(years: int | None = None) -> list[dict]:
    """Récupère les marchés et le day-ahead, sans dépendance entre les deux."""
    rows, failures = fetch_all_commodities_detailed(years)
    if not rows:
        raise RuntimeError("; ".join(failures))
    return rows
