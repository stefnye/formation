"""Tableau de bord du formateur (page minimale de l'étape 2)."""

import pytest

pytestmark = pytest.mark.usefixtures("hygiene_sortie")


def test_tableau_de_bord_en_mode_normal(navigateur_normal, outils):
    reponse = navigateur_normal.get("/formateur")
    assert reponse.status_code == 200
    html = reponse.text
    assert "Tableau de bord" in html
    assert "Se déconnecter" in html and 'action="/deconnexion"' in html
    assert outils.jeton_csrf(html)  # le formulaire de déconnexion porte le jeton de la session
    assert "<script" not in html and "style=" not in html


def test_tableau_de_bord_no_store(navigateur_normal):
    assert navigateur_normal.get("/formateur").headers["cache-control"] == "no-store"


def test_tableau_de_bord_sans_session(navigateur):
    reponse = navigateur.get("/formateur", follow_redirects=False)
    assert reponse.status_code == 303 and reponse.headers["location"] == "/connexion"


def test_tableau_de_bord_refuse_si_mot_de_passe_a_changer(navigateur_a_changer):
    reponse = navigateur_a_changer.get("/formateur", follow_redirects=False)
    assert reponse.status_code == 303 and reponse.headers["location"] == "/formateur/mot-de-passe"


def test_tableau_de_bord_n_accepte_que_get(navigateur_normal):
    assert navigateur_normal.post("/formateur", follow_redirects=False).status_code == 405
