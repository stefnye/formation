"""Fixtures communes : configuration temporaire, base temporaire, application, horloge."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app import db, horloge
from app.config import Configuration, charger_configuration
from app.main import create_app

# Clé de test uniquement (pas un secret réel) : 40 octets.
CLE_DE_TEST = "cle-de-test-uniquement-0123456789-abcdefgh"
URL_PUBLIQUE_TEST = "http://192.168.1.20:8000"


@pytest.fixture
def configuration(tmp_path) -> Configuration:
    fichier = tmp_path / "emargement.toml"
    fichier.write_text(
        f'[application]\nurl_publique = "{URL_PUBLIQUE_TEST}"\n'
        f'[base]\nchemin = "{tmp_path / "test.sqlite3"}"\n',
        encoding="utf-8",
    )
    return charger_configuration(
        {"EMARGEMENT_CLE_SECRETE": CLE_DE_TEST, "EMARGEMENT_CONFIG": str(fichier)}
    )


@pytest.fixture
def connexion(configuration):
    db.preparer_base(configuration.chemin_base)
    c = db.connecter(configuration.chemin_base)
    yield c
    c.close()


@pytest.fixture
def app(configuration):
    return create_app(configuration)


@pytest.fixture
def client(app):
    return TestClient(app, base_url=URL_PUBLIQUE_TEST)


@pytest.fixture
def horloge_figee():
    """Fige l'horloge ; retourne une fonction `fixer(datetime_aware)`."""

    def fixer(instant: datetime) -> None:
        horloge.definir_source(lambda: instant)

    fixer(datetime(2026, 12, 6, 9, 0, tzinfo=timezone.utc))
    yield fixer
    horloge.definir_source(None)
