"""Dépendances d'accès : états de session et routes protégées (menaces M20, M21)."""

import re

import pytest
from fastapi import APIRouter, Depends
from fastapi.testclient import TestClient

from app.securite import sessions
from app.securite.dependances import (
    DEPENDANCES_D_ACCES,
    Etat,
    exiger,
    formateur_ou_changement_mdp,
    formateur_requis,
    verifier_csrf,
)


def routes_formateur(app, outils):
    return [r for r in outils.routes(app) if r.path.startswith("/formateur")]


def chemin_concret(chemin):
    return re.sub(r"\{[^}]+\}", "1", chemin)


KIOSQUE_REQUIS = exiger(Etat.KIOSQUE)  # dépendance des routes K (d'essai tant qu'aucune route K réelle n'existe)


@pytest.fixture
def app_avec_essais(application):
    """Application réelle + routes d'essai de chaque type (F, M, K) : mêmes dépendances que les futures routes."""
    routeur = APIRouter()
    kiosque_requis = KIOSQUE_REQUIS

    @routeur.get("/formateur/essai-f", dependencies=[Depends(formateur_requis)])
    def essai_f():
        return {"ok": True}

    @routeur.post("/formateur/essai-f", dependencies=[Depends(formateur_requis), Depends(verifier_csrf)])
    def essai_f_post():
        return {"ok": True}

    @routeur.get("/formateur/essai-m", dependencies=[Depends(formateur_ou_changement_mdp)])
    def essai_m():
        return {"ok": True}

    @routeur.get("/formateur/essai-k", dependencies=[Depends(kiosque_requis)])
    def essai_k():
        return {"ok": True}

    @routeur.post("/formateur/essai-k", dependencies=[Depends(kiosque_requis), Depends(verifier_csrf)])
    def essai_k_post():
        return {"ok": True}

    application.include_router(routeur)
    return application


# --- sécurité n°1 ---
def test_tableau_de_bord_sans_cookie_redirige_vers_la_connexion(navigateur):
    reponse = navigateur.get("/formateur", follow_redirects=False)
    assert reponse.status_code == 303 and reponse.headers["location"] == "/connexion"


def test_deconnexion_sans_cookie_refusee(navigateur):
    assert navigateur.post("/deconnexion", follow_redirects=False).status_code == 403


# --- sécurité n°2 : parcours de app.routes ---
def test_toute_route_formateur_refuse_une_requete_non_authentifiee(app_avec_essais, outils):
    routes = routes_formateur(app_avec_essais, outils)
    chemins = {r.path for r in routes}
    assert {"/formateur", "/formateur/mot-de-passe", "/formateur/essai-f"} <= chemins  # le parcours n'est pas vide
    with TestClient(app_avec_essais, base_url="https://testserver") as client:
        for route in routes:
            for methode in route.methods - {"HEAD", "OPTIONS"}:
                reponse = client.request(methode, chemin_concret(route.path), follow_redirects=False)
                if methode == "GET":
                    assert reponse.status_code == 303, route.path
                    assert reponse.headers["location"] == "/connexion", route.path
                else:
                    assert reponse.status_code == 403, (methode, route.path)


def test_toute_route_formateur_porte_une_dependance_d_acces(application, outils):
    routes = routes_formateur(application, outils)
    assert routes
    for route in routes:
        assert set(outils.appels(route.dependant)) & set(DEPENDANCES_D_ACCES), route.path


def test_toute_route_post_authentifiee_verifie_le_csrf(application, outils):
    posts = [r for r in outils.routes(application) if "POST" in r.methods and r.path != "/connexion"]
    assert {r.path for r in posts} >= {"/deconnexion", "/formateur/mot-de-passe"}
    for route in posts:
        assert verifier_csrf in outils.appels(route.dependant), route.path


def test_methodes_get_et_post_uniquement(application, outils):
    for route in outils.routes(application):
        assert route.methods <= {"GET", "POST"}, route.path


# --- tableau des états (docs/conception.md 3) ---
def test_etat_mot_de_passe_a_changer(app_avec_essais, outils):
    with TestClient(app_avec_essais, base_url="https://testserver") as client:
        assert outils.se_connecter(client).headers["location"] == "/formateur/mot-de-passe"
        # routes M : accessibles
        assert client.get("/formateur/mot-de-passe", follow_redirects=False).status_code == 200
        assert client.get("/formateur/essai-m", follow_redirects=False).status_code == 200
        # toute autre route F ou K : GET -> 303 vers le changement, POST -> 403
        for chemin in ("/formateur", "/formateur/essai-f", "/formateur/essai-k"):
            reponse = client.get(chemin, follow_redirects=False)
            assert (reponse.status_code, reponse.headers["location"]) == (303, "/formateur/mot-de-passe"), chemin
        jeton = outils.jeton_de_page(client, "/formateur/mot-de-passe")
        assert client.post("/formateur/essai-f", data={"csrf": jeton}, follow_redirects=False).status_code == 403
        assert client.post("/formateur/essai-f", follow_redirects=False).status_code == 403


