"""Demi-journées (conception 2.2, D5, D7, D8). Écritures conditionnelles : aucun « lire puis écrire »."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from enum import Enum

from app import db
from app.services import qr


class Resultat(Enum):
    OK = "ok"
    ABSENTE = "absente"
    HORS_BORNES = "hors_bornes"
    DOUBLON = "doublon"
    VERROUILLEE = "verrouillee"


@dataclass(frozen=True)
class DemiJournee:
    id: int
    formation_id: int
    date: str  # AAAA-MM-JJ
    creneau: str  # 'matin' | 'apres_midi'
    heure_debut: str  # HH:MM


@dataclass(frozen=True)
class ResultatCreation:
    resultat: Resultat
    demi_journee_id: int | None = None


@dataclass(frozen=True)
class Presence:
    """Présence enregistrée : jamais la signature (image lue uniquement par la route dédiée)."""

    id: int  # identifiant de l'émargement (route de l'image de signature, « Marquer absent »)
    candidat_id: int
    signe_le: int
    mode: str


_COLONNES = "id, formation_id, date, creneau, heure_debut"
_ORDRE = "date, CASE creneau WHEN 'matin' THEN 0 ELSE 1 END, id"  # 'apres_midi' < 'matin' alphabétiquement
_EMARGEMENT_EXISTE = "EXISTS (SELECT 1 FROM emargements e WHERE e.demi_journee_id = {table}.id)"
_UNICITE = "demi_journees.formation_id"  # fragment du message SQLite de UNIQUE (formation_id, date, creneau)


def depuis_ligne(ligne: sqlite3.Row) -> DemiJournee:
    return DemiJournee(ligne["id"], ligne["formation_id"], ligne["date"], ligne["creneau"], ligne["heure_debut"])


def _verrouillee(connexion: sqlite3.Connection, demi_journee_id: int) -> bool:
    """Diagnostic d'un refus (jamais une condition préalable d'écriture)."""
    return bool(
        connexion.execute(
            "SELECT " + _EMARGEMENT_EXISTE.format(table="demi_journees") + " FROM demi_journees WHERE id = ?",  # noqa: S608 - fragments constants du module, garde M6 (tests/securite/test_sql_parametre.py)
            (demi_journee_id,),
        ).fetchone()[0]
    )


def creer(
    connexion: sqlite3.Connection,
    formation_id: int,
    jour: date,
    creneau: str,
    heure: str,
    generer_jeton: Callable[[], str] = qr.nouveau_jeton,
) -> ResultatCreation:
    """Demi-journée et jeton QR dans une seule transaction ; date contrôlée dans l'INSERT (D5)."""
    from app.modeles import jetons_qr  # import tardif : jetons_qr importe ce module

    iso = jour.isoformat()
    with db.transaction(connexion):
        try:
            curseur = connexion.execute(
                "INSERT INTO demi_journees (formation_id, date, creneau, heure_debut) "
                "SELECT id, ?, ?, ? FROM formations WHERE id = ? AND ? BETWEEN date_debut AND date_fin",
                (iso, creneau, heure, formation_id, iso),
            )
        except sqlite3.IntegrityError as erreur:
            if _UNICITE in str(erreur):
                return ResultatCreation(Resultat.DOUBLON)
            raise
        if curseur.rowcount == 0:
            existe = connexion.execute("SELECT 1 FROM formations WHERE id = ?", (formation_id,)).fetchone()
            return ResultatCreation(Resultat.ABSENTE if existe is None else Resultat.HORS_BORNES)
        identifiant = curseur.lastrowid
        jetons_qr.creer(connexion, identifiant, generer_jeton)
    return ResultatCreation(Resultat.OK, identifiant)


def lire(connexion: sqlite3.Connection, demi_journee_id: int) -> DemiJournee | None:
    ligne = connexion.execute(f"SELECT {_COLONNES} FROM demi_journees WHERE id = ?", (demi_journee_id,)).fetchone()  # noqa: S608 - fragments constants du module, garde M6 (tests/securite/test_sql_parametre.py)
    return None if ligne is None else depuis_ligne(ligne)


