"""Création du compte formateur et réinitialisation du mot de passe au démarrage.

Voir docs/conception.md 4.2 (menaces M23 et M25). Appelé dans le `lifespan`, avant toute
requête. Les messages nomment la variable fautive et la règle, jamais une valeur ; rien
n'est journalisé qui contienne l'identifiant, un mot de passe ou une empreinte.
"""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Mapping

from app import db
from app.config import ErreurConfiguration
from app.modeles import formateur
from app.securite import mots_de_passe

journal = logging.getLogger("emargement.compte")

VAR_IDENTIFIANT = "FORMATEUR_IDENTIFIANT"
VAR_MOT_DE_PASSE = "FORMATEUR_MOT_DE_PASSE_INITIAL"
VAR_REINITIALISER = "FORMATEUR_REINITIALISER"

IDENTIFIANT_MIN = 3
IDENTIFIANT_MAX = 64
PREFIXE_CLE_COMPTE = "compte:"
MESSAGE_DEJA_APPLIQUEE = (
    "Réinitialisation déjà appliquée : retirez %s et %s de la configuration. "
    "Pour une nouvelle réinitialisation, utilisez un nouveau mot de passe jamais employé."
)


def _reinitialisation_demandee(env: Mapping[str, str]) -> bool:
    """`1` -> vrai ; `0` ou absente -> faux ; toute autre valeur (chaîne vide comprise) -> refus."""
    if VAR_REINITIALISER not in env:
        return False
    valeur = env[VAR_REINITIALISER]
    if valeur == "1":
        return True
    if valeur == "0":
        return False
    raise ErreurConfiguration(f"{VAR_REINITIALISER} doit valoir 1 ou 0 (ou être absente).")


def _lire_identifiant(env: Mapping[str, str]) -> str:
    identifiant = env.get(VAR_IDENTIFIANT, "")
    if not identifiant:
        raise ErreurConfiguration(f"Variable d'environnement {VAR_IDENTIFIANT} absente ou vide.")
    if not IDENTIFIANT_MIN <= len(identifiant) <= IDENTIFIANT_MAX:
        raise ErreurConfiguration(
            f"{VAR_IDENTIFIANT} doit comporter entre {IDENTIFIANT_MIN} et {IDENTIFIANT_MAX} caractères."
        )
    try:
        identifiant.encode("utf-8")
    except UnicodeEncodeError:
        raise ErreurConfiguration(f"{VAR_IDENTIFIANT} contient des caractères non pris en charge.") from None
    return identifiant


def _lire_mot_de_passe(env: Mapping[str, str], identifiant: str) -> str:
    mot_de_passe = env.get(VAR_MOT_DE_PASSE, "")
    if not mot_de_passe:
        raise ErreurConfiguration(f"Variable d'environnement {VAR_MOT_DE_PASSE} absente ou vide.")
    try:
        mots_de_passe.valider_nouveau_mot_de_passe(mot_de_passe, identifiant)
    except mots_de_passe.ErreurMotDePasse as erreur:
        raise ErreurConfiguration(f"{VAR_MOT_DE_PASSE} refusée : {erreur}") from None
    return mot_de_passe


def _creer_compte(connexion: sqlite3.Connection, env: Mapping[str, str]) -> None:
    identifiant = _lire_identifiant(env)
    mot_de_passe = _lire_mot_de_passe(env, identifiant)
    empreinte = mots_de_passe.hacher(mot_de_passe)
    empreinte_env = mots_de_passe.hacher(mot_de_passe)  # autre sel
    with db.transaction(connexion):
        if formateur.lire(connexion) is not None:
            cree = False
        else:
            formateur.inserer(connexion, identifiant, empreinte, empreinte_env, doit_changer_mdp=True)
            cree = True
    if cree:
        journal.info("Compte formateur créé")
    else:
        journal.warning("Compte déjà créé par un autre processus")


def _reinitialiser(connexion: sqlite3.Connection, env: Mapping[str, str], compte: formateur.Formateur) -> None:
    mot_de_passe = _lire_mot_de_passe(env, compte.identifiant)
    if mots_de_passe.verifier(compte.mdp_env_hash, mot_de_passe):
        journal.warning(
            MESSAGE_DEJA_APPLIQUEE, VAR_REINITIALISER, VAR_MOT_DE_PASSE
        )
        return
    empreinte = mots_de_passe.hacher(mot_de_passe)
    empreinte_env = mots_de_passe.hacher(mot_de_passe)  # autre sel
    with db.transaction(connexion):
        courant = formateur.lire(connexion)
        if courant is None or courant.mdp_env_hash != compte.mdp_env_hash:
            appliquee = False  # un autre processus est passé entre-temps : rien n'est écrit
        else:
            appliquee = True
            formateur.mettre_a_jour_mot_de_passe(connexion, empreinte, True)
            formateur.mettre_a_jour_mdp_env_hash(connexion, empreinte_env)
            connexion.execute("DELETE FROM sessions")  # toutes, kiosque comprises
            connexion.execute(
                "DELETE FROM tentatives_connexion WHERE substr(cle, 1, ?) = ?",
                (len(PREFIXE_CLE_COMPTE), PREFIXE_CLE_COMPTE),
            )  # le blocage par IP (`ip:`) est conservé
    if appliquee:
        journal.warning("Mot de passe formateur réinitialisé depuis l'environnement")
    else:
        journal.warning(MESSAGE_DEJA_APPLIQUEE, VAR_REINITIALISER, VAR_MOT_DE_PASSE)


def appliquer_au_demarrage(connexion: sqlite3.Connection, env: Mapping[str, str]) -> None:
    """Crée le compte ou applique la réinitialisation ; lève ErreurConfiguration si le démarrage doit être refusé."""
    reinitialiser = _reinitialisation_demandee(env)
    compte = formateur.lire(connexion)
    if compte is None:
        if reinitialiser:
            journal.warning("%s est sans effet : le compte est créé normalement.", VAR_REINITIALISER)
        _creer_compte(connexion, env)
        return
    if reinitialiser:
        _reinitialiser(connexion, env, compte)
        return
    # Compte existant, pas de réinitialisation : les variables ne sont ni lues ni comparées.
    if VAR_MOT_DE_PASSE in env:
        journal.warning(
            "La variable %s est toujours définie : retirez-la de la configuration de l'hébergement.",
            VAR_MOT_DE_PASSE,
        )
