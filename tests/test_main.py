"""Application complète : liste des routes et de leur protection, pages d'erreur, démarrage."""

import ast
import asyncio
import dataclasses
import inspect
import logging
import sqlite3
import textwrap
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone

import pytest
from fastapi import Depends, Request
from fastapi.responses import JSONResponse, PlainTextResponse
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app import db
from app.config import Configuration, ErreurConfiguration
from app.main import create_app
from app.modeles import evaluations, images_entete
from app.securite.dependances import (
    formateur_ou_changement_mdp,
    formateur_requis,
    kiosque_requis,
    session_quelconque,
    verifier_csrf,
)
from app.services.images_entete import valider
from tests.conftest import (
    CLE_DE_TEST,
    CONTACT_DONNEES_TEST,
    FORMATION_PURGEE_TEST,
    IDENTIFIANT_TEST,
    MDP_INITIAL_TEST,
    NOM_FORMATEUR_ENTETE_TEST,
    NOM_PURGE_TEST,
    NUMERO_DECLARATION_TEST,
    ORGANISME_ENTETE_TEST,
    PNG_TEST,
    PRENOM_PURGE_TEST,
    URL_HTTPS_TEST,
    enregistrements_du_test,
)

pytestmark = pytest.mark.usefixtures("hygiene_sortie")

