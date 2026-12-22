"""Horloge injectable : toute logique dépendant de l'heure passe par ce module.

Les dates métier sont en heure murale Europe/Paris ; les horodatages sont des
secondes Unix UTC. En test, `definir_source` remplace l'horloge système.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

FUSEAU = ZoneInfo("Europe/Paris")  # constante métier, non configurable

_source: Callable[[], datetime] | None = None


def definir_source(source: Callable[[], datetime] | None) -> None:
    """Remplace l'horloge (tests) ; `None` rétablit l'horloge système."""
    global _source
    _source = source


def maintenant() -> datetime:
    """Instant courant, avec fuseau UTC."""
    instant = _source() if _source is not None else datetime.now(timezone.utc)
    if instant.tzinfo is None:
        raise ValueError("L'horloge doit fournir un instant avec fuseau horaire.")
    return instant.astimezone(timezone.utc)


def maintenant_paris() -> datetime:
    return maintenant().astimezone(FUSEAU)


def horodatage() -> int:
    """Secondes Unix UTC de l'instant courant."""
    return int(maintenant().timestamp())


def aujourd_hui() -> date:
    """Date du jour en Europe/Paris."""
    return maintenant_paris().date()


def vers_paris(horodatage_utc: int) -> datetime:
    """Convertit des secondes Unix UTC en datetime Europe/Paris."""
    return datetime.fromtimestamp(horodatage_utc, tz=timezone.utc).astimezone(FUSEAU)
