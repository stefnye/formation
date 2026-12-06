"""Accès SQLite : connexions réglées, création/migration du schéma, transactions.

Le SQL est toujours paramétré (`?`), jamais construit par concaténation.
"""

from __future__ import annotations

import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from fastapi import Request

VERSION_SCHEMA = 1
SQLITE_MINIMALE = (3, 37, 0)  # tables STRICT
_FICHIER_SCHEMA = Path(__file__).with_name("schema.sql")


class ErreurBase(Exception):
    """Base inutilisable : l'application refuse de démarrer."""


def verifier_sqlite() -> None:
    if sqlite3.sqlite_version_info < SQLITE_MINIMALE:
        requis = ".".join(map(str, SQLITE_MINIMALE))
        raise ErreurBase(f"SQLite {requis} ou plus récent est requis (version installée : {sqlite3.sqlite_version}).")


def connecter(chemin: Path | str) -> sqlite3.Connection:
    """Ouvre une connexion avec les réglages de la section 2.1 (autocommit, transactions explicites)."""
    connexion = sqlite3.connect(
        str(chemin),
        isolation_level=None,  # transactions gérées explicitement par `transaction()`
        check_same_thread=False,  # dépendance FastAPI et route peuvent tourner dans des threads différents
    )
    connexion.row_factory = sqlite3.Row
    connexion.execute("PRAGMA foreign_keys = ON")
    connexion.execute("PRAGMA secure_delete = ON")
    connexion.execute("PRAGMA journal_mode = WAL")
    connexion.execute("PRAGMA busy_timeout = 5000")
    return connexion


@contextmanager
def transaction(connexion: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """Transaction d'écriture : validée en sortie normale, annulée sur exception."""
    connexion.execute("BEGIN IMMEDIATE")
    try:
        yield connexion
    except BaseException:
        connexion.execute("ROLLBACK")
        raise
    connexion.execute("COMMIT")


def initialiser_schema(connexion: sqlite3.Connection) -> None:
    """Crée le schéma (idempotent) ; refuse une base plus récente que l'application."""
    verifier_sqlite()
    version = connexion.execute("PRAGMA user_version").fetchone()[0]
    if version > VERSION_SCHEMA:
        raise ErreurBase(
            f"La base est en version {version}, plus récente que l'application ({VERSION_SCHEMA})."
        )
    if version == VERSION_SCHEMA:
        return
    schema = _FICHIER_SCHEMA.read_text(encoding="utf-8")
    script = f"BEGIN IMMEDIATE;\n{schema}\nPRAGMA user_version = {VERSION_SCHEMA};\nCOMMIT;"
    try:
        connexion.executescript(script)
    except BaseException:
        if connexion.in_transaction:
            connexion.execute("ROLLBACK")
        raise


def preparer_base(chemin: Path | str) -> None:
    """Crée le dossier et le fichier (droits 600) si besoin, puis initialise le schéma."""
    chemin = Path(chemin)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    if not chemin.exists():
        descripteur = os.open(chemin, os.O_CREAT | os.O_WRONLY, 0o600)
        os.close(descripteur)
    connexion = connecter(chemin)
    try:
        initialiser_schema(connexion)
    finally:
        connexion.close()


def obtenir_connexion(request: Request) -> Iterator[sqlite3.Connection]:
    """Dépendance FastAPI : une connexion par requête, fermée en fin de requête."""
    connexion = connecter(request.app.state.configuration.chemin_base)
    try:
        yield connexion
    finally:
        connexion.close()
