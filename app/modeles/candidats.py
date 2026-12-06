"""Candidats : nom et prénom seulement, rattachés à une formation (conception 2.2, D8)."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from enum import Enum

from app import db


class Resultat(Enum):
    OK = "ok"
    ABSENT = "absent"
    VERROUILLEE = "verrouillee"


@dataclass(frozen=True)
class Candidat:
    id: int
    formation_id: int
    nom: str = field(repr=False)
    prenom: str = field(repr=False)


def _depuis_ligne(ligne: sqlite3.Row) -> Candidat:
    return Candidat(ligne["id"], ligne["formation_id"], ligne["nom"], ligne["prenom"])


def creer(connexion: sqlite3.Connection, formation_id: int, nom: str, prenom: str) -> Candidat | None:
    """`None` si la formation n'existe pas (l'INSERT ne sélectionne alors aucune ligne)."""
    with db.transaction(connexion):
        curseur = connexion.execute(
            "INSERT INTO candidats (formation_id, nom, prenom) SELECT id, ?, ? FROM formations WHERE id = ?",
            (nom, prenom, formation_id),
        )
    if curseur.rowcount == 0:
        return None
    return Candidat(curseur.lastrowid, formation_id, nom, prenom)


def lire(connexion: sqlite3.Connection, candidat_id: int) -> Candidat | None:
    ligne = connexion.execute(
        "SELECT id, formation_id, nom, prenom FROM candidats WHERE id = ?", (candidat_id,)
    ).fetchone()
    return None if ligne is None else _depuis_ligne(ligne)


def lister_par_formation(connexion: sqlite3.Connection, formation_id: int) -> list[Candidat]:
    """Ordre de stockage (`id`) : le tri d'affichage (`affichage.cle_de_tri`, D7) est fait par l'appelant."""
    lignes = connexion.execute(
        "SELECT id, formation_id, nom, prenom FROM candidats WHERE formation_id = ? ORDER BY id", (formation_id,)
    ).fetchall()
    return [_depuis_ligne(ligne) for ligne in lignes]


def modifier(connexion: sqlite3.Connection, candidat_id: int, nom: str, prenom: str) -> Resultat:
    """Nom et prénom seulement : le rattachement à la formation n'est jamais modifiable."""
    with db.transaction(connexion):
        curseur = connexion.execute(
            "UPDATE candidats SET nom = ?, prenom = ? WHERE id = ?", (nom, prenom, candidat_id)
        )
    return Resultat.OK if curseur.rowcount == 1 else Resultat.ABSENT


def supprimer(connexion: sqlite3.Connection, candidat_id: int) -> Resultat:
    """D8 : `DELETE` conditionnel (aucun émargement), jamais précédé d'une lecture décisive."""
    with db.transaction(connexion):
        curseur = connexion.execute(
            "DELETE FROM candidats WHERE id = ? AND NOT EXISTS "
            "(SELECT 1 FROM emargements e WHERE e.candidat_id = candidats.id)",
            (candidat_id,),
        )
        if curseur.rowcount == 1:
            return Resultat.OK
        return Resultat.ABSENT if lire(connexion, candidat_id) is None else Resultat.VERROUILLEE
