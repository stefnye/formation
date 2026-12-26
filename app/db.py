"""Accès SQLite : connexions réglées, création/migration du schéma, transactions.

Le SQL est toujours paramétré (`?`), jamais construit par concaténation.
"""

from __future__ import annotations

import logging
import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from fastapi import Request

VERSION_SCHEMA = 5
SQLITE_MINIMALE = (3, 37, 0)  # tables STRICT
_FICHIER_SCHEMA = Path(__file__).with_name("schema.sql")
journal = logging.getLogger("emargement.db")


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
    # Explicite : la valeur par défaut dépend de la compilation de SQLite ; NORMAL en WAL peut perdre, après une
    # coupure de la machine, des transactions déjà annoncées au candidat (§15.9.1).
    connexion.execute("PRAGMA synchronous = FULL")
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


# Migrations : `MIGRATIONS[n]` fait passer la base de la version n - 1 à la version n (une seule transaction).
# Le script de la version 2 reprend la section 2.5 bis de la conception ; `schema.sql` contient le schéma complet
# (base neuve) et doit aboutir au même résultat (test d'équivalence des deux chemins dans tests/test_db.py).
# `CREATE TABLE` sans `IF NOT EXISTS` : une table préexistante fait échouer la migration, qui est annulée.
MIGRATIONS: dict[int, str] = {
    2: """
ALTER TABLE parametres ADD COLUMN numero_declaration TEXT NOT NULL DEFAULT ''
    CHECK (length(numero_declaration) <= 20);
ALTER TABLE parametres ADD COLUMN cachet_sur_feuilles INTEGER NOT NULL DEFAULT 0
    CHECK (cachet_sur_feuilles IN (0, 1));
ALTER TABLE parametres ADD COLUMN contact_donnees TEXT NOT NULL DEFAULT ''
    CHECK (length(contact_donnees) <= 200);
CREATE TABLE images_entete (
    nature  TEXT PRIMARY KEY CHECK (nature IN ('logo', 'cachet')),
    png     BLOB NOT NULL CHECK (length(png) BETWEEN 8 AND 1200000
                                 AND substr(png, 1, 8) = X'89504E470D0A1A0A'),
    largeur INTEGER NOT NULL CHECK (largeur BETWEEN 1 AND 600),
    hauteur INTEGER NOT NULL CHECK (hauteur BETWEEN 1 AND 600)
) STRICT;
""",
    3: """
CREATE TABLE appareils_reconnus (
    jeton_hash   TEXT PRIMARY KEY CHECK (length(jeton_hash) = 64),
    formateur_id INTEGER NOT NULL REFERENCES formateur(id) ON DELETE CASCADE,
    expire_le    INTEGER NOT NULL CHECK (expire_le > 0)
) STRICT;
CREATE TRIGGER oubli_appareils_apres_reinitialisation
AFTER UPDATE OF mdp_env_hash ON formateur
BEGIN
    DELETE FROM appareils_reconnus;
END;
""",
    4: """
CREATE TABLE evaluations (
    formation_id          INTEGER PRIMARY KEY REFERENCES formations(id) ON DELETE CASCADE,
    jeton                 TEXT NOT NULL UNIQUE CHECK (length(jeton) = 43),
    version_questionnaire INTEGER NOT NULL CHECK (version_questionnaire = 1),
    close_le              INTEGER CHECK (close_le IS NULL OR close_le > 0)
) STRICT;
CREATE TABLE participations_evaluation (
    formation_id INTEGER NOT NULL REFERENCES evaluations(formation_id) ON DELETE CASCADE,
    candidat_id  INTEGER NOT NULL,
    PRIMARY KEY (formation_id, candidat_id),
    FOREIGN KEY (formation_id, candidat_id)
        REFERENCES candidats(formation_id, id) ON DELETE CASCADE
) STRICT, WITHOUT ROWID;
CREATE TABLE reponses_evaluation (
    id                    BLOB PRIMARY KEY CHECK (typeof(id) = 'blob' AND length(id) = 16),
    formation_id          INTEGER NOT NULL REFERENCES evaluations(formation_id) ON DELETE CASCADE,
    version_questionnaire INTEGER NOT NULL CHECK (version_questionnaire = 1),
    suite                 TEXT CHECK (suite IN ('oui', 'non')),
    suite_precision       TEXT NOT NULL DEFAULT '' CHECK (length(suite_precision) <= 500),
    satisfaction          INTEGER CHECK (satisfaction BETWEEN 1 AND 5),
    note_a INTEGER CHECK (note_a BETWEEN 1 AND 5),
    note_b INTEGER CHECK (note_b BETWEEN 1 AND 5),
    note_c INTEGER CHECK (note_c BETWEEN 1 AND 5),
    note_d INTEGER CHECK (note_d BETWEEN 1 AND 5),
    note_e INTEGER CHECK (note_e BETWEEN 1 AND 5),
    note_f INTEGER CHECK (note_f BETWEEN 1 AND 5),
    note_g INTEGER CHECK (note_g BETWEEN 1 AND 5),
    note_h INTEGER CHECK (note_h BETWEEN 0 AND 5),
    note_i INTEGER CHECK (note_i BETWEEN 0 AND 5),
    note_j INTEGER CHECK (note_j BETWEEN 0 AND 5),
    remarques             TEXT NOT NULL DEFAULT '' CHECK (length(remarques) <= 2000),
    CHECK (suite_precision = '' OR suite IS NOT NULL),
    CHECK (suite IS NOT NULL OR suite_precision <> '' OR satisfaction IS NOT NULL
           OR coalesce(note_a, note_b, note_c, note_d, note_e, note_f, note_g,
                       note_h, note_i, note_j) IS NOT NULL
           OR remarques <> '')
) STRICT, WITHOUT ROWID;
CREATE INDEX idx_reponses_evaluation_formation ON reponses_evaluation(formation_id, id);
""",
    5: """
ALTER TABLE evaluations ADD COLUMN ouverte INTEGER NOT NULL DEFAULT 0 CHECK (ouverte IN (0, 1)) CHECK (close_le IS NULL OR ouverte = 0);
""",
}


