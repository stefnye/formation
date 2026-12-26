"""Journal d'accès applicatif (C6, E21) : masquage du jeton, absence d'IP et de requête, affichage.

`hygiene_sortie` est active (conftest du dossier) : aucune sortie console, aucun jeton ni IP dans les journaux.
"""

import asyncio
import io
import logging
import re
import threading
from datetime import datetime, timezone

import pytest
from fastapi import Form, Request
from fastapi.testclient import TestClient
from starlette.requests import ClientDisconnect

from app.main import create_app
from app.modeles import evaluations, jetons_qr
from app.securite import journal_acces
from app.securite.journal_acces import masquer_chemin
from tests.conftest import IDENTIFIANT_TEST, MDP_INITIAL_TEST, URL_PUBLIQUE_TEST

J43 = "Ab3" + "x" * 20 + "_-" + "Q" * 18  # 43 caractères
assert len(J43) == 43


# --- masquer_chemin (pur) ---
@pytest.mark.parametrize(
    ("entree", "attendu"),
    [
        (f"/e/{J43}", "/e/***"),
        (f"/e/{J43}/candidats/7", "/e/***/candidats/7"),
        (f"/e/{J43[:42]}", "/e/***"),
        ("/e/abc", "/e/***"),
        ("/e/", "/e/"),
        ("/e", "/e"),
        (f"/ev/{J43}", "/ev/***"),
        (f"/ev/{J43}/merci", "/ev/***/merci"),
        (f"/ev/{J43[:42]}", "/ev/***"),
        ("/ev/abc", "/ev/***"),
        ("/ev/abc/merci", "/ev/***/merci"),
        ("/ev/abc\nINFO faux 200", "/ev/***"),
        ("/ev/", "/ev/"),
        ("/ev", "/ev"),
        ("/evx/abc", "/evx/abc"),
        ("/formateur/demi-journees/3/qr", "/formateur/demi-journees/3/qr"),
        ("/formateur/x/" + "a1_-" * 5, "/formateur/x/***"),
        ("/formateur/x/" + "a" * 19, "/formateur/x/" + "a" * 19),
        ("/", "/"),
        ("/connexion", "/connexion"),
        (f"/e/{J43}/{J43}", "/e/***/***"),
        ("/e/abc\nINFO faux 200", "/e/***"),
        ("/formateur/a\nb", "/formateur/a?b"),
    ],
)
def test_masquer_chemin(entree, attendu):
    assert masquer_chemin(entree) == attendu


def test_masquer_chemin_borne_la_longueur():
    assert len(masquer_chemin("/formateur/" + "é" * 5000)) <= journal_acces.LONGUEUR_MAX_CHEMIN


# --- middleware ---
def _lignes_acces(caplog):
    return [r for r in caplog.get_records("call") if r.name == "emargement.acces"]


@pytest.fixture
def c(configuration):
    app = create_app(configuration)

    @app.get("/essai/{reste}")
    def essai(reste: str):
        return {"ok": True}

    @app.post("/formateur/ecrire")
    def ecrire():
        return {"ok": True}

    return TestClient(app, base_url=URL_PUBLIQUE_TEST, raise_server_exceptions=False)


@pytest.fixture
def jeton_reel(connexion, donnees, horloge_figee):
    """Jeton QR réel de la fixture `donnees`, horloge figée à l'ouverture de la demi-journée (11/01/2027 09:00 Paris)."""
    horloge_figee(datetime(2027, 1, 11, 8, 0, tzinfo=timezone.utc))
    jeton = jetons_qr.lire_par_demi_journee(connexion, donnees.matin.id).jeton
    assert len(jeton) == 43
    return jeton


def test_ligne_d_acces_masque_le_jeton_la_requete_et_l_ip(c, caplog, jeton_reel):
    """Vraie route 36 : la page répond 200 (fenêtre ouverte) et la ligne d'accès masque jeton, requête et IP."""
    reponse = c.get(f"/e/{jeton_reel}?a=b&jeton={jeton_reel}")
    assert reponse.status_code == 200
    assert jeton_reel in reponse.text  # le jeton figure bien dans la page : il doit être absent du journal
    lignes = _lignes_acces(caplog)
    assert len(lignes) == 1
    message = lignes[0].getMessage()
    assert lignes[0].levelno == logging.INFO
    assert message.startswith("GET /e/*** 200 ") and message.endswith(" ms")
    assert jeton_reel not in message and "a=b" not in message and "?" not in message
    assert "testclient" not in message and "127.0.0.1" not in message


