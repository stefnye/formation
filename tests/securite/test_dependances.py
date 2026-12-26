"""Dépendances d'accès : états de session et routes protégées (menaces M20, M21)."""

import inspect
import re
import secrets
from types import SimpleNamespace

import pytest
from fastapi import APIRouter, Depends, Request
from fastapi.testclient import TestClient

from app import horloge
from app.main import create_app
from app.securite import sessions
from app.securite.dependances import (
    DEPENDANCES_D_ACCES,
    Contexte,
    formateur_ou_changement_mdp,
    formateur_requis,
    kiosque_requis,
    session_quelconque,
    verifier_csrf,
)
from tests.conftest import CHAMP_SIGNATURE_TEST


def routes_formateur(app, outils):
    return [r for r in outils.routes(app) if r.path.startswith("/formateur")]


def chemin_concret(chemin):
    return re.sub(r"\{[^}]+\}", "1", chemin)




@pytest.fixture
def app_avec_essais(application):
    """Application réelle + routes d'essai de chaque type (F, M, K) : mêmes dépendances que les futures routes."""
    routeur = APIRouter()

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


# Garde CSRF de toute route POST (sauf /connexion, CSRF signé lié au cookie `__Host-csrf`, testé à part) :
# - soit `verifier_csrf` (jeton synchroniseur lié à la session) figure dans ses dépendances ;
# - soit c'est une route publique `/e/` dont un espion prouve qu'elle appelle réellement `csrf.verifier_emargement`
#   avec la clé de l'application, le jeton et le candidat de son chemin, et qu'elle répond 403 à un champ absent,
#   alors que le jeton, la fenêtre et la signature sont valides (sans le contrôle, l'émargement serait écrit).
# - soit c'est une route publique `/ev/` (questionnaire d'évaluation, sans session) dont un espion prouve qu'elle
#   appelle réellement `csrf.verifier_evaluation` avec la clé de l'application, le jeton de son chemin et le champ
#   reçu, qu'elle répond 403 à un champ vide sans rien écrire, et pas 403 au même POST muni d'un champ signé valide
#   (contrôle positif : un refus qui ne dépend pas du champ ne suffit pas).
# Arbitrage Opus du blocage E3 (docs/blocages.md) : pas d'exclusion par préfixe. Arbitrage du blocage EV3 : même
# principe pour `/ev/`, préfixe strict (`/evaluation/…` reste fautive), un seul paramètre de chemin, `jeton`.
def _post_public_sans_csrf_refuse(application, route, contexte, monkeypatch) -> bool:
    """Vrai si, pour chacun des deux candidats (identifiants distincts : un candidat constant ne passe pas), l'espion
    voit l'appel attendu, le POST sans champ CSRF répond 403 et aucun émargement n'est écrit."""
    return all(
        _un_post_public_refuse(application, route, contexte, candidat_id, monkeypatch)
        for candidat_id in contexte.candidats
    )


def _un_post_public_refuse(application, route, contexte, candidat_id, monkeypatch) -> bool:
    from app.securite import csrf

    valeurs = {"jeton": contexte.jeton, "candidat_id": str(candidat_id)}
    noms = re.findall(r"\{([^}]+)\}", route.path)
    if "jeton" not in noms or any(nom not in valeurs for nom in noms):
        return False  # paramètre inconnu : la garde doit être étendue, jamais contournée
    chemin = route.path
    for nom in noms:
        # `get` : sans la clause ci-dessus, le témoin doit être admis (échec par assertion), pas lever `KeyError`
        chemin = chemin.replace("{" + nom + "}", valeurs.get(nom, "1"))
    vraie = csrf.verifier_emargement
    appels = []

    def espion(*args, **kwargs):
        lies = inspect.signature(vraie).bind(*args, **kwargs).arguments
        resultat = vraie(*args, **kwargs)
        appels.append((lies, resultat))
        return resultat

    with monkeypatch.context() as m:
        m.setattr(csrf, "verifier_emargement", espion)
        with TestClient(application, base_url="https://testserver") as client:
            reponse = client.post(chemin, data={"signature": CHAMP_SIGNATURE_TEST}, follow_redirects=False)
    attendu = {"cle": contexte.cle, "jeton": contexte.jeton, "candidat_id": candidat_id, "champ": ""}
    verifie = any(
        {k: lies.get(k) for k in attendu} == attendu and resultat is csrf.Verification.INVALIDE
        for lies, resultat in appels
    )
    return verifie and reponse.status_code == 403 and contexte.nb_emargements() == 0


