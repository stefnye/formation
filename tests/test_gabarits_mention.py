"""Mention d'information des candidats (RGPD, article 13) sur les deux listes de noms (conception 12.4, H8, Q22).

Le texte est celui de `docs/conception.md` §12.4 (H8), reproduit ici mot pour mot. Les deux listes rendues
(publique et kiosque) doivent l'afficher exactement, une seule fois, sans lien ni script. Depuis X7 et H11, le
gabarit ajoute deux lignes d'identité (responsable du traitement, contact) après ce paragraphe (Q30, Q32).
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
PARTIEL_NOM = "_mention_information.html"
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
LIGNE_RESPONSABLE = (
    '{% if responsable %}<p class="information">Responsable du traitement : {{ responsable }}</p>{% endif %}'
)
LIGNE_CONTACT = (
    '{% if contact %}<p class="information">Contact pour les données personnelles : {{ contact }}</p>{% endif %}'
)
SAIN = PARTIEL.read_text(encoding="utf-8")

PARAGRAPHE = re.compile(r'<p class="information">(.*?)</p>', re.S)
BALISES_JINJA = re.compile(r"\{%.*?%\}|\{\{.*?\}\}", re.S)
BALISES_JINJA_ATTENDUES = [
    "{% if responsable %}",
    "{{ responsable }}",
    "{% endif %}",
    "{% if contact %}",
    "{{ contact }}",
    "{% endif %}",
]
INTERDITS = ["<a", "href", "mailto:", "tel:", "<script", "<img", "<form"]
OUVRANT = '<p class="information">'
PARAGRAPHE_OUVRANT = re.compile(r"<p\b[^>]*>")


def premier_paragraphe(source: str) -> str | None:
    """Texte du premier paragraphe d'information (H8), espaces normalisées, balises retirées."""
    corps = PARAGRAPHE.findall(source)
    if not corps:
        return None
    return " ".join(html.unescape(re.sub(r"<[^>]+>", "", corps[0])).split())


def anomalies(source: str) -> set[str]:
    """Écarts au gabarit. Une étiquette par branche (et par interdit) : un témoin ne doit en produire qu'une."""
    trouvees = set()
    if premier_paragraphe(source) != TEXTE_ATTENDU:
        trouvees.add("texte H8")
    if BALISES_JINJA.findall(source) != BALISES_JINJA_ATTENDUES:
        trouvees.add("balises Jinja2")
    minuscules = source.lower()
    for interdit in INTERDITS:
        if interdit in minuscules:
            trouvees.add(f"interdit {interdit}")
    # Liste fermée : hors balises Jinja2 et des trois paragraphes attendus, aucun `<` ni `>`.
    reste = BALISES_JINJA.sub("", source).replace(OUVRANT, "").replace("</p>", "")
    if "<" in reste or ">" in reste or PARAGRAPHE_OUVRANT.findall(source) != [OUVRANT] * 3:
        trouvees.add("balises HTML")
    return trouvees


def rendre(gabarit: str, **identite) -> str:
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
    contexte.update(identite)
    return modeles.env.get_template(gabarit).render(contexte)


def test_texte_du_premier_paragraphe_est_le_texte_h8():
    assert premier_paragraphe(SAIN) == TEXTE_ATTENDU


def test_partiel_sain_sans_anomalie():
    assert anomalies(SAIN) == set()


def test_partiel_contient_les_deux_lignes_d_identite_dans_l_ordre():
    assert SAIN.splitlines()[1:] == [LIGNE_RESPONSABLE, LIGNE_CONTACT]


def _lignes_identite_inversees():
    return SAIN.replace(LIGNE_RESPONSABLE + "\n" + LIGNE_CONTACT, LIGNE_CONTACT + "\n" + LIGNE_RESPONSABLE)


