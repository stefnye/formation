"""Formations (SQL paramétré uniquement ; conception 2.2, D5, D6, D7)."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import date
from enum import Enum

from app import db


@dataclass(frozen=True)
class Formation:
    id: int
    nom: str = field(repr=False)
    date_debut: str  # AAAA-MM-JJ
    date_fin: str


class Statut(Enum):
    MODIFIEE = "modifiee"
    ABSENTE = "absente"
    HORS_BORNES = "hors_bornes"


@dataclass(frozen=True)
class ResultatModification:
    statut: Statut
    hors_bornes: int = 0  # nombre de demi-journées hors des nouvelles bornes (si HORS_BORNES)


def _depuis_ligne(ligne: sqlite3.Row) -> Formation:
    return Formation(id=ligne["id"], nom=ligne["nom"], date_debut=ligne["date_debut"], date_fin=ligne["date_fin"])


def creer(connexion: sqlite3.Connection, nom: str, date_debut: date, date_fin: date) -> Formation:
    """Insère une formation déjà validée par `services.saisie.formation`."""
    with db.transaction(connexion):
        curseur = connexion.execute(
            "INSERT INTO formations (nom, date_debut, date_fin) VALUES (?, ?, ?)",
            (nom, date_debut.isoformat(), date_fin.isoformat()),
        )
    return Formation(curseur.lastrowid, nom, date_debut.isoformat(), date_fin.isoformat())


def lire(connexion: sqlite3.Connection, formation_id: int) -> Formation | None:
    ligne = connexion.execute(
        "SELECT id, nom, date_debut, date_fin FROM formations WHERE id = ?", (formation_id,)
    ).fetchone()
    return None if ligne is None else _depuis_ligne(ligne)


def lister(connexion: sqlite3.Connection) -> list[Formation]:
    """D7 : `date_debut` décroissante, puis `id` décroissant."""
    lignes = connexion.execute(
        "SELECT id, nom, date_debut, date_fin FROM formations ORDER BY date_debut DESC, id DESC"
    ).fetchall()
    return [_depuis_ligne(ligne) for ligne in lignes]


def _compter_hors_bornes(connexion: sqlite3.Connection, formation_id: int, debut: str, fin: str) -> int:
    return connexion.execute(
        "SELECT COUNT(*) FROM demi_journees WHERE formation_id = ? AND (date < ? OR date > ?)",
        (formation_id, debut, fin),
    ).fetchone()[0]


def modifier(
    connexion: sqlite3.Connection, formation_id: int, nom: str, date_debut: date, date_fin: date
) -> ResultatModification:
    """D5/D6 : écriture conditionnelle unique ; la relecture ne sert qu'à qualifier un refus."""
    debut, fin = date_debut.isoformat(), date_fin.isoformat()
    with db.transaction(connexion):
        curseur = connexion.execute(
            "UPDATE formations SET nom = ?, date_debut = ?, date_fin = ? WHERE id = ? "
            "AND NOT EXISTS (SELECT 1 FROM demi_journees d WHERE d.formation_id = formations.id "
            "AND (d.date < ? OR d.date > ?))",
            (nom, debut, fin, formation_id, debut, fin),
        )
        if curseur.rowcount == 1:
            return ResultatModification(Statut.MODIFIEE)
        if lire(connexion, formation_id) is None:
            return ResultatModification(Statut.ABSENTE)
        return ResultatModification(Statut.HORS_BORNES, _compter_hors_bornes(connexion, formation_id, debut, fin))
