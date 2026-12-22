"""Salle d'attente des routes argon2 (M1b, M15 ; docs/conception.md 15.13.6, tests a, b, c, d, e)."""

from __future__ import annotations

import ast
import asyncio
import inspect
import textwrap
import threading
import time
import types
from datetime import datetime, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.securite import attente, mots_de_passe, sessions
from app.securite.attente import CHEMINS_ARGON2, PAGES, SalleAttenteArgon2Middleware
from app.securite.entetes import CSP
from tests.conftest import IDENTIFIANT_TEST, MDP_INITIAL_TEST, URL_HTTPS_TEST, URL_PUBLIQUE_TEST

CHEMINS = ["/connexion", "/formateur/mot-de-passe", "/formateur/kiosque/sortie"]


def tentatives(connexion) -> int:
    return connexion.execute("SELECT COUNT(*) FROM tentatives_connexion").fetchone()[0]


def salle_de(application) -> SalleAttenteArgon2Middleware:
    """Instance réellement montée dans l'application (après la première requête)."""
    couche = application.middleware_stack
    while couche is not None and not isinstance(couche, SalleAttenteArgon2Middleware):
        couche = getattr(couche, "app", None)
    assert couche is not None, "salle d'attente absente de la pile"
    return couche


def dans_un_fil(fonction, delai=5.0):
    """(sortie, fil) : exécute `fonction` dans un fil neuf, attend au plus `delai` secondes."""
    sortie = {}

    def cible():
        try:
            sortie["valeur"] = fonction()
        except BaseException as erreur:  # noqa: BLE001 - relayée au test
            sortie["erreur"] = erreur

    fil = threading.Thread(target=cible, daemon=True)
    fil.start()
    fil.join(delai)
    return sortie, fil


def poster(client, jeton, identifiant="personne-inconnue"):
    donnees = {"identifiant": identifiant, "mot_de_passe": "mot-de-passe-faux-salle", "csrf": jeton}
    return client.post("/connexion", data=donnees, follow_redirects=False)


@pytest.fixture
def route_bloquee(monkeypatch):
    """Espion de `mots_de_passe.verifier` qui bloque chaque appel jusqu'à `liberer` (M15, test a)."""
    liberer = threading.Event()
    entrees = threading.Semaphore(0)
    appels = []

    def bloquer(empreinte, mot_de_passe):
        appels.append(1)
        entrees.release()
        liberer.wait(20)
        return False

    monkeypatch.setattr(mots_de_passe, "verifier", bloquer)
    yield types.SimpleNamespace(liberer=liberer, entrees=entrees, appels=appels)
    liberer.set()


def occuper(client, outils, route_bloquee, nombre):
    """Lance `nombre` connexions et attend qu'elles soient toutes dans le calcul."""
    jeton = outils.jeton_csrf(client.get("/connexion").text)
    fils = []
    reponses = []
    for i in range(nombre):
        fil = threading.Thread(
            target=lambda i=i: reponses.append(poster(client, jeton, f"personne-{i}").status_code), daemon=True
        )
        fil.start()
        fils.append(fil)
    for _ in range(nombre):
        assert route_bloquee.entrees.acquire(timeout=10), "une requête n'est pas entrée dans la route"
    return jeton, fils, reponses


# --- a, b : pleine, puis libérée --------------------------------------------------------------------


def test_places_occupees_503_immediat_sans_calcul_et_emargement_servi(
    navigateur, outils, connexion, donnees, route_bloquee, horloge_figee
):
    horloge_figee(datetime(2027, 1, 11, 8, 5, tzinfo=timezone.utc))  # QR du matin ouvert (09:05 à Paris)
    jeton_qr = connexion.execute(
        "SELECT jeton FROM jetons_qr WHERE demi_journee_id = ?", (donnees.matin.id,)
    ).fetchone()[0]
    jeton, fils, reponses = occuper(navigateur, outils, route_bloquee, 4)
    avant = tentatives(connexion)
    try:
        for chemin in CHEMINS:  # les trois routes partagent les quatre places
            sortie, fil = dans_un_fil(
                lambda: navigateur.post(chemin, data={"csrf": jeton}, follow_redirects=False), 0.5
            )
            assert not fil.is_alive(), f"{chemin} : pas de réponse en 0,5 s"
            reponse = sortie["valeur"]
            assert reponse.status_code == 503, chemin
            assert reponse.headers["retry-after"] == "5" and reponse.content == PAGES[chemin]
        assert tentatives(connexion) == avant and len(route_bloquee.appels) == 4
        sortie, fil = dans_un_fil(lambda: navigateur.get(f"/e/{jeton_qr}"), 0.5)
        assert not fil.is_alive() and sortie["valeur"].status_code == 200
    finally:
        route_bloquee.liberer.set()
        for fil in fils:
            fil.join(10)
    assert reponses == [401] * 4
    assert salle_de(navigateur.app).en_cours == 0


