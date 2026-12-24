"""Fixtures des tests en navigateur réel (Playwright + Chromium + vrai serveur uvicorn).

Tout est ignoré proprement si Playwright ou le navigateur est absent. Les secrets sont factices,
aléatoires, générés à chaque exécution, et ne sont jamais écrits dans le dépôt : la base et la
configuration vivent dans un dossier temporaire. Voir README, section « Tests en navigateur ».
"""

from __future__ import annotations

import logging
import os
import secrets
import socket
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

try:  # un `skip` au niveau d'un conftest fait échouer pytest : l'absence est gérée par les fixtures
    from playwright import sync_api
except ImportError:
    sync_api = None

import uvicorn

from app.config import charger_configuration
from app.main import create_app
from tests.conftest import (
    APPAREIL_IMAGE_TEST,
    CONTACT_DONNEES_TEST,
    FORMATION_PURGEE_TEST,
    FORMATION_RAPPEL_TEST,
    JOURNAUX_EXCLUS,
    MARQUEUR_PURGE_OCTETS,
    MOTIF_JETON_43,
    NOM_AUTRE_FORMATION_TEST,
    NOM_FICHIER_IMAGE_TEST,
    NOM_FORMATEUR_ENTETE_TEST,
    NOM_PURGE_TEST,
    NUMERO_DECLARATION_GROUPE_TEST,
    NUMERO_DECLARATION_TEST,
    ORGANISME_ENTETE_TEST,
    PRENOM_AUTRE_FORMATION_TEST,
    PRENOM_PURGE_TEST,
    enregistrements_du_test,
)

# Environnement de développement : navigateurs préinstallés ici, sans jamais lancer `playwright install`.
if "PLAYWRIGHT_BROWSERS_PATH" not in os.environ and Path("/opt/pw-browsers").is_dir():
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = "/opt/pw-browsers"

IDENTIFIANT = "formateur-e2e"
# Noms et prénoms fictifs saisis par les parcours (`preparer_seance_ouverte`, `bureau`, gestion) : donnée
# personnelle de candidat, jamais attendue dans un journal. Ajoutés aux interdits de `hygiene_e2e` par `_serveur`.
NOMS_CANDIDATS_E2E = ("DUPONT", "MARTIN", "Marie", "Paul", "Jean", "Jacques", "Alice", "Alicia", "BERNARD", "Luc", "Dupont")
# Paramètres de l'en-tête saisis par les parcours de T8 (F20, F37, F44) et valeurs piégées : donnée du responsable
# de traitement, jamais attendue dans un journal. Ajoutées aux interdits de `hygiene_e2e` par `_serveur`.
VALEUR_PIEGEE_E2E = "<img src=x onerror=alert(1)>"
CONTACT_TELEPHONE_E2E = "01 23 45 67 89"  # forme de numéro que certains navigateurs transforment en lien `tel:`
DONNEES_PARAMETRES_E2E = (
    NOM_FORMATEUR_ENTETE_TEST,
    ORGANISME_ENTETE_TEST,
    NUMERO_DECLARATION_TEST,
    NUMERO_DECLARATION_GROUPE_TEST,
    CONTACT_DONNEES_TEST,
    NOM_FICHIER_IMAGE_TEST,
    APPAREIL_IMAGE_TEST,
    VALEUR_PIEGEE_E2E,
    CONTACT_TELEPHONE_E2E,
)
# Données de la purge (T10, G21) : intitulés, candidats, marqueur d'octets, noms des formations du bandeau, et
# valeurs que les parcours de purge écrivent à la main dans la base (suites d'octets des signatures, texte d'un
# déclencheur qui fait échouer la purge). Donnée de candidat ou secret de test : jamais attendue dans un journal.
SUITE_SIGNATURE_PURGEE_E2E = "SUITE-E2E-SIGNATURE-PURGEE-0123456789"
SUITE_SIGNATURE_CONSERVEE_E2E = "SUITE-E2E-SIGNATURE-CONSERVEE-0123456789"
DETAIL_ECHEC_PURGE_E2E = "detail-secret-echec-purge-e2e"
FORMATION_CONSERVEE_E2E = "Formation-Conservee-Test"
DONNEES_PURGE_E2E = (
    FORMATION_PURGEE_TEST,
    NOM_PURGE_TEST,
    PRENOM_PURGE_TEST,
    MARQUEUR_PURGE_OCTETS,
    FORMATION_RAPPEL_TEST,
    NOM_AUTRE_FORMATION_TEST,
    PRENOM_AUTRE_FORMATION_TEST,
    FORMATION_CONSERVEE_E2E,
    SUITE_SIGNATURE_PURGEE_E2E,
    SUITE_SIGNATURE_CONSERVEE_E2E,
    DETAIL_ECHEC_PURGE_E2E,
)