def _post_evaluation_sans_csrf_refuse(application, route, contexte, monkeypatch) -> bool:
    """Route publique `/ev/` : évaluation forcée ouverte ; champ vide → `verifier_evaluation(clé, jeton, "")` vue par
    l'espion, 403, rien d'écrit (participations et réponses, tables entières) ; champ signé valide → pas 403."""
    from app.securite import csrf
    from app.services import fenetre

    if re.findall(r"\{([^}]+)\}", route.path) != ["jeton"]:
        return False  # paramètre inconnu : la garde doit être étendue, jamais contournée
    chemin = route.path.replace("{jeton}", contexte.jeton_evaluation)
    valide = csrf.champ_evaluation(contexte.cle, contexte.jeton_evaluation, int(horloge.maintenant().timestamp()) + 3600)
    vraie = csrf.verifier_evaluation
    appels = []

    def espion(*args, **kwargs):
        appels.append(inspect.signature(vraie).bind(*args, **kwargs).arguments)
        return vraie(*args, **kwargs)

    with monkeypatch.context() as m:
        m.setattr(csrf, "verifier_evaluation", espion)
        m.setattr(fenetre, "evaluation_ouverte", lambda *args, **kwargs: True)  # seul le champ signé peut refuser
        with TestClient(application, base_url="https://testserver") as client:
            refusee = client.post(
                chemin, data={"csrf": "", "candidat": str(contexte.candidats[0])}, follow_redirects=False
            )
            ecrit = contexte.nb_reponses()
            acceptee = client.post(chemin, data={"csrf": valide}, follow_redirects=False)  # sans nom : rien d'écrit
    attendu = {"cle": contexte.cle, "jeton": contexte.jeton_evaluation, "champ": ""}
    verifie = any({k: lies.get(k) for k in attendu} == attendu for lies in appels)
    return verifie and refusee.status_code == 403 and ecrit == 0 and acceptee.status_code != 403


def _publique_verifiee(application, route, contexte, monkeypatch) -> bool:
    """Vrai si la route est publique sous `/e/` ou `/ev/`, et sous aucun autre préfixe, et passe son espion."""
    if route.path.startswith("/e/"):
        return _post_public_sans_csrf_refuse(application, route, contexte, monkeypatch)
    if route.path.startswith("/ev/"):
        return _post_evaluation_sans_csrf_refuse(application, route, contexte, monkeypatch)
    return False


def fautes_csrf(application, outils, contexte, monkeypatch):
    """(routes POST fautives, routes publiques `/e/` et `/ev/` validées par l'espion)."""
    fautes, publiques = [], []
    for route in outils.routes(application):
        if "POST" not in route.methods or route.path == "/connexion":
            continue
        if verifier_csrf in outils.appels(route.dependant):
            continue
        if _publique_verifiee(application, route, contexte, monkeypatch):
            publiques.append(route.path)
        else:
            fautes.append(route.path)
    return fautes, publiques


@pytest.fixture
def contexte_csrf(configuration, connexion, donnees, horloge_figee):
    """Fenêtre QR du matin ouverte, jeton et candidat réels : seul le CSRF signé peut refuser le POST."""
    from datetime import datetime, timezone

    from app.modeles import jetons_qr

    horloge_figee(datetime(2027, 1, 11, 8, 10, tzinfo=timezone.utc))
    # Évaluation écrite directement (colonnes communes aux schémas n° 4 et 5) : la garde ne dépend pas de l'API du
    # modèle ; l'ouverture est forcée par `fenetre.evaluation_ouverte` dans `_post_evaluation_sans_csrf_refuse`.
    jeton_evaluation = secrets.token_urlsafe(32)
    connexion.execute(
        "INSERT INTO evaluations (formation_id, jeton, version_questionnaire) VALUES (?, ?, 1)",
        (donnees.formation.id, jeton_evaluation),
    )
    return SimpleNamespace(
        cle=configuration.cle_secrete,
        jeton=jetons_qr.lire_par_demi_journee(connexion, donnees.matin.id).jeton,
        candidats=(donnees.premier.id, donnees.second.id),
        formation_id=donnees.formation.id,
        jeton_evaluation=jeton_evaluation,
        nb_reponses=lambda: connexion.execute(
            "SELECT (SELECT COUNT(*) FROM participations_evaluation) + (SELECT COUNT(*) FROM reponses_evaluation)"
        ).fetchone()[0],
        nb_emargements=lambda: connexion.execute("SELECT COUNT(*) FROM emargements").fetchone()[0],
    )