TEMOINS_FAUTIFS = {
    "texte H8 modifié d'un mot": (SAIN.replace("réclamation", "plainte", 1), {"texte H8"}),
    "|safe sur responsable": (SAIN.replace("{{ responsable }}", "{{ responsable|safe }}"), {"balises Jinja2"}),
    "|safe sur contact": (SAIN.replace("{{ contact }}", "{{ contact|safe }}"), {"balises Jinja2"}),
    "variable autre que responsable et contact": (
        SAIN.replace("{{ contact }}", "{{ autre }}"),
        {"balises Jinja2"},
    ),
    "ordre contact puis responsable": (_lignes_identite_inversees(), {"balises Jinja2"}),
    "lien <a href=\"/\">": (SAIN + '<a href="/">Accueil</a>\n', {"interdit <a", "interdit href", "balises HTML"}),
    "<a> seul": (SAIN + "<a>x</a>\n", {"interdit <a", "balises HTML"}),
    "href seul": (SAIN + "href\n", {"interdit href"}),
    "mailto: en texte": (SAIN + "mailto:x@exemple.invalid\n", {"interdit mailto:"}),
    "tel:": (SAIN + "tel:0102030405\n", {"interdit tel:"}),
    "<script>": (SAIN + "<script></script>\n", {"interdit <script", "balises HTML"}),
    "<img>": (SAIN + '<img src="x">\n', {"interdit <img", "balises HTML"}),
    "<form>": (SAIN + "<form></form>\n", {"interdit <form", "balises HTML"}),
    "meta refresh en fin de première ligne": (
        SAIN.replace("(cnil.fr).</p>", '(cnil.fr).</p><meta http-equiv="refresh" content="30;url=https://exemple.invalid/">'),
        {"balises HTML"},
    ),
    "iframe en fin de première ligne": (
        SAIN.replace("(cnil.fr).</p>", '(cnil.fr).</p><iframe src="https://exemple.invalid/"></iframe>'),
        {"balises HTML"},
    ),
    "style en fin de troisième ligne": (
        SAIN.replace(LIGNE_CONTACT, LIGNE_CONTACT + "<style>p{display:none}</style>"),
        {"balises HTML"},
    ),
    "onclick sur le paragraphe d'identité": (
        SAIN.replace('<p class="information">Responsable', '<p class="information" onclick="x()">Responsable'),
        {"balises HTML"},
    ),
    "quatrième paragraphe d'information": (SAIN + '<p class="information">Texte ajouté</p>\n', {"balises HTML"}),
}


@pytest.mark.parametrize("nom", list(TEMOINS_FAUTIFS))
def test_garde_repere_chaque_temoin_fautif(nom):
    source, attendu = TEMOINS_FAUTIFS[nom]
    assert source != SAIN, "le témoin doit différer du fichier livré"
    assert anomalies(source) == attendu, nom


def test_partiel_ne_contient_pas_de_lien_ni_de_script():
    minuscules = SAIN.lower()
    for interdit in INTERDITS:
        assert interdit not in minuscules, interdit


def test_seules_balises_jinja_attendues_dans_l_ordre():
    assert BALISES_JINJA.findall(SAIN) == BALISES_JINJA_ATTENDUES


@pytest.mark.parametrize("gabarit", LISTES)
def test_liste_inclut_le_partiel_a_la_place_de_l_ancien_paragraphe(gabarit):
    contenu = (DOSSIER / gabarit).read_text(encoding="utf-8")
    assert contenu.count(INCLUDE) == 1, gabarit
    assert "Votre nom, votre prénom" not in contenu, gabarit


@pytest.mark.parametrize("gabarit", LISTES)
def test_liste_rendue_affiche_le_texte_exact_une_seule_fois(gabarit):
    rendu = rendre(gabarit)
    assert premier_paragraphe(rendu) == TEXTE_ATTENDU, gabarit
    assert rendu.count(TEXTE_ATTENDU) == 1, gabarit
    assert "<a " not in rendu.split('<p class="information">')[1].split("</p>")[0], gabarit


def test_rendu_responsable_script_echappe():
    rendu = rendre(PARTIEL_NOM, responsable="<script>alert(1)</script>")
    assert "<script" not in rendu
    assert "Responsable du traitement : &lt;script&gt;alert(1)&lt;/script&gt;</p>" in rendu


def test_rendu_contact_lien_echappe_sans_lien_cree():
    lien = '<a href="mailto:x@exemple.invalid">x</a>'
    rendu = rendre(PARTIEL_NOM, contact=lien)
    assert "<a" not in rendu
    assert "Contact pour les données personnelles : &lt;a href=&#34;mailto:x@exemple.invalid&#34;&gt;" in rendu


