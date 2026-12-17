"""Durée de conservation des données (RGPD) : source unique du seuil de purge.

La saisie des formations (refus d'une formation déjà périmée) et la purge (étape 6) utilisent
la même fonction : elles ne peuvent pas diverger (conception 2.4).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, timedelta

DUREE_CONSERVATION_ANS = 5


def seuil_de_purge(aujourd_hui: date) -> date:
    """Date du jour moins 5 ans (29 février -> 28 février). Une formation est conservée si `date_fin >= seuil`."""
    try:
        return aujourd_hui.replace(year=aujourd_hui.year - DUREE_CONSERVATION_ANS)
    except ValueError:  # 29 février d'une année non bissextile
        return aujourd_hui.replace(year=aujourd_hui.year - DUREE_CONSERVATION_ANS, day=28)


def _ajouter_ans(jour: date, ans: int) -> date:
    try:
        return jour.replace(year=jour.year + ans)
    except ValueError:  # 29 février d'une année non bissextile
        return jour.replace(year=jour.year + ans, day=28)


def echeance(date_fin: date) -> date:
    """Premier jour J tel que `date_fin < seuil_de_purge(J)` : jour où la formation est supprimée (conception G2).

    La formule naïve « date_fin + 5 ans + 1 jour » est fausse quand `date_fin` est un 28 février dont l'année + 5
    est bissextile : on vérifie donc la définition et on avance d'un jour au plus.
    """
    jour = _ajouter_ans(date_fin, DUREE_CONSERVATION_ANS) + timedelta(days=1)
    if not date_fin < seuil_de_purge(jour):
        jour += timedelta(days=1)
    return jour


@dataclass(frozen=True)
class Rappel:
    """Une formation proche de sa suppression (bandeau du tableau de bord, G19)."""

    nom: str = field(repr=False)
    echeance: date
    atteinte: bool  # l'échéance est aujourd'hui ou passée (purge en attente ou en échec)


def formations_a_rappeler(formations: Iterable, aujourd_hui: date, rappel_jours: int) -> list[Rappel]:
    """Formations (objets portant `nom` et `date_fin` au format AAAA-MM-JJ) à rappeler, triées par échéance puis nom.

    Une formation est rappelée quand `(echeance - aujourd_hui).days <= rappel_jours` (J-30 oui, J-31 non pour 30).
    """
    rappels = []
    for formation in formations:
        jour = echeance(date.fromisoformat(formation.date_fin))
        if (jour - aujourd_hui).days <= rappel_jours:
            rappels.append(Rappel(nom=formation.nom, echeance=jour, atteinte=jour <= aujourd_hui))
    return sorted(rappels, key=lambda r: (r.echeance, r.nom))
