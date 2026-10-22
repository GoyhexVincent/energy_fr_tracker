"""Cours boursiers des entreprises énergétiques via Yahoo Finance."""

from __future__ import annotations

import logging
import time

from .. import assets, config, http
from .commodities import parse_yahoo_chart

logger = logging.getLogger(__name__)


def fetch_equity_assets() -> list[dict]:
    rows = []
    for item in assets.EQUITIES:
        rows.append(
            {
                "ticker": item.ticker,
                "yahoo_symbol": item.yahoo_symbol,
                "name": item.name,
                "country": item.country,
                "segment": item.segment,
                "currency": item.currency,
                "is_listed": item.is_listed,
                "display_order": item.display_order,
                "metadata": item.metadata,
            }
        )
    return rows


def fetch_equity_prices(years: int | None = None) -> list[dict]:
    years = years or config.EQUITY_YEARS
    rows: list[dict] = []
    failures: list[str] = []
    for item in assets.EQUITIES:
        if not item.is_listed:
            continue
        try:
            series, meta = _fetch_one(item.yahoo_symbol, f"{years}y")
            for row in series:
                rows.append(
                    {
                        "ticker": item.ticker,
                        "trade_date": row["trade_date"],
                        "close": row["close"],
                        "adj_close": row["adj_close"],
                        "volume": None,
                        "currency": meta.get("currency") or item.currency,
                    }
                )
            logger.info("Action %s : %s séances", item.ticker, len(series))
        except Exception as exc:
            logger.warning("Action %s en échec : %s", item.ticker, exc)
            failures.append(f"{item.ticker}: {exc}")
        time.sleep(config.HTTP_DELAY)
    if failures and not rows:
        raise RuntimeError("; ".join(failures))
    return rows


def _fetch_one(symbol: str, range_: str):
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
            chart = result[0]
            rows = parse_yahoo_chart(payload, symbol)
            # Le volume n'est pas indispensable au dashboard, mais disponible.
            quote = ((chart.get("indicators") or {}).get("quote") or [{}])[0]
            volumes = quote.get("volume") or []
            timestamps = chart.get("timestamp") or []
            volume_by_day = {}
            from datetime import datetime, timezone

            for index, stamp in enumerate(timestamps):
                if index < len(volumes) and volumes[index] is not None:
                    day = datetime.fromtimestamp(int(stamp), tz=timezone.utc).date()
                    volume_by_day[day] = volumes[index]
            for row in rows:
                row["volume"] = volume_by_day.get(row["trade_date"])
            return rows, chart.get("meta") or {}
        except Exception as exc:
            last_error = exc
            logger.warning("Yahoo %s indisponible : %s", symbol, exc)
            time.sleep(config.HTTP_DELAY)
    raise RuntimeError(str(last_error))
