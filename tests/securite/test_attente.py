"""Salle d'attente des routes argon2 (M1b, M15 ; docs/conception.md 15.13.6, tests a, b, c, d, e).

Lecture du corps avant la prise de place (M1c ; 15.15.6, tests a à h) : section « M1c » en fin de fichier.
"""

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

from app.securite import attente, compte_initial, mots_de_passe, sessions
from app.securite.attente import (
    CHEMINS_ARGON2,
    PAGES,
    PAGES_DELAI,
    PAGES_TROP_GROS,
    SalleAttenteArgon2Middleware,
)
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
                lambda chemin=chemin: navigateur.post(chemin, data={"csrf": jeton}, follow_redirects=False), 0.5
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


def portee_complete(chemin="/connexion", requete=b"", hote=b"testserver", en_plus=()):
    entetes = [(b"host", hote), (b"content-type", b"application/x-www-form-urlencoded"), *en_plus]
    return {
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST", "scheme": "https",
        "path": chemin, "raw_path": chemin.encode(), "root_path": "", "query_string": requete, "headers": entetes,
        "client": ("testclient", 50000), "server": ("testserver", 443),
    }


def test_compteur_rendu_apres_la_deconnexion_du_client(application, navigateur):
    """Le client part avant d'avoir envoyé son corps : aucune place n'a été prise, aucune réponse envoyée."""
    pendant = []
    envoyes = []

    async def receive():
        pendant.append(salle_de(application).en_cours)
        return {"type": "http.disconnect"}

    async def send(message):
        envoyes.append(message)

    for _ in range(5):
        navigateur.portal.call(application, portee_complete(en_plus=[(b"content-length", b"100")]), receive, send)
    assert pendant and set(pendant) == {0}  # la requête n'est pas comptée pendant la lecture
    assert envoyes == []
    assert salle_de(application).en_cours == 0


# --- Middleware seul (sans les protections voisines) ------------------------------------------------


def jouer(coroutine_factory, delai=10):
    """Joue une coroutine dans un fil neuf qui a sa propre boucle (jamais `asyncio.run` dans le fil principal)."""
    sortie, fil = dans_un_fil(lambda: asyncio.run(coroutine_factory()), delai)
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
    """Vrai si la fonction (ou une fonction de son module ou d'un module `app.*` qu'elle cite) référence un
    calcul argon2."""
    vues = set() if vues is None else vues
    vues.add(fonction)
    fonction = inspect.unwrap(fonction)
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
            and (cible.__module__ == fonction.__module__ or cible.__module__.startswith("app."))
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


def _autre_module():
    return compte_initial.appliquer_au_demarrage


def _saine():
    return mots_de_passe.a_rehacher("x")


verifier_importe = mots_de_passe.verifier


def test_detecteur_de_routes_argon2_temoins(outils):
    assert appelle_argon2(_attribut)  # branche attribut de module
    assert appelle_argon2(_alias)  # branche nom importé
    assert appelle_argon2(_indirecte)  # branche fonction du même module
    assert appelle_argon2(_autre_module)  # branche fonction d'un autre module `app.*`
    assert not appelle_argon2(_saine)
    fautive = FastAPI()
    fautive.add_api_route("/formateur/autre", _attribut, methods=["POST"])
    assert set(chemins_argon2(fautive, outils)) == {"/formateur/autre"} != set(CHEMINS_ARGON2)


# --- M1c : corps lu en entier, borné, avant la prise de place ------------------------------------


def corps_jamais():
    """`receive` d'un client qui a envoyé ses en-têtes et n'envoie jamais le corps."""

    async def receive():
        await asyncio.Event().wait()

    return receive


def corps_en_morceaux(*morceaux, fin=True):
    """`receive` qui rend les morceaux un à un (dernier : `more_body` faux si `fin`), puis la déconnexion."""
    restants = [
        {"type": "http.request", "body": morceau, "more_body": not fin or i < len(morceaux) - 1}
        for i, morceau in enumerate(morceaux)
    ]

    async def receive():
        return restants.pop(0) if restants else {"type": "http.disconnect"}

    return receive


