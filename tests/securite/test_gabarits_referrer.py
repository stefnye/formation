"""Garde M18 : aucun gabarit ne redéfinit la politique de référent (conception 4.6).

Une balise `<meta name="referrer">` (avec ou sans guillemets, avec ou sans espaces autour du `=`),
un attribut `referrerpolicy` ou un `rel="noreferrer"` (la spécification HTML de soumission de
formulaire fait de `noreferrer` une politique de référent : le formulaire n'enverrait plus
l'en-tête Origin/Referer attendu) remplaceraient l'en-tête `Referrer-Policy: same-origin` pour le
document et recréeraient le blocage des formulaires. Le test est donc volontairement large : le mot
`referrer` est interdit dans tout fichier du dossier des gabarits, quelle que soit son extension.
"""

from pathlib import Path

import pytest

DOSSIER_GABARITS = Path(__file__).resolve().parents[2] / "app" / "templates"
GABARITS = sorted(f for f in DOSSIER_GABARITS.rglob("*") if f.is_file())


def test_gabarits_trouves():
    assert GABARITS, "aucun gabarit trouvé : le test de garde passerait à vide"


@pytest.mark.parametrize("gabarit", GABARITS, ids=lambda p: str(p.relative_to(DOSSIER_GABARITS)))
def test_gabarit_sans_politique_referrer(gabarit):
    contenu = gabarit.read_text(encoding="utf-8").lower()
    assert "referrer" not in contenu