def pytest_collection_modifyitems(items):
    """Marque automatiquement tout test de ce dossier : `-m navigateur` les sélectionne."""
    for item in items:
        if "/e2e/" in str(item.path).replace("\\", "/"):
            item.add_marker(pytest.mark.navigateur)


@dataclass
class Site:
    origine: str  # http://localhost:<port>
    identifiant: str
    mot_de_passe_initial: str = field(repr=False)
    secrets_factices: tuple[str, ...] = field(repr=False, default=())
    base: Path | None = field(repr=False, default=None)  # fichier SQLite du site de test
    origine_reseau: str = ""  # http://<adresse non loopback>:<port> (site_reseau_local seulement)
    url_publique: str = ""  # url_publique configurée (site_reseau_local seulement)


def _port_libre(hote: str = "127.0.0.1") -> socket.socket:
    sock = socket.socket()
    sock.bind((hote, 0))
    return sock


def controler_journaux(enregistrements, interdits) -> None:
    """Contrôle des journaux de `hygiene_e2e` (extrait pour être testé seul) : échoue par `AssertionError`.

    Mêmes règles que `hygiene_sortie` (tests/conftest.py) : tous les journaux sauf httpx/httpcore, sur le
    message et la trace, secrets factices et motif de jeton de 43 caractères.
    """
    texte = "\n".join(f"{r.name} {r.getMessage()} {r.exc_text or ''}" for r in enregistrements)
    for interdit in interdits:
        assert interdit not in texte
    for enregistrement in enregistrements:
        if enregistrement.name.split(".")[0] not in JOURNAUX_EXCLUS:
            corps = f"{enregistrement.getMessage()} {enregistrement.exc_text or ''}"
            assert not MOTIF_JETON_43.search(corps), "jeton probable dans un journal"


@pytest.fixture
def hygiene_e2e(capsys, caplog):
    """Aucune sortie console ; journaux sans les secrets factices du site (ajoutés par `site`) ni jeton.

    Enregistrements des trois phases (`controler_journaux`). Le site de test lance uvicorn avec
    `log_config=None` : uvicorn ne configure plus la journalisation, donc les journaux `uvicorn*` (dont les
    traces d'exception du serveur) se propagent au logger racine, donc au gestionnaire de `caplog`, et sont
    contrôlés comme les autres.
    Testée par `tests/e2e/test_hygiene_e2e.py`.
    """
    caplog.set_level(logging.DEBUG)
    interdits: list[str] = []
    yield interdits
    sortie = capsys.readouterr()
    assert sortie.out == ""
    assert sortie.err == ""
    controler_journaux(enregistrements_du_test(caplog), interdits)


