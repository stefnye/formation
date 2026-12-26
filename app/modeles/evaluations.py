"""Évaluation de la formation (docs/evaluation.md 2 et 8.4). SQL paramétré uniquement.

Seul module qui écrit dans les trois tables de l'évaluation
(garde `tests/securite/test_evaluation_garde.py`). Une réponse ne désigne jamais un candidat et n'est pas datée ;
la participation est enregistrée à part, dans la même transaction. Jeton, textes libres et identifiant de réponse
sont masqués dans `repr` et jamais journalisés.
"""

from __future__ import annotations

import secrets
import sqlite3
from dataclasses import dataclass, field
from datetime import date, datetime
from enum import Enum

from app import db
from app.horloge import FUSEAU
from app.modeles import formations

VERSION_QUESTIONNAIRE = 1


@dataclass(frozen=True)
class Evaluation:
    formation_id: int
    jeton: str = field(repr=False)
    version_questionnaire: int
    close_le: int | None
    ouverte: bool


@dataclass(frozen=True)
class ReponseEvaluation:
    """Valeurs déjà validées, un champ par colonne ; `note_h` à `note_j` : 0 = Sans objet."""

    suite: str | None
    suite_precision: str = field(repr=False)
    satisfaction: int | None
    note_a: int | None
    note_b: int | None
    note_c: int | None
    note_d: int | None
    note_e: int | None
    note_f: int | None
    note_g: int | None
    note_h: int | None
    note_i: int | None
    note_j: int | None
    remarques: str = field(repr=False)


@dataclass(frozen=True)
class ReponseEnregistree(ReponseEvaluation):
    id: bytes = field(repr=False)


class Resultat(Enum):
    ENREGISTREE = "enregistree"
    DEJA_REPONDU = "deja_repondu"
    FERMEE = "fermee"
    JETON_INCONNU = "jeton_inconnu"
    CANDIDAT_INCONNU = "candidat_inconnu"


class ResultatOuverture(Enum):
    OUVERTE = "ouverte"
    DEJA_OUVERTE = "deja_ouverte"
    CLOSE = "close"
    HORS_PERIODE = "hors_periode"
    ABSENTE = "absente"  # formation inconnue


class ResultatSuspension(Enum):
    SUSPENDUE = "suspendue"
    DEJA_SUSPENDUE = "deja_suspendue"  # fermée sans être close (suspendue ou jamais ouverte)
    CLOSE = "close"
    ABSENTE = "absente"  # aucune évaluation


def _depuis_ligne(ligne: sqlite3.Row | None) -> Evaluation | None:
    if ligne is None:
        return None
    return Evaluation(
        ligne["formation_id"],
        ligne["jeton"],
        ligne["version_questionnaire"],
        ligne["close_le"],
        bool(ligne["ouverte"]),
    )


def lire_par_formation(base: sqlite3.Connection, formation_id: int) -> Evaluation | None:
    return _depuis_ligne(
        base.execute(
            "SELECT formation_id, jeton, version_questionnaire, close_le, ouverte FROM evaluations WHERE formation_id = ?",
            (formation_id,),
        ).fetchone()
    )


def lire_par_jeton(base: sqlite3.Connection, jeton: str) -> Evaluation | None:
    return _depuis_ligne(
        base.execute(
            "SELECT formation_id, jeton, version_questionnaire, close_le, ouverte FROM evaluations WHERE jeton = ?",
            (jeton,),
        ).fetchone()
    )


def ouvrir(base: sqlite3.Connection, formation_id: int, instant: datetime) -> ResultatOuverture:
    """Ouverture par le formateur, du premier au dernier jour de la formation (dates de Paris).

    Crée l'évaluation et son jeton au premier appel réussi ; le jeton est ensuite conservé. La formation est relue
    et la période contrôlée sous le verrou d'écriture. Hors période, rien n'est écrit. Une évaluation close le reste.
    `instant` doit porter un fuseau.
    """
    if instant.tzinfo is None:
        raise ValueError("L'instant comparé doit porter un fuseau horaire.")
    jour = instant.astimezone(FUSEAU).date()
    with db.transaction(base):
        formation = formations.lire(base, formation_id)
        if formation is None:
            return ResultatOuverture.ABSENTE
        if not date.fromisoformat(formation.date_debut) <= jour <= date.fromisoformat(formation.date_fin):
            existante = lire_par_formation(base, formation_id)
            if existante is not None and existante.close_le is not None:
                return ResultatOuverture.CLOSE
            return ResultatOuverture.HORS_PERIODE
        base.execute(
            "INSERT INTO evaluations (formation_id, jeton, version_questionnaire) VALUES (?, ?, ?) "
            "ON CONFLICT (formation_id) DO NOTHING",
            (formation_id, secrets.token_urlsafe(32), VERSION_QUESTIONNAIRE),
        )
        curseur = base.execute(
            "UPDATE evaluations SET ouverte = 1 WHERE formation_id = ? AND close_le IS NULL AND ouverte = 0",
            (formation_id,),
        )
        if curseur.rowcount == 1:
            return ResultatOuverture.OUVERTE
        if lire_par_formation(base, formation_id).close_le is not None:
            return ResultatOuverture.CLOSE
        return ResultatOuverture.DEJA_OUVERTE