def test_trois_places_occupees_la_quatrieme_requete_passe(navigateur, outils, route_bloquee):
    """Borne basse : la quatrième requête entre dans le calcul (tue `>=` remplacé par `>` avec le test ci-dessus)."""
    jeton, fils, _ = occuper(navigateur, outils, route_bloquee, 3)
    fil = threading.Thread(target=lambda: poster(navigateur, jeton, "personne-4"), daemon=True)
    fil.start()
    assert route_bloquee.entrees.acquire(timeout=10)
    route_bloquee.liberer.set()
    for f in (*fils, fil):
        f.join(10)


def test_apres_liberation_le_formateur_se_connecte(navigateur, outils, connexion, monkeypatch, route_bloquee):
    _, fils, _ = occuper(navigateur, outils, route_bloquee, 4)
    assert dans_un_fil(lambda: navigateur.get("/connexion"))[0]["valeur"].status_code == 200  # GET jamais compté
    route_bloquee.liberer.set()
    for fil in fils:
        fil.join(10)
    monkeypatch.undo()
    assert outils.se_connecter(navigateur).status_code == 303


@pytest.mark.parametrize("cookie", [None, "z" * 5000, "cookie-invalide"])
def test_non_blocage_cookie_absent_invalide_ou_demesure(application, navigateur, outils, cookie):
    client = TestClient(application, base_url=URL_HTTPS_TEST)
    if cookie:
        client.cookies.set(sessions.NOM_COOKIE, cookie)
    assert outils.se_connecter(client).status_code == 303


def test_compteur_rendu_apres_des_exceptions_de_la_route(application, navigateur, outils, monkeypatch):
    client = TestClient(application, base_url=URL_HTTPS_TEST, raise_server_exceptions=False)
    jeton = outils.jeton_csrf(client.get("/connexion").text)

    def echouer(*_):
        raise RuntimeError("panne")

    with monkeypatch.context() as contexte:
        contexte.setattr(mots_de_passe, "verifier", echouer)
        # moins que le seuil de blocage du compte (identifiants distincts), plus que les quatre places
        assert [poster(client, jeton, f"personne-{i}").status_code for i in range(6)] == [500] * 6
    assert salle_de(application).en_cours == 0
    assert outils.se_connecter(client).status_code == 303


def test_compteur_rendu_apres_la_deconnexion_du_client(application, navigateur):
    """Le client part avant d'avoir envoyé son corps : la place est rendue."""
    entetes = [
        (b"host", b"testserver"),
        (b"content-type", b"application/x-www-form-urlencoded"),
        (b"content-length", b"100"),
    ]
    portee = {
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST", "scheme": "https",
        "path": "/connexion", "raw_path": b"/connexion", "root_path": "", "query_string": b"", "headers": entetes,
        "client": ("testclient", 50000), "server": ("testserver", 443),
    }
    pendant = []

    async def receive():
        pendant.append(salle_de(application).en_cours)
        return {"type": "http.disconnect"}

    async def send(message):
        pass

    for _ in range(5):
        try:
            navigateur.portal.call(application, dict(portee), receive, send)
        except Exception:  # noqa: BLE001 - la déconnexion peut remonter sous forme d'exception
            pass
    assert pendant and set(pendant) == {1}  # la requête était bien comptée pendant la lecture
    assert salle_de(application).en_cours == 0


# --- Middleware seul (sans les protections voisines) ------------------------------------------------


def jouer(coroutine_factory):
    """Joue une coroutine dans un fil neuf qui a sa propre boucle (jamais `asyncio.run` dans le fil principal)."""
    sortie, fil = dans_un_fil(lambda: asyncio.run(coroutine_factory()), 10)
    assert not fil.is_alive()
    if "erreur" in sortie:
        raise sortie["erreur"]
    return sortie["valeur"]


