"""Mention d'information des candidats (RGPD, article 13) sur les deux listes de noms (conception 12.4, H8, Q22).

Le texte est celui de `docs/conception.md` §12.4 (H8), reproduit ici mot pour mot. Les deux listes rendues
(publique et kiosque) doivent l'afficher exactement, une seule fois, sans lien ni script.
"""

import html
import re
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.templating import Jinja2Templates

from app.services import affichage

pytestmark = pytest.mark.usefixtures("hygiene_sortie")

DOSSIER = Path(__file__).resolve().parents[1] / "app" / "templates"
PARTIEL = DOSSIER / "_mention_information.html"
LISTES = ["public/liste_noms.html", "kiosque/liste_noms.html"]
INCLUDE = '{% include "_mention_information.html" %}'

TEXTE_ATTENDU = (
    "Vos données personnelles : votre formateur, responsable du traitement, enregistre votre nom, votre prénom, "
    "votre signature, la date et l'heure de signature, votre présence et le mode d'émargement (QR code ou "
    "signature assistée). Ces éléments servent uniquement à justifier votre présence à la formation, y compris, "
    "le cas échéant, auprès de son financeur. Ils sont conservés 5 ans après la fin de la formation, puis "
    "supprimés. Pour demander à y accéder, à les faire rectifier ou effacer, ou à en limiter l'usage, "
    "adressez-vous au formateur. Vous pouvez aussi adresser une réclamation à la CNIL (cnil.fr)."
)
PARAGRAPHE = re.compile(r'<p class="information">(.*?)</p>', re.S)


def texte_du_paragraphe(source: str) -> str:
    """Contenu du paragraphe d'information, espaces normalisés, balises retirées."""
    corps = PARAGRAPHE.findall(source)
    assert len(corps) == 1, f"{len(corps)} paragraphe(s) d'information au lieu d'un"
    return " ".join(html.unescape(re.sub(r"<[^>]+>", "", corps[0])).split())


def rendre(gabarit: str) -> str:
    """Rendu réel du gabarit avec l'environnement Jinja2 de l'application (même autoescape et mêmes filtres)."""
    modeles = Jinja2Templates(directory=str(DOSSIER))
    for nom_filtre in ("date_courte", "date_avec_jour", "creneau", "date_heure"):
        modeles.env.filters[nom_filtre] = getattr(affichage, nom_filtre)
    contexte = {
        "request": None,
        "formation": SimpleNamespace(nom="Formation de test"),
        "demi_journee": SimpleNamespace(date="2027-01-11", creneau="matin"),
        "lignes": [SimpleNamespace(id=1, libelle="Libellé de test")],
        "jeton": "jeton-de-test",
        "message": None,
    }
    return modeles.env.get_template(gabarit).render(contexte)


def test_texte_du_partiel_est_exact():
    assert texte_du_paragraphe(PARTIEL.read_text(encoding="utf-8")) == TEXTE_ATTENDU


def test_partiel_sans_lien_sans_expression_sans_script():
    contenu = PARTIEL.read_text(encoding="utf-8")
    for interdit in ("<a", "{{", "{%", "<script", "<img", "<form"):
        assert interdit not in contenu.lower(), interdit
    assert re.findall(r"<(\w+)", contenu) == ["p"], "seule balise permise : <p>"


@pytest.mark.parametrize("gabarit", LISTES)
def test_liste_inclut_le_partiel_a_la_place_de_l_ancien_paragraphe(gabarit):
    contenu = (DOSSIER / gabarit).read_text(encoding="utf-8")
    assert contenu.count(INCLUDE) == 1, gabarit
    assert "Votre nom, votre prénom" not in contenu, gabarit


@pytest.mark.parametrize("gabarit", LISTES)
def test_liste_rendue_affiche_le_texte_exact_une_seule_fois(gabarit):
    rendu = rendre(gabarit)
    assert texte_du_paragraphe(rendu) == TEXTE_ATTENDU, gabarit
    assert rendu.count(TEXTE_ATTENDU) == 1, gabarit
    assert "<a " not in rendu.split('<p class="information">')[1].split("</p>")[0], gabarit