def _instructions(script: str) -> list[str]:
    """Découpe un script en instructions complètes (`sqlite3.complete_statement`), sans exécuter de script.

    `executescript` validerait une transaction ouverte : on exécute donc instruction par instruction, ce qui
    permet de relire la version DANS la transaction `BEGIN IMMEDIATE` (deux démarrages simultanés).
    """
    instructions: list[str] = []
    courante = ""
    for ligne in script.splitlines(keepends=True):
        courante += ligne
        if sqlite3.complete_statement(courante):
            if courante.strip():
                instructions.append(courante)
            courante = ""
    if courante.strip() and not all(l.strip().startswith("--") or not l.strip() for l in courante.splitlines()):
        raise ErreurBase("Script de schéma incomplet.")
    return instructions


def initialiser_schema(connexion: sqlite3.Connection) -> None:
    """Crée le schéma (base neuve) ou migre la base ; refuse une base plus récente que l'application.

    Tout se passe dans une transaction `BEGIN IMMEDIATE`, version relue à l'intérieur, `user_version` écrit
    dans la même transaction : un échec laisse la base dans sa version d'origine.
    """
    verifier_sqlite()
    version = connexion.execute("PRAGMA user_version").fetchone()[0]
    if version > VERSION_SCHEMA:
        raise ErreurBase(
            f"La base est en version {version}, plus récente que l'application ({VERSION_SCHEMA})."
        )
    if version == VERSION_SCHEMA:
        return
    connexion.execute("BEGIN IMMEDIATE")
    try:
        version = connexion.execute("PRAGMA user_version").fetchone()[0]  # relue sous verrou
        if version > VERSION_SCHEMA:
            raise ErreurBase(
                f"La base est en version {version}, plus récente que l'application ({VERSION_SCHEMA})."
            )
        if version < VERSION_SCHEMA:
            if version == 0:  # base neuve (ou rejeu du schéma complet, idempotent) : schéma n° VERSION_SCHEMA
                scripts = [_FICHIER_SCHEMA.read_text(encoding="utf-8")]
            else:
                scripts = [MIGRATIONS[n] for n in range(version + 1, VERSION_SCHEMA + 1)]
            for script in scripts:
                for instruction in _instructions(script):
                    connexion.execute(instruction)
            connexion.execute(f"PRAGMA user_version = {VERSION_SCHEMA}")
        connexion.execute("COMMIT")
    except BaseException:
        if connexion.in_transaction:
            connexion.execute("ROLLBACK")
        raise


def preparer_base(chemin: Path | str) -> None:
    """Crée le dossier (700) et le fichier (600) si besoin, puis initialise le schéma.

    Un dossier créé ici est en 700 quel que soit l'umask ; un dossier préexistant n'est pas modifié (choix de
    l'utilisateur). Un fichier préexistant plus ouvert que 600 est ramené à 600 (avertissement sans chemin) ;
    les fichiers `-wal` et `-shm` prennent les droits du fichier principal.
    """
    chemin = Path(chemin)
    if not chemin.parent.exists():
        chemin.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if chemin.parent.stat().st_mode & 0o777 != 0o700:  # `mkdir(mode)` est filtré par l'umask : on l'impose
            os.chmod(chemin.parent, 0o700)
    if not chemin.exists():
        descripteur = os.open(chemin, os.O_CREAT | os.O_WRONLY, 0o600)
        os.close(descripteur)
    mode = chemin.stat().st_mode & 0o777
    if mode != 0o600:  # l'umask a pu retirer un bit à la création (ex. 400) : lecture et écriture du propriétaire
        os.chmod(chemin, 0o600)
        if mode & 0o177:  # un bit de groupe, d'autres ou d'exécution : plus ouvert que 600
            journal.warning("Droits du fichier de la base trop ouverts : ramenés à 600.")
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