def test_etat_normal(app_avec_essais, outils, configuration):
    from app import db

    with TestClient(app_avec_essais, base_url="https://testserver") as client:
        base = db.connecter(configuration.chemin_base)
        base.execute("UPDATE formateur SET doit_changer_mdp = 0")
        base.close()
        assert outils.se_connecter(client).headers["location"] == "/formateur"
        for chemin in ("/formateur", "/formateur/mot-de-passe", "/formateur/essai-f", "/formateur/essai-m"):
            assert client.get(chemin, follow_redirects=False).status_code == 200, chemin
        reponse = client.get("/formateur/essai-k", follow_redirects=False)  # route K : refusée en mode normal
        assert (reponse.status_code, reponse.headers["location"]) == (303, "/formateur")
        jeton = outils.jeton_de_page(client, "/formateur")
        assert client.post("/formateur/essai-f", data={"csrf": jeton}, follow_redirects=False).status_code == 200
        assert client.post("/formateur/essai-f", follow_redirects=False).status_code == 403  # CSRF absent


def test_etat_kiosque_jamais_traite_comme_normal(app_avec_essais, outils, connexion, configuration, env_formateur):
    """L'état kiosque est déjà reconnu : une session kiosque n'ouvre aucune route F ou M."""
    with TestClient(app_avec_essais, base_url="https://testserver") as client:
        connexion.execute("UPDATE formateur SET doit_changer_mdp = 0")
        connexion.execute("PRAGMA foreign_keys = OFF")  # la demi-journée n'existe pas avant l'étape 3
        jeton, session = sessions.creer(connexion, configuration, 1, kiosque_demi_journee_id=1)
        client.cookies.set(sessions.NOM_COOKIE, jeton, domain="testserver.local")
        for chemin in ("/formateur", "/formateur/mot-de-passe", "/formateur/essai-f", "/formateur/essai-m"):
            reponse = client.get(chemin, follow_redirects=False)
            assert (reponse.status_code, reponse.headers["location"]) == (303, "/formateur/kiosque"), chemin
        assert client.get("/formateur/essai-k", follow_redirects=False).status_code == 200
        assert client.post("/formateur/essai-f", data={"csrf": session.csrf}, follow_redirects=False).status_code == 403
        # la déconnexion reste possible
        assert client.post("/deconnexion", data={"csrf": session.csrf}, follow_redirects=False).status_code == 303


# --- parcours générique par état (C2) ---
def _routes_par_acces(app, outils, acces):
    return [r for r in routes_formateur(app, outils) if acces in outils.appels(r.dependant)]


def _methodes(route):
    return sorted(route.methods - {"HEAD", "OPTIONS"})


@pytest.mark.parametrize("etat, destination", [("mdp", "/formateur/mot-de-passe"), ("kiosque", "/formateur/kiosque")])
def test_toute_route_f_refusee_dans_les_etats_mdp_et_kiosque(
    app_avec_essais, outils, client_dans_l_etat, etat, destination
):
    """Toute route F : GET -> 303 vers la page de l'état, POST -> 403 (même avec un jeton CSRF valide)."""
    routes = _routes_par_acces(app_avec_essais, outils, formateur_requis)
    assert {"/formateur", "/formateur/essai-f"} <= {r.path for r in routes}
    client, jeton = client_dans_l_etat(app_avec_essais, etat)
    vues = set()
    for route in routes:
        for methode in _methodes(route):
            vues.add(methode)
            if methode == "GET":
                reponse = client.get(chemin_concret(route.path), follow_redirects=False)
                assert (reponse.status_code, reponse.headers.get("location")) == (303, destination), route.path
            else:
                for donnees in ({"csrf": jeton}, {}):
                    reponse = client.request(
                        methode, chemin_concret(route.path), data=donnees, follow_redirects=False
                    )
                    assert reponse.status_code == 403, (methode, route.path)
    assert vues == {"GET", "POST"}


def test_toute_route_k_refusee_dans_l_etat_normal(app_avec_essais, outils, client_dans_l_etat):
    """Toute route K : GET -> 303 vers le tableau de bord, POST -> 403 (même avec un jeton CSRF valide)."""
    routes = _routes_par_acces(app_avec_essais, outils, KIOSQUE_REQUIS)
    assert {(r.path, m) for r in routes for m in _methodes(r)} >= {
        ("/formateur/essai-k", "GET"),
        ("/formateur/essai-k", "POST"),
    }
    client, jeton = client_dans_l_etat(app_avec_essais, "normal")
    for route in routes:
        for methode in _methodes(route):
            if methode == "GET":
                reponse = client.get(chemin_concret(route.path), follow_redirects=False)
                assert (reponse.status_code, reponse.headers.get("location")) == (303, "/formateur"), route.path
            else:
                reponse = client.request(
                    methode, chemin_concret(route.path), data={"csrf": jeton}, follow_redirects=False
                )
                assert reponse.status_code == 403, (methode, route.path)
