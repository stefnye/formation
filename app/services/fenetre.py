"""Fenêtres temporelles : QR d'une demi-journée (conception 5.1), signature assistée, évaluation (M43).

Fenêtre : [début, début + 60 min + tolérance[. Le début est l'heure murale Europe/Paris de la
demi-journée (`fold=0` : heure ambiguë -> première occurrence ; heure inexistante -> décalage d'avant
le changement), converti en UTC. Seule définition de la fenêtre : affichage et contrôle serveur.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone

from app.horloge import FUSEAU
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


def _debut_du_jour(jour: date | str) -> datetime:
    """`jour` à 00:00 Paris, en UTC."""
    return datetime.combine(_jour(jour), time(0, 0), tzinfo=FUSEAU).astimezone(timezone.utc)


def _fin_du_jour(jour: date | str) -> datetime:
    """Lendemain de `jour` à 00:00 Paris, en UTC."""
    return _debut_du_jour(_jour(jour) + timedelta(days=1))


def plage_assistee(jour: date | str, heure_debut: str, date_fin: date | str) -> tuple[datetime, datetime]:
    """(début, fin) en UTC de la signature assistée : [début de la demi-journée, lendemain de `date_fin` 00:00 Paris[.

    Même `_debut_utc` que la fenêtre QR. Minuit existe toujours à Paris (les changements d'heure ont lieu la nuit,
    à 2 h ou 3 h).
    """
    return _debut_utc(jour, heure_debut), _fin_du_jour(date_fin)


def plage_assistee_ouverte(
    jour: date | str, heure_debut: str, date_fin: date | str, maintenant: datetime
) -> bool:
    """Vrai sur [début, lendemain de `date_fin` 00:00[ ; `maintenant` doit porter un fuseau."""
    if maintenant.tzinfo is None:
        raise ValueError("L'instant comparé doit porter un fuseau horaire.")
    debut, fin = plage_assistee(jour, heure_debut, date_fin)
    return debut <= maintenant < fin


def evaluation_ouverte(evaluation: Evaluation | None, formation: Formation, maintenant: datetime) -> bool:
    """Évaluation ouverte par le formateur, non close, et `maintenant` dans [`date_debut` 00:00, lendemain de
    `date_fin` 00:00[ (Paris).

    Les bornes suivent les dates courantes de la formation (M43, Q79) : reportée en entier, l'évaluation est vue
    fermée jusqu'au nouveau premier jour, sans nouvelle ouverture. `maintenant` doit porter un fuseau.
    """
    if maintenant.tzinfo is None:
        raise ValueError("L'instant comparé doit porter un fuseau horaire.")
    if evaluation is None or not evaluation.ouverte or evaluation.close_le is not None:
        return False
    return _debut_du_jour(formation.date_debut) <= maintenant < _fin_du_jour(formation.date_fin)