def portee(methode="POST", chemin="/connexion", genre="http"):
    return {"type": genre, "method": methode, "path": chemin, "headers": []}


async def appeler(salle, scope):
    messages = []

    async def receive():
        return {"type": "http.request", "body": b""}

    async def send(message):
        messages.append(message)

    await salle(scope, receive, send)
    return messages


@pytest.mark.parametrize(
    "methode, chemin",
    [
        ("GET", "/connexion"), ("HEAD", "/connexion"), ("GET", "/formateur/mot-de-passe"),
        ("GET", "/formateur/kiosque/sortie"), ("POST", "/connexion/"), ("POST", "/connexion-autre"),
        ("POST", "/formateur/mot-de-passe/x"), ("POST", "/formateur/kiosque"), ("POST", "/deconnexion"),
        ("POST", "/e/jeton"),
    ],
)
def test_seuls_les_post_des_trois_chemins_exacts_sont_comptes(methode, chemin):
    vus = []

    async def interieure(scope, receive, send):
        vus.append(salle.en_cours)

    salle = SalleAttenteArgon2Middleware(interieure)

    async def scenario():
        salle.en_cours = attente.PLACES  # salle pleine
        await appeler(salle, portee(methode, chemin))

    jouer(scenario)
    assert vus == [attente.PLACES] and salle.en_cours == attente.PLACES  # transmise, ni refusée ni comptée


def test_portee_non_http_transmise():
    vus = []

    async def interieure(scope, receive, send):
        vus.append(scope["type"])

    salle = SalleAttenteArgon2Middleware(interieure)
    jouer(lambda: appeler(salle, {"type": "lifespan"}))
    assert vus == ["lifespan"]


@pytest.mark.parametrize("chemin", CHEMINS)
def test_salle_pleine_refuse_sans_appeler_l_application(chemin):
    async def interieure(scope, receive, send):
        raise AssertionError("application appelée")

    salle = SalleAttenteArgon2Middleware(interieure)
    salle.en_cours = 4
    debut, corps = jouer(lambda: appeler(salle, portee(chemin=chemin)))
    assert debut["status"] == 503 and corps["body"] == PAGES[chemin]
    assert dict(debut["headers"]) == {
        b"content-type": b"text/html; charset=utf-8",
        b"content-length": str(len(PAGES[chemin])).encode(),
        b"cache-control": b"no-store",
        b"retry-after": b"5",
    }
    assert salle.en_cours == 4


@pytest.mark.parametrize("erreur", [RuntimeError, asyncio.CancelledError])
def test_compteur_rendu_apres_exception_ou_annulation(erreur):
    async def interieure(scope, receive, send):
        assert salle.en_cours == 1
        raise erreur

    salle = SalleAttenteArgon2Middleware(interieure)

    async def scenario():
        for _ in range(3):
            try:
                await appeler(salle, portee())
            except erreur:
                pass

    jouer(scenario)
    assert salle.en_cours == 0


# --- c : valeurs ---------------------------------------------------------------------------------


def test_valeurs_de_la_salle():
    assert attente.PLACES == 4
    assert sorted(CHEMINS_ARGON2) == sorted(CHEMINS)
    assert mots_de_passe.DELAI_ATTENTE_S == 2.0


# --- d : page constante, en-têtes de sécurité, lien de retour -------------------------------------