def test_rendu_mailto_reste_du_texte():
    rendu = rendre(PARTIEL_NOM, contact="mailto:x@exemple.invalid")
    assert "<a" not in rendu
    assert "Contact pour les données personnelles : mailto:x@exemple.invalid</p>" in rendu


@pytest.mark.parametrize("responsable,contact", [(None, None), ("", ""), (None, ""), ("", None)])
def test_identite_absente_ou_vide_un_seul_paragraphe(responsable, contact):
    rendu = rendre(PARTIEL_NOM, responsable=responsable, contact=contact)
    assert len(PARAGRAPHE.findall(rendu)) == 1
    assert premier_paragraphe(rendu) == TEXTE_ATTENDU
    assert "Responsable du traitement" not in rendu
    assert "Contact pour les données personnelles" not in rendu


def test_responsable_seul_affiche_sa_ligne():
    rendu = rendre(PARTIEL_NOM, responsable="Formateur de test", contact=None)
    assert len(PARAGRAPHE.findall(rendu)) == 2
    assert "Responsable du traitement : Formateur de test</p>" in rendu
    assert "Contact pour les données personnelles" not in rendu


def test_contact_seul_affiche_sa_ligne():
    rendu = rendre(PARTIEL_NOM, responsable="", contact="contact.test@exemple.invalid")
    assert len(PARAGRAPHE.findall(rendu)) == 2
    assert "Contact pour les données personnelles : contact.test@exemple.invalid</p>" in rendu
    assert "Responsable du traitement" not in rendu


def test_deux_lignes_d_identite_dans_l_ordre():
    rendu = rendre(PARTIEL_NOM, responsable="Formateur de test", contact="contact.test@exemple.invalid")
    assert len(PARAGRAPHE.findall(rendu)) == 3
    assert rendu.index("Responsable du traitement") < rendu.index("Contact pour les données personnelles")


@pytest.mark.parametrize("gabarit", LISTES)
def test_liste_avec_identite_affiche_les_deux_lignes_apres_la_mention(gabarit):
    rendu = rendre(gabarit, responsable="Formateur de test", contact="contact.test@exemple.invalid")
    assert premier_paragraphe(rendu) == TEXTE_ATTENDU, gabarit
    assert rendu.count("Responsable du traitement : Formateur de test</p>") == 1, gabarit
    assert rendu.count("Contact pour les données personnelles : contact.test@exemple.invalid</p>") == 1, gabarit


# Mention d'information de l'évaluation (H15, docs/evaluation.md §3.5 et §8.1 h1 à h3).
# Partiel nouveau, rendu seul ici : EV3 l'inclura en tête du questionnaire. Ses témoins fautifs sont
# h1 (un mot du texte changé), h2 (un lien ajouté) et h3 (une ligne d'identité retirée).

PARTIEL_EVALUATION = DOSSIER / "_mention_evaluation.html"
PARTIEL_EVALUATION_NOM = "_mention_evaluation.html"
SAIN_EVALUATION = PARTIEL_EVALUATION.read_text(encoding="utf-8")

TEXTE_EVALUATION_ATTENDU = (
    "Ce questionnaire est facultatif. Votre formateur, responsable du traitement, l'utilise pour évaluer et "
    "améliorer la formation et, le cas échéant, en rendre compte à son financeur ou à son certificateur qualité. "
    "Votre nom sert uniquement à vérifier que vous ne répondez qu'une fois : il n'est pas enregistré avec vos "
    "réponses, qui ne peuvent donc pas vous être restituées ni être modifiées après envoi. N'indiquez pas dans les "
    "zones de texte d'informations personnelles vous concernant ou concernant d'autres personnes. Les réponses sont "
    "conservées 5 ans après la fin de la formation, puis supprimées. Pour toute question ou pour exercer vos droits, "
    "adressez-vous au formateur. Vous pouvez aussi adresser une réclamation à la CNIL (cnil.fr)."
)