def test_ligne_d_acces_masque_aussi_les_sous_chemins_du_jeton(c, caplog, jeton_reel, donnees):
    reponse = c.get(f"/e/{jeton_reel}/candidats/{donnees.premier.id}")
    assert reponse.status_code == 200
    message = _lignes_acces(caplog)[0].getMessage()
    assert message.startswith(f"GET /e/***/candidats/{donnees.premier.id} 200 ")
    assert jeton_reel not in message


def test_jeton_de_42_caracteres_masque_aussi(c, caplog):
    reponse = c.get(f"/e/{J43[:42]}")
    assert reponse.status_code == 404  # jeton mal formé : 404 générique de la vraie route
    message = _lignes_acces(caplog)[0].getMessage()
    assert message.startswith("GET /e/*** 404 ")
    assert J43[:42] not in message


def test_ligne_d_acces_masque_le_jeton_d_evaluation(c, caplog, connexion, donnees):
    evaluations.ouvrir(connexion, donnees.formation.id, datetime(2027, 1, 11, 12, 0, tzinfo=timezone.utc))
    jeton = evaluations.lire_par_formation(connexion, donnees.formation.id).jeton
    for chemin in (f"/ev/{jeton}?jeton={jeton}", f"/ev/{jeton}/merci", "/ev/abc"):
        c.get(chemin)
    messages = [r.getMessage() for r in _lignes_acces(caplog)]
    assert [m.split()[1] for m in messages] == ["/ev/***", "/ev/***/merci", "/ev/***"]
    assert all(jeton not in m and "abc" not in m and "?" not in m for m in messages)


def test_chemin_formateur_inchange(c, caplog):
    c.get("/essai/page")
    assert " /essai/page " in _lignes_acces(caplog)[0].getMessage()


def test_origine_etrangere_journalisee_avec_403(c, caplog):
    reponse = c.post("/formateur/ecrire", headers={"Origin": "http://autre.example"})
    assert reponse.status_code == 403
    lignes = _lignes_acces(caplog)
    assert len(lignes) == 1
    assert lignes[0].getMessage().startswith("POST /formateur/ecrire 403 ")


def test_requete_trop_volumineuse_journalisee_avec_413(c, caplog):
    reponse = c.post("/formateur/ecrire", content=b"x" * (600 * 1024))
    assert reponse.status_code == 413
    assert _lignes_acces(caplog)[0].getMessage().startswith("POST /formateur/ecrire 413 ")


def test_exception_de_l_application_journalisee_en_500_puis_relancee(configuration, caplog):
    app = create_app(configuration)

    @app.get("/panne")
    def panne():
        raise RuntimeError("panne volontaire")

    client = TestClient(app, base_url=URL_PUBLIQUE_TEST)  # raise_server_exceptions=True : l'exception remonte
    with pytest.raises(RuntimeError, match="panne volontaire"):
        client.get("/panne")
    lignes = _lignes_acces(caplog)
    assert len(lignes) == 1
    assert lignes[0].getMessage().startswith("GET /panne 500 ")


def test_une_seule_ligne_par_requete(c, caplog):
    c.get("/essai/a")
    c.get("/essai/b")
    assert len(_lignes_acces(caplog)) == 2


# --- client parti avant la réponse (J1) ---
MORCEAU = f"identifiant={IDENTIFIANT_TEST}&mot_de_passe={MDP_INITIAL_TEST}".encode()  # corps jamais terminé
DEBUT_DE_CORPS = {"type": "http.request", "body": MORCEAU, "more_body": True}
CORPS_ENTIER = {"type": "http.request", "body": b"", "more_body": False}
DECONNEXION = {"type": "http.disconnect"}


