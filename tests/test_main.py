"""Application complète : liste des routes et de leur protection, pages d'erreur, démarrage."""

import inspect

import pytest
from fastapi.testclient import TestClient

from app.config import ErreurConfiguration
from app.main import create_app
from app.securite.dependances import (
    formateur_ou_changement_mdp,
    formateur_requis,
    session_quelconque,
    verifier_csrf,
)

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
}
ACCES = {
    formateur_requis: "F",
    formateur_ou_changement_mdp: "M",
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
        chemin = route.path.replace("{", "").replace("}", "")  # aucun paramètre de chemin avant l'étape 3
        for methode in sorted(route.methods - {"HEAD", "OPTIONS"}):
            if methode == "GET":
                reponse = client.get(chemin, follow_redirects=False)
                assert (reponse.status_code, reponse.headers["location"]) == (303, destination), chemin
            else:
                reponse = client.request(methode, chemin, data={"csrf": jeton}, follow_redirects=False)
                assert reponse.status_code == 403, (methode, chemin)


def test_toute_route_sous_formateur_est_protegee(application, outils):
    for route in outils.routes(application):
        if route.path.startswith("/formateur"):
            assert set(outils.appels(route.dependant)) & set(ACCES), route.path


def test_documentation_automatique_desactivee(navigateur):
    for chemin in ("/docs", "/redoc", "/openapi.json"):
        assert navigateur.get(chemin, follow_redirects=False).status_code == 404


def test_pages_d_erreur_generiques(navigateur):
    reponse = navigateur.get("/n-existe-pas")
    assert reponse.status_code == 404 and "Page introuvable." in reponse.text
    assert "/n-existe-pas" not in reponse.text  # aucune donnée de la requête renvoyée


def test_fichiers_statiques_publics(navigateur):
    assert navigateur.get("/static/css/style.css").status_code == 200


def test_aucune_route_asynchrone_dans_les_routes_applicatives(application, outils):
    for route in outils.routes(application):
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