@contextmanager
def _serveur(
    tmp_path, tolerance, interdits, preparer=None, hote="127.0.0.1", url_publique=None, origines_supp=(), cles=None
):
    """Démarre uvicorn (fil dédié, `hote`, port libre) sur une base temporaire, secrets aléatoires.

    `preparer(application)` (facultatif) est appelé avant le démarrage : ajout d'une route de test.
    `url_publique` reçoit le port en paramètre (fonction) ; par défaut `http://localhost:<port>`.
    `cles` (facultatif) : `(clé de session, mot de passe initial)` d'un lancement précédent, pour redémarrer le
    même site (même base, sessions encore valables) ; par défaut, des secrets neufs.
    """
    sock = _port_libre(hote)
    port = sock.getsockname()[1]
    origine = f"http://localhost:{port}"
    publique = origine if url_publique is None else url_publique(port)
    supplementaires = ", ".join(f'"{o(port)}"' for o in origines_supp)
    cle, mdp = cles if cles is not None else (secrets.token_urlsafe(48), secrets.token_urlsafe(24))
    (tmp_path / "emargement.toml").write_text(
        f'[application]\nurl_publique = "{publique}"\norigines_supplementaires = [{supplementaires}]\n'
        f'[emargement]\ntolerance_qr_minutes = {tolerance}\n'
        f'[base]\nchemin = "{tmp_path / "e2e.sqlite3"}"\n',
        encoding="utf-8",
    )
    env = {
        "EMARGEMENT_CLE_SECRETE": cle,
        "EMARGEMENT_CONFIG": str(tmp_path / "emargement.toml"),
        "FORMATEUR_IDENTIFIANT": IDENTIFIANT,
        "FORMATEUR_MOT_DE_PASSE_INITIAL": mdp,
    }
    application = create_app(charger_configuration(env), env=env)
    if preparer is not None:
        preparer(application)
    serveur = uvicorn.Server(
        uvicorn.Config(application, log_config=None, log_level="info", access_log=False, lifespan="on")
    )
    # Le serveur est lancé sans journal d'accès d'uvicorn, comme par le lanceur `python -m app` (`app/lancement.py` :
    # `access_log=False` ; `app/main.py` appelle `neutraliser_journal_uvicorn`). Sous pytest, le gestionnaire de
    # capture s'attache aussi à `uvicorn.access` (propagate désactivé), ce qui fait croire à uvicorn qu'il a un
    # gestionnaire : le journal d'accès du serveur, qui écrit le jeton `/e/{jeton}`, serait alors actif. On le
    # désactive donc explicitement (le journal applicatif `emargement.acces` masque le jeton).
    journal_uvicorn_acces = logging.getLogger("uvicorn.access")
    journal_uvicorn_acces.disabled = True
    fil = threading.Thread(target=serveur.run, kwargs={"sockets": [sock]}, daemon=True)
    fil.start()
    for _ in range(100):
        if serveur.started:
            break
        time.sleep(0.05)
    else:  # pragma: no cover
        pytest.fail("Le serveur de test n'a pas démarré.")
    interdits.extend([cle, mdp, IDENTIFIANT, *NOMS_CANDIDATS_E2E, *DONNEES_PARAMETRES_E2E, *DONNEES_PURGE_E2E])
    try:
        yield Site(origine, IDENTIFIANT, mdp, (cle, mdp), tmp_path / "e2e.sqlite3", url_publique=publique)
    finally:
        serveur.should_exit = True
        fil.join(timeout=10)
        sock.close()
        journal_uvicorn_acces.disabled = False


@pytest.fixture
def site(tmp_path, hygiene_e2e, request):
    """Serveur uvicorn réel (fil dédié, 127.0.0.1, port libre), base temporaire, secrets aléatoires.

    Paramétrage indirect facultatif : `@pytest.mark.parametrize("site", [15], indirect=True)` fixe la
    tolérance du QR (0 par défaut).
    """
    with _serveur(tmp_path, getattr(request, "param", 0), hygiene_e2e) as s:
        yield s


def adresse_non_loopback() -> str | None:
    """Adresse IPv4 non loopback de la machine (socket UDP « connecté » : aucun paquet n'est envoyé)."""
    sonde = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sonde.connect(("192.0.2.1", 9))
        adresse = sonde.getsockname()[0]
    except OSError:
        return None
    finally:
        sonde.close()
    return None if adresse.startswith("127.") or adresse == "0.0.0.0" else adresse


HOTE_DE_REPLI = "emargement.test"  # `.test` : jamais un contexte sûr ; résolu vers 127.0.0.1 par Chromium


@pytest.fixture
def site_reseau_local(tmp_path, hygiene_e2e, request):
    """Site joignable sur une origine « réseau local » `http://<A>:<port>` (non loopback, donc **pas** un contexte sûr).

    `A` est une adresse IPv4 non loopback de la machine ; à défaut, le nom `emargement.test` (résolu vers
    127.0.0.1 par le Chromium de `chromium_reseau`). Jamais `127.0.0.x` : Chromium le tient pour sûr.
    Le serveur écoute sur toutes les interfaces. Le formateur utilise `site.origine` (`http://localhost:<port>`,
    origine supplémentaire) ; le candidat utilise `site.origine_reseau`.

    Paramétrage indirect : `"nominal"` (défaut) : `url_publique` = origine réseau ; `"divergent"` :
    `url_publique` = `http://localhost:<port>` seulement (contre-épreuve : le POST du téléphone doit être refusé).
    Si l'adresse n'est pas joignable : saut « non vérifié » (jamais vert).
    """
    variante = getattr(request, "param", "nominal")
    adresse = adresse_non_loopback()
    hote = adresse or HOTE_DE_REPLI
    reseau = lambda port: f"http://{hote}:{port}"  # noqa: E731 - fabrique d'origine d'une ligne, nommée pour la lisibilité
    local = lambda port: f"http://localhost:{port}"  # noqa: E731 - fabrique d'origine d'une ligne, nommée pour la lisibilité
    if variante == "nominal":
        parametres = {"url_publique": reseau, "origines_supp": (local,)}
    else:
        parametres = {"url_publique": local}
    with _serveur(tmp_path, 0, hygiene_e2e, hote="0.0.0.0", **parametres) as s:
        port = int(s.origine.rsplit(":", 1)[1])
        try:
            socket.create_connection((adresse or "127.0.0.1", port), timeout=3).close()
        except OSError as erreur:
            pytest.skip(f"NON VÉRIFIÉ : {adresse or HOTE_DE_REPLI}:{port} injoignable ({type(erreur).__name__})")
        s.origine_reseau = reseau(port)
        yield s