def _appeler(application, methode, chemin, messages):
    """Appel ASGI direct, dans un fil neuf : rend les messages envoyés et l'exception remontée (ou None).

    `messages` est ce que le serveur rend à `receive`, dans l'ordre ; ensuite, toujours la déconnexion.
    """
    hote = URL_PUBLIQUE_TEST.split("://", 1)[1]
    scope = {
        "type": "http", "asgi": {"version": "3.0", "spec_version": "2.4"}, "http_version": "1.1",
        "method": methode, "scheme": URL_PUBLIQUE_TEST.split("://", 1)[0], "path": chemin,
        "raw_path": chemin.encode(), "root_path": "", "query_string": b"", "client": ("192.0.2.7", 50000),
        "server": (hote, 80),
        "headers": [(b"host", hote.encode()), (b"content-type", b"application/x-www-form-urlencoded")],
    }
    file = list(messages)
    envoyes, erreurs = [], []

    async def receive():
        return file.pop(0) if file else DECONNEXION

    async def send(message):
        envoyes.append(message)

    def jouer():
        try:
            asyncio.run(application(scope, receive, send))
        except Exception as erreur:  # noqa: BLE001 - recueillie dans le fil, chaque test affirme sa valeur
            erreurs.append(erreur)

    fil = threading.Thread(target=jouer, daemon=True)
    fil.start()
    fil.join(10)
    assert not fil.is_alive(), "l'application n'a pas rendu la main"
    return envoyes, erreurs[0] if erreurs else None


def _seule_ligne(caplog, methode, chemin, statut):
    """Une seule ligne, faite exactement de la méthode, du chemin, du statut et de la durée."""
    lignes = [r.getMessage() for r in _lignes_acces(caplog)]
    assert len(lignes) == 1, lignes
    assert re.fullmatch(rf"{methode} {re.escape(chemin)} {statut} \d+ ms", lignes[0]), lignes[0]


def test_deconnexion_pendant_la_lecture_du_corps_de_connexion(configuration, caplog):
    """Vraie application : la salle d'attente rend la main sans répondre."""
    envoyes, erreur = _appeler(create_app(configuration), "POST", "/connexion", [DEBUT_DE_CORPS, DECONNEXION])
    assert envoyes == [] and erreur is None
    _seule_ligne(caplog, "POST", "/connexion", 499)


def test_formulaire_interrompu_auquel_fastapi_repond_dans_le_vide(configuration, caplog):
    """Hors salle d'attente, FastAPI change la déconnexion en 400 : le journal ne doit pas le noter."""
    app = create_app(configuration)

    @app.post("/essai-formulaire")
    def formulaire(champ: str = Form()):
        return {"ok": True}

    envoyes, erreur = _appeler(app, "POST", "/essai-formulaire", [DEBUT_DE_CORPS, DECONNEXION])
    assert envoyes[0]["status"] == 400 and erreur is None  # prémisse : sans elle le test ne prouve rien
    _seule_ligne(caplog, "POST", "/essai-formulaire", 499)


def test_client_disconnect_remonte_note_499_puis_relance(configuration, caplog):
    app = create_app(configuration)

    @app.post("/essai-corps")
    async def corps(request: Request):
        await request.body()

    _, erreur = _appeler(app, "POST", "/essai-corps", [DEBUT_DE_CORPS, DECONNEXION])
    assert isinstance(erreur, ClientDisconnect)
    _seule_ligne(caplog, "POST", "/essai-corps", 499)


def test_exception_apres_deconnexion_reste_500(configuration, caplog):
    app = create_app(configuration)

    @app.post("/essai-panne")
    async def panne(request: Request):
        try:
            await request.body()
        except ClientDisconnect:
            raise RuntimeError("panne volontaire") from None

    _, erreur = _appeler(app, "POST", "/essai-panne", [DEBUT_DE_CORPS, DECONNEXION])
    assert isinstance(erreur, RuntimeError)
    _seule_ligne(caplog, "POST", "/essai-panne", 500)


@pytest.mark.parametrize("statut", [200, 201])
def test_deconnexion_lue_apres_le_debut_de_la_reponse_garde_le_statut(caplog, statut):
    async def application(scope, receive, send):
        await receive()
        await send({"type": "http.response.start", "status": statut, "headers": []})
        assert (await receive())["type"] == "http.disconnect"
        await send({"type": "http.response.body", "body": b""})

    _, erreur = _appeler(journal_acces.JournalAccesMiddleware(application), "GET", "/essai", [CORPS_ENTIER])
    assert erreur is None
    _seule_ligne(caplog, "GET", "/essai", statut)


