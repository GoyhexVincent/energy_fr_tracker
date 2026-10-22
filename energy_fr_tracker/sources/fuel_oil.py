"""Fioul domestique — série Fioulmarket (prix indicatifs, particuliers).

Fioulmarket publie un prix national et un prix par département. La page
``/chart-price/{location}/{id}`` renvoie une série hebdomadaire sur douze mois ;
la page publique contient aussi le prix du jour. On conserve les deux
granularités : le dashboard privilégie le point quotidien quand il existe.

Ce n'est pas une source officielle : les prix sont des moyennes commerciales
indicatives, hors promotions et hors cuve. La méthodologie et l'attribution
sont affichées dans le dashboard.
"""

from __future__ import annotations

import logging
import re
from datetime import date
from typing import Any

from .. import config, http

logger = logging.getLogger(__name__)

SOURCE = "fioulmarket.fr"

DEFAULT_CHART_PATHS = {
    "national": ("country", "1"),
    "department_94": ("department", "94"),
}

CURRENT_PRICE_RE = re.compile(
    r"current-price[^>]*data-orig=[\"']?([0-9]+(?:[.,][0-9]+)?)",
    re.IGNORECASE,
)
FALLBACK_PRICE_RE = re.compile(
    r"de\s*<strong>\s*([0-9][0-9\s.,]*)\s*euros\s*</strong>\s*les\s*1000\s*litres",
    re.IGNORECASE,
)


def parse_chart_payload(payload: dict[str, Any], scope: str) -> list[dict]:
    """Transforme la réponse JSON de Fioulmarket en lignes hebdomadaires."""
    entries = payload.get("fioulmarketPrices") or []
    rows: list[dict] = []
    for entry in entries:
        raw_date = entry.get("dateStart") or entry.get("dateEnd")
        value = entry.get("y")
        if not raw_date or value is None:
            continue
        try:
            price_per_1000 = float(value)
            day = date.fromisoformat(str(raw_date)[:10])
        except (TypeError, ValueError):
            continue
        if not 300 <= price_per_1000 <= 5000:
            continue
        rows.append(
            {
                "price_date": day,
                "scope": scope,
                "price_eur_l": round(price_per_1000 / 1000.0, 4),
                "granularity": "weekly",
                "source": SOURCE,
            }
        )
    return rows


def parse_current_price(html: str) -> float | None:
    """Extrait le prix du jour (€/1000 L) de la page publique."""
    match = CURRENT_PRICE_RE.search(html)
    if not match:
        match = FALLBACK_PRICE_RE.search(html)
    if not match:
        return None
    raw = match.group(1).replace(" ", "").replace(".", "").replace(",", ".")
    try:
        value = float(raw)
    except ValueError:
        return None
    # Le motif de secours contient parfois « 1 890 » ; le premier format est
    # déjà un entier en euros pour 1000 litres.
    return value if 300 <= value <= 5000 else None


def fetch_weekly(scope: str) -> list[dict]:
    location, ident = DEFAULT_CHART_PATHS[scope]
    url = config.FIOULMARKET_CHART_URL.format(location=location, id=ident)
    payload = http.get_json(url, headers={"Accept": "application/json"})
    rows = parse_chart_payload(payload, scope)
    logger.info("Fioul %s : %s points hebdomadaires", scope, len(rows))
    return rows


def fetch_daily(scope: str) -> dict | None:
    """Relève le prix du jour sur la page nationale ou départementale."""
    url = (
        config.FIOULMARKET_NATIONAL_URL
        if scope == "national"
        else config.FIOULMARKET_DEPARTMENT_URL
    )
    response = http.get(url, headers={"Accept": "text/html"})
    value = parse_current_price(response.text)
    if value is None:
        logger.warning("Fioul %s : prix du jour introuvable dans la page", scope)
        return None
    return {
        "price_date": date.today(),
        "scope": scope,
        "price_eur_l": round(value / 1000.0, 4),
        "granularity": "daily",
        "source": SOURCE,
    }


def fetch_all() -> list[dict]:
    """Série complète : hebdomadaire 12 mois + point du jour, pour les 2 zones."""
    rows: list[dict] = []
    for scope in ("national", "department_94"):
        try:
            rows.extend(fetch_weekly(scope))
        except Exception as exc:
            logger.warning("Fioul hebdomadaire %s indisponible : %s", scope, exc)
        try:
            daily = fetch_daily(scope)
            if daily:
                rows.append(daily)
        except Exception as exc:
            logger.warning("Fioul quotidien %s indisponible : %s", scope, exc)
    return rows
