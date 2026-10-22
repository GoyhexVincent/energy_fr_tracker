"""Imports annuels de gaz et de produits pétroliers par pays (Eurostat).

Eurostat publie des données annuelles, avec un décalage de plusieurs mois.
Ce n'est donc pas un flux temps réel : c'est la meilleure source ouverte
gratuite pour la répartition par pays d'origine. Les flux physiques de gaz
au jour le jour ne sont pas publics ; les flux pétroliers nécessitent des
données commerciales de suivi de cargaisons.
"""

from __future__ import annotations

import logging
from typing import Any

from .. import config, http

logger = logging.getLogger(__name__)

COUNTRY_FR = {
    "BE": "Belgique", "BG": "Bulgarie", "CZ": "Tchéquie", "DK": "Danemark",
    "DE": "Allemagne", "EE": "Estonie", "IE": "Irlande", "EL": "Grèce",
    "ES": "Espagne", "FR": "France", "HR": "Croatie", "IT": "Italie",
    "CY": "Chypre", "LV": "Lettonie", "LT": "Lituanie", "LU": "Luxembourg",
    "HU": "Hongrie", "MT": "Malte", "NL": "Pays-Bas", "AT": "Autriche",
    "PL": "Pologne", "PT": "Portugal", "RO": "Roumanie", "SI": "Slovénie",
    "SK": "Slovaquie", "FI": "Finlande", "SE": "Suède", "IS": "Islande",
    "NO": "Norvège", "CH": "Suisse", "UK": "Royaume-Uni", "GB": "Royaume-Uni",
    "RU": "Russie", "US": "États-Unis", "DZ": "Algérie", "KZ": "Kazakhstan",
    "NG": "Nigeria", "SA": "Arabie saoudite", "QA": "Qatar",
    "AE": "Émirats arabes unis", "IQ": "Irak", "LY": "Libye",
    "AZ": "Azerbaïdjan", "TM": "Turkménistan", "EG": "Égypte",
    "AO": "Angola", "CM": "Cameroun", "CG": "Congo", "GA": "Gabon",
    "GQ": "Guinée équatoriale", "BR": "Brésil", "CA": "Canada",
    "MX": "Mexique", "VE": "Venezuela", "CO": "Colombie", "AR": "Argentine",
    "OM": "Oman", "KW": "Koweït", "TR": "Turquie", "UA": "Ukraine",
    "BY": "Biélorussie", "TN": "Tunisie", "MA": "Maroc", "IN": "Inde",
    "CN": "Chine", "SG": "Singapour", "KR": "Corée du Sud", "JP": "Japon",
    "MY": "Malaisie", "ID": "Indonésie", "AU": "Australie",
    "ZA": "Afrique du Sud", "TOTAL": "Total", "NSP": "Non spécifié",
    "EUR_OTH": "Autres pays européens", "EX_SU_OTH": "Autres ex-URSS",
}

PRODUCTS = {
    "gas": {
        "url": config.EUROSTAT_GAS_URL,
        "siec": "G3000",
        "unit": "TJ_GCV",
        "label": "Gaz naturel",
        "normalized_unit": "TWh",
        "divisor": 3600.0,  # TJ -> GWh, puis /1000 pour TWh
    },
    "oil_total": {
        "url": config.EUROSTAT_OIL_URL,
        "siec": "O4000",
        "unit": "THS_T",
        "label": "Produits pétroliers",
        "normalized_unit": "Mt",
        "divisor": 1000.0,  # milliers de tonnes -> Mt
    },
}


def _decode_jsonstat(document: dict[str, Any]) -> list[dict[str, Any]]:
    """Décode le format JSON-stat 2.0 utilisé par Eurostat."""
    dimensions = document.get("id") or []
    sizes = document.get("size") or []
    if not dimensions or not sizes:
        return []
    categories = {
        dim: (document.get("dimension", {}).get(dim, {}).get("category", {}) or {})
        for dim in dimensions
    }
    inverse = {
        dim: {index: code for code, index in (categories[dim].get("index") or {}).items()}
        for dim in dimensions
    }
    rows: list[dict[str, Any]] = []
    for flat, value in (document.get("value") or {}).items():
        if value is None:
            continue
        try:
            index = int(flat)
        except (TypeError, ValueError):
            continue
        coords: list[int] = []
        for size in reversed(sizes):
            coords.append(index % size)
            index //= size
        coords.reverse()
        row = {dim: inverse[dim].get(pos) for dim, pos in zip(dimensions, coords)}
        row["value"] = value
        rows.append(row)
    return rows


def parse_imports(document: dict[str, Any], product: str) -> list[dict]:
    spec = PRODUCTS[product]
    partner_labels = (
        document.get("dimension", {}).get("partner", {}).get("category", {}).get("label", {})
    )
    rows: list[dict] = []
    for item in _decode_jsonstat(document):
        if item.get("siec") != spec["siec"] or item.get("unit") != spec["unit"]:
            continue
        partner = item.get("partner")
        year = item.get("time")
        value = item.get("value")
        if not partner or not year:
            continue
        try:
            quantity = float(value) / spec["divisor"]
            year_int = int(str(year)[:4])
        except (TypeError, ValueError):
            continue
        if quantity <= 0:
            continue
        rows.append(
            {
                "year": year_int,
                "product": product,
                "partner_code": partner,
                "partner_name": COUNTRY_FR.get(partner, partner_labels.get(partner, partner)),
                "quantity": round(quantity, 4),
                "unit": spec["normalized_unit"],
                "source": f"Eurostat ({spec['url'].rsplit('/', 1)[-1]})",
            }
        )
    return rows


def fetch_imports(start_year: int | None = None) -> list[dict]:
    start_year = start_year or config.IMPORTS_START_YEAR
    rows: list[dict] = []
    failures: list[str] = []
    for product, spec in PRODUCTS.items():
        try:
            document = http.get_json(
                spec["url"],
                params={
                    "format": "JSON",
                    "lang": "EN",
                    "geo": "FR",
                    "sinceTimePeriod": start_year,
                    "siec": spec["siec"],
                    "unit": spec["unit"],
                },
                timeout=90,
            )
            product_rows = parse_imports(document, product)
            rows.extend(product_rows)
            logger.info(
                "Imports %s : %s lignes, années %s",
                product,
                len(product_rows),
                sorted({row["year"] for row in product_rows}),
            )
        except Exception as exc:
            logger.warning("Imports %s indisponibles : %s", product, exc)
            failures.append(f"{product}: {exc}")
    if failures and not rows:
        raise RuntimeError("; ".join(failures))
    return rows
