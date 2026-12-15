"""Paramètres de l'en-tête des feuilles PDF (table à une ligne, conception 2.5, 2.5 bis, F12, F28, F29, F40, F42).

SQL paramétré uniquement. Les images (logo, cachet) sont dans `modeles/images_entete.py`, jamais ici.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field

from app import db


@dataclass(frozen=True)
class Parametres:
    nom_formateur: str = field(repr=False)  # donnée personnelle du responsable de traitement
    organisme: str
    case_signature_formateur: bool
    numero_declaration: str = ""  # texte libre, 20 caractères au plus, imprimé tel que saisi (F28)
    cachet_sur_feuilles: bool = False  # décochée par défaut (F29)
    contact_donnees: str = field(default="", repr=False)  # peut être une adresse personnelle (F44)


@dataclass(frozen=True)
class Identite:
    """Les trois champs affichés aux candidats sous la mention d'information (F40) : jamais dans un `repr`."""

    nom_formateur: str = field(repr=False)
    organisme: str = field(repr=False)
    contact_donnees: str = field(repr=False)


def lire(connexion: sqlite3.Connection) -> Parametres:
    """Ligne unique `id = 1`, créée avec le schéma ; colonnes lues par nom."""
    ligne = connexion.execute(
        "SELECT nom_formateur, organisme, case_signature_formateur, numero_declaration, "
        "cachet_sur_feuilles, contact_donnees FROM parametres WHERE id = 1"
    ).fetchone()
    return Parametres(
        nom_formateur=ligne["nom_formateur"],
        organisme=ligne["organisme"],
        case_signature_formateur=bool(ligne["case_signature_formateur"]),
        numero_declaration=ligne["numero_declaration"],
        cachet_sur_feuilles=bool(ligne["cachet_sur_feuilles"]),
        contact_donnees=ligne["contact_donnees"],
    )


def lire_identite(connexion: sqlite3.Connection) -> Identite:
    """Trois colonnes seulement (aucune image, aucun autre champ) pour les listes publique et kiosque (F40)."""
    ligne = connexion.execute("SELECT nom_formateur, organisme, contact_donnees FROM parametres WHERE id = 1").fetchone()
    return Identite(ligne["nom_formateur"], ligne["organisme"], ligne["contact_donnees"])


def modifier(
    connexion: sqlite3.Connection,
    nom_formateur: str,
    organisme: str,
    case: bool,
    *,
    numero_declaration: str = "",
    cachet_sur_feuilles: bool = False,
    contact_donnees: str = "",
) -> None:
    """Valeurs déjà validées par `services.saisie.texte_facultatif` ; une seule ligne doit être modifiée.

    Écrit toutes les colonnes : l'appelant (route 42) passe le formulaire complet.
    """
    with db.transaction(connexion):
        curseur = connexion.execute(
            "UPDATE parametres SET nom_formateur = ?, organisme = ?, case_signature_formateur = ?, "
            "numero_declaration = ?, cachet_sur_feuilles = ?, contact_donnees = ? WHERE id = 1",
            (
                nom_formateur,
                organisme,
                1 if case else 0,
                numero_declaration,
                1 if cachet_sur_feuilles else 0,
                contact_donnees,
            ),
        )
        if curseur.rowcount != 1:
            raise RuntimeError("Ligne des paramètres absente")
