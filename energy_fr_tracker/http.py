"""Petit client HTTP partagé : retries, timeouts, User-Agent, cache de fichiers."""

from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Any

import requests

from . import config

logger = logging.getLogger(__name__)

RETRY_STATUS = {408, 425, 429, 500, 502, 503, 504}


class HttpError(RuntimeError):
    """Erreur HTTP ou réseau après épuisement des tentatives."""


def _headers(extra: dict[str, str] | None = None) -> dict[str, str]:
    headers = {
        "User-Agent": config.USER_AGENT,
        "Accept": "*/*",
    }
    if extra:
        headers.update(extra)
    return headers


def get(
    url: str,
    *,
    params: dict[str, Any] | None = None,
    timeout: int | None = None,
    retries: int | None = None,
    headers: dict[str, str] | None = None,
    stream: bool = False,
) -> requests.Response:
    """GET avec retries exponentiels et messages d'erreur lisibles."""
    attempts = max(1, retries if retries is not None else config.HTTP_RETRIES)
    last_error: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            response = requests.get(
                url,
                params=params,
                headers=_headers(headers),
                timeout=timeout or config.HTTP_TIMEOUT,
                stream=stream,
                allow_redirects=True,
            )
            if response.status_code in RETRY_STATUS and attempt < attempts:
                logger.warning(
                    "HTTP %s sur %s (tentative %s/%s), nouvel essai…",
                    response.status_code,
                    url,
                    attempt,
                    attempts,
                )
                response.close()
                time.sleep(min(8.0, 1.5 * (2 ** (attempt - 1))))
                continue
            response.raise_for_status()
            return response
        except requests.RequestException as exc:
            last_error = exc
            status = getattr(getattr(exc, "response", None), "status_code", None)
            if status is not None and status not in RETRY_STATUS and status < 500:
                break
            if attempt < attempts:
                logger.warning(
                    "Échec réseau sur %s (tentative %s/%s) : %s",
                    url,
                    attempt,
                    attempts,
                    exc,
                )
                time.sleep(min(8.0, 1.5 * (2 ** (attempt - 1))))
    raise HttpError(f"Impossible de récupérer {url} : {last_error}")


def get_json(url: str, **kwargs: Any) -> Any:
    response = get(url, **kwargs)
    try:
        return response.json()
    except ValueError as exc:
        raise HttpError(f"Réponse JSON invalide depuis {url}") from exc


def get_bytes(url: str, **kwargs: Any) -> bytes:
    return get(url, **kwargs).content


def download(url: str, destination: Path, *, max_age_hours: float = 0.0) -> Path:
    """Télécharge un fichier, en réutilisant le cache s'il est assez récent."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists() and max_age_hours > 0:
        age_hours = (time.time() - destination.stat().st_mtime) / 3600.0
        if age_hours <= max_age_hours:
            logger.info("Cache utilisé : %s (%.1f h)", destination.name, age_hours)
            return destination

    response = get(url, stream=True, timeout=max(config.HTTP_TIMEOUT, 120))
    tmp = destination.with_suffix(destination.suffix + ".part")
    with tmp.open("wb") as handle:
        for chunk in response.iter_content(chunk_size=1024 * 1024):
            if chunk:
                handle.write(chunk)
    tmp.replace(destination)
    return destination
