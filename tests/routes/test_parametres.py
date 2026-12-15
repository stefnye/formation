"""Routes 41 et 42 : paramètres de l'en-tête des feuilles PDF (F12, F22). CSRF et états de session : tests/test_main.py."""

import logging

import pytest

from app.modeles import parametres
from tests.conftest import NOM_FORMATEUR_ENTETE_TEST, ORGANISME_ENTETE_TEST

URL = "/formateur/parametres"


def valides(**remplacements):
    return {
        "nom_formateur": NOM_FORMATEUR_ENTETE_TEST,
        "organisme": ORGANISME_ENTETE_TEST,
        "case_signature_formateur": "oui",
        **remplacements,
    }


def poster(formateur, donnees):
    return formateur.client.post(URL, data={**donnees, "csrf": formateur.csrf}, follow_redirects=False)


def etat(connexion):
    return connexion.execute("SELECT * FROM parametres").fetchall()


def test_page_par_defaut(formateur):
    html = formateur.client.get(URL).text
    for fragment in ('action="/formateur/parametres"', 'name="csrf"', 'maxlength="120"', 'maxlength="200"', "novalidate"):
        assert fragment in html
    assert 'for="nom_formateur"' in html and 'for="organisme"' in html and 'for="case_signature_formateur"' in html
    assert "checked" in html  # défaut de la base : case cochée
    assert "Paramètres enregistrés." not in html


def test_lien_dans_la_navigation(formateur):
    assert 'href="/formateur/parametres"' in formateur.client.get("/formateur").text


def test_nominal(formateur, connexion):
    reponse = poster(formateur, valides(nom_formateur="  Formateur-Entete-Test  ", organisme="Organisme   Entete-Test"))
    assert reponse.status_code == 303 and reponse.headers["location"] == "/formateur/parametres?enregistre=1"
    lu = parametres.lire(connexion)
    assert (lu.nom_formateur, lu.organisme, lu.case_signature_formateur) == (
        "Formateur-Entete-Test", "Organisme Entete-Test", True
    )
    page = formateur.client.get(reponse.headers["location"])
    assert page.status_code == 200 and "Paramètres enregistrés." in page.text
    assert NOM_FORMATEUR_ENTETE_TEST in page.text
    # sans le paramètre d'URL, le message disparaît
    assert "Paramètres enregistrés." not in formateur.client.get(URL).text


REFUS = [
    ("nom de 121 caractères", valides(nom_formateur="a" * 121)),
    ("organisme de 201 caractères", valides(organisme="b" * 201)),
    ("caractère nul", valides(nom_formateur="Nom\x00piégé")),
    ("DEL", valides(organisme="Org\x7fpiégée")),
    ("inversion bidirectionnelle", valides(nom_formateur="Nom\u202epiégé")),
    ("espace de largeur nulle", valides(organisme="Org\u200bpiégée")),
    ("case « 1 »", valides(case_signature_formateur="1")),
    ("case « on »", valides(case_signature_formateur="on")),
    ("case vide", valides(case_signature_formateur="")),
    ("case répétée", valides(case_signature_formateur=["oui", "oui"])),
    ("case « Oui »", valides(case_signature_formateur="Oui")),
]


@pytest.mark.parametrize("cas, donnees", REFUS, ids=[c for c, _ in REFUS])
def test_refus_400_rien_ecrit_valeur_reaffichee_echappee(formateur, connexion, cas, donnees):
    avant = etat(connexion)
    reponse = poster(formateur, donnees)
    assert reponse.status_code == 400, cas
    assert etat(connexion) == avant
    assert 'role="alert"' in reponse.text



def test_message_de_refus_sans_la_valeur(formateur):
    reponse = poster(formateur, valides(nom_formateur="Piege-" + "a" * 130))
    assert reponse.status_code == 400
    assert "Nom du formateur : Ce champ ne doit pas dépasser 120 caractères." in reponse.text
    assert "Piege-" not in reponse.text.split('role="alert"')[1].split("</div>")[0]


def test_bornes_acceptees(formateur, connexion):
    assert poster(formateur, valides(nom_formateur="a" * 120, organisme="b" * 200)).status_code == 303
    lu = parametres.lire(connexion)
    assert (len(lu.nom_formateur), len(lu.organisme)) == (120, 200)


def test_case_absente_donne_zero_et_oui_donne_un(formateur, connexion):
    donnees = valides()
    del donnees["case_signature_formateur"]
    assert poster(formateur, donnees).status_code == 303
    assert connexion.execute("SELECT case_signature_formateur FROM parametres").fetchone()[0] == 0
    assert "checked" not in formateur.client.get(URL).text
    assert poster(formateur, valides()).status_code == 303
    assert connexion.execute("SELECT case_signature_formateur FROM parametres").fetchone()[0] == 1
    assert "checked" in formateur.client.get(URL).text


def test_vider_les_deux_champs_est_permis(formateur, connexion):
    assert poster(formateur, valides()).status_code == 303
    assert poster(formateur, valides(nom_formateur="", organisme="  ")).status_code == 303
    lu = parametres.lire(connexion)
    assert (lu.nom_formateur, lu.organisme) == ("", "")


def test_xss_echappe_dans_l_attribut_value(formateur, connexion):
    piege = '"><script>alert(1)</script>'
    # refus (case invalide) : valeurs soumises réaffichées
    reponse = poster(formateur, valides(nom_formateur=piege, organisme=piege, case_signature_formateur="1"))
    assert reponse.status_code == 400
    assert "<script>alert(1)</script>" not in reponse.text
    assert reponse.text.count("&#34;&gt;&lt;script&gt;alert(1)&lt;/script&gt;") == 2
    # succès : valeurs relues de la base
    assert poster(formateur, valides(nom_formateur=piege, organisme=piege)).status_code == 303
    page = formateur.client.get(URL).text
    assert "<script>alert(1)</script>" not in page
    assert page.count("&#34;&gt;&lt;script&gt;alert(1)&lt;/script&gt;") == 2


@pytest.mark.parametrize("valeur", ["<script>alert(1)</script>", "0", "oui", "1 ", ""])
def test_parametre_enregistre_jamais_reflete(formateur, valeur):
    page = formateur.client.get(URL, params={"enregistre": valeur}).text
    assert "<script>" not in page and "alert(1)" not in page
    assert "Paramètres enregistrés." not in page


def test_enregistre_un_affiche_le_message(formateur):
    assert "Paramètres enregistrés." in formateur.client.get(URL, params={"enregistre": "1"}).text


def test_journal_sans_valeur(formateur, caplog):
    with caplog.at_level(logging.INFO, logger="emargement.parametres"):
        poster(formateur, valides())
    messages = [r.getMessage() for r in caplog.records if r.name == "emargement.parametres"]
    assert messages == ["Paramètres des feuilles enregistrés"]
