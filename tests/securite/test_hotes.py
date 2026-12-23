"""Contrôle de l'en-tête Host (M2b, M36 ; docs/conception.md 15.12) : page française autonome, égalité exacte.

`hygiene_sortie` est active (conftest du dossier).
"""

import asyncio
import threading
from urllib.parse import urlsplit

import pytest
from fastapi import Request
from fastapi.testclient import TestClient

from app.config import Configuration
from app.main import create_app
from app.securite.hotes import PAGE_HOTE_REFUSE, HotesAutorisesMiddleware, nom_d_hote

URL = "http://192.168.1.20:8000"
MARQUEUR_ENTETE = "marqueur-entete-hote-test"
MARQUEUR_REQUETE = "valeur-secrete-hote-test"

HOTES_ETRANGERS = [
    "evil.example",
    "evil.example:8000",
    "192.168.1.20.evil.example",  # suffixe : un contrôle « commence par » passerait
    "x192.168.1.20",  # préfixe : un contrôle « se termine par » passerait
    "192.168.1.21:8000",
    "testserver.evil.example",
]
CHEMINS_HOTE = [
    "/connexion", "/e/abcdef", "/formateur", "/formateur/", "/formateur/essai", "/ailleurs", "/static/css/style.css",
]


def _app_avec_routes(configuration):
    app = create_app(configuration)

    @app.get("/formateur/essai")
    def essai_formateur():
        return {"ok": True}

    @app.get("/connexion")
    def essai_connexion():
        return {"ok": True}

    @app.get("/ailleurs")
    def essai_ailleurs():
        return {"ok": True}

    @app.post("/formateur/ecrire")
    async def essai_post(request: Request):
        return {"taille": len(await request.body())}

    return app


@pytest.fixture
def c_hote(configuration):
    """Client dont l'hôte envoyé se choisit par requête."""
    return TestClient(_app_avec_routes(configuration), base_url=URL, follow_redirects=False)


def _lignes_acces(caplog):
    return [r.getMessage() for r in caplog.get_records("call") if r.name == "emargement.acces"]


# --- page de refus : française, autonome, constante ---


@pytest.mark.parametrize("hote", HOTES_ETRANGERS)
@pytest.mark.parametrize("chemin", CHEMINS_HOTE)
def test_hote_etranger_refuse_par_la_page_francaise(c_hote, hote, chemin):
    r = c_hote.get(f"{chemin}?secret={MARQUEUR_REQUETE}", headers={"host": hote})
    assert r.status_code == 400
    assert "location" not in r.headers
    assert r.headers["content-type"] == "text/html; charset=utf-8"
    assert "<h1>Adresse non reconnue</h1>" in r.text
    assert "prévenez le formateur" in r.text
    assert '<html lang="fr">' in r.text
    assert '<meta name="viewport" content="width=device-width, initial-scale=1">' in r.text
    assert r.content == PAGE_HOTE_REFUSE
    assert "Invalid host header" not in r.text


def test_hote_etranger_refuse_aussi_sur_post(c_hote):
    r = c_hote.post("/formateur/ecrire", content=b"x", headers={"host": "evil.example"})
    assert r.status_code == 400 and r.content == PAGE_HOTE_REFUSE


def test_corps_identique_quel_que_soit_l_hote_le_chemin_la_requete_et_les_en_tetes(c_hote):
    reponses = [
        c_hote.get("/connexion", headers={"host": "evil.example"}),
        c_hote.get(f"/formateur/essai?q={MARQUEUR_REQUETE}", headers={"host": "autre.example:99"}),
        c_hote.get("/ailleurs", headers={"host": "troisieme.example", "x-marqueur": MARQUEUR_ENTETE}),
        c_hote.get(f"/e/abcdef?{MARQUEUR_REQUETE}=1", headers={"host": "quatrieme.example", "referer": MARQUEUR_ENTETE}),
    ]
    assert {r.status_code for r in reponses} == {400}
    assert len({r.content for r in reponses}) == 1
    for r in reponses:
        for marqueur in (MARQUEUR_REQUETE, MARQUEUR_ENTETE, "evil.example", "autre.example", "troisieme", "quatrieme"):
            assert marqueur not in r.text