def suspendre(base: sqlite3.Connection, formation_id: int) -> ResultatSuspension:
    """Ferme l'accès sans clore (aucun résultat n'est montré) ; `reprendre` le rétablit."""
    with db.transaction(base):
        curseur = base.execute(
            "UPDATE evaluations SET ouverte = 0 WHERE formation_id = ? AND close_le IS NULL AND ouverte = 1",
            (formation_id,),
        )
        if curseur.rowcount == 1:
            return ResultatSuspension.SUSPENDUE
        evaluation = lire_par_formation(base, formation_id)
        if evaluation is None:
            return ResultatSuspension.ABSENTE
        if evaluation.close_le is not None:
            return ResultatSuspension.CLOSE
        return ResultatSuspension.DEJA_SUSPENDUE


def reprendre(base: sqlite3.Connection, formation_id: int, instant: datetime) -> ResultatOuverture:
    """Reprise après une suspension : mêmes contrôles que l'ouverture (période, non close)."""
    return ouvrir(base, formation_id, instant)


def regenerer_jeton(base: sqlite3.Connection, formation_id: int) -> Evaluation | None:
    """Nouveau jeton, l'ancien cesse d'être accepté ; `None` si l'évaluation est absente ou close."""
    with db.transaction(base):
        curseur = base.execute(
            "UPDATE evaluations SET jeton = ? WHERE formation_id = ? AND close_le IS NULL",
            (secrets.token_urlsafe(32), formation_id),
        )
        return lire_par_formation(base, formation_id) if curseur.rowcount == 1 else None


def clore(base: sqlite3.Connection, formation_id: int, instant: int) -> Evaluation | None:
    """Clôture définitive ; sans effet si déjà close (première date conservée), `None` si absente."""
    with db.transaction(base):
        base.execute(
            "UPDATE evaluations SET close_le = ?, ouverte = 0 WHERE formation_id = ? AND close_le IS NULL",
            (instant, formation_id),
        )
        return lire_par_formation(base, formation_id)


def enregistrer_reponse(
    base: sqlite3.Connection, jeton: str, candidat_id: int, reponse: ReponseEvaluation
) -> Resultat:
    """Participation puis réponse, dans une seule transaction `BEGIN IMMEDIATE` (D4).

    L'évaluation est relue par son jeton sous le verrou d'écriture : une clôture, une suspension ou une régénération
    concurrente ne laisse passer aucune réponse. La fin du dernier jour est vérifiée par l'appelant. Une violation de contrainte de la
    réponse est propagée et annule aussi la participation.
    """
    with db.transaction(base):
        evaluation = lire_par_jeton(base, jeton)
        if evaluation is None:
            return Resultat.JETON_INCONNU
        if evaluation.close_le is not None or not evaluation.ouverte:
            return Resultat.FERMEE
        appartient = base.execute(
            "SELECT 1 FROM candidats WHERE id = ? AND formation_id = ?", (candidat_id, evaluation.formation_id)
        ).fetchone()
        if appartient is None:
            return Resultat.CANDIDAT_INCONNU
        try:
            base.execute(
                "INSERT INTO participations_evaluation (formation_id, candidat_id) VALUES (?, ?)",
                (evaluation.formation_id, candidat_id),
            )
        except sqlite3.IntegrityError:
            return Resultat.DEJA_REPONDU  # instruction annulée par SQLite : rien d'écrit
        base.execute(
            "INSERT INTO reponses_evaluation (id, formation_id, version_questionnaire, suite, suite_precision, "
            "satisfaction, note_a, note_b, note_c, note_d, note_e, note_f, note_g, note_h, note_i, note_j, remarques) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                secrets.token_bytes(16),
                evaluation.formation_id,
                evaluation.version_questionnaire,
                reponse.suite,
                reponse.suite_precision,
                reponse.satisfaction,
                reponse.note_a,
                reponse.note_b,
                reponse.note_c,
                reponse.note_d,
                reponse.note_e,
                reponse.note_f,
                reponse.note_g,
                reponse.note_h,
                reponse.note_i,
                reponse.note_j,
                reponse.remarques,
            ),
        )
    return Resultat.ENREGISTREE


def nombre_reponses(base: sqlite3.Connection, formation_id: int) -> int:
    return base.execute("SELECT COUNT(*) FROM reponses_evaluation WHERE formation_id = ?", (formation_id,)).fetchone()[0]


def lister_reponses(base: sqlite3.Connection, formation_id: int) -> list[ReponseEnregistree]:
    """Dans l'ordre des clés aléatoires, jamais dans l'ordre d'arrivée (M39)."""
    lignes = base.execute(
        "SELECT id, suite, suite_precision, satisfaction, note_a, note_b, note_c, note_d, note_e, note_f, note_g, "
        "note_h, note_i, note_j, remarques FROM reponses_evaluation WHERE formation_id = ? ORDER BY id",
        (formation_id,),
    ).fetchall()
    return [ReponseEnregistree(**dict(ligne)) for ligne in lignes]


def supprimer_reponse(base: sqlite3.Connection, formation_id: int, reponse_id: bytes) -> bool:
    """Vrai si la réponse de cette formation a été supprimée ; la participation reste."""
    with db.transaction(base):
        curseur = base.execute(
            "DELETE FROM reponses_evaluation WHERE id = ? AND formation_id = ?", (reponse_id, formation_id)
        )
    return curseur.rowcount == 1
