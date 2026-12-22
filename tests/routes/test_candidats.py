"""Routes 22 à 24 : modification et suppression d'un candidat (D8, D9, D17)."""

from datetime import date

import pytest

from app.modeles import candidats, formations
from tests.conftest import NOM_CANDIDAT_TEST, PRENOM_CANDIDAT_TEST

TABLES = ("formations", "demi_journees", "candidats", "jetons_qr", "emargements")


def instantane(connexion):
    return {t: connexion.execute(f"SELECT * FROM {t} ORDER BY 1").fetchall() for t in TABLES}


def modifier(formateur, candidat_id, **champs):
    return formateur.client.post(
        f"/formateur/candidats/{candidat_id}/modifier",
        data={"nom": "Martin", "prenom": "Anne", **champs, "csrf": formateur.csrf},
        follow_redirects=False,
    )


def supprimer(formateur, candidat_id, **champs):
    return formateur.client.post(
        f"/formateur/candidats/{candidat_id}/supprimer",
        data={**champs, "csrf": formateur.csrf},
        follow_redirects=False,
    )


def test_formulaire_prerempli_avec_retour_vers_la_formation(formateur, donnees):
    html = formateur.client.get(f"/formateur/candidats/{donnees.premier.id}/modifier").text
    assert f'value="{NOM_CANDIDAT_TEST}"' in html and f'value="{PRENOM_CANDIDAT_TEST}"' in html
    assert f'action="/formateur/candidats/{donnees.premier.id}/modifier"' in html
    assert f'action="/formateur/candidats/{donnees.premier.id}/supprimer"' in html
    assert 'name="confirmation"' in html and 'type="checkbox"' in html
    assert f'href="/formateur/formations/{donnees.formation.id}"' in html


def test_modification_nominale(formateur, donnees, connexion):
    reponse = modifier(formateur, donnees.premier.id, nom="  O'Brien ", prenom="Jean   Marc")
    assert reponse.status_code == 303
    assert reponse.headers["location"] == f"/formateur/formations/{donnees.formation.id}"
    c = candidats.lire(connexion, donnees.premier.id)
    assert (c.nom, c.prenom, c.formation_id) == ("O'Brien", "Jean Marc", donnees.formation.id)


@pytest.mark.parametrize(
    "champs",
    [{"nom": ""}, {"prenom": ""}, {"nom": "a" * 101}, {"prenom": "a" * 101}, {"nom": "x\u202ey"}, {"prenom": "x\x00"}],
)
def test_modification_refusee_sans_ecriture(formateur, donnees, connexion, champs):
    avant = instantane(connexion)
    reponse = modifier(formateur, donnees.premier.id, **champs)
    assert reponse.status_code == 400 and 'role="alert"' in reponse.text
    assert instantane(connexion) == avant


def test_modification_bornes_100_caracteres(formateur, donnees):
    assert modifier(formateur, donnees.premier.id, nom="a" * 100, prenom="b" * 100).status_code == 303


def test_modification_permise_avec_emargement(formateur, donnees, connexion):
    donnees.emarger(donnees.premier.id, donnees.matin.id)
    assert modifier(formateur, donnees.premier.id, nom="Renommé").status_code == 303
    assert candidats.lire(connexion, donnees.premier.id).nom == "Renommé"
    assert connexion.execute("SELECT COUNT(*) FROM emargements").fetchone()[0] == 1


def test_formation_id_parasite_ignore(formateur, donnees, connexion):
    autre = formations.creer(connexion, "Autre formation", date(2027, 5, 3), date(2027, 5, 4))
    reponse = modifier(formateur, donnees.premier.id, formation_id=str(autre.id))
    assert reponse.status_code == 303
    assert reponse.headers["location"] == f"/formateur/formations/{donnees.formation.id}"
    assert candidats.lire(connexion, donnees.premier.id).formation_id == donnees.formation.id


def test_suppression_sans_confirmation_400(formateur, donnees, connexion):
    avant = instantane(connexion)
    for champs in ({}, {"confirmation": "1"}, {"confirmation": "Oui"}, {"confirmation": ""}):
        assert supprimer(formateur, donnees.premier.id, **champs).status_code == 400
    assert instantane(connexion) == avant


def test_suppression_avec_confirmation(formateur, donnees, connexion):
    reponse = supprimer(formateur, donnees.premier.id, confirmation="oui")
    assert reponse.status_code == 303
    assert reponse.headers["location"] == f"/formateur/formations/{donnees.formation.id}"
    assert candidats.lire(connexion, donnees.premier.id) is None
    assert candidats.lire(connexion, donnees.second.id) is not None


def test_suppression_avec_emargement_409_tout_conserve(formateur, donnees, connexion):
    donnees.emarger(donnees.premier.id, donnees.matin.id)
    avant = instantane(connexion)
    reponse = supprimer(formateur, donnees.premier.id, confirmation="oui")
    assert reponse.status_code == 409
    assert "des émargements sont enregistrés" in reponse.text
    assert instantane(connexion) == avant
    assert connexion.execute("SELECT COUNT(*) FROM emargements").fetchone()[0] == 1