def test_toute_route_post_verifie_le_csrf(application, outils, contexte_csrf, monkeypatch):
    posts = {r.path for r in outils.routes(application) if "POST" in r.methods}
    assert posts >= {"/deconnexion", "/formateur/mot-de-passe", "/e/{jeton}/candidats/{candidat_id}"}
    fautes, publiques = fautes_csrf(application, outils, contexte_csrf, monkeypatch)
    assert fautes == []
    assert "/e/{jeton}/candidats/{candidat_id}" in publiques  # la branche publique n'est pas vide
    assert "/ev/{jeton}" in publiques  # la branche de l'évaluation non plus


def test_garde_csrf_fautes_et_temoins(application, outils, contexte_csrf, monkeypatch, env_formateur):
    """La garde échoue sur chaque cas fautif connu et passe sur le témoin (convention CLAUDE.md)."""
    from fastapi import Form, HTTPException

    from app.securite import csrf

    def route_verifiant(cle_de, prefixe, suffixe=""):
        def vue(request: Request, jeton: str, candidat_id: int, champ: str = Form("", alias="csrf")):
            cle = cle_de(request)
            resultat = csrf.verifier_emargement(cle, jeton, candidat_id, champ, horloge.maintenant())
            if resultat is not csrf.Verification.VALIDE:
                raise HTTPException(status_code=403)
            return {"ok": True}

        return prefixe + "/{jeton}/essai/{candidat_id}" + suffixe, vue

    def verifie_sans_jeton_au_chemin(request: Request, candidat_id: int, champ: str = Form("", alias="csrf")):
        cle = request.app.state.configuration.cle_secrete
        resultat = csrf.verifier_emargement(cle, contexte_csrf.jeton, candidat_id, champ, horloge.maintenant())
        if resultat is not csrf.Verification.VALIDE:
            raise HTTPException(status_code=403)
        return {"ok": True}

    def ignore_le_resultat(request: Request, jeton: str, candidat_id: int, champ: str = Form("", alias="csrf")):
        csrf.verifier_emargement(request.app.state.configuration.cle_secrete, jeton, candidat_id, champ, horloge.maintenant())
        return {"ok": True}

    def sans_rien(jeton: str):
        return {"ok": True}

    def kiosque_sans_csrf(contexte: Contexte = Depends(kiosque_requis)):
        return {"ok": True}

    def formateur_sans_csrf(contexte: Contexte = Depends(formateur_requis)):
        return {"ok": True}

    cle_reelle = lambda request: request.app.state.configuration.cle_secrete  # noqa: E731 - fournisseur de clé d'une ligne, local au test
    cas = {
        "/e/ sans CSRF": ("/e/{jeton}/essai-nu", sans_rien),
        "/e/ résultat ignoré": ("/e/{jeton}/essai-ignore/{candidat_id}", ignore_le_resultat),
        "/e/ clé vide": route_verifiant(lambda request: b"", "/e"),
        # ces deux vues vérifient correctement : seule la clause des paramètres du chemin les rend fautives
        "/e/ paramètre inconnu": route_verifiant(cle_reelle, "/e", "/{autre}"),
        "/e/ sans {jeton}": ("/e/essai/{candidat_id}", verifie_sans_jeton_au_chemin),
        "hors /e/ avec CSRF signé": route_verifiant(cle_reelle, "/public"),
        "/formateur sans verifier_csrf": ("/formateur/essai-nu", sans_rien),
        "K authentifiée sans verifier_csrf": ("/formateur/kiosque/essai-nu", kiosque_sans_csrf),
        "F authentifiée sans verifier_csrf": ("/formateur/essai-f-nu", formateur_sans_csrf),
    }
    for nom, (chemin, vue) in cas.items():
        app_essai = create_app(application.state.configuration, env=env_formateur)
        routeur = APIRouter()
        routeur.post(chemin)(vue)
        app_essai.include_router(routeur)
        fautes, _ = fautes_csrf(app_essai, outils, contexte_csrf, monkeypatch)
        assert fautes == [chemin], nom

    temoin = create_app(application.state.configuration, env=env_formateur)
    routeur = APIRouter()
    chemin, vue = route_verifiant(cle_reelle, "/e")
    routeur.post(chemin)(vue)
    routeur.post("/formateur/essai-f", dependencies=[Depends(formateur_requis), Depends(verifier_csrf)])(sans_rien)
    temoin.include_router(routeur)
    fautes, publiques = fautes_csrf(temoin, outils, contexte_csrf, monkeypatch)
    assert fautes == [] and chemin in publiques


