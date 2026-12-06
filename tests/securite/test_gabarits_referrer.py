"""Garde M18 : aucun gabarit ne redéfinit la politique de référent (conception 4.6).

Une balise `<meta name="referrer">` ou un attribut `referrerpolicy` remplacerait l'en-tête
`Referrer-Policy: same-origin` pour le document et recréerait le blocage des formulaires.
"""

from pathlib import Path

import pytest

DOSSIER_GABARITS = Path(__file__).resolve().parents[2] / "app" / "templates"
GABARITS = sorted(DOSSIER_GABARITS.rglob("*.html"))


def test_gabarits_trouves():
    assert GABARITS, "aucun gabarit trouvé : le test de garde passerait à vide"


@pytest.mark.parametrize("gabarit", GABARITS, ids=lambda p: str(p.relative_to(DOSSIER_GABARITS)))
def test_gabarit_sans_politique_referrer(gabarit):
    contenu = gabarit.read_text(encoding="utf-8").lower()
    assert 'name="referrer"' not in contenu
    assert "name='referrer'" not in contenu
    assert "referrerpolicy" not in contenu
