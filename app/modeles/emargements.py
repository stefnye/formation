"""Émargements (conception 2.2, E7). SQL paramétré uniquement.

Seul module de l'application qui écrit (`INSERT`) ou lit (`signature_png`) la table `emargements` ;
une garde (`tests/securite/test_ecriture_emargements.py`) le vérifie.
"""

from __future__ import annotations

import sqlite3

from app import db


def inserer(
    connexion: sqlite3.Connection,
    formation_id: int,
    demi_journee_id: int,
    candidat_id: int,
    png: bytes,
    signe_le: int,
    mode: str,
) -> int:
    """Insère l'émargement dans la transaction de l'appelant (aucune transaction propre) ; renvoie son `id`.

    Les violations (`UNIQUE`, clés étrangères, `CHECK`) sont propagées : le service décide.
    """
    curseur = connexion.execute(
        "INSERT INTO emargements (formation_id, demi_journee_id, candidat_id, signature_png, signe_le, mode) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (formation_id, demi_journee_id, candidat_id, png, signe_le, mode),
    )
    return curseur.lastrowid


def existe(connexion: sqlite3.Connection, candidat_id: int, demi_journee_id: int) -> bool:
    return (
        connexion.execute(
            "SELECT 1 FROM emargements WHERE candidat_id = ? AND demi_journee_id = ?", (candidat_id, demi_journee_id)
        ).fetchone()
        is not None
    )


def demi_journee_de(connexion: sqlite3.Connection, emargement_id: int) -> int | None:
    """Identifiant de la demi-journée de l'émargement (jamais la signature), `None` s'il n'existe pas."""
    ligne = connexion.execute("SELECT demi_journee_id FROM emargements WHERE id = ?", (emargement_id,)).fetchone()
    return None if ligne is None else ligne[0]


def lire_signature(connexion: sqlite3.Connection, emargement_id: int) -> bytes | None:
    """Seule lecture de `signature_png` de l'application (route de l'image, E19)."""
    ligne = connexion.execute("SELECT signature_png FROM emargements WHERE id = ?", (emargement_id,)).fetchone()
    return None if ligne is None else bytes(ligne[0])


def supprimer(connexion: sqlite3.Connection, emargement_id: int) -> bool:
    """Vrai si un émargement a été supprimé (« Marquer absent »)."""
    with db.transaction(connexion):
        curseur = connexion.execute("DELETE FROM emargements WHERE id = ?", (emargement_id,))
    return curseur.rowcount == 1