def test_garde_csrf_evaluation_fautes_et_temoins(application, outils, contexte_csrf, connexion, monkeypatch, env_formateur):
    """Branche `/ev/` : chaque témoin fautif ne passe que par une clause de `_post_evaluation_sans_csrf_refuse`
    (commentaire de chaque cas) ; le témoin correct est admis (convention CLAUDE.md, arbitrage du blocage EV3)."""
    from fastapi import Form, HTTPException

    from app import db
    from app.securite import csrf

    autre_jeton = "A" * 43

    def route(chemin, *, cle=True, jeton_de=lambda j: j, champ_de=lambda c: c, decision="resultat", ecrire=False):
        def vue(request: Request, jeton: str, champ: str = Form("", alias="csrf"), base=Depends(db.obtenir_connexion)):
            if ecrire:
                base.execute(
                    "INSERT OR IGNORE INTO participations_evaluation (formation_id, candidat_id) VALUES (?, ?)",
                    (contexte_csrf.formation_id, contexte_csrf.candidats[0]),
                )
            resultat = None
            if cle is not None:
                cle_utilisee = request.app.state.configuration.cle_secrete if cle is True else cle
                resultat = csrf.verifier_evaluation(cle_utilisee, jeton_de(jeton), champ_de(champ), horloge.maintenant())
            refus = {
                "resultat": resultat is not csrf.Verification.VALIDE,
                "vide": champ == "",
                "jamais": False,
                "toujours": True,
            }[decision]
            if refus:
                raise HTTPException(status_code=403)
            return {"ok": True}

        return chemin, vue

    def sans_rien(jeton: str):
        return {"ok": True}

    cas = {
        "/ev/ sans CSRF": ("/ev/{jeton}/essai-nu", sans_rien),
        # clause « espion » seule : refus sur le champ vide, sans vérification signée
        "/ev/ refus sans vérification": route("/ev/{jeton}/essai-a", cle=None, decision="vide"),
        # clause « clé » seule
        "/ev/ clé vide": route("/ev/{jeton}/essai-b", cle=b"", decision="vide"),
        # clause « jeton » seule
        "/ev/ jeton d'une autre évaluation": route("/ev/{jeton}/essai-c", jeton_de=lambda j: autre_jeton, decision="vide"),
        # clause « champ » seule
        "/ev/ champ remplacé": route("/ev/{jeton}/essai-d", champ_de=lambda c: "1." + "0" * 43, decision="vide"),
        # clause « 403 » seule : vérification exacte, résultat ignoré
        "/ev/ résultat ignoré": route("/ev/{jeton}/essai-e", decision="jamais"),
        # clause « rien d'écrit » seule : écriture avant le refus
        "/ev/ écrit avant le refus": route("/ev/{jeton}/essai-f", ecrire=True),
        # clause « contrôle positif » seule : refus qui ne dépend pas du champ
        "/ev/ toujours 403": route("/ev/{jeton}/essai-g", decision="toujours"),
        # clause « paramètres du chemin » seule
        "/ev/ paramètre inconnu": route("/ev/{jeton}/essai/{autre}"),
        # préfixe strict : `/ev` sans barre ne suffit pas
        "hors /ev/ avec CSRF d'évaluation": route("/evaluation/{jeton}"),
        # branches non interchangeables : le champ d'évaluation ne vaut pas sous `/e/`
        "/e/ avec CSRF d'évaluation": route("/e/{jeton}/essai-ev"),
    }
    for nom, (chemin, vue) in cas.items():
        app_essai = create_app(application.state.configuration, env=env_formateur)
        routeur = APIRouter()
        routeur.post(chemin)(vue)
        app_essai.include_router(routeur)
        fautes, _ = fautes_csrf(app_essai, outils, contexte_csrf, monkeypatch)
        connexion.execute("DELETE FROM participations_evaluation")  # le cas « écrit » ne gêne pas les suivants
        assert fautes == [chemin], nom

    temoin = create_app(application.state.configuration, env=env_formateur)
    routeur = APIRouter()
    chemin, vue = route("/ev/{jeton}/essai")
    routeur.post(chemin)(vue)
    temoin.include_router(routeur)
    fautes, publiques = fautes_csrf(temoin, outils, contexte_csrf, monkeypatch)
    assert fautes == [] and chemin in publiques


