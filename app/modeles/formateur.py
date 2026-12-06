"""Accès au compte formateur unique (SQL paramétré uniquement)."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Formateur:
    identifiant: str = field(repr=False)
    mot_de_passe_hash: str = field(repr=False)
    doit_changer_mdp: bool
    mdp_env_hash: str = field(repr=False)


def lire(connexion: sqlite3.Connection) -> Formateur | None:
    ligne = connexion.execute(
        "SELECT identifiant, mot_de_passe_hash, doit_changer_mdp, mdp_env_hash FROM formateur WHERE id = 1"
    ).fetchone()
    if ligne is None:
        return None
    return Formateur(
        identifiant=ligne["identifiant"],
        mot_de_passe_hash=ligne["mot_de_passe_hash"],
        doit_changer_mdp=bool(ligne["doit_changer_mdp"]),
        mdp_env_hash=ligne["mdp_env_hash"],
    )


def inserer(
    connexion: sqlite3.Connection,
    identifiant: str,
    mot_de_passe_hash: str,
    mdp_env_hash: str,
    doit_changer_mdp: bool = True,
) -> None:
    connexion.execute(
        "INSERT INTO formateur (id, identifiant, mot_de_passe_hash, doit_changer_mdp, mdp_env_hash) "
        "VALUES (1, ?, ?, ?, ?)",
        (identifiant, mot_de_passe_hash, int(doit_changer_mdp), mdp_env_hash),
    )


def mettre_a_jour_mot_de_passe(
    connexion: sqlite3.Connection, mot_de_passe_hash: str, doit_changer_mdp: bool
) -> None:
    connexion.execute(
        "UPDATE formateur SET mot_de_passe_hash = ?, doit_changer_mdp = ? WHERE id = 1",
        (mot_de_passe_hash, int(doit_changer_mdp)),
    )


def remplacer_mot_de_passe_si_inchange(
    connexion: sqlite3.Connection, ancien_hash: str, nouveau_hash: str
) -> int:
    """Rehachage conditionnel : n'écrit que si le hash en base est encore `ancien_hash`.

    Renvoie le nombre de lignes modifiées (1, ou 0 si le mot de passe a changé entre-temps).
    `doit_changer_mdp` et `mdp_env_hash` ne sont jamais touchés.
    """
    return connexion.execute(
        "UPDATE formateur SET mot_de_passe_hash = ? WHERE id = 1 AND mot_de_passe_hash = ?",
        (nouveau_hash, ancien_hash),
    ).rowcount


def mettre_a_jour_mdp_env_hash(connexion: sqlite3.Connection, mdp_env_hash: str) -> None:
    connexion.execute("UPDATE formateur SET mdp_env_hash = ? WHERE id = 1", (mdp_env_hash,))
