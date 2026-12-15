"""Application complète : liste des routes et de leur protection, pages d'erreur, démarrage."""

import inspect

import pytest
from fastapi.testclient import TestClient

from app.config import ErreurConfiguration
from app.main import create_app
from app.securite.dependances import (
    formateur_ou_changement_mdp,
    formateur_requis,
    kiosque_requis,
    session_quelconque,
    verifier_csrf,
)
from tests.conftest import NOM_FORMATEUR_ENTETE_TEST, ORGANISME_ENTETE_TEST

pytestmark = pytest.mark.usefixtures("hygiene_sortie")

# (méthode, chemin) -> (accès, CSRF). Toute route ajoutée doit être déclarée ici : la liste des
# routes protégées est vérifiée par ce test (CLAUDE.md : « vérifier la liste des routes protégées »).
ROUTES_ATTENDUES = {
    ("GET", "/"): ("public", None),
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
    # Étape 4 : routes publiques d'émargement par QR (36 à 39), accès Q : jeton QR dans l'URL, aucune session.
    ("GET", "/e/{jeton}"): ("Q", None),
    ("GET", "/e/{jeton}/candidats/{candidat_id}"): ("Q", "émet le jeton signé"),
    ("POST", "/e/{jeton}/candidats/{candidat_id}"): ("Q", "jeton signé (jeton QR + candidat + expiration)"),
    ("GET", "/e/{jeton}/confirmation"): ("Q", None),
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
        "case_signature_formateur": "oui",
    },
}
INEXISTANT = 999999
IDS_QUELCONQUES = {"formation_id": 1, "demi_journee_id": 1, "candidat_id": 1, "emargement_id": 1}
IDS_INEXISTANTS = dict.fromkeys(IDS_QUELCONQUES, INEXISTANT)
TABLES_SURVEILLEES = ("formations", "demi_journees", "candidats", "jetons_qr", "emargements", "parametres")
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
    # le CSRF signé est vérifié dans le corps de la route (testé par tests/routes/test_public.py)
    publiques = [cle for cle in observees if cle[1].startswith("/e/")]
    assert len(publiques) == 4
    for cle in publiques:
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


def test_aucune_route_asynchrone_dans_les_routes_applicatives(application, outils):
    routes = outils.routes(application)
    assert routes
    for route in routes:
        assert not inspect.iscoroutinefunction(route.endpoint), route.path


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
    }


@pytest.fixture
def emargement_id(donnees):
    """Un émargement existant du premier candidat (cible des routes 25 et 26 dans les parcours génériques)."""
    return donnees.emarger(donnees.premier.id, donnees.matin.id)


def donnees_de(route, jeton):
    assert route.path in DONNEES_POST, f"données valides à ajouter à DONNEES_POST pour {route.path}"
    return {**DONNEES_POST[route.path], "csrf": jeton}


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
                reponse = client.post(chemin, data=donnees_de(route, jeton), follow_redirects=False)
                assert reponse.status_code == 403, chemin


def test_routes_f_en_mode_normal_get(application, outils, client_dans_l_etat, donnees, emargement_id):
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
            reponse = client.post(chemin, data=envoye, headers=entetes, follow_redirects=False)
            assert reponse.status_code == 403, (chemin, envoye.get("csrf"), entetes)
            assert instantane(connexion) == avant, chemin
        nombre += 1
    assert nombre >= 9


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
                chemin = outils.chemin_concret(route, ids)
                if methode == "GET":
                    reponse = client.get(chemin, follow_redirects=False)
                else:
                    reponse = client.post(chemin, data=donnees_de(route, jeton), follow_redirects=False)
                assert reponse.status_code == attendu, (methode, chemin)
                assert instantane(connexion) == avant, (methode, chemin)
    assert avec_parametre >= 12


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