async def servir(salle, receive, chemin="/connexion"):
    """(messages envoyés, durée) d'une requête POST."""
    messages = []

    async def send(message):
        messages.append(message)

    debut = time.monotonic()
    await salle(portee(chemin=chemin), receive, send)
    return messages, time.monotonic() - debut


def salle_temoin():
    """Salle devant une application qui note le premier message reçu et le compteur."""
    appels = []

    async def interieure(scope, receive, send):
        appels.append((scope["path"], salle.en_cours, await receive()))

    salle = SalleAttenteArgon2Middleware(interieure)
    return salle, appels


def test_corps_jamais_envoye_aucune_place_tenue_puis_408(monkeypatch):
    monkeypatch.setattr(attente, "DELAI_CORPS_S", 0.2)
    salle, appels = salle_temoin()

    async def scenario():
        muettes = [asyncio.create_task(servir(salle, corps_jamais())) for _ in range(attente.PLACES)]
        await asyncio.sleep(0.05)
        assert salle.en_cours == 0 and not any(t.done() for t in muettes)
        for chemin in CHEMINS:
            messages, _ = await servir(salle, corps_en_morceaux(b"a=1"), chemin)
            assert messages == []  # pas de 503 : l'application témoin ne répond rien
        return await asyncio.gather(*muettes)

    resultats = jouer(scenario)
    assert [chemin for chemin, _, _ in appels] == CHEMINS
    for messages, duree in resultats:
        assert messages[0]["status"] == 408 and messages[1]["body"] == PAGES_DELAI["/connexion"]
        assert 0.2 <= duree < 1
    assert salle.en_cours == 0


def test_corps_goutte_a_goutte_delai_total_et_non_par_morceau(monkeypatch):
    monkeypatch.setattr(attente, "DELAI_CORPS_S", 0.3)
    salle, appels = salle_temoin()

    async def receive():
        await asyncio.sleep(0.05)
        return {"type": "http.request", "body": b"a", "more_body": True}

    messages, duree = jouer(lambda: servir(salle, receive), 5)
    assert messages[0]["status"] == 408 and 0.3 <= duree < 0.6
    assert appels == [] and salle.en_cours == 0


def test_valeurs_reelles_de_la_lecture():
    assert attente.DELAI_CORPS_S == 10.0
    assert attente.TAILLE_MAX_CORPS == 65536


def test_delai_reel_sans_remplacement():
    salle, appels = salle_temoin()
    messages, duree = jouer(lambda: servir(salle, corps_jamais()), 15)
    assert messages[0]["status"] == 408 and 9.5 <= duree < 11
    assert appels == []


def test_corps_a_la_taille_maximale_transmis():
    salle, appels = salle_temoin()
    morceaux = (b"a" * 40000, b"b" * (65536 - 40000 - 1), b"c")
    messages, _ = jouer(lambda: servir(salle, corps_en_morceaux(*morceaux)))
    assert messages == [] and appels[0][2]["body"] == b"".join(morceaux)


@pytest.mark.parametrize("morceaux", [(b"a" * 65537,), (b"a" * 40000, b"b" * (65536 - 40000), b"c")])
def test_un_octet_de_trop_413_sans_appeler_l_application(morceaux):
    salle, appels = salle_temoin()
    messages, _ = jouer(lambda: servir(salle, corps_en_morceaux(*morceaux)))
    assert messages[0]["status"] == 413 and messages[1]["body"] == PAGES_TROP_GROS["/connexion"]
    assert appels == [] and salle.en_cours == 0


def test_trop_gros_refuse_sans_attendre_la_fin_du_corps():
    """La lecture s'arrête au dépassement : le client qui annonce encore des morceaux reçoit 413 tout de suite."""
    salle, appels = salle_temoin()
    messages, _ = jouer(lambda: servir(salle, corps_en_morceaux(b"a" * 65537, fin=False)))
    assert messages and messages[0]["status"] == 413 and appels == []