@pytest.mark.parametrize("chemin", CHEMINS)
def test_page_constante_en_tetes_et_lien_de_retour(application, navigateur, monkeypatch, chemin, caplog):
    monkeypatch.setattr(attente, "PLACES", 0)
    public = TestClient(application, base_url=URL_PUBLIQUE_TEST)
    requetes = [
        navigateur.post(chemin, follow_redirects=False),
        navigateur.post(
            chemin + "?secret=valeur-secrete-salle",
            data={"identifiant": IDENTIFIANT_TEST, "mot_de_passe": MDP_INITIAL_TEST},
            headers={"X-Essai": "marqueur-entete-hote-test"},
        ),
        public.post(chemin, content=b"corps-quelconque"),
    ]
    assert {r.status_code for r in requetes} == {503}
    assert {r.content for r in requetes} == {PAGES[chemin]}
    for r in requetes:
        assert r.headers["content-security-policy"] == CSP and r.headers["x-content-type-options"] == "nosniff"
        assert r.headers["cache-control"] == "no-store" and r.headers["retry-after"] == "5"
    texte = requetes[0].text
    for attendu in (
        "rien n'a été vérifié", "n'est pas comptée", "Réessayez dans quelques secondes", f'href="{chemin}"',
        'href="/static/css/style.css"', 'lang="fr"',
    ):
        assert attendu in texte
    journaux = [
        r.getMessage() for r in caplog.get_records("call") if r.name.startswith("emargement")
    ]
    assert any("503" in m for m in journaux)  # le refus est journalisé par le journal d'accès
    assert not any("valeur-secrete-salle" in m for m in journaux)


def test_hote_etranger_refuse_avant_la_salle(navigateur, monkeypatch):
    """La salle est à l'intérieur du contrôle d'hôte (tue « ajoutée en dernier »)."""
    monkeypatch.setattr(attente, "PLACES", 0)
    reponse = navigateur.post("/connexion", headers={"Host": "evil.example"})
    assert reponse.status_code == 400


def test_origine_etrangere_refusee_avant_la_salle(navigateur, monkeypatch):
    monkeypatch.setattr(attente, "PLACES", 0)
    reponse = navigateur.post("/connexion", headers={"Origin": "https://tiers.test"})
    assert reponse.status_code == 403


# --- e : la liste des chemins est celle des routes qui calculent argon2 ----------------------------

FONCTIONS_ARGON2 = (mots_de_passe.verifier, mots_de_passe.verifier_factice, mots_de_passe.hacher)


def appelle_argon2(fonction, vues=None) -> bool:
    """Vrai si la fonction (ou une fonction de son module qu'elle cite) référence un calcul argon2."""
    vues = set() if vues is None else vues
    vues.add(fonction)
    arbre = ast.parse(textwrap.dedent(inspect.getsource(fonction)))
    globales = fonction.__globals__
    for noeud in ast.walk(arbre):
        cible = None
        if isinstance(noeud, ast.Name):
            cible = globales.get(noeud.id)
        elif isinstance(noeud, ast.Attribute) and isinstance(noeud.value, ast.Name):
            module = globales.get(noeud.value.id)
            if isinstance(module, types.ModuleType):
                cible = getattr(module, noeud.attr, None)
        if any(cible is f for f in FONCTIONS_ARGON2):
            return True
        if (
            isinstance(cible, types.FunctionType)
            and cible not in vues
            and cible.__module__ == fonction.__module__
            and appelle_argon2(cible, vues)
        ):
            return True
    return False


def chemins_argon2(application, outils) -> dict[str, set[str]]:
    routes = outils.routes(application)
    assert routes
    trouves: dict[str, set[str]] = {}
    for route in routes:
        if appelle_argon2(route.endpoint):
            trouves.setdefault(route.path, set()).update(route.methods)
    return trouves


def test_les_chemins_de_la_salle_sont_exactement_ceux_des_routes_argon2(application, outils):
    trouves = chemins_argon2(application, outils)
    assert set(trouves) == set(CHEMINS_ARGON2)
    assert all(methodes == {"POST"} for methodes in trouves.values())  # seuls les POST sont comptés


def _attribut(mot: str = ""):
    return mots_de_passe.hacher(mot)


def _alias(mot: str = ""):
    return verifier_importe("x", mot)


def _aide():
    return mots_de_passe.verifier_factice("x")


def _indirecte():
    return _aide()


def _saine():
    return mots_de_passe.a_rehacher("x")


verifier_importe = mots_de_passe.verifier


def test_detecteur_de_routes_argon2_temoins(outils):
    assert appelle_argon2(_attribut)  # branche attribut de module
    assert appelle_argon2(_alias)  # branche nom importé
    assert appelle_argon2(_indirecte)  # branche fonction du même module
    assert not appelle_argon2(_saine)
    fautive = FastAPI()
    fautive.add_api_route("/formateur/autre", _attribut, methods=["POST"])
    assert set(chemins_argon2(fautive, outils)) == {"/formateur/autre"} != set(CHEMINS_ARGON2)