# (méthode, chemin) -> (accès, CSRF). Toute route ajoutée doit être déclarée ici : la liste des
# routes protégées est vérifiée par ce test (CLAUDE.md : « vérifier la liste des routes protégées »).
ROUTES_ATTENDUES = {
    ("GET", "/"): ("public", None),
    # M13 : contrôle de santé, réponse constante « ok », sans session ni donnée.
    ("GET", "/sante"): ("public", None),
    ("GET", "/connexion"): ("public", "émet le jeton signé"),
    ("POST", "/connexion"): ("public", "jeton signé (cookie __Host-csrf + champ)"),
    ("POST", "/deconnexion"): ("session", "synchroniseur"),
    ("GET", "/formateur"): ("F", None),
    ("GET", "/formateur/mot-de-passe"): ("M", None),
    ("POST", "/formateur/mot-de-passe"): ("M", "synchroniseur"),
    # Étape 3 : formations (8 à 13, 21) et candidats (22 à 24), tous réservés au formateur en mode normal.
    ("GET", "/formateur/formations/nouvelle"): ("F", None),
    ("POST", "/formateur/formations"): ("F", "synchroniseur"),
    ("GET", "/formateur/formations/{formation_id}"): ("F", None),
    ("GET", "/formateur/formations/{formation_id}/modifier"): ("F", None),
    ("POST", "/formateur/formations/{formation_id}/modifier"): ("F", "synchroniseur"),
    ("POST", "/formateur/formations/{formation_id}/demi-journees"): ("F", "synchroniseur"),
    ("POST", "/formateur/formations/{formation_id}/candidats"): ("F", "synchroniseur"),
    ("GET", "/formateur/candidats/{candidat_id}/modifier"): ("F", None),
    ("POST", "/formateur/candidats/{candidat_id}/modifier"): ("F", "synchroniseur"),
    ("POST", "/formateur/candidats/{candidat_id}/supprimer"): ("F", "synchroniseur"),
    # Étape 3 : demi-journées et QR (14 à 20).
    ("GET", "/formateur/demi-journees/{demi_journee_id}"): ("F", None),
    ("GET", "/formateur/demi-journees/{demi_journee_id}/modifier"): ("F", None),
    ("POST", "/formateur/demi-journees/{demi_journee_id}/modifier"): ("F", "synchroniseur"),
    ("POST", "/formateur/demi-journees/{demi_journee_id}/supprimer"): ("F", "synchroniseur"),
    ("GET", "/formateur/demi-journees/{demi_journee_id}/qr"): ("F", None),
    ("GET", "/formateur/demi-journees/{demi_journee_id}/qr.svg"): ("F", None),
    ("POST", "/formateur/demi-journees/{demi_journee_id}/qr/regenerer"): ("F", "synchroniseur"),
    # Étape 4 : mode kiosque (27 à 33). 27 : entrée, depuis la page de la demi-journée (F) ; 28 à 33 : accès K,
    # aucune ne prend d'identifiant de demi-journée (celle de la session fait foi).
    ("POST", "/formateur/demi-journees/{demi_journee_id}/kiosque"): ("F", "synchroniseur"),
    ("GET", "/formateur/kiosque"): ("K", None),
    ("GET", "/formateur/kiosque/candidats/{candidat_id}"): ("K", None),
    ("POST", "/formateur/kiosque/candidats/{candidat_id}"): ("K", "synchroniseur"),
    ("GET", "/formateur/kiosque/confirmation"): ("K", None),
    ("GET", "/formateur/kiosque/sortie"): ("K", None),
    ("POST", "/formateur/kiosque/sortie"): ("K", "synchroniseur"),
    # Étape 4 : côté formateur, « Marquer absent » (25) et image de la signature (26).
    ("POST", "/formateur/emargements/{emargement_id}/supprimer"): ("F", "synchroniseur"),
    ("GET", "/formateur/emargements/{emargement_id}/signature.png"): ("F", None),
    # Étape 5 : export PDF d'une demi-journée (34) et de toute la formation (35), F (aucun CSRF : GET sans effet).
    ("GET", "/formateur/demi-journees/{demi_journee_id}/feuille.pdf"): ("F", None),
    ("GET", "/formateur/formations/{formation_id}/feuilles.pdf"): ("F", None),
    # Étape 5 : paramètres de l'en-tête des feuilles PDF (41 et 42).
    ("GET", "/formateur/parametres"): ("F", None),
    ("POST", "/formateur/parametres"): ("F", "synchroniseur"),
    # Étape 5 : logo et cachet de l'en-tête (43 envoi `multipart`, 44 suppression, 45 aperçu).
    ("POST", "/formateur/parametres/images/{nature}"): ("F", "synchroniseur"),
    ("POST", "/formateur/parametres/images/{nature}/supprimer"): ("F", "synchroniseur"),
    ("GET", "/formateur/parametres/images/{nature}.png"): ("F", None),
    # Étape 4 : routes publiques d'émargement par QR (36 à 39), accès Q : jeton QR dans l'URL, aucune session.
    ("GET", "/e/{jeton}"): ("Q", None),
    ("GET", "/e/{jeton}/candidats/{candidat_id}"): ("Q", "émet le jeton signé"),
    ("POST", "/e/{jeton}/candidats/{candidat_id}"): ("Q", "jeton signé (jeton QR + candidat + expiration)"),
    ("GET", "/e/{jeton}/confirmation"): ("Q", None),
    # Version 2 : évaluation (46 à 48), accès Q : jeton d'évaluation dans l'URL, aucune session.
    ("GET", "/ev/{jeton}"): ("Q", "émet le jeton signé"),
    ("POST", "/ev/{jeton}"): ("Q", "jeton signé (jeton d'évaluation + expiration)"),
    ("GET", "/ev/{jeton}/merci"): ("Q", None),
    # Version 2 : évaluation côté formateur (49 à 54 et « suspendre »), tous réservés au formateur en mode normal.
    ("GET", "/formateur/formations/{formation_id}/evaluation"): ("F", None),
    ("POST", "/formateur/formations/{formation_id}/evaluation/ouvrir"): ("F", "synchroniseur"),
    ("POST", "/formateur/formations/{formation_id}/evaluation/suspendre"): ("F", "synchroniseur"),
    ("GET", "/formateur/formations/{formation_id}/evaluation/qr"): ("F", None),
    ("POST", "/formateur/formations/{formation_id}/evaluation/qr/regenerer"): ("F", "synchroniseur"),
    ("POST", "/formateur/formations/{formation_id}/evaluation/clore"): ("F", "synchroniseur"),
    ("POST", "/formateur/formations/{formation_id}/evaluation/reponses/{reponse_id}/supprimer"): ("F", "synchroniseur"),
    # Version 2 : exports (55, 56), après clôture seulement, GET réservés au formateur en mode normal.
    ("GET", "/formateur/formations/{formation_id}/evaluation.pdf"): ("F", None),
    ("GET", "/formateur/formations/{formation_id}/evaluation.csv"): ("F", None),
}
# Données de formulaire VALIDES de chaque POST de l'étape 3 (formation de la fixture `donnees` : 11 au 12/01/2027).
# Toute route POST F ajoutée plus tard doit y figurer : les parcours génériques ci-dessous l'exigent.
DONNEES_POST = {
    "/formateur/formations": {"nom": "Nouvelle formation", "date_debut": "2027-02-01", "date_fin": "2027-02-02"},
    "/formateur/formations/{formation_id}/modifier": {
        "nom": "Formation renommée", "date_debut": "2027-01-11", "date_fin": "2027-01-12"
    },
    "/formateur/formations/{formation_id}/demi-journees": {"date": "2027-01-12", "creneau": "matin", "heure": "09:00"},
    "/formateur/formations/{formation_id}/candidats": {"nom": "Durand", "prenom": "Luc"},
    "/formateur/candidats/{candidat_id}/modifier": {"nom": "Martin", "prenom": "Anne"},
    "/formateur/candidats/{candidat_id}/supprimer": {"confirmation": "oui"},
    "/formateur/demi-journees/{demi_journee_id}/modifier": {"date": "2027-01-12", "creneau": "matin", "heure": "09:30"},
    "/formateur/demi-journees/{demi_journee_id}/supprimer": {"confirmation": "oui"},
    "/formateur/demi-journees/{demi_journee_id}/qr/regenerer": {},
    "/formateur/demi-journees/{demi_journee_id}/kiosque": {},
    "/formateur/emargements/{emargement_id}/supprimer": {"confirmation": "oui"},
    "/formateur/parametres": {
        "nom_formateur": NOM_FORMATEUR_ENTETE_TEST, "organisme": ORGANISME_ENTETE_TEST,
        "case_signature_formateur": "oui", "cachet_sur_feuilles": "oui",
        "numero_declaration": NUMERO_DECLARATION_TEST, "contact_donnees": CONTACT_DONNEES_TEST,
    },
    # 43 : le fichier est joint par FICHIERS_POST (corps `multipart`) ; 44 : aucun champ hors `csrf`.
    "/formateur/parametres/images/{nature}": {},
    "/formateur/parametres/images/{nature}/supprimer": {},
    # Évaluation (EV4).
    "/formateur/formations/{formation_id}/evaluation/ouvrir": {},
    "/formateur/formations/{formation_id}/evaluation/suspendre": {},
    "/formateur/formations/{formation_id}/evaluation/qr/regenerer": {},
    "/formateur/formations/{formation_id}/evaluation/clore": {"confirmation": "oui"},
    "/formateur/formations/{formation_id}/evaluation/reponses/{reponse_id}/supprimer": {"confirmation": "oui"},
}
# Fichiers valides des POST `multipart` (un PNG de 100 x 50 : accepté par `valider`).
FICHIERS_POST = {"/formateur/parametres/images/{nature}": {"fichier": ("logo.png", PNG_TEST, "image/png")}}
INEXISTANT = 999999
IDS_QUELCONQUES = {
    "formation_id": 1, "demi_journee_id": 1, "candidat_id": 1, "emargement_id": 1, "nature": "logo",
    "reponse_id": "a" * 32,
}
# `reponse_id` garde un format valide (sinon 422 et non 404) : aucune réponse n'a cet identifiant.
IDS_INEXISTANTS = {**dict.fromkeys(IDS_QUELCONQUES, INEXISTANT), "reponse_id": "f" * 32}
TABLES_SURVEILLEES = (
    "formations", "demi_journees", "candidats", "jetons_qr", "emargements", "parametres", "images_entete",
    "evaluations", "participations_evaluation", "reponses_evaluation",
)
# Toute autre table du schéma, avec la raison de son absence (D11) : les parcours la modifient légitimement.
TABLES_NON_SURVEILLEES = {
    "sessions": "l'ouverture d'une session et l'activité (dernière activité) l'écrivent à chaque requête",
    "tentatives_connexion": "la limitation des tentatives y enregistre les essais de connexion",
    "formateur": "compte unique, créé au démarrage et modifié par le changement de mot de passe",
    "appareils_reconnus": "la connexion enregistre l'appareil reconnu du formateur",
}


