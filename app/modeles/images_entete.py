"""Images d'en-tête (logo, cachet) : conception 2.5 bis, F33 ; SQL paramétré uniquement.

`lire_png` est le SEUL lecteur de la colonne `png` (garde AST : tests/securite/test_images_entete_garde.py) ;
elle n'est appelée que par `routes/parametres.py` (aperçu) et `routes/exports.py` (feuilles).
"""

from __future__ import annotations

import sqlite3

from app import db
from app.services.images_entete import NATURES, ImageValidee

__all__ = ["ImageValidee", "enregistrer", "supprimer", "presentes", "lire_png"]


def _nature(nature: str) -> str:
    if nature not in NATURES:
        raise ValueError("Nature d'image inconnue.")
    return nature


def enregistrer(connexion: sqlite3.Connection, nature: str, image: ImageValidee) -> None:
    """Une ligne par nature : un remplacement est une seule écriture atomique."""
    with db.transaction(connexion):
        connexion.execute(
            "INSERT INTO images_entete (nature, png, largeur, hauteur) VALUES (?, ?, ?, ?) "
            "ON CONFLICT (nature) DO UPDATE SET png = excluded.png, largeur = excluded.largeur, "
            "hauteur = excluded.hauteur",
            (_nature(nature), image.png, image.largeur, image.hauteur),
        )


def supprimer(connexion: sqlite3.Connection, nature: str) -> bool:
    """`True` si une image a été supprimée, `False` si elle était absente (idempotent ; `secure_delete` actif)."""
    with db.transaction(connexion):
        curseur = connexion.execute("DELETE FROM images_entete WHERE nature = ?", (_nature(nature),))
        return curseur.rowcount == 1


def presentes(connexion: sqlite3.Connection) -> dict[str, tuple[int, int]]:
    """Dimensions (largeur, hauteur) des images enregistrées ; ne lit jamais la colonne `png`."""
    lignes = connexion.execute("SELECT nature, largeur, hauteur FROM images_entete").fetchall()
    return {ligne["nature"]: (ligne["largeur"], ligne["hauteur"]) for ligne in lignes}


def lire_png(connexion: sqlite3.Connection, nature: str) -> bytes | None:
    """Octets du PNG stocké, ou `None` si absent."""
    ligne = connexion.execute("SELECT png FROM images_entete WHERE nature = ?", (_nature(nature),)).fetchone()
    return None if ligne is None else bytes(ligne["png"])
