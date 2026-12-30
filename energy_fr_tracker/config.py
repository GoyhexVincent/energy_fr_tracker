"""Configuration du Energy FR Tracker.

Toute la configuration passe par des variables d'environnement. Un fichier
``.env`` à la racine du dépôt est chargé automatiquement s'il existe ; il est
ignoré par Git. Aucun secret n'est présent dans le code.

Les noms de variables reprennent volontairement les conventions de
``Agentic_finance`` (PGHOST, PGPORT, PGDATABASE, PGUSER, PGPASSWORD), afin de
pouvoir réutiliser les mêmes credentials Jenkins/Grafana.
"""

from __future__ import annotations

import os
import re
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SQL_DIR = ROOT / "sql"
SCHEMA_FILE = SQL_DIR / "10_schema.sql"
CACHE_DIR = ROOT / ".cache"
DATA_DIR = ROOT / "data"


def _load_dotenv() -> None:
    """Charge .env sans écraser les variables déjà définies."""
    path = ROOT / ".env"
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key:
            os.environ.setdefault(key, value)


_load_dotenv()


def _str(name: str, default: str) -> str:
    value = os.getenv(name)
    return default if value is None or not value.strip() else value.strip()


def _int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise SystemExit(f"ERROR : {name} doit être un entier (reçu : {raw!r}).") from exc


def _float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return float(raw)
    except ValueError as exc:
        raise SystemExit(f"ERROR : {name} doit être un nombre (reçu : {raw!r}).") from exc


def _bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in ("1", "true", "yes", "oui", "on")


def _iso_date(name: str, default: date) -> date:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return date.fromisoformat(raw.strip())
    except ValueError as exc:
        raise SystemExit(
            f"ERROR : {name} doit être une date ISO (AAAA-MM-JJ), reçu : {raw!r}."
        ) from exc


DB_CONFIG = {
    "host": _str("PGHOST", "localhost"),
    "port": _int("PGPORT", 5432),
    "dbname": _str("PGDATABASE", "energy_db"),
    "user": _str("PGUSER", "energy"),
    "password": os.getenv("PGPASSWORD") or None,
}

SCHEMA = _str("ENERGY_SCHEMA", "energy")
if not re.fullmatch(r"[a-z_][a-z0-9_]*", SCHEMA):
    raise SystemExit(f"ERROR : ENERGY_SCHEMA invalide : {SCHEMA!r}")

START_DATE = _iso_date("ENERGY_START_DATE", date(2021, 1, 1))
END_DATE = _iso_date("ENERGY_END_DATE", date.today())

# Garde-fou anti-déclenchement excessif. 0 = désactivé.
MIN_IMPORT_INTERVAL_HOURS = _float("ENERGY_MIN_IMPORT_INTERVAL_HOURS", 6.0)
FORCE_IMPORT = _bool("ENERGY_FORCE_IMPORT", False)

HTTP_TIMEOUT = _int("ENERGY_HTTP_TIMEOUT", 45)
HTTP_RETRIES = _int("ENERGY_HTTP_RETRIES", 3)
HTTP_DELAY = _float("ENERGY_HTTP_DELAY", 0.35)
USER_AGENT = _str(
    "ENERGY_USER_AGENT",
    "Energy-FR-Tracker/0.1 (+https://github.com/GoyhexVincent/energy_fr_tracker)",
)

# Carburants
FUEL_DEPARTMENT = _str("ENERGY_FUEL_DEPARTMENT", "94")
FUEL_DEPARTMENT_NAME = _str("ENERGY_FUEL_DEPARTMENT_NAME", "Val-de-Marne")
FUEL_HISTORY_YEARS = _str("ENERGY_FUEL_HISTORY_YEARS", "")
FUEL_STATION_MIN = _int("ENERGY_FUEL_STATION_MIN", 40)
FUEL_PRICE_MAX_AGE_DAYS = _int("ENERGY_FUEL_PRICE_MAX_AGE_DAYS", 30)
FUEL_DAILY_URL = _str(
    "ENERGY_FUEL_DAILY_URL", "https://donnees.roulez-eco.fr/opendata/jour"
)
FUEL_ANNUAL_URL = _str(
    "ENERGY_FUEL_ANNUAL_URL", "https://donnees.roulez-eco.fr/opendata/annee/{year}"
)
FUEL_ARCHIVE_CACHE_HOURS = _float("ENERGY_FUEL_ARCHIVE_CACHE_HOURS", 12.0)
FUEL_DAILY_CACHE_HOURS = _float("ENERGY_FUEL_DAILY_CACHE_HOURS", 1.0)