def tables_non_declarees(tables, surveillees, non_surveillees) -> list[str]:
    """Tables du schéma ni surveillées ni exemptées avec une raison écrite."""
    return sorted(
        t for t in tables
        if t not in surveillees and not non_surveillees.get(t, "").strip()
    )


def test_toute_table_est_surveillee_ou_exemptee_avec_une_raison(connexion):
    tables = [r[0] for r in connexion.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND substr(name, 1, 7) <> 'sqlite_'")]
    assert "formations" in tables and "reponses_evaluation" in tables  # le parcours ne passe pas à vide
    assert tables_non_declarees(tables, TABLES_SURVEILLEES, TABLES_NON_SURVEILLEES) == []
    assert set(TABLES_SURVEILLEES).isdisjoint(TABLES_NON_SURVEILLEES)
    assert set(TABLES_SURVEILLEES) | set(TABLES_NON_SURVEILLEES) == set(tables)  # aucune déclaration périmée


def test_la_garde_des_tables_surveillees_voit_chaque_defaut():
    assert tables_non_declarees(["a", "b"], ("a",), {"b": "raison"}) == []  # témoin
    assert tables_non_declarees(["a", "nouvelle"], ("a",), {}) == ["nouvelle"]  # table non déclarée
    assert tables_non_declarees(["a", "b"], ("a",), {"b": "  "}) == ["b"]  # exemption sans raison
ACCES = {
    formateur_requis: "F",
    formateur_ou_changement_mdp: "M",
    kiosque_requis: "K",
    session_quelconque: "session",
}


def test_liste_des_routes_et_de_leur_protection(application, outils):
    observees = {}
    for route in outils.routes(application):
        appels = outils.appels(route.dependant)
        acces = sorted({ACCES[a] for a in appels if a in ACCES})
        assert len(acces) <= 1, route.path
        for methode in route.methods - {"HEAD", "OPTIONS"}:
            csrf = "synchroniseur" if verifier_csrf in appels else None
            observees[(methode, route.path)] = (acces[0] if acces else "public", csrf)
    # les deux routes publiques à jeton signé : la vérification est dans le corps de la route
    for cle in (("GET", "/connexion"), ("POST", "/connexion")):
        acces, _ = observees[cle]
        observees[cle] = (acces, ROUTES_ATTENDUES[cle][1])
    # routes publiques à jeton QR (accès Q) : aucune dépendance de session ni de CSRF synchroniseur ;
    # le CSRF signé est vérifié dans le corps de la route (tests/routes/test_public.py et test_evaluation_publique.py)
    publiques = [cle for cle in observees if cle[1].startswith("/e/")]
    assert len(publiques) == 4
    publiques_evaluation = [cle for cle in observees if cle[1].startswith("/ev/")]
    assert len(publiques_evaluation) == 3
    for cle in publiques + publiques_evaluation:
        assert observees[cle] == ("public", None), cle
        observees[cle] = ("Q", ROUTES_ATTENDUES.get(cle, ("?", "?"))[1])
    assert observees == ROUTES_ATTENDUES


@pytest.mark.parametrize("etat, destination", [("mdp", "/formateur/mot-de-passe"), ("kiosque", "/formateur/kiosque")])
def test_toute_route_f_reelle_refusee_dans_les_etats_mdp_et_kiosque(
    application, outils, client_dans_l_etat, etat, destination
):
    """Routes réelles de l'application : toute route F est fermée en états « mot de passe à changer » et kiosque."""
    routes = [r for r in outils.routes(application) if formateur_requis in outils.appels(r.dependant)]
    assert routes
    client, jeton = client_dans_l_etat(application, etat)
    for route in routes:
        chemin = outils.chemin_concret(route, IDS_QUELCONQUES)  # l'état de session est contrôlé avant l'identifiant
        for methode in sorted(route.methods - {"HEAD", "OPTIONS"}):
            if methode == "GET":
                reponse = client.get(chemin, follow_redirects=False)
                assert (reponse.status_code, reponse.headers["location"]) == (303, destination), chemin
            else:
                reponse = client.request(methode, chemin, data={"csrf": jeton}, follow_redirects=False)
                assert reponse.status_code == 403, (methode, chemin)


def test_les_routes_d_export_34_et_35_sont_dans_les_parcours_generiques(application, outils):
    """Les parcours ci-dessous partent de `routes_f` : 34 et 35 y figurent (GET, F), sinon ils passeraient à vide."""
    chemins = {r.path: methodes(r) for r in routes_f(application, outils)}
    assert chemins["/formateur/demi-journees/{demi_journee_id}/feuille.pdf"] == ["GET"]
    assert chemins["/formateur/formations/{formation_id}/feuilles.pdf"] == ["GET"]


def test_toute_route_sous_formateur_est_protegee(application, outils):
    routes = [r for r in outils.routes(application) if r.path.startswith("/formateur")]
    assert routes  # un parcours vide passerait sans rien contrôler
    for route in routes:
        assert set(outils.appels(route.dependant)) & set(ACCES), route.path


def test_sante_repond_ok_sans_cache_ni_cookie(navigateur, caplog):
    reponse = navigateur.get("/sante", follow_redirects=False)
    assert reponse.status_code == 200
    assert reponse.content == b"ok"  # constante : aucune donnée, version ni compteur
    assert reponse.headers["content-type"] == "text/plain; charset=utf-8"
    assert reponse.headers["cache-control"] == "no-store"
    assert "set-cookie" not in reponse.headers
    lignes = [r.getMessage() for r in caplog.get_records("call") if r.name.startswith("emargement")]
    assert len(lignes) == 1 and lignes[0].startswith("GET /sante 200 ")


def test_sante_n_ouvre_jamais_la_base(application, client_dans_l_etat, monkeypatch):
    """Ni lecture ni écriture, même avec une session ouverte (aucune prolongation de session)."""
    client, _ = client_dans_l_etat(application, "normal")

    def base_interdite(*args, **kwargs):
        raise AssertionError("base ouverte")

    monkeypatch.setattr(sqlite3, "connect", base_interdite)
    with pytest.raises(AssertionError, match="base ouverte"):  # témoin : le remplacement atteint bien la base
        db.connecter(application.state.configuration.chemin_base)
    reponse = client.get("/sante")
    assert (reponse.status_code, reponse.text) == (200, "ok")


@pytest.mark.parametrize("methode", ["HEAD", "POST", "PUT", "DELETE"])
def test_sante_en_get_seulement(navigateur, methode):
    reponse = navigateur.request(methode, "/sante", follow_redirects=False)
    assert reponse.status_code == 405


def test_documentation_automatique_desactivee(navigateur):
    for chemin in ("/docs", "/redoc", "/openapi.json"):
        assert navigateur.get(chemin, follow_redirects=False).status_code == 404


def test_pages_d_erreur_generiques(navigateur):
    reponse = navigateur.get("/n-existe-pas")
    assert reponse.status_code == 404 and "Page introuvable." in reponse.text
    assert "/n-existe-pas" not in reponse.text  # aucune donnée de la requête renvoyée


def test_page_erreur_lien_retour_seulement_dans_l_espace_formateur(application, client_dans_l_etat, navigateur):
    client, _ = client_dans_l_etat(application, "normal")
    reponse = client.get("/formateur/formations/999999")
    assert reponse.status_code == 404
    assert 'href="/formateur"' in reponse.text and "Retour au tableau de bord" in reponse.text
    for chemin in ("/e/jeton-inconnu", "/inexistant", "/connexion/inexistant", "/static/absent.css"):
        reponse = navigateur.get(chemin, follow_redirects=False)
        assert reponse.status_code == 404, chemin
        assert 'href="/formateur' not in reponse.text and "Retour au tableau de bord" not in reponse.text, chemin


def test_fichiers_statiques_publics(navigateur):
    assert navigateur.get("/static/css/style.css").status_code == 200


def routes_asynchrones_interdites(routes):
    """Routes `async def`, hors la seule exemption : `GET /sante`, chemin ET méthodes exacts (M13c).

    Partagée avec la garde des routes d'authentification (tests/routes/test_auth.py)."""
    return [
        (route.path, sorted(route.methods))
        for route in routes
        if inspect.iscoroutinefunction(route.endpoint) and (route.path, route.methods) != ("/sante", {"GET"})
    ]


def test_aucune_route_asynchrone_dans_les_routes_applicatives(application, outils):
    routes = outils.routes(application)
    assert routes
    assert routes_asynchrones_interdites(routes) == []


async def _asynchrone():
    return None


def _synchrone():
    return None


@pytest.mark.parametrize(
    "chemin,methodes,fonction,refusee",
    [
        ("/sante", ["GET"], _asynchrone, False),
        ("/sante", ["POST"], _asynchrone, True),
        ("/sante", ["HEAD"], _asynchrone, True),
        ("/sante", ["GET", "HEAD"], _asynchrone, True),
        ("/deconnexion", ["GET"], _asynchrone, True),
        ("/sante/detail", ["GET"], _asynchrone, True),
        ("/deconnexion", ["POST"], _synchrone, False),
    ],
)
def test_la_garde_des_routes_asynchrones_n_exempte_que_get_sante(chemin, methodes, fonction, refusee):
    route = APIRoute(chemin, fonction, methods=methodes)
    assert bool(routes_asynchrones_interdites([route])) is refusee


def defauts_de_la_route_exemptee(route):
    """Ce qui permettrait à la route `async` exemptée de bloquer la boucle d'événements (15.20.3, A3)."""
    defauts = []
    if route.dependant.dependencies:
        defauts.append("dépendance")
    if inspect.signature(route.endpoint).parameters:
        defauts.append("paramètre")
    [fonction] = ast.parse(textwrap.dedent(inspect.getsource(route.endpoint))).body
    if not isinstance(fonction, ast.AsyncFunctionDef):
        defauts.append("non asynchrone")
    if len(fonction.body) != 1:
        return [*defauts, "plusieurs instructions"]
    [instruction] = fonction.body
    if not isinstance(instruction, ast.Return):
        return [*defauts, "pas un return"]
    reponse = instruction.value
    if not isinstance(reponse, ast.Call):
        return [*defauts, "pas un appel"]
    if not (isinstance(reponse.func, ast.Name) and reponse.func.id == "PlainTextResponse"):
        defauts.append("autre réponse")
    internes = [n for argument in [*reponse.args, *reponse.keywords] for n in ast.walk(argument)]
    if any(isinstance(n, ast.Call) for n in internes):
        defauts.append("appel imbriqué")
    if any(isinstance(n, ast.Await) for n in internes):
        defauts.append("await")
    return defauts


def test_sante_est_asynchrone(application, outils):
    """Structurel (M13c) : `/sante` ne passe pas par le pool de fils partagé, et rien ne peut y bloquer la boucle."""
    routes = [r for r in outils.routes(application) if r.path == "/sante"]
    assert len(routes) == 1
    assert routes[0].methods == {"GET"}
    assert defauts_de_la_route_exemptee(routes[0]) == []


# Témoins du détecteur : un par branche, chacun ne s'écartant de la forme admise que sur un point.
ATTENTE_FICTIVE = None  # jamais attendue : les témoins sont analysés, pas exécutés


async def _conforme() -> PlainTextResponse:
    return PlainTextResponse("ok", headers={"Cache-Control": "no-store"})


async def _avec_parametre(request: Request):
    return PlainTextResponse("ok")


def _sans_async():
    return PlainTextResponse("ok")


async def _bloquante():
    time.sleep(0)  # noqa: ASYNC251 - témoin fautif voulu : appel bloquant que le détecteur doit voir
    return PlainTextResponse("ok")


async def _sans_return():
    raise RuntimeError


async def _return_sans_appel():
    return "ok"


async def _autre_reponse():
    return JSONResponse("ok")


async def _appel_en_argument():
    return PlainTextResponse(str(1))


async def _appel_en_en_tete():
    return PlainTextResponse("ok", headers={"X-T": str(1)})


async def _await_en_argument():
    return PlainTextResponse(await ATTENTE_FICTIVE)


@pytest.mark.parametrize(
    "fonction,dependances,attendus",
    [
        (_conforme, [], []),
        (_conforme, [Depends(_synchrone)], ["dépendance"]),
        (_avec_parametre, [], ["paramètre"]),
        (_sans_async, [], ["non asynchrone"]),
        (_bloquante, [], ["plusieurs instructions"]),
        (_sans_return, [], ["pas un return"]),
        (_return_sans_appel, [], ["pas un appel"]),
        (_autre_reponse, [], ["autre réponse"]),
        (_appel_en_argument, [], ["appel imbriqué"]),
        (_appel_en_en_tete, [], ["appel imbriqué"]),
        (_await_en_argument, [], ["await"]),
    ],
)
def test_le_detecteur_de_la_route_exemptee_voit_chaque_defaut(fonction, dependances, attendus):
    route = APIRoute("/sante", fonction, methods=["GET"], dependencies=dependances)
    assert defauts_de_la_route_exemptee(route) == attendus


def test_demarrage_cree_le_compte_via_le_lifespan(configuration, env_formateur, connexion):
    app = create_app(configuration, env=env_formateur)
    assert connexion.execute("SELECT COUNT(*) FROM formateur").fetchone()[0] == 0  # pas de lifespan sans `with`
    with TestClient(app, base_url="https://testserver"):
        assert connexion.execute("SELECT COUNT(*) FROM formateur").fetchone()[0] == 1


def test_demarrage_refuse_sans_variables(configuration):
    with pytest.raises(ErreurConfiguration):
        with TestClient(create_app(configuration, env={}), base_url="https://testserver"):
            pass


# --- Parcours génériques des routes F (étape 3, D3 tests 2 à 4) -----------------------------------


def routes_f(application, outils):
    """Routes F (formateur en mode normal) de l'application ; la liste n'est jamais vide."""
    routes = [r for r in outils.routes(application) if formateur_requis in outils.appels(r.dependant)]
    assert len(routes) >= 17
    return routes


def methodes(route):
    return sorted(route.methods - {"HEAD", "OPTIONS"})


def ids_existants(donnees, emargement_id):
    return {
        "formation_id": donnees.formation.id,
        "demi_journee_id": donnees.matin.id,
        "candidat_id": donnees.premier.id,
        "emargement_id": emargement_id,
        "nature": "logo",
        "reponse_id": "a" * 32,
    }


@pytest.fixture
def emargement_id(donnees):
    """Un émargement existant du premier candidat (cible des routes 25 et 26 dans les parcours génériques)."""
    return donnees.emarger(donnees.premier.id, donnees.matin.id)


def _evaluation_ouverte(connexion, donnees):
    evaluations.ouvrir(connexion, donnees.formation.id, datetime(2027, 1, 11, 13, 0, tzinfo=timezone.utc))
    assert evaluations.lire_par_formation(connexion, donnees.formation.id).ouverte


def donnees_de(route, jeton):
    assert route.path in DONNEES_POST, f"données valides à ajouter à DONNEES_POST pour {route.path}"
    return {**DONNEES_POST[route.path], "csrf": jeton}


def poster(client, route, chemin, donnees, **options):
    """POST d'une route F : `multipart` (fichier valide joint) pour la route 43, formulaire ordinaire sinon."""
    return client.post(chemin, data=donnees, files=FICHIERS_POST.get(route.path), follow_redirects=False, **options)


def instantane(connexion):
    return {t: connexion.execute(f"SELECT * FROM {t} ORDER BY 1").fetchall() for t in TABLES_SURVEILLEES}


@pytest.mark.parametrize(
    "etat, destination_get",
    [
        ("aucune", "/connexion"),
        ("mdp", "/formateur/mot-de-passe"),
        ("kiosque", "/formateur/kiosque"),
    ],
)
@pytest.mark.parametrize("existant", [True, False])
def test_routes_f_fermees_hors_mode_normal(
    application, outils, client_dans_l_etat, navigateur, donnees, emargement_id, etat, destination_get, existant
):
    """Même réponse pour un identifiant existant ou non (aucun oracle) ; POST : 403."""
    ids = ids_existants(donnees, emargement_id) if existant else IDS_INEXISTANTS
    if etat == "aucune":
        client, jeton = navigateur, ""
    else:
        client, jeton = client_dans_l_etat(application, etat)
    for route in routes_f(application, outils):
        chemin = outils.chemin_concret(route, ids)
        for methode in methodes(route):
            if methode == "GET":
                reponse = client.get(chemin, follow_redirects=False)
                assert (reponse.status_code, reponse.headers["location"]) == (303, destination_get), chemin
            else:
                reponse = poster(client, route, chemin, donnees_de(route, jeton))
                assert reponse.status_code == 403, chemin


def test_routes_f_en_mode_normal_get(application, outils, client_dans_l_etat, donnees, emargement_id, connexion):
    images_entete.enregistrer(connexion, "logo", valider(PNG_TEST))  # la route 45 sert 200 seulement si l'image existe
    _evaluation_ouverte(connexion, donnees)  # la route 51 sert 200 seulement si l'évaluation existe
    evaluations.clore(connexion, donnees.formation.id, 1)  # les exports (55, 56) servent 200 après clôture seulement
    client, _ = client_dans_l_etat(application, "normal")
    avec_get = 0
    for route in routes_f(application, outils):
        if "GET" not in route.methods:
            continue
        avec_get += 1
        assert client.get(outils.chemin_concret(route, ids_existants(donnees, emargement_id))).status_code == 200, route.path
        attendu = 404 if "{" in route.path else 200
        assert client.get(outils.chemin_concret(route, IDS_INEXISTANTS)).status_code == attendu, route.path
    assert avec_get >= 9


def test_csrf_generique_sur_chaque_post_f(application, outils, client_dans_l_etat, connexion, donnees, emargement_id):
    client, jeton = client_dans_l_etat(application, "normal")
    autre, jeton_autre = client_dans_l_etat(application, "normal")
    assert jeton_autre != jeton
    _evaluation_ouverte(connexion, donnees)  # sans le contrôle, suspendre, régénérer et clore écriraient
    avant = instantane(connexion)
    nombre = 0
    for route in routes_f(application, outils):
        if "POST" not in route.methods:
            continue
        chemin = outils.chemin_concret(route, ids_existants(donnees, emargement_id))
        valides = donnees_de(route, jeton)
        sans_champ = {k: v for k, v in valides.items() if k != "csrf"}
        for envoye, entetes in (
            (sans_champ, {}),
            ({**valides, "csrf": "0" * 43}, {}),
            ({**valides, "csrf": jeton_autre}, {}),
            (valides, {"Origin": "https://evil.example"}),
        ):
            reponse = poster(client, route, chemin, envoye, headers=entetes)
            assert reponse.status_code == 403, (chemin, envoye.get("csrf"), entetes)
            assert instantane(connexion) == avant, chemin
        nombre += 1
    assert nombre >= 11  # dont 42, 43 et 44


def test_identifiants_inexistants_ou_invalides(application, outils, client_dans_l_etat, connexion, donnees):
    client, jeton = client_dans_l_etat(application, "normal")
    avant = instantane(connexion)
    avec_parametre = 0
    for route in routes_f(application, outils):
        if "{" not in route.path:
            continue
        avec_parametre += 1
        for methode in methodes(route):
            for ids, attendu in (
                (IDS_INEXISTANTS, 404),
                (dict.fromkeys(IDS_QUELCONQUES, "abc"), 422),
                (dict.fromkeys(IDS_QUELCONQUES, "0"), 422),
                (dict.fromkeys(IDS_QUELCONQUES, "-1"), 422),
                (dict.fromkeys(IDS_QUELCONQUES, "9223372036854775808"), 422),
            ):
                if "{nature}" in route.path:
                    attendu = 404  # `nature` n'est pas un entier : toute valeur hors {logo, cachet} est inconnue
                chemin = outils.chemin_concret(route, ids)
                if methode == "GET":
                    reponse = client.get(chemin, follow_redirects=False)
                else:
                    reponse = poster(client, route, chemin, donnees_de(route, jeton))
                assert reponse.status_code == attendu, (methode, chemin)
                assert instantane(connexion) == avant, (methode, chemin)
    assert avec_parametre >= 15


# --- Parcours génériques des routes K (étape 4, E4 test 1) ----------------------------------------


def routes_k(application, outils):
    """Routes K (session kiosque) de l'application ; la liste n'est jamais vide."""
    routes = [r for r in outils.routes(application) if kiosque_requis in outils.appels(r.dependant)]
    assert {r.path for r in routes} == {
        "/formateur/kiosque",
        "/formateur/kiosque/candidats/{candidat_id}",
        "/formateur/kiosque/confirmation",
        "/formateur/kiosque/sortie",
    }
    assert sum(len(methodes(r)) for r in routes) == 6  # 4 GET + 2 POST (30 et 33)
    return routes


@pytest.mark.parametrize(
    "etat, destination_get",
    [("aucune", "/connexion"), ("mdp", "/formateur/mot-de-passe"), ("normal", "/formateur")],
)
def test_routes_k_fermees_hors_kiosque(application, outils, client_dans_l_etat, navigateur, donnees, etat, destination_get):
    """Routes K sans session, en « mot de passe à changer » et en mode normal : GET -> 303, POST -> 403 (CSRF valide)."""
    if etat == "aucune":
        client, jeton = navigateur, ""
    else:
        client, jeton = client_dans_l_etat(application, etat)
    ids = {"candidat_id": donnees.premier.id}
    for route in routes_k(application, outils):
        chemin = outils.chemin_concret(route, ids)
        for methode in methodes(route):
            if methode == "GET":
                reponse = client.get(chemin, follow_redirects=False)
                assert (reponse.status_code, reponse.headers["location"]) == (303, destination_get), chemin
            else:
                donnees_envoyees = {"csrf": jeton, "signature": "x", "mot_de_passe": "x"}
                reponse = client.post(chemin, data=donnees_envoyees, follow_redirects=False)
                assert reponse.status_code == 403, chemin


# --- Routes 43 à 45 (logo et cachet) dans les quatre états de session ---------------------------------

PREFIXE_IMAGES = "/formateur/parametres/images"
ROUTES_IMAGES = {"/formateur/parametres/images/{nature}", "/formateur/parametres/images/{nature}/supprimer",
                 "/formateur/parametres/images/{nature}.png"}


def autre_png() -> bytes:
    from io import BytesIO

    from PIL import Image

    sortie = BytesIO()
    Image.new("RGB", (80, 40), (200, 30, 30)).save(sortie, format="PNG")
    return sortie.getvalue()


def test_les_routes_43_a_45_sont_dans_les_parcours_generiques(application, outils):
    """Les parcours génériques partent de `routes_f` : 43, 44 et 45 y figurent, sinon ils passeraient à vide."""
    parcourues = {r.path: methodes(r) for r in routes_f(application, outils) if r.path in ROUTES_IMAGES}
    assert parcourues == {
        "/formateur/parametres/images/{nature}": ["POST"],
        "/formateur/parametres/images/{nature}/supprimer": ["POST"],
        "/formateur/parametres/images/{nature}.png": ["GET"],
    }
    assert set(parcourues) <= set(FICHIERS_POST) | set(DONNEES_POST) | {"/formateur/parametres/images/{nature}.png"}


@pytest.mark.parametrize(
    "etat, destination", [("aucune", "/connexion"), ("mdp", "/formateur/mot-de-passe"), ("kiosque", "/formateur/kiosque")]
)
def test_routes_43_a_45_fermees_hors_mode_normal_image_conservee(
    application, client_dans_l_etat, navigateur, connexion, etat, destination
):
    """GET 45 -> 303 ; POST 43 et 44 -> 403 ; l'image stockée n'est ni remplacée ni supprimée, rien n'est écrit."""
    images_entete.enregistrer(connexion, "logo", valider(PNG_TEST))
    client, jeton = (navigateur, "") if etat == "aucune" else client_dans_l_etat(application, etat)
    avant = instantane(connexion)  # après l'ouverture : l'état kiosque crée sa formation
    assert avant["images_entete"]
    reponse = client.get(f"{PREFIXE_IMAGES}/logo.png", follow_redirects=False)
    assert (reponse.status_code, reponse.headers["location"]) == (303, destination)
    envoi = client.post(
        f"{PREFIXE_IMAGES}/logo", data={"csrf": jeton},
        files={"fichier": ("x.png", autre_png(), "image/png")}, follow_redirects=False,
    )
    assert envoi.status_code == 403
    suppression = client.post(f"{PREFIXE_IMAGES}/logo/supprimer", data={"csrf": jeton}, follow_redirects=False)
    assert suppression.status_code == 403
    assert instantane(connexion) == avant


def test_routes_43_a_45_en_mode_normal(application, client_dans_l_etat, connexion):
    client, jeton = client_dans_l_etat(application, "normal")
    envoi = client.post(
        f"{PREFIXE_IMAGES}/cachet", data={"csrf": jeton},
        files={"fichier": ("x.png", PNG_TEST, "image/png")}, follow_redirects=False,
    )
    assert (envoi.status_code, envoi.headers["location"]) == (303, "/formateur/parametres?enregistre=1")
    assert client.get(f"{PREFIXE_IMAGES}/cachet.png").status_code == 200
    suppression = client.post(f"{PREFIXE_IMAGES}/cachet/supprimer", data={"csrf": jeton}, follow_redirects=False)
    assert suppression.status_code == 303
    assert client.get(f"{PREFIXE_IMAGES}/cachet.png").status_code == 404


@pytest.mark.parametrize("cookie", [None, "invalide", "x" * 5000], ids=["expire", "invalide", "5000-caracteres"])
def test_routes_43_a_45_cookie_expire_invalide_ou_demesure_puis_connexion_possible(
    application, client_dans_l_etat, connexion, outils, horloge_figee, cookie
):
    """Non-blocage : session expirée, cookie invalide ou démesuré -> comportement normal, reconnexion possible."""
    from datetime import datetime, timedelta, timezone

    from app.securite import sessions

    images_entete.enregistrer(connexion, "logo", valider(PNG_TEST))
    client, jeton = client_dans_l_etat(application, "normal")
    avant = instantane(connexion)
    assert client.get(f"{PREFIXE_IMAGES}/logo.png").status_code == 200
    if cookie is None:
        horloge_figee(datetime.now(timezone.utc) + timedelta(days=30))  # session expirée (inactivité)
    else:
        client.cookies.set(sessions.NOM_COOKIE, cookie, domain="testserver.local")
    reponse = client.get(f"{PREFIXE_IMAGES}/logo.png", follow_redirects=False)
    assert (reponse.status_code, reponse.headers["location"]) == (303, "/connexion")
    assert client.post(
        f"{PREFIXE_IMAGES}/logo", data={"csrf": jeton}, files={"fichier": ("x.png", autre_png(), "image/png")},
        follow_redirects=False,
    ).status_code == 403
    assert client.post(f"{PREFIXE_IMAGES}/logo/supprimer", data={"csrf": jeton}, follow_redirects=False).status_code == 403
    assert instantane(connexion) == avant
    client.cookies.clear()
    assert outils.se_connecter(client).headers["location"] == "/formateur"
    assert client.get(f"{PREFIXE_IMAGES}/logo.png").status_code == 200


# --- Purge automatique au démarrage et à l'arrêt (étape 6, P2 ; G7, G9, G17) ---------------------------


def _formation_echue_avec_jeton(connexion):
    """Formation échue le 2026-12-06 (date_fin 2021-12-05), avec un candidat, une demi-journée et son jeton QR."""
    from app.modeles import candidats, demi_journees, formations

    formation = formations.creer(connexion, FORMATION_PURGEE_TEST, date(2021, 12, 4), date(2021, 12, 5))
    candidats.creer(connexion, formation.id, NOM_PURGE_TEST, PRENOM_PURGE_TEST)
    seance = demi_journees.creer(connexion, formation.id, date(2021, 12, 5), "matin", "09:00")
    jeton = connexion.execute(
        "SELECT jeton FROM jetons_qr WHERE demi_journee_id = ?", (seance.demi_journee_id,)
    ).fetchone()[0]
    return formation.id, jeton


@pytest.mark.parametrize("chemin_de_creation", ["configuration", "sans_configuration"])
def test_formation_echue_supprimee_avant_la_premiere_requete(
    chemin_de_creation, configuration, env_formateur, connexion, horloge_figee, outils, caplog, monkeypatch, tmp_path
):
    """Même code dans les deux chemins de `create_app` : la purge ne dépend pas de la branche « lancement réel »."""
    formation_id, jeton = _formation_echue_avec_jeton(connexion)
    voisine = connexion.execute(
        "INSERT INTO formations (nom, date_debut, date_fin) VALUES ('Voisine', '2021-12-06', '2021-12-06')"
    ).lastrowid  # date_fin == seuil : conservée
    if chemin_de_creation == "configuration":
        application = create_app(configuration, env=env_formateur)
    else:
        fichier = tmp_path / "emargement.toml"
        fichier.write_text(
            f'[application]\nurl_publique = "{configuration.url_publique}"\norigines_supplementaires = ["{URL_HTTPS_TEST}"]\n'
            f'[base]\nchemin = "{configuration.chemin_base}"\n',
            encoding="utf-8",
        )
        for nom, valeur in (
            ("EMARGEMENT_CLE_SECRETE", CLE_DE_TEST), ("EMARGEMENT_CONFIG", str(fichier)),
            ("FORMATEUR_IDENTIFIANT", IDENTIFIANT_TEST), ("FORMATEUR_MOT_DE_PASSE_INITIAL", MDP_INITIAL_TEST),
        ):
            monkeypatch.setenv(nom, valeur)
        # état global du journal (affichage, uvicorn) : non touché ici, il est testé dans test_journal_acces.py
        monkeypatch.setattr("app.main.journal_acces.configurer_affichage", lambda: None)
        monkeypatch.setattr("app.main.journal_acces.neutraliser_journal_uvicorn", lambda: None)
        application = create_app()
    with TestClient(application, base_url=URL_HTTPS_TEST) as client:
        # avant toute requête : la ligne de journal est là et les données sont parties
        assert [
            r.getMessage() for r in enregistrements_du_test(caplog)
            if r.name == "emargement.purge" and r.levelno == logging.INFO
        ] == ["Purge automatique : 1 formation(s) supprimée(s)."]
        assert [r[0] for r in connexion.execute("SELECT id FROM formations")] == [voisine]
        assert connexion.execute("SELECT COUNT(*) FROM candidats").fetchone()[0] == 0
        assert client.get(f"/e/{jeton}", follow_redirects=False).status_code == 404
        assert outils.se_connecter(client).status_code == 303
        reponse = client.get(f"/formateur/formations/{formation_id}", follow_redirects=False)
        assert reponse.status_code in (303, 404)  # 303 tant que le mot de passe initial n'est pas changé
        connexion.execute("UPDATE formateur SET doit_changer_mdp = 0")
        assert outils.se_connecter(client).headers["location"] == "/formateur"
        assert client.get(f"/formateur/formations/{formation_id}").status_code == 404
        assert client.get(f"/formateur/formations/{voisine}").status_code == 200


def test_configuration_sans_champ_de_purge_hors_rappel_jours():
    champs = [champ.name for champ in dataclasses.fields(Configuration)]
    assert champs  # un parcours vide passerait sans rien contrôler
    assert [nom for nom in champs if "purge" in nom] == []
    assert "rappel_jours" in champs  # le seul réglage voisin : l'affichage du bandeau, pas la purge


def test_create_app_n_accepte_aucun_parametre_de_purge():
    parametres = list(inspect.signature(create_app).parameters)
    assert parametres == ["configuration", "env"]  # G9 : aucun drapeau, aucune option


def test_tache_de_purge_terminee_des_la_sortie_du_lifespan_sans_avertissement(application, caplog):
    """Le cycle de vie est joué sans `TestClient` : sa fermeture annulerait toute tâche restante et masquerait l'oubli."""
    import gc

    async def parcours():
        async with application.router.lifespan_context(application):
            tache = application.state.tache_purge
            assert not tache.done()  # vivante pendant que l'application sert
            assert application.state.purge.derniere_date is not None  # purge de démarrage faite avant de servir
        return tache, tache.done(), tache.cancelled()  # état à la sortie du lifespan, avant tout nettoyage de la boucle

    with ThreadPoolExecutor(max_workers=1) as fil:  # boucle neuve : un test navigateur laisse une boucle dans le fil principal
        tache, terminee, annulee = fil.submit(asyncio.run, parcours()).result()
    assert (terminee, annulee) == (True, True)
    del tache
    gc.collect()  # « Task was destroyed but it is pending » est émis à la destruction de la tâche
    assert [r for r in enregistrements_du_test(caplog) if r.levelno >= logging.WARNING] == []


def test_la_tache_quotidienne_tourne_dans_l_application(
    configuration, env_formateur, connexion, horloge_figee, monkeypatch
):
    """Vraie boucle de l'application (réveil raccourci) : une formation devenue échue après le démarrage disparaît."""
    from datetime import datetime, timezone

    from app import tache_purge
    from app.modeles import formations

    monkeypatch.setattr(tache_purge, "INTERVALLE_VERIFICATION_S", 0.01)
    horloge_figee(datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc))
    formations.creer(connexion, FORMATION_PURGEE_TEST, date(2021, 12, 15), date(2021, 12, 16))  # conservée le 16
    with TestClient(create_app(configuration, env=env_formateur), base_url=URL_HTTPS_TEST):
        time.sleep(0.2)  # plusieurs réveils le 16 : rien à purger
        assert connexion.execute("SELECT COUNT(*) FROM formations").fetchone()[0] == 1
        horloge_figee(datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc))
        limite = time.monotonic() + 5
        while time.monotonic() < limite and connexion.execute("SELECT COUNT(*) FROM formations").fetchone()[0]:
            time.sleep(0.02)
        assert connexion.execute("SELECT COUNT(*) FROM formations").fetchone()[0] == 0