def lister_par_formation(connexion: sqlite3.Connection, formation_id: int) -> list[DemiJournee]:
    """D7 : date croissante, matin avant après-midi, puis `id`."""
    lignes = connexion.execute(
        f"SELECT {_COLONNES} FROM demi_journees WHERE formation_id = ? ORDER BY {_ORDRE}", (formation_id,)  # noqa: S608 - fragments constants du module, garde M6 (tests/securite/test_sql_parametre.py)
    ).fetchall()
    return [depuis_ligne(ligne) for ligne in lignes]


def a_des_emargements(connexion: sqlite3.Connection, demi_journee_id: int) -> bool:
    """Information d'affichage uniquement : ne conditionne jamais une écriture (D8)."""
    return connexion.execute(
        "SELECT 1 FROM emargements WHERE demi_journee_id = ? LIMIT 1", (demi_journee_id,)
    ).fetchone() is not None


def emargements(connexion: sqlite3.Connection, demi_journee_id: int) -> list[Presence]:
    """Présents de la demi-journée (sans la signature), par heure de signature."""
    lignes = connexion.execute(
        "SELECT id, candidat_id, signe_le, mode FROM emargements WHERE demi_journee_id = ? ORDER BY signe_le, id",
        (demi_journee_id,),
    ).fetchall()
    return [Presence(ligne["id"], ligne["candidat_id"], ligne["signe_le"], ligne["mode"]) for ligne in lignes]


def modifier(connexion: sqlite3.Connection, demi_journee_id: int, jour: date, creneau: str, heure: str) -> Resultat:
    """D5 + D8 : un seul UPDATE conditionnel (non verrouillée, dans les bornes, valeurs différentes).

    Valeurs identiques : aucune écriture, `OK`, même si la demi-journée est verrouillée.
    """
    iso = jour.isoformat()
    with db.transaction(connexion):
        try:
            curseur = connexion.execute(
                "UPDATE demi_journees SET date = ?, creneau = ?, heure_debut = ? WHERE id = ? "  # noqa: S608 - fragments constants du module, garde M6 (tests/securite/test_sql_parametre.py)
                "AND NOT (date = ? AND creneau = ? AND heure_debut = ?) "
                "AND NOT " + _EMARGEMENT_EXISTE.format(table="demi_journees") + " "
                "AND EXISTS (SELECT 1 FROM formations f WHERE f.id = demi_journees.formation_id "
                "AND ? BETWEEN f.date_debut AND f.date_fin)",
                (iso, creneau, heure, demi_journee_id, iso, creneau, heure, iso),
            )
        except sqlite3.IntegrityError as erreur:
            if _UNICITE in str(erreur):
                return Resultat.DOUBLON
            raise
        if curseur.rowcount == 1:
            return Resultat.OK
        actuelle = lire(connexion, demi_journee_id)
        if actuelle is None:
            return Resultat.ABSENTE
        if (actuelle.date, actuelle.creneau, actuelle.heure_debut) == (iso, creneau, heure):
            return Resultat.OK
        if _verrouillee(connexion, demi_journee_id):
            return Resultat.VERROUILLEE
        return Resultat.HORS_BORNES


def supprimer(connexion: sqlite3.Connection, demi_journee_id: int) -> Resultat:
    """D8 : `DELETE` conditionnel ; les cascades ne peuvent jamais effacer une signature."""
    with db.transaction(connexion):
        curseur = connexion.execute(
            "DELETE FROM demi_journees WHERE id = ? AND NOT " + _EMARGEMENT_EXISTE.format(table="demi_journees"),  # noqa: S608 - fragments constants du module, garde M6 (tests/securite/test_sql_parametre.py)
            (demi_journee_id,),
        )
        if curseur.rowcount == 1:
            return Resultat.OK
        return Resultat.ABSENTE if lire(connexion, demi_journee_id) is None else Resultat.VERROUILLEE