def test_client_disconnect_apres_le_debut_de_la_reponse_garde_le_statut(caplog):
    async def application(scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": []})
        raise ClientDisconnect

    _, erreur = _appeler(journal_acces.JournalAccesMiddleware(application), "GET", "/essai", [])
    assert isinstance(erreur, ClientDisconnect)
    _seule_ligne(caplog, "GET", "/essai", 200)


def test_aucune_reponse_sans_deconnexion_reste_500(caplog):
    """Défaut de l'application (le serveur répond 500) : ne pas l'attribuer au client."""

    async def application(scope, receive, send):
        await receive()

    _, erreur = _appeler(journal_acces.JournalAccesMiddleware(application), "GET", "/essai", [CORPS_ENTIER])
    assert erreur is None
    _seule_ligne(caplog, "GET", "/essai", 500)


# --- affichage de production ---
def _restaurer_uvicorn_access():
    """Active `uvicorn.access` pour le test, puis restaure l'état d'origine (`create_app()` le modifie pour tout le processus)."""
    journal = logging.getLogger("uvicorn.access")
    avant = journal.disabled
    journal.disabled = False
    yield journal
    journal.disabled = avant


uvicorn_access_restaure = pytest.fixture(_restaurer_uvicorn_access)


@pytest.fixture
def journal_emargement_propre(uvicorn_access_restaure):
    journal = logging.getLogger("emargement")
    avant = (list(journal.handlers), journal.level)
    journal.handlers = []
    yield journal
    journal.handlers, journal.level = avant[0], avant[1]


def test_configurer_affichage_ecrit_une_ligne_au_format_attendu(journal_emargement_propre):
    flux = io.StringIO()
    journal_acces.configurer_affichage(flux)
    logging.getLogger("emargement.acces").info("GET /e/*** 200 3 ms")
    ligne = flux.getvalue()
    assert ligne.count("\n") == 1
    assert ligne.rstrip("\n").endswith(" INFO emargement.acces GET /e/*** 200 3 ms")
    assert ligne[:4].isdigit()  # %(asctime)s en tête


def test_configurer_affichage_idempotent(journal_emargement_propre):
    flux = io.StringIO()
    journal_acces.configurer_affichage(flux)
    journal_acces.configurer_affichage(flux)
    assert len(journal_emargement_propre.handlers) == 1
    logging.getLogger("emargement.acces").info("une fois")
    assert flux.getvalue().count("une fois") == 1


def test_create_app_avec_configuration_n_ajoute_aucun_gestionnaire(configuration, journal_emargement_propre):
    create_app(configuration)
    assert journal_emargement_propre.handlers == []


def test_create_app_avec_configuration_ne_touche_pas_uvicorn_access(configuration, uvicorn_access_restaure):
    create_app(configuration)
    assert uvicorn_access_restaure.disabled is False


def test_neutraliser_journal_uvicorn_est_idempotent(uvicorn_access_restaure):
    journal_acces.neutraliser_journal_uvicorn()
    journal_acces.neutraliser_journal_uvicorn()
    assert uvicorn_access_restaure.disabled is True


@pytest.mark.parametrize("etat_initial", [True, False])
def test_la_fixture_restaure_uvicorn_access(etat_initial):
    """Garde de la fixture : elle active le journal pendant le test et remet l'état d'origine ensuite."""
    journal = logging.getLogger("uvicorn.access")
    origine = journal.disabled
    try:
        journal.disabled = etat_initial
        generateur = _restaurer_uvicorn_access()
        assert next(generateur) is journal and journal.disabled is False
        journal_acces.neutraliser_journal_uvicorn()  # ce que `create_app()` ferait pendant le test
        assert journal.disabled is True
        with pytest.raises(StopIteration):
            next(generateur)
        assert journal.disabled is etat_initial
    finally:
        journal.disabled = origine


def test_create_app_sans_configuration_attache_l_affichage(configuration, journal_emargement_propre, monkeypatch, tmp_path):
    monkeypatch.setenv("EMARGEMENT_CLE_SECRETE", configuration.cle_secrete.decode())
    monkeypatch.setenv("EMARGEMENT_CONFIG", str(tmp_path / "emargement.toml"))
    (tmp_path / "emargement.toml").write_text(
        f'[application]\nurl_publique = "{URL_PUBLIQUE_TEST}"\n[base]\nchemin = "{tmp_path / "x.sqlite3"}"\n',
        encoding="utf-8",
    )
    flux = io.StringIO()
    monkeypatch.setattr("sys.stderr", flux)  # `StreamHandler()` lit `sys.stderr` à la création
    uvicorn_access = logging.getLogger("uvicorn.access")
    assert uvicorn_access.disabled is False
    create_app()
    assert len(journal_emargement_propre.handlers) == 1
    assert uvicorn_access.disabled is True  # lancement réel : uvicorn n'écrit jamais jeton, requête ni IP
    create_app()
    assert len(journal_emargement_propre.handlers) == 1
    assert uvicorn_access.disabled is True
