"""Purge des formations dont la conservation de 5 ans est échue (conception 14, G1 à G6, G10, G12 à G14, G16).

Fichier de sécurité (suppression de données). Règles :
- une seule instruction de suppression métier, SQL paramétré, dans une transaction `BEGIN IMMEDIATE` ;
- les cascades (clés étrangères) emportent demi-journées, jetons, candidats, émargements, sessions kiosque ;
- `purger` ne journalise rien ; `executer` journalise le nombre de formations et le nom de classe d'une erreur,
  jamais un nom, un identifiant, une date ni le texte d'une exception ;
- aucune lecture de l'heure ici hors du module `horloge` (garde AST).
"""

from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from app import db, horloge
from app.securite.limitation import CONSERVATION_SECONDES
from app.services import conservation

journal = logging.getLogger("emargement.purge")


@dataclass(frozen=True)
class ResultatPurge:
    """Compteurs de la purge ; aucune donnée personnelle."""

    formations: int  # lignes de `formations` supprimées (hors cascades)
    sessions: int
    tentatives: int
    vidage_complet: bool  # le point de contrôle du journal WAL a tout reporté et tronqué


def _verifier_connexion(connexion: sqlite3.Connection) -> None:
    """La purge ne fait pas confiance à l'appelant : sans clés étrangères, des candidats resteraient orphelins ;
    sans `secure_delete`, les octets resteraient dans le fichier."""
    if (
        connexion.execute("PRAGMA foreign_keys").fetchone()[0] != 1
        or connexion.execute("PRAGMA secure_delete").fetchone()[0] != 1
    ):
        raise RuntimeError("Connexion non conforme pour la purge")


def _vidage_complet(connexion: sqlite3.Connection) -> bool:
    """Point de contrôle du journal WAL, tronqué : efface des trames du journal les données supprimées.

    Délai court (I3/M5) : appelé après le COMMIT de la suppression, qui a gardé les 5 s de `db.connecter`. Un lecteur
    resté ouvert bloque le point de contrôle, qui tient alors le verrou d'écriture : avec 5 s, une signature attendrait
    jusqu'à 5 s. Un vidage incomplet est repris dans l'heure (`vider_journal`)."""
    connexion.execute("PRAGMA busy_timeout = 200")
    occupe, trames, reportees = connexion.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
    return occupe == 0 and (trames < 0 or trames == reportees)  # trames < 0 : base hors journal WAL


def purger(connexion: sqlite3.Connection, aujourd_hui: date, maintenant: int) -> ResultatPurge:
    """Supprime les formations échues et le nettoyage technique, en une transaction, puis vide le journal WAL."""
    _verifier_connexion(connexion)
    seuil = conservation.seuil_de_purge(aujourd_hui)
    with db.transaction(connexion):
        formations = connexion.execute("DELETE FROM formations WHERE date_fin < ?", (seuil.isoformat(),)).rowcount
        sessions = connexion.execute("DELETE FROM sessions WHERE expire_le < ?", (maintenant,)).rowcount
        tentatives = connexion.execute(
            "DELETE FROM tentatives_connexion WHERE instant <= ?", (maintenant - CONSERVATION_SECONDES,)
        ).rowcount
    return ResultatPurge(formations, sessions, tentatives, _vidage_complet(connexion))


def _journaliser_echec(erreur: Exception) -> None:
    # Nom de classe seulement : le texte d'une exception SQLite peut citer une valeur ; pas d'`exc_info`.
    journal.error("Purge automatique en échec (%s) : nouvelle tentative dans l'heure.", type(erreur).__name__)


def _journaliser_vidage_incomplet() -> None:
    journal.warning("Vidage du journal de la base incomplet : nouvelle tentative dans l'heure.")


def executer(chemin_base: Path | str) -> ResultatPurge | None:
    """Ouvre une connexion, purge à la date de Paris, journalise. Renvoie None en cas d'échec (l'appli continue)."""
    try:
        connexion = db.connecter(chemin_base)
        try:
            resultat = purger(connexion, horloge.aujourd_hui(), horloge.horodatage())
        finally:
            connexion.close()
    except Exception as erreur:  # noqa: BLE001 - jamais BaseException : l'arrêt et l'annulation passent ; seul le nom de classe est journalisé
        _journaliser_echec(erreur)
        return None
    journal.info("Purge automatique : %d formation(s) supprimée(s).", resultat.formations)
    if not resultat.vidage_complet:
        _journaliser_vidage_incomplet()
    return resultat


def vider_journal(chemin_base: Path | str) -> bool | None:
    """Relance du seul point de contrôle (vidage incomplet de la purge du jour). None en cas d'échec."""
    try:
        connexion = db.connecter(chemin_base)
        try:
            complet = _vidage_complet(connexion)
        finally:
            connexion.close()
    except Exception as erreur:  # noqa: BLE001 - un échec de vidage n'interrompt pas l'application ; seul le nom de classe est journalisé
        _journaliser_echec(erreur)
        return None
    if not complet:
        _journaliser_vidage_incomplet()
    return complet
