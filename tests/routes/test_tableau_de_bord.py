"""Tableau de bord du formateur : liste des formations (route 7, D7)."""

from datetime import date

from app.modeles import formations


def test_tableau_de_bord_en_mode_normal(navigateur_normal, outils):
    reponse = navigateur_normal.get("/formateur")
    assert reponse.status_code == 200
    html = reponse.text
    assert "Tableau de bord" in html
    assert "Se déconnecter" in html and 'action="/deconnexion"' in html
    assert outils.jeton_csrf(html)  # le formulaire de déconnexion porte le jeton de la session
    assert "<script" not in html and "style=" not in html
    assert 'href="/formateur/formations/nouvelle"' in html and "Nouvelle formation" in html
    assert "Aucune formation pour le moment." in html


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


def test_liste_des_formations_ordre_d7_et_formats_d1(formateur, connexion):
    ancienne = formations.creer(connexion, "Ancienne", date(2027, 1, 5), date(2027, 1, 6))
    premiere = formations.creer(connexion, "Même jour A", date(2027, 3, 1), date(2027, 3, 2))
    seconde = formations.creer(connexion, "Même jour B", date(2027, 3, 1), date(2027, 3, 4))
    recente = formations.creer(connexion, "Récente", date(2027, 6, 7), date(2027, 6, 8))
    html = formateur.client.get("/formateur").text
    ordre = [html.index(f">{f.nom}</a>") for f in (recente, seconde, premiere, ancienne)]
    assert ordre == sorted(ordre)  # date_debut décroissante, puis id décroissant
    assert f'href="/formateur/formations/{recente.id}"' in html
    assert "<td>07/06/2027</td>" in html and "<td>08/06/2027</td>" in html
    assert "Aucune formation pour le moment." not in html
