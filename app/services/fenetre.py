"""Fenêtres temporelles : QR d'une demi-journée (conception 5.1), signature assistée, évaluation (M43).

Fenêtre : [début, début + 60 min + tolérance[. Le début est l'heure murale Europe/Paris de la
demi-journée (`fold=0` : heure ambiguë -> première occurrence ; heure inexistante -> décalage d'avant
le changement), converti en UTC. Seule définition de la fenêtre : affichage et contrôle serveur.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, datetime, time, timedelta, timezone

from app.horloge import FUSEAU
from app.modeles.demi_journees import DemiJournee
from app.modeles.evaluations import Evaluation
from app.modeles.formations import Formation

DUREE_QR = timedelta(minutes=60)
TOLERANCE_MAX_MINUTES = 30


def _debut_utc(jour: date | str, heure_debut: str) -> datetime:
    if isinstance(jour, str):
        jour = date.fromisoformat(jour)
    heures, minutes = heure_debut.split(":")
    mural = datetime.combine(jour, time(int(heures), int(minutes)), tzinfo=FUSEAU)  # fold=0 par défaut
    return mural.astimezone(timezone.utc)


def fenetre_qr(jour: date | str, heure_debut: str, tolerance_minutes: int) -> tuple[datetime, datetime]:
    """(début, fin) en UTC. Tolérance hors 0-30 (ou non entière) : `ValueError` (défense en profondeur)."""
    if (
        not isinstance(tolerance_minutes, int)
        or isinstance(tolerance_minutes, bool)
        or not 0 <= tolerance_minutes <= TOLERANCE_MAX_MINUTES
    ):
        raise ValueError("La tolérance du QR doit être un entier entre 0 et 30 minutes.")
    debut = _debut_utc(jour, heure_debut)
    return debut, debut + DUREE_QR + timedelta(minutes=tolerance_minutes)


def qr_ouvert(jour: date | str, heure_debut: str, tolerance_minutes: int, maintenant: datetime) -> bool:
    """Vrai sur [début, fin[ ; `maintenant` doit porter un fuseau."""
    if maintenant.tzinfo is None:
        raise ValueError("L'instant comparé doit porter un fuseau horaire.")
    debut, fin = fenetre_qr(jour, heure_debut, tolerance_minutes)
    return debut <= maintenant < fin


def _jour(valeur: date | str) -> date:
    return date.fromisoformat(valeur) if isinstance(valeur, str) else valeur


def plage_assistee(jour: date | str, heure_debut: str, date_fin: date | str) -> tuple[datetime, datetime]:
    """(début, fin) en UTC de la signature assistée : [début de la demi-journée, lendemain de `date_fin` 00:00 Paris[.

    Même `_debut_utc` que la fenêtre QR. Minuit existe toujours à Paris (les changements d'heure ont lieu la nuit,
    à 2 h ou 3 h).
    """
    lendemain = _jour(date_fin) + timedelta(days=1)
    fin = datetime.combine(lendemain, time(0, 0), tzinfo=FUSEAU).astimezone(timezone.utc)
    return _debut_utc(jour, heure_debut), fin


def plage_assistee_ouverte(
    jour: date | str, heure_debut: str, date_fin: date | str, maintenant: datetime
) -> bool:
    """Vrai sur [début, lendemain de `date_fin` 00:00[ ; `maintenant` doit porter un fuseau."""
    if maintenant.tzinfo is None:
        raise ValueError("L'instant comparé doit porter un fuseau horaire.")
    debut, fin = plage_assistee(jour, heure_debut, date_fin)
    return debut <= maintenant < fin


def derniere_demi_journee(demi_journees: Iterable[DemiJournee]) -> DemiJournee | None:
    """Celle dont le début est le plus tardif (même `_debut_utc`) ; `None` s'il n'y en a aucune."""
    return max(demi_journees, key=lambda d: _debut_utc(d.date, d.heure_debut), default=None)


def evaluation_ouverte(
    evaluation: Evaluation | None,
    formation: Formation,
    derniere_demi_journee: DemiJournee | None,
    maintenant: datetime,
) -> bool:
    """Évaluation préparée, non close, et `maintenant` dans [début de la dernière demi-journée, lendemain de `date_fin` 00:00[.

    Mêmes bornes que `plage_assistee` (M43) ; `maintenant` doit porter un fuseau.
    """
    if maintenant.tzinfo is None:
        raise ValueError("L'instant comparé doit porter un fuseau horaire.")
    if evaluation is None or evaluation.close_le is not None or derniere_demi_journee is None:
        return False
    debut, fin = plage_assistee(derniere_demi_journee.date, derniere_demi_journee.heure_debut, formation.date_fin)
    return debut <= maintenant < fin
