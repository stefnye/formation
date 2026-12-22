"""Ordonnancement de la purge automatique : au démarrage, puis chaque jour (conception 14, G7, G8, G10 à G12, G14).

Fichier de cycle de vie. Règles :
- aucun réglage ne désactive, ne retarde ni ne modifie la tâche (G9) ;
- la purge elle-même est dans `app/services/purge.py` (lue uniquement par `purge.executer` et `purge.vider_journal`) ;
- aucune lecture de l'heure hors du module `horloge` (garde AST) ;
- la boucle ne meurt jamais sur une `Exception` ; l'annulation (`CancelledError`) passe.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from app import horloge
from app.services import purge

INTERVALLE_VERIFICATION_S = 3600  # le réveil compare la date de Paris : il rattrape veille, changement d'heure, redémarrage


@dataclass
class EtatPurge:
    """État en mémoire d'une application (G11) ; rien en base, aucune donnée personnelle."""

    derniere_date: date | None = None  # date de Paris de la dernière purge réussie
    en_echec: bool = False
    vidage_incomplet: bool = False


async def _purger(chemin_base: Path | str, etat: EtatPurge) -> None:
    """Une purge complète dans un fil ; l'état est mis à jour ici, dans la coroutine, d'après le retour (G11)."""
    aujourd_hui = horloge.aujourd_hui()  # lue avant : un passage de minuit pendant la purge relance la suivante
    resultat = await asyncio.to_thread(purge.executer, chemin_base)
    if resultat is None:
        etat.en_echec = True
        return
    etat.en_echec = False
    etat.derniere_date = aujourd_hui
    etat.vidage_incomplet = not resultat.vidage_complet


async def _vider(chemin_base: Path | str, etat: EtatPurge) -> None:
    """Relance du seul point de contrôle (G12) : pas de seconde purge le même jour."""
    complet = await asyncio.to_thread(purge.vider_journal, chemin_base)
    if complet is None:
        etat.en_echec = True  # le réveil suivant relance une purge complète, idempotente
    else:
        etat.vidage_incomplet = not complet


async def _reveil(chemin_base: Path | str, etat: EtatPurge) -> None:
    if etat.en_echec or etat.derniere_date != horloge.aujourd_hui():
        await _purger(chemin_base, etat)
    elif etat.vidage_incomplet:
        await _vider(chemin_base, etat)


async def demarrer(chemin_base: Path | str, etat: EtatPurge) -> None:
    """Purge de démarrage, avant la première requête. Un échec n'empêche pas de servir (G10)."""
    try:
        await _purger(chemin_base, etat)
    except Exception as erreur:  # noqa: BLE001 - jamais BaseException ; seul le nom de classe est journalisé
        etat.en_echec = True
        purge._journaliser_echec(erreur)


async def boucle(
    chemin_base: Path | str,
    etat: EtatPurge,
    attendre: Callable[[float], Awaitable[object]] = asyncio.sleep,
) -> None:
    """Réveil toutes les heures ; ne purge que si la date de Paris a changé ou après un échec (G8, G10)."""
    while True:
        await attendre(INTERVALLE_VERIFICATION_S)
        try:
            await _reveil(chemin_base, etat)
        except Exception as erreur:  # noqa: BLE001 - la boucle ne meurt jamais tant que l'application tourne ; seul le nom de classe est journalisé
            etat.en_echec = True
            purge._journaliser_echec(erreur)