def test_page_sans_ressource_ni_lien():
    texte = PAGE_HOTE_REFUSE.decode("utf-8").lower()
    for interdit in ("<link", "<script", "<img", "<style", "href=", "src="):
        assert interdit not in texte


@pytest.mark.parametrize("chemin", ["/ailleurs", "/static/css/style.css", "/connexion", "/formateur/essai"])
def test_refus_jamais_garde_en_cache_quel_que_soit_le_chemin(c_hote, chemin):
    r = c_hote.get(chemin, headers={"host": "evil.example"})
    assert r.status_code == 400
    assert r.headers["cache-control"] == "no-store"


def test_refus_porte_les_en_tetes_de_securite_et_est_journalise_sans_l_hote(c_hote, caplog):
    from app.securite.entetes import CSP

    r = c_hote.get("/ailleurs", headers={"host": "evil.example"})
    assert r.status_code == 400
    assert r.headers["content-security-policy"] == CSP
    assert r.headers["x-frame-options"] == "DENY"
    assert r.headers["x-content-type-options"] == "nosniff"
    lignes = _lignes_acces(caplog)
    assert len(lignes) == 1 and lignes[0].startswith("GET /ailleurs 400 ")
    assert "evil.example" not in "".join(
        m for phase in ("setup", "call", "teardown") for m in (x.getMessage() for x in caplog.get_records(phase))
    )


def test_refus_d_hote_ne_journalise_pas_la_chaine_de_requete(c_hote, caplog):
    r = c_hote.get(f"/ailleurs?secret={MARQUEUR_REQUETE}", headers={"host": "evil.example"})
    assert r.status_code == 400
    lignes = _lignes_acces(caplog)
    assert len(lignes) == 1 and lignes[0].startswith("GET /ailleurs 400 ")
    messages = [
        x.getMessage()
        for phase in ("setup", "call", "teardown")
        for x in caplog.get_records(phase)
        if x.name.startswith("emargement")
    ]
    assert messages and all(MARQUEUR_REQUETE not in m for m in messages)


# --- contrôle de santé : seul chemin exempté (M13, conception 15.12.1) ---


@pytest.mark.parametrize("hote", ["evil.example", "127.0.0.1:8000", "testserver:abc", ""])
def test_sante_exemptee_du_controle_d_hote(c_hote, hote):
    r = c_hote.get("/sante", headers={"host": hote})
    assert (r.status_code, r.content) == (200, b"ok")
    assert r.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("chemin", ["/sante/", "/santex", "/Sante", "/SANTE", "/sante/x", "/x/sante", "//sante"])
def test_chemins_voisins_de_sante_non_exemptes(c_hote, chemin):
    r = c_hote.get(URL + chemin, headers={"host": "evil.example"})
    assert r.request.url.path == chemin  # le chemin voulu est bien celui envoyé
    assert r.status_code == 400 and r.content == PAGE_HOTE_REFUSE


def test_sante_reponse_identique_quel_que_soit_l_hote(configuration):
    """Chemin exempté (L10) : la réponse ne dépend pas de l'en-tête que le contrôle d'hôte ne regarde plus.

    Portée ASGI jouée directement : seule façon d'envoyer une requête sans aucun en-tête Host.
    """
    application = _app_avec_routes(configuration)
    hotes = [
        "testserver",  # autorisé
        "evil.example",  # étranger
        f"{MARQUEUR_ENTETE}.example:4321",  # valeur marquée
        f"{MARQUEUR_ENTETE}:abc",  # valeur marquée, mal formée
        "",  # vide
        None,  # absent
    ]
    reponses = []
    for hote in hotes:
        entetes = [] if hote is None else [(b"host", hote.encode())]
        debut, *corps = _appeler_asgi(application, {**_portee(entetes=entetes), "path": "/sante"})
        reponses.append(
            (
                debut["status"],
                sorted((n.lower(), v) for n, v in debut["headers"] if n.lower() != b"date"),
                b"".join(m.get("body", b"") for m in corps),
            )
        )
    statut, entetes_reponse, corps_reponse = reponses[0]
    assert (statut, corps_reponse) == (200, b"ok")
    assert (b"cache-control", b"no-store") in entetes_reponse
    for hote, reponse in zip(hotes, reponses, strict=True):
        assert reponse == reponses[0], hote
        texte = repr(reponse).lower()
        for marqueur in (MARQUEUR_ENTETE, "evil.example", "testserver"):
            assert marqueur not in texte, hote