# Routes POST du kiosque (27, 30, 33) : chacune porte EXACTEMENT une dépendance d'accès (F pour l'entrée, K pour la
# signature et la sortie) PUIS `verifier_csrf`. Toute nouvelle route POST du kiosque doit être déclarée ici.
POST_KIOSQUE_ATTENDUS = {
    "/formateur/demi-journees/{demi_journee_id}/kiosque": formateur_requis,
    "/formateur/kiosque/candidats/{candidat_id}": kiosque_requis,
    "/formateur/kiosque/sortie": kiosque_requis,
}


def fautes_post_kiosque(application, outils) -> list[str]:
    fautes = []
    for route in outils.routes(application):
        if "POST" not in route.methods or not (
            route.path.startswith("/formateur/kiosque") or route.path.endswith("/kiosque")
        ):
            continue
        acces = POST_KIOSQUE_ATTENDUS.get(route.path)
        appels = outils.appels(route.dependant)
        if (
            acces is None
            or {a for a in appels if a in DEPENDANCES_D_ACCES} != {acces}  # une seule dépendance d'accès, la bonne
            or verifier_csrf not in appels
            or appels.index(verifier_csrf) < appels.index(acces)  # accès contrôlé AVANT le CSRF
        ):
            fautes.append(route.path)
    return fautes


def test_les_post_du_kiosque_portent_l_acces_attendu_puis_le_csrf(application, outils):
    vus = {r.path for r in outils.routes(application) if "POST" in r.methods and r.path in POST_KIOSQUE_ATTENDUS}
    assert vus == set(POST_KIOSQUE_ATTENDUS)  # la garde n'est pas vide
    assert fautes_post_kiosque(application, outils) == []


def test_garde_post_kiosque_fautes_et_temoins(application, env_formateur, outils):
    """La garde échoue sur chaque cas fautif connu (route POST du kiosque non déclarée, sans CSRF, mauvais accès,
    CSRF avant l'accès, deux accès) et passe sur le témoin."""

    def sans_rien():
        return {"ok": True}

    cas = {
        "non déclarée": ("/formateur/kiosque/autre", [Depends(kiosque_requis), Depends(verifier_csrf)]),
        "sans CSRF": ("/formateur/kiosque/sortie", [Depends(kiosque_requis)]),
        "accès F au lieu de K": ("/formateur/kiosque/sortie", [Depends(formateur_requis), Depends(verifier_csrf)]),
        "session quelconque": ("/formateur/kiosque/sortie", [Depends(session_quelconque), Depends(verifier_csrf)]),
        "CSRF avant l'accès": ("/formateur/kiosque/sortie", [Depends(verifier_csrf), Depends(kiosque_requis)]),
        "deux accès": (
            "/formateur/kiosque/sortie",
            [Depends(kiosque_requis), Depends(formateur_requis), Depends(verifier_csrf)],
        ),
    }
    for nom, (chemin, dependances) in cas.items():
        app_essai = create_app(application.state.configuration, env=env_formateur)
        routeur = APIRouter()
        routeur.post(chemin, dependencies=dependances)(sans_rien)
        app_essai.include_router(routeur)
        assert fautes_post_kiosque(app_essai, outils) == [chemin], nom
    temoin = create_app(application.state.configuration, env=env_formateur)
    routeur = APIRouter()
    routeur.post("/formateur/kiosque/sortie", dependencies=[Depends(kiosque_requis), Depends(verifier_csrf)])(sans_rien)
    temoin.include_router(routeur)
    assert fautes_post_kiosque(temoin, outils) == []


def test_methodes_get_et_post_uniquement(application, outils):
    routes = outils.routes(application)
    assert routes
    for route in routes:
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
    routes = _routes_par_acces(app_avec_essais, outils, kiosque_requis)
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
