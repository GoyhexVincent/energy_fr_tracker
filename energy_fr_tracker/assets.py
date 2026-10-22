"""Référentiels suivis par le tracker."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class EquityAsset:
    ticker: str
    yahoo_symbol: str
    name: str
    country: str
    segment: str
    currency: str
    is_listed: bool = True
    display_order: int = 1000
    metadata: dict = field(default_factory=dict)


EQUITIES: tuple[EquityAsset, ...] = (
    EquityAsset("ENGI", "ENGI.PA", "Engie", "France", "Services publics / gaz", "EUR", display_order=10),
    EquityAsset("TTE", "TTE.PA", "TotalEnergies", "France", "Pétrole et gaz intégrés", "EUR", display_order=20),
    EquityAsset("VIE", "VIE.PA", "Veolia Environnement", "France", "Eau, déchets, énergie", "EUR", display_order=30),
    EquityAsset(
        "EDF",
        "EDF.PA",
        "EDF",
        "France",
        "Électricité / nucléaire",
        "EUR",
        is_listed=False,
        display_order=40,
        metadata={
            "note": "EDF a été retiré de la cote en juin 2023 (renationalisation). "
                    "Aucun cours coté n'est disponible depuis ; l'entreprise reste "
                    "suivie via le parc nucléaire et les prix de l'électricité."
        },
    ),
    EquityAsset("ENEL", "ENEL.MI", "Enel", "Italie", "Services publics / électricité", "EUR", display_order=50),
    EquityAsset("IBE", "IBE.MC", "Iberdrola", "Espagne", "Services publics / renouvelables", "EUR", display_order=60),
    EquityAsset("RWE", "RWE.DE", "RWE", "Allemagne", "Services publics / électricité", "EUR", display_order=70),
    EquityAsset("EOAN", "EOAN.DE", "E.ON", "Allemagne", "Services publics / réseaux", "EUR", display_order=80),
    EquityAsset("SHEL", "SHEL.L", "Shell", "Royaume-Uni", "Pétrole et gaz intégrés", "GBP", display_order=90),
    EquityAsset("BP", "BP.L", "BP", "Royaume-Uni", "Pétrole et gaz intégrés", "GBP", display_order=100),
    EquityAsset("EQNR", "EQNR.OL", "Equinor", "Norvège", "Pétrole et gaz intégrés", "NOK", display_order=110),
    EquityAsset("ORSTED", "ORSTED.CO", "Ørsted", "Danemark", "Éolien / renouvelables", "DKK", display_order=120),
    EquityAsset("FCHI", "^FCHI", "CAC 40", "France", "Indice de marché", "EUR", display_order=200),
)

EQUITY_BY_TICKER = {asset.ticker: asset for asset in EQUITIES}


@dataclass(frozen=True)
class Commodity:
    symbol: str
    name: str
    yahoo_symbol: str | None
    unit: str
    currency: str
    source: str


COMMODITIES: tuple[Commodity, ...] = (
    Commodity("BRENT", "Brent (dernier contrat)", "BZ=F", "USD/baril", "USD", "Yahoo Finance / ICE"),
    Commodity("WTI", "WTI (dernier contrat)", "CL=F", "USD/baril", "USD", "Yahoo Finance / NYMEX"),
    Commodity("TTF", "Gaz TTF (dernier contrat)", "TTF=F", "EUR/MWh", "EUR", "Yahoo Finance / ICE Endex"),
    Commodity("HENRY_HUB", "Gaz Henry Hub (dernier contrat)", "NG=F", "USD/MMBtu", "USD", "Yahoo Finance / NYMEX"),
)

COMMODITY_BY_SYMBOL = {item.symbol: item for item in COMMODITIES}