def test_sante_avec_chaine_de_requete_reste_exemptee_et_non_journalisee(c_hote, caplog):
    r = c_hote.get(f"/sante?secret={MARQUEUR_REQUETE}", headers={"host": "evil.example"})
    assert (r.status_code, r.content) == (200, b"ok")
    messages = [x.getMessage() for x in caplog.get_records("call") if x.name.startswith("emargement")]
    assert len(messages) == 1 and messages[0].startswith("GET /sante 200 ")
    assert MARQUEUR_REQUETE not in messages[0]


def test_sante_autre_methode_sous_hote_etranger_405_sans_reprendre_l_hote(c_hote):
    r = c_hote.post("/sante", headers={"host": "evil.example"})
    assert r.status_code == 405 and "evil.example" not in r.text


def test_portee_websocket_sur_sante_non_exemptee():
    espion = _Espion()
    portee = {**_portee("websocket", [(b"host", b"evil.example")]), "path": "/sante"}
    envoyes = _appeler_asgi(HotesAutorisesMiddleware(espion, ORIGINES), portee)
    assert [m["type"] for m in envoyes] == ["websocket.close"] and espion.portees == []


# --- égalité exacte ---


@pytest.mark.parametrize(
    "hote",
    ["testserver.evil.example", "eviltestserver", "xtestserverx", "testserver.", "estserve", "testserver.testserver"],
)
def test_hote_refuse_sauf_egalite_exacte(c_hote, hote):
    # préfixe, suffixe, inclusion, point final, sous-chaîne d'un hôte accepté : tous refusés
    assert c_hote.get("/ailleurs", headers={"host": hote}).status_code == 400


@pytest.mark.parametrize(
    "hote", ["192.168.1.20:8000", "192.168.1.20", "192.168.1.20:9999", "testserver", "TESTSERVER", "testserver:8000"]
)
def test_hote_attendu_accepte(c_hote, hote):
    # Le port n'est pas comparé (conception 15.12.4) : seul le nom d'hôte compte, casse ignorée.
    for chemin in ("/ailleurs", "/connexion", "/e/abcdef"):
        assert c_hote.get(chemin, headers={"host": hote}).status_code != 400, (hote, chemin)
    assert c_hote.get("/ailleurs", headers={"host": hote}).status_code == 200


# --- analyse de l'en-tête (fonction pure, un témoin fautif par branche) ---


@pytest.mark.parametrize(
    "entete",
    [
        None, "",  # absent, vide
        "[::1", "[::1]x", "[::1]:", "[::1]:abc", "[::1]:123456", "[]",  # IPv6 mal formé
        "::1",  # IPv6 sans crochets (plusieurs deux-points)
        "testserver:80:80",
        "testserver:", "testserver:abc", "testserver:123456", "testserver:-1", "testserver: 80",
        ":80",  # nom vide
    ],
)
def test_analyse_refuse_les_en_tetes_mal_formes(entete):
    assert nom_d_hote(entete) is None


@pytest.mark.parametrize(
    ("entete", "attendu"),
    [
        ("testserver", "testserver"), ("TestServer:8000", "testserver"), ("testserver:1", "testserver"),
        ("[::1]", "::1"), ("[::1]:8000", "::1"), ("[FE80::A]", "fe80::a"), ("192.168.1.20:8000", "192.168.1.20"),
    ],
)
def test_analyse_extrait_le_nom(entete, attendu):
    assert nom_d_hote(entete) == attendu


