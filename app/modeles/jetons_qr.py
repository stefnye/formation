"""Jetons QR : un jeton par demi-journée, régénérable (conception 5.1, 2.2).

Le jeton est un secret : masqué dans `repr`, jamais journalisé.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field

from app import db, horloge
from app.modeles import demi_journees
from app.services import qr

ESSAIS_MAXIMUM = 3
_COLLISION = "jetons_qr.jeton"  # fragment du message SQLite d'une violation UNIQUE (jeton)


class CollisionDeJeton(RuntimeError):
    """Trois jetons tirés au sort existaient déjà : situation anormale, aucune écriture."""


@dataclass(frozen=True)
class JetonQr:
    id: int
    demi_journee_id: int
    jeton: str = field(repr=False)
    cree_le: int


def _est_collision_de_jeton(erreur: sqlite3.IntegrityError) -> bool:
    return _COLLISION in str(erreur)


def creer(
    connexion: sqlite3.Connection, demi_journee_id: int, generer_jeton: Callable[[], str] = qr.nouveau_jeton
) -> str:
    """Insère le jeton dans la transaction de l'appelant ; collision -> nouveau tirage (3 essais au plus).

    Une autre violation (second jeton pour la même demi-journée) est propagée telle quelle.
    """
    for _ in range(ESSAIS_MAXIMUM):
        jeton = generer_jeton()
        try:
            connexion.execute(
                "INSERT INTO jetons_qr (demi_journee_id, jeton, cree_le) VALUES (?, ?, ?)",
                (demi_journee_id, jeton, horloge.horodatage()),
            )
        except sqlite3.IntegrityError as erreur:
            if _est_collision_de_jeton(erreur):
                continue
            raise
        return jeton
    raise CollisionDeJeton("Impossible de générer un jeton QR unique.")


def regenerer(
    connexion: sqlite3.Connection, demi_journee_id: int, generer_jeton: Callable[[], str] = qr.nouveau_jeton
) -> str | None:
    """Remplace le jeton (UPDATE de la ligne existante) ; l'ancien cesse d'être accepté. `None` si absent."""
    with db.transaction(connexion):
        for _ in range(ESSAIS_MAXIMUM):
            jeton = generer_jeton()
            try:
                curseur = connexion.execute(
                    "UPDATE jetons_qr SET jeton = ?, cree_le = ? WHERE demi_journee_id = ?",
                    (jeton, horloge.horodatage(), demi_journee_id),
                )
            except sqlite3.IntegrityError as erreur:
                if _est_collision_de_jeton(erreur):
                    continue
                raise
            return jeton if curseur.rowcount == 1 else None
        raise CollisionDeJeton("Impossible de générer un jeton QR unique.")


def lire_par_demi_journee(connexion: sqlite3.Connection, demi_journee_id: int) -> JetonQr | None:
    ligne = connexion.execute(
        "SELECT id, demi_journee_id, jeton, cree_le FROM jetons_qr WHERE demi_journee_id = ?", (demi_journee_id,)
    ).fetchone()
    if ligne is None:
        return None
    return JetonQr(ligne["id"], ligne["demi_journee_id"], ligne["jeton"], ligne["cree_le"])


def trouver(connexion: sqlite3.Connection, jeton: str) -> demi_journees.DemiJournee | None:
    """Demi-journée portant ce jeton (recherche indexée, SQL paramétré) ; `None` si inconnu."""
    ligne = connexion.execute(
        "SELECT d.id, d.formation_id, d.date, d.creneau, d.heure_debut FROM jetons_qr j "
        "JOIN demi_journees d ON d.id = j.demi_journee_id WHERE j.jeton = ?",
        (jeton,),
    ).fetchone()
    return None if ligne is None else demi_journees.depuis_ligne(ligne)
