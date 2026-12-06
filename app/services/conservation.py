"""Durée de conservation des données (RGPD) : source unique du seuil de purge.

La saisie des formations (refus d'une formation déjà périmée) et la purge (étape 6) utilisent
la même fonction : elles ne peuvent pas diverger (conception 2.4).
"""

from __future__ import annotations

from datetime import date

DUREE_CONSERVATION_ANS = 5


def seuil_de_purge(aujourd_hui: date) -> date:
    """Date du jour moins 5 ans (29 février -> 28 février). Une formation est conservée si `date_fin >= seuil`."""
    try:
        return aujourd_hui.replace(year=aujourd_hui.year - DUREE_CONSERVATION_ANS)
    except ValueError:  # 29 février d'une année non bissextile
        return aujourd_hui.replace(year=aujourd_hui.year - DUREE_CONSERVATION_ANS, day=28)
