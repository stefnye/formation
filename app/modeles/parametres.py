"""Paramètres de l'en-tête des feuilles PDF (table à une ligne, conception 2.5 et F12 ; SQL paramétré uniquement)."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field

from app import db


@dataclass(frozen=True)
class Parametres:
    nom_formateur: str = field(repr=False)  # donnée personnelle du responsable de traitement
    organisme: str
    case_signature_formateur: bool


def lire(connexion: sqlite3.Connection) -> Parametres:
    """Ligne unique `id = 1`, créée avec le schéma."""
    ligne = connexion.execute(
        "SELECT nom_formateur, organisme, case_signature_formateur FROM parametres WHERE id = 1"
    ).fetchone()
    return Parametres(ligne["nom_formateur"], ligne["organisme"], bool(ligne["case_signature_formateur"]))


def modifier(connexion: sqlite3.Connection, nom_formateur: str, organisme: str, case: bool) -> None:
    """Valeurs déjà validées par `services.saisie.texte_facultatif` ; une seule ligne doit être modifiée."""
    with db.transaction(connexion):
        curseur = connexion.execute(
            "UPDATE parametres SET nom_formateur = ?, organisme = ?, case_signature_formateur = ? WHERE id = 1",
            (nom_formateur, organisme, 1 if case else 0),
        )
        if curseur.rowcount != 1:
            raise RuntimeError("Ligne des paramètres absente")