# Fioul domestique
FIOULMARKET_ENABLED = _bool("ENERGY_FIOULMARKET_ENABLED", True)
FIOULMARKET_NATIONAL_URL = _str(
    "ENERGY_FIOULMARKET_NATIONAL_URL", "https://www.fioulmarket.fr/prix-fioul"
)
FIOULMARKET_DEPARTMENT_URL = _str(
    "ENERGY_FIOULMARKET_DEPARTMENT_URL",
    "https://www.fioulmarket.fr/prix-du-fioul-val-de-marne",
)
FIOULMARKET_CHART_URL = _str(
    "ENERGY_FIOULMARKET_CHART_URL",
    "https://www.fioulmarket.fr/chart-price/{location}/{id}",
)

# Électricité / parc
ECO2MIX_URL = _str(
    "ENERGY_ECO2MIX_URL",
    "https://odre.opendatasoft.com/api/explore/v2.1/catalog/datasets/"
    "eco2mix-national-tr/records",
)
POWER_DAYS = _int("ENERGY_POWER_DAYS", 7)
NUCLEAR_FLEET_URL = _str(
    "ENERGY_NUCLEAR_FLEET_URL",
    "https://opendata.edf.fr/data-fair/api/v1/datasets/"
    "centrales-de-production-nucleaire-edf/convert",
)

# Marchés
ENERGY_CHARTS_PRICE_URL = _str(
    "ENERGY_CHARTS_PRICE_URL", "https://api.energy-charts.info/price"
)
ENERGY_CHARTS_STATIC_PRICE_URL = _str(
    "ENERGY_CHARTS_STATIC_PRICE_URL",
    "https://www.energy-charts.info/charts/price_spot_market/data/fr/year_{year}.json",
)
YAHOO_CHART_URL = _str(
    "ENERGY_YAHOO_CHART_URL",
    "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}",
)
YAHOO_CHART_FALLBACK_URL = _str(
    "ENERGY_YAHOO_CHART_FALLBACK_URL",
    "https://query2.finance.yahoo.com/v8/finance/chart/{symbol}",
)
COMMODITY_YEARS = _int("ENERGY_COMMODITY_YEARS", 5)
EQUITY_YEARS = _int("ENERGY_EQUITY_YEARS", 5)

# Imports annuels gaz / pétrole (Eurostat)
EUROSTAT_GAS_URL = _str(
    "ENERGY_EUROSTAT_GAS_URL",
    "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/nrg_ti_gas",
)
EUROSTAT_OIL_URL = _str(
    "ENERGY_EUROSTAT_OIL_URL",
    "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/nrg_ti_oil",
)
IMPORTS_START_YEAR = _int("ENERGY_IMPORTS_START_YEAR", 2021)

MAX_FUEL_AGE_DAYS = _float("MAX_FUEL_AGE_DAYS", 5.0)
MAX_FUEL_OIL_AGE_DAYS = _float("MAX_FUEL_OIL_AGE_DAYS", 10.0)
MAX_MARKET_AGE_DAYS = _float("MAX_MARKET_AGE_DAYS", 7.0)
MAX_POWER_AGE_DAYS = _float("MAX_POWER_AGE_DAYS", 2.0)
MAX_IMPORT_AGE_HOURS = _float("MAX_IMPORT_AGE_HOURS", 36.0)
FRESHNESS_THRESHOLDS = {
    "Prix carburants": MAX_FUEL_AGE_DAYS,
    "Fioul domestique": MAX_FUEL_OIL_AGE_DAYS,
    "Électricité day-ahead": MAX_MARKET_AGE_DAYS,
    "Brent / TTF": MAX_MARKET_AGE_DAYS,
    "Actions énergie": MAX_MARKET_AGE_DAYS,
    "Mix électrique": MAX_POWER_AGE_DAYS,
    "Imports gaz / pétrole": 1200.0,
}

LOG_LEVEL = _str("ENERGY_LOG_LEVEL", "INFO").upper()


def require_remote_password() -> None:
    """Sur une base distante, impose un mot de passe explicite."""
    if DB_CONFIG["password"]:
        return
    host = str(DB_CONFIG["host"])
    if host not in ("localhost", "127.0.0.1", "::1") and not host.startswith("/"):
        raise SystemExit(
            "ERROR : PGPASSWORD n'est pas défini pour une connexion distante "
            f"(PGHOST={host})."
        )


def ensure_cache_dir() -> Path:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    return CACHE_DIR