@pytest.mark.parametrize("statut, pages", [(408, "PAGES_DELAI"), (413, "PAGES_TROP_GROS")])
@pytest.mark.parametrize("chemin", CHEMINS)
def test_refus_de_lecture_en_tetes_et_connexion_fermee(monkeypatch, statut, pages, chemin):
    monkeypatch.setattr(attente, "DELAI_CORPS_S", 0.05)
    salle, _ = salle_temoin()
    receive = corps_jamais() if statut == 408 else corps_en_morceaux(b"a" * 65537)
    (debut, corps), _ = jouer(lambda: servir(salle, receive, chemin))
    page = getattr(attente, pages)[chemin]
    assert debut["status"] == statut and corps["body"] == page
    assert dict(debut["headers"]) == {
        b"content-type": b"text/html; charset=utf-8",
        b"content-length": str(len(page)).encode(),
        b"cache-control": b"no-store",
        b"connection": b"close",
    }
    texte = page.decode()
    assert f'href="{chemin}"' in texte and "rien n'a été vérifié" in texte and "n'est pas comptée" in texte


def test_changement_de_mot_de_passe_le_plus_long_jamais_413(navigateur_normal, outils):
    jeton = outils.jeton_de_page(navigateur_normal, "/formateur/mot-de-passe")
    long = "\u20ac" * 256
    reponse = navigateur_normal.post(
        "/formateur/mot-de-passe",
        data={"mot_de_passe_actuel": long, "nouveau_mot_de_passe": long, "confirmation": long, "csrf": jeton},
        follow_redirects=False,
    )
    assert len(reponse.request.content) < attente.TAILLE_MAX_CORPS
    assert reponse.status_code not in (408, 413, 503)


def test_rejeu_corps_exact_une_seule_fois_puis_receive_d_origine():
    vus = []

    async def interieure(scope, receive, send):
        for _ in range(3):
            vus.append(await receive())

    salle = SalleAttenteArgon2Middleware(interieure)
    jouer(lambda: servir(salle, corps_en_morceaux(b"abc", b"def", b"ghi")))
    assert vus == [
        {"type": "http.request", "body": b"abcdefghi", "more_body": False},
        {"type": "http.disconnect"},
        {"type": "http.disconnect"},
    ]


@pytest.mark.parametrize("morceaux", [(), (b"debut",)])
def test_deconnexion_pendant_la_lecture_aucune_reponse(morceaux):
    salle, appels = salle_temoin()
    messages, _ = jouer(lambda: servir(salle, corps_en_morceaux(*morceaux, fin=False)))
    assert messages == [] and appels == [] and salle.en_cours == 0


@pytest.mark.parametrize("statut, pages", [(408, PAGES_DELAI), (413, PAGES_TROP_GROS)])
@pytest.mark.parametrize("chemin", CHEMINS)
def test_refus_de_lecture_page_constante_securisee_et_journalisee(
    application, navigateur, monkeypatch, caplog, statut, pages, chemin
):
    monkeypatch.setattr(attente, "DELAI_CORPS_S", 0.1)
    variantes = [
        portee_complete(chemin),
        portee_complete(chemin, b"secret=valeur-secrete-salle", en_plus=[(b"x-essai", b"marqueur-entete-hote-test")]),
        portee_complete(chemin, hote=URL_PUBLIQUE_TEST.split("//")[1].encode()),
    ]
    for scope in variantes:
        envoyes = []
        receive = corps_jamais() if statut == 408 else corps_en_morceaux(b"valeur-secrete-salle" * 4000)

        async def send(message, envoyes=envoyes):
            envoyes.append(message)

        navigateur.portal.call(application, scope, receive, send)
        debut, corps = envoyes
        assert debut["status"] == statut and corps["body"] == pages[chemin]
        entetes = {nom.decode().lower(): valeur.decode() for nom, valeur in debut["headers"]}
        assert entetes["content-security-policy"] == CSP and entetes["x-content-type-options"] == "nosniff"
        assert entetes["cache-control"] == "no-store" and "retry-after" not in entetes
    journaux = [r.getMessage() for r in caplog.get_records("call") if r.name.startswith("emargement")]
    assert sum(f"POST {chemin} {statut} " in m for m in journaux) == 3
    assert not any("valeur-secrete-salle" in m for m in journaux)