@pytest.mark.parametrize("hote", ["testserver:", "testserver:abc", "testserver:123456", "testserver:80:80", "::1"])
def test_hote_mal_forme_refuse_par_l_application(c_hote, hote):
    assert c_hote.get("/ailleurs", headers={"host": hote}).status_code == 400


def _appeler_asgi(application, scope):
    """Joue une portée ASGI dans un fil neuf (boucle propre) ; retourne les messages envoyés."""
    envoyes: list = []

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        envoyes.append(message)

    def travail():
        asyncio.run(application(scope, receive, send))

    fil = threading.Thread(target=travail)
    fil.start()
    fil.join()
    return envoyes


def _portee(type_="http", entetes=()):
    portee = {"type": type_, "path": "/ailleurs", "method": "GET", "headers": list(entetes), "query_string": b""}
    if type_ == "websocket":
        portee["method"] = None
    return portee


class _Espion:
    def __init__(self):
        self.portees = []

    async def __call__(self, scope, receive, send):
        self.portees.append(scope["type"])
        if scope["type"] == "http":
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await send({"type": "http.response.body", "body": b"ok"})


ORIGINES = ["http://192.168.1.20:8000", "https://testserver"]


@pytest.mark.parametrize("entetes", [[], [(b"host", b"")]])
def test_host_absent_ou_vide_refuse_sans_appeler_l_application(entetes):
    espion = _Espion()
    envoyes = _appeler_asgi(HotesAutorisesMiddleware(espion, ORIGINES), _portee(entetes=entetes))
    assert envoyes[0]["status"] == 400 and espion.portees == []
    assert envoyes[1]["body"] == PAGE_HOTE_REFUSE


def test_host_absent_refuse_par_l_application_complete(configuration):
    envoyes = _appeler_asgi(_app_avec_routes(configuration), _portee())
    assert envoyes[0]["status"] == 400
    assert envoyes[-1]["body"] == PAGE_HOTE_REFUSE


def test_host_attendu_transmis_a_l_application_interieure():
    espion = _Espion()
    envoyes = _appeler_asgi(HotesAutorisesMiddleware(espion, ORIGINES), _portee(entetes=[(b"host", b"testserver")]))
    assert espion.portees == ["http"] and envoyes[0]["status"] == 200


def test_portee_websocket_d_hote_etranger_fermee_sans_appeler_l_application():
    espion = _Espion()
    envoyes = _appeler_asgi(
        HotesAutorisesMiddleware(espion, ORIGINES), _portee("websocket", [(b"host", b"evil.example")])
    )
    assert [m["type"] for m in envoyes] == ["websocket.close"]
    assert espion.portees == []


def test_portee_websocket_d_hote_attendu_transmise():
    espion = _Espion()
    _appeler_asgi(HotesAutorisesMiddleware(espion, ORIGINES), _portee("websocket", [(b"host", b"testserver")]))
    assert espion.portees == ["websocket"]


def test_portee_lifespan_transmise_sans_controle():
    espion = _Espion()
    _appeler_asgi(HotesAutorisesMiddleware(espion, ORIGINES), {"type": "lifespan"})
    assert espion.portees == ["lifespan"]


# --- construction ---


@pytest.mark.parametrize("origines", [[], ["https://testserver", "pas-une-url"], ["/chemin-seul"]])
def test_construction_refusee_si_un_hote_est_absent(origines):
    with pytest.raises(ValueError):
        HotesAutorisesMiddleware(_Espion(), origines)


# --- IPv6, origines supplémentaires, cohérence avec le contrôle Origin ---