def anomalies_evaluation(source: str) -> set[str]:
    """Écarts au gabarit de la mention de l'évaluation. Une étiquette par branche ; un témoin n'en produit qu'une."""
    trouvees = set()
    if premier_paragraphe(source) != TEXTE_EVALUATION_ATTENDU:
        trouvees.add("texte h1")
    if BALISES_JINJA.findall(source) != BALISES_JINJA_ATTENDUES:
        trouvees.add("balises Jinja2")
    minuscules = source.lower()
    for interdit in INTERDITS:
        if interdit in minuscules:
            trouvees.add(f"interdit {interdit}")
    reste = BALISES_JINJA.sub("", source).replace(OUVRANT, "").replace("</p>", "")
    if "<" in reste or ">" in reste or PARAGRAPHE_OUVRANT.findall(source) != [OUVRANT] * 3:
        trouvees.add("balises HTML")
    return trouvees


TEMOINS_FAUTIFS_EVALUATION = {
    "h1 : un mot du texte changé": (
        SAIN_EVALUATION.replace("facultatif", "obligatoire", 1),
        {"texte h1"},
    ),
    "h2 : lien ajouté dans la mention": (
        SAIN_EVALUATION.replace("(cnil.fr).", '(<a href="https://exemple.invalid/">cnil.fr</a>).', 1),
        {"interdit <a", "interdit href", "balises HTML"},
    ),
    "h3 : ligne d'identité retirée": (
        SAIN_EVALUATION.replace(LIGNE_CONTACT + "\n", ""),
        {"balises Jinja2", "balises HTML"},
    ),
}


def test_mention_evaluation_texte_exact_une_seule_fois():
    assert premier_paragraphe(SAIN_EVALUATION) == TEXTE_EVALUATION_ATTENDU
    assert SAIN_EVALUATION.count(TEXTE_EVALUATION_ATTENDU) == 1


def test_mention_evaluation_partiel_sain_sans_anomalie():
    assert anomalies_evaluation(SAIN_EVALUATION) == set()


def test_mention_evaluation_identite_dans_l_ordre():
    assert SAIN_EVALUATION.splitlines()[1:] == [LIGNE_RESPONSABLE, LIGNE_CONTACT]


def test_mention_evaluation_seules_balises_jinja_attendues():
    assert BALISES_JINJA.findall(SAIN_EVALUATION) == BALISES_JINJA_ATTENDUES


def test_mention_evaluation_sans_lien_ni_script():
    minuscules = SAIN_EVALUATION.lower()
    for interdit in INTERDITS:
        assert interdit not in minuscules, interdit


@pytest.mark.parametrize("nom", list(TEMOINS_FAUTIFS_EVALUATION))
def test_garde_mention_evaluation_repere_chaque_temoin_fautif(nom):
    source, attendu = TEMOINS_FAUTIFS_EVALUATION[nom]
    assert source != SAIN_EVALUATION, "le témoin doit différer du fichier livré"
    assert anomalies_evaluation(source) == attendu, nom


def test_rendu_mention_evaluation_seule_sans_identite():
    rendu = rendre(PARTIEL_EVALUATION_NOM, responsable=None, contact=None)
    assert len(PARAGRAPHE.findall(rendu)) == 1
    assert premier_paragraphe(rendu) == TEXTE_EVALUATION_ATTENDU
    assert rendu.count(TEXTE_EVALUATION_ATTENDU) == 1
    assert "Responsable du traitement" not in rendu
    assert "Contact pour les données personnelles" not in rendu


def test_rendu_mention_evaluation_avec_identite_dans_l_ordre():
    rendu = rendre(PARTIEL_EVALUATION_NOM, responsable="Formateur de test", contact="contact.test@exemple.invalid")
    assert len(PARAGRAPHE.findall(rendu)) == 3
    assert premier_paragraphe(rendu) == TEXTE_EVALUATION_ATTENDU
    assert rendu.count("Responsable du traitement : Formateur de test</p>") == 1
    assert rendu.count("Contact pour les données personnelles : contact.test@exemple.invalid</p>") == 1
    assert rendu.index("Responsable du traitement") < rendu.index("Contact pour les données personnelles")


def test_rendu_mention_evaluation_responsable_script_echappe():
    rendu = rendre(PARTIEL_EVALUATION_NOM, responsable="<script>alert(1)</script>", contact=None)
    assert "<script" not in rendu
    assert "Responsable du traitement : &lt;script&gt;alert(1)&lt;/script&gt;</p>" in rendu
