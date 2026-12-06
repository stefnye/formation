"""Active `hygiene_sortie` pour tous les tests de ce dossier (aucune sortie, journaux sans donnée personnelle)."""

import pytest


@pytest.fixture(autouse=True)
def _hygiene_sortie_automatique(hygiene_sortie):
    yield
