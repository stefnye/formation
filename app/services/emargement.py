"""Enregistrement d'un émargement, par QR ou assisté (conception 5.1, E5 à E7).

Un seul chemin d'écriture. Chaque appel ouvre une transaction `BEGIN IMMEDIATE` ; tout ce qui dépend de
l'état de la base (jeton, demi-journée, fenêtre, candidat, doublon) est relu et écrit dans cette
transaction, et l'instant contrôlé (lu après l'obtention du verrou) est l'instant enregistré.
Le PNG reçu est déjà validé par `signatures.valider`. Ce module ne dépend ni de FastAPI ni de Starlette.
"""

from __future__ import annotations

import logging
import sqlite3
from enum import Enum

from app import db, horloge
from app.config import Configuration
from app.modeles import candidats, demi_journees, emargements, formations, jetons_qr
from app.services import fenetre

journal = logging.getLogger("emargement.emargement")

_UNICITE = "UNIQUE constraint failed: emargements.candidat_id"  # fragment du message SQLite de UNIQUE (candidat_id, demi_journee_id)


class Resultat(Enum):
    ENREGISTRE = "enregistre"
    JETON_INCONNU = "jeton_inconnu"  # jeton absent ou régénéré ; aussi : demi-journée inconnue (assisté)
    FERME = "ferme"
    PAS_ENCORE_OUVERT = "pas_encore_ouvert"
    CANDIDAT_INCONNU = "candidat_inconnu"
    DEJA_EMARGE = "deja_emarge"


def _ecrire(
    connexion: sqlite3.Connection,
    demi_journee: demi_journees.DemiJournee,
    candidat_id: int,
    png: bytes,
    maintenant,
    mode: str,
) -> Resultat:
    """Fin commune, dans la transaction : candidat de la formation, doublon, insertion."""
    candidat = candidats.lire(connexion, candidat_id)
    if candidat is None or candidat.formation_id != demi_journee.formation_id:
        return Resultat.CANDIDAT_INCONNU
    if emargements.existe(connexion, candidat_id, demi_journee.id):
        return Resultat.DEJA_EMARGE
    try:
        emargements.inserer(
            connexion, demi_journee.formation_id, demi_journee.id, candidat_id, png, int(maintenant.timestamp()), mode
        )
    except sqlite3.IntegrityError as erreur:
        if _est_unicite(erreur):  # E7 : l'UNIQUE prend le relais du contrôle applicatif
            return Resultat.DEJA_EMARGE
        raise
    journal.info("Émargement enregistré (mode %s)", mode)
    return Resultat.ENREGISTRE


def _est_unicite(erreur: sqlite3.IntegrityError) -> bool:
    """Seule la violation UNIQUE (candidat, demi-journée) vaut « déjà émargé » ; une NOT NULL ou une clé étrangère est relancée."""
    return getattr(erreur, "sqlite_errorname", None) == "SQLITE_CONSTRAINT_UNIQUE" and _UNICITE in str(erreur)


def enregistrer_qr(
    connexion: sqlite3.Connection, configuration: Configuration, jeton: str, candidat_id: int, png: bytes
) -> Resultat:
    with db.transaction(connexion):
        maintenant = horloge.maintenant()  # lu après le verrou : c'est l'instant contrôlé et enregistré
        demi_journee = jetons_qr.trouver(connexion, jeton)
        if demi_journee is None:
            return Resultat.JETON_INCONNU
        tolerance = configuration.tolerance_qr_minutes
        if not fenetre.qr_ouvert(demi_journee.date, demi_journee.heure_debut, tolerance, maintenant):
            debut, _ = fenetre.fenetre_qr(demi_journee.date, demi_journee.heure_debut, tolerance)
            return Resultat.PAS_ENCORE_OUVERT if maintenant < debut else Resultat.FERME
        return _ecrire(connexion, demi_journee, candidat_id, png, maintenant, "qr")


def enregistrer_assiste(
    connexion: sqlite3.Connection, demi_journee_id: int, candidat_id: int, png: bytes
) -> Resultat:
    with db.transaction(connexion):
        maintenant = horloge.maintenant()
        demi_journee = demi_journees.lire(connexion, demi_journee_id)
        formation = None if demi_journee is None else formations.lire(connexion, demi_journee.formation_id)
        if demi_journee is None or formation is None:
            return Resultat.JETON_INCONNU
        if not fenetre.plage_assistee_ouverte(
            demi_journee.date, demi_journee.heure_debut, formation.date_fin, maintenant
        ):
            debut, _ = fenetre.plage_assistee(demi_journee.date, demi_journee.heure_debut, formation.date_fin)
            return Resultat.PAS_ENCORE_OUVERT if maintenant < debut else Resultat.FERME
        return _ecrire(connexion, demi_journee, candidat_id, png, maintenant, "assiste")