@pytest.fixture(scope="session")
def chromium_reseau(_playwright):
    """Chromium qui résout `emargement.test` vers 127.0.0.1 (repli de `site_reseau_local`) et ignore tout proxy."""
    try:
        navigateur = _playwright.chromium.launch(
            args=[f"--host-resolver-rules=MAP {HOTE_DE_REPLI} 127.0.0.1", "--no-proxy-server"]
        )
    except Exception as erreur:  # noqa: BLE001 - navigateur absent ou non lançable : test sauté, jamais compté vert
        pytest.skip(f"Chromium indisponible : {type(erreur).__name__}")
    yield navigateur
    navigateur.close()


CHAINE_43_EXCEPTION = "Z" * 20 + "y" * 20 + "-_1"


@pytest.fixture
def site_erreur_serveur(tmp_path, caplog):
    """Site dont l'application a une route `/erreur-test` qui lève une exception portant une chaîne de 43
    caractères. Sans `hygiene_e2e` : le test lit lui-même les journaux (la fuite y est voulue)."""
    caplog.set_level(logging.DEBUG)

    def ajouter_route(application):
        @application.get("/erreur-test")
        def erreur_test():
            raise RuntimeError(CHAINE_43_EXCEPTION)

    with _serveur(tmp_path, 0, [], ajouter_route) as s:
        yield s


@pytest.fixture(scope="session")
def _playwright():
    if sync_api is None:
        pytest.skip("Playwright n'est pas installé (extra « navigateur »)")
    with sync_api.sync_playwright() as p:
        yield p


@pytest.fixture(scope="session")
def chromium(_playwright):
    try:
        navigateur = _playwright.chromium.launch()
    except Exception as erreur:  # noqa: BLE001 - navigateur absent ou non lançable : test sauté, jamais compté vert
        pytest.skip(f"Chromium indisponible : {type(erreur).__name__}")
    yield navigateur
    navigateur.close()


@pytest.fixture
def page(chromium):
    contexte = chromium.new_context(locale="fr-FR")
    p = contexte.new_page()
    yield p
    contexte.close()


class _Tiers(BaseHTTPRequestHandler):
    def do_GET(self):
        self.server.requetes.append({k.lower(): v for k, v in self.headers.items()})
        corps = b"<!doctype html><title>tiers</title><p>tiers</p>"
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(corps)))
        self.end_headers()
        self.wfile.write(corps)

    do_POST = do_GET

    def log_message(self, *args):  # aucune sortie
        pass


@pytest.fixture
def tiers():
    """Petit serveur « site tiers » (autre origine : 127.0.0.1) qui enregistre les en-têtes reçus."""
    serveur = HTTPServer(("127.0.0.1", 0), _Tiers)
    serveur.requetes = []
    fil = threading.Thread(target=serveur.serve_forever, daemon=True)
    fil.start()
    serveur.url = f"http://127.0.0.1:{serveur.server_address[1]}/"
    yield serveur
    serveur.shutdown()
    serveur.server_close()


def connecter_en_mode_normal(page, site) -> str:
    """Connexion avec le mot de passe initial, puis changement obligatoire : renvoie le nouveau mot de passe.

    Arrive sur le tableau de bord (état « normal » : les pages de gestion sont accessibles).
    """
    nouveau = secrets.token_urlsafe(24)
    page.goto(f"{site.origine}/connexion")
    page.get_by_label("Identifiant").fill(site.identifiant)
    page.get_by_label("Mot de passe").fill(site.mot_de_passe_initial)
    page.get_by_role("button", name="Se connecter").click()
    page.wait_for_url(f"{site.origine}/formateur/mot-de-passe")
    page.get_by_label("Mot de passe actuel").fill(site.mot_de_passe_initial)
    page.get_by_label("Nouveau mot de passe", exact=False).first.fill(nouveau)
    page.get_by_label("Confirmation du nouveau mot de passe").fill(nouveau)
    page.get_by_role("button", name="Changer le mot de passe").click()
    page.get_by_role("status").wait_for()
    page.goto(f"{site.origine}/formateur")
    return nouveau