def test_hote_ipv6_accepte_avec_et_sans_port(configuration):
    config = Configuration(**{**configuration.__dict__, "origines_supplementaires": ("http://[::1]:8000",)})
    c = TestClient(_app_avec_routes(config), base_url=URL, follow_redirects=False)
    assert c.get("/ailleurs", headers={"host": "[::1]:8000"}).status_code == 200
    assert c.get("/ailleurs", headers={"host": "[::1]"}).status_code == 200
    assert c.get("/ailleurs", headers={"host": "[::2]:8000"}).status_code == 400
    assert c.get("/ailleurs", headers={"host": "::1"}).status_code == 400


def test_hote_issu_de_l_origine_supplementaire_accepte(configuration):
    config = Configuration(**{**configuration.__dict__, "origines_supplementaires": ("http://localhost:8000",)})
    c = TestClient(_app_avec_routes(config), base_url=URL, follow_redirects=False)
    assert c.get("/ailleurs", headers={"host": "localhost:8000"}).status_code == 200
    assert c.get("/ailleurs", headers={"host": "localhost"}).status_code == 200
    assert c.get("/ailleurs", headers={"host": "testserver"}).status_code == 400  # absent de cette configuration
    assert c.get("/ailleurs", headers={"host": "autre:8000"}).status_code == 400


def test_coherence_hotes_acceptes_et_origines_controlees_par_le_csrf(configuration):
    """Chaque origine acceptée par le contrôle Origin a son hôte accepté, et réciproquement."""
    config = Configuration(
        **{**configuration.__dict__, "origines_supplementaires": ("http://localhost:8000", "https://exemple.fr")}
    )
    c = TestClient(_app_avec_routes(config), base_url=URL, follow_redirects=False)
    assert len(config.origines_autorisees) >= 3
    for origine in config.origines_autorisees:
        hote = urlsplit(origine).netloc
        assert c.get("/ailleurs", headers={"host": hote}).status_code == 200, origine
        ok = c.post("/formateur/ecrire", content=b"x", headers={"host": hote, "origin": origine})
        assert ok.status_code == 200, origine
    for origine in ("http://evil.example", "https://evil.example:8000", "http://localhost:9"):
        hote = urlsplit(origine).netloc
        refus_origine = c.post("/formateur/ecrire", content=b"x", headers={"origin": origine})
        assert refus_origine.status_code == 403, origine
        if urlsplit(origine).hostname != "localhost":  # `localhost` est un hôte autorisé (port non contrôlé)
            assert c.get("/ailleurs", headers={"host": hote}).status_code == 400, origine


# --- non-blocage et redirections ---


@pytest.mark.parametrize("chemin", ["/formateur/essai/", "/e/essai/", "/ailleurs/", "/connexion/", "/formateur/ecrire/"])
def test_barre_finale_donne_404_sans_location(c_hote, chemin):
    # Protection propre à `redirect_slashes=False` : l'hôte est autorisé, donc seule la redirection automatique
    # de Starlette (307 vers l'hôte de la requête) pourrait répondre autrement.
    r = c_hote.get(chemin)
    assert r.status_code == 404 and "location" not in r.headers
    r = c_hote.get(chemin, headers={"host": "testserver"})
    assert r.status_code == 404 and "location" not in r.headers


def test_hote_etranger_sur_formateur_avec_barre_finale_jamais_de_307(c_hote):
    r = c_hote.get("/formateur/", headers={"host": "evil.example"})
    assert r.status_code == 400 and "location" not in r.headers


def test_connexion_formateur_normale_apres_m2b(navigateur, outils):
    # Non-blocage : client https://testserver (hôte ajouté à la configuration de test), vrai formulaire.
    reponse = outils.se_connecter(navigateur)
    assert reponse.status_code == 303
    assert navigateur.get("/formateur", follow_redirects=False).status_code in (200, 303)


def test_qr_et_kiosque_non_bloques_par_le_controle_d_hote(c_hote):
    assert c_hote.get("/e/jeton-inconnu").status_code == 404  # jeton inconnu : 404 de l'application, pas 400
    assert c_hote.get("/formateur/kiosque").status_code != 400
