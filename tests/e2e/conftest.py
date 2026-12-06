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
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

try:  # un `skip` au niveau d'un conftest fait échouer pytest : l'absence est gérée par les fixtures
    from playwright import sync_api
except ImportError:
    sync_api = None

import uvicorn  # noqa: E402

from app.config import charger_configuration  # noqa: E402
from app.main import create_app  # noqa: E402
from tests.conftest import JOURNAUX_EXCLUS, MOTIF_JETON_43, enregistrements_du_test  # noqa: E402

# Environnement de développement : navigateurs préinstallés ici, sans jamais lancer `playwright install`.
if "PLAYWRIGHT_BROWSERS_PATH" not in os.environ and Path("/opt/pw-browsers").is_dir():
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = "/opt/pw-browsers"

IDENTIFIANT = "formateur-e2e"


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


def _port_libre() -> socket.socket:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    return sock


@pytest.fixture
def hygiene_e2e(capsys, caplog):
    """Aucune sortie console ; journaux sans les secrets factices du site (ajoutés par `site`) ni jeton.

    Mêmes règles que `hygiene_sortie` (tests/conftest.py) : enregistrements des trois phases, tous les
    journaux sauf httpx/httpcore, sur le message et la trace, motif de 43 caractères. Les journaux du
    serveur uvicorn (fil dédié) remontent au logger racine, donc au gestionnaire de `caplog`.
    Testée par `tests/e2e/test_hygiene_e2e.py`.
    """
    caplog.set_level(logging.DEBUG)
    interdits: list[str] = []
    yield interdits
    sortie = capsys.readouterr()
    assert sortie.out == ""
    assert sortie.err == ""
    enregistrements = enregistrements_du_test(caplog)
    texte = "\n".join(f"{r.name} {r.getMessage()} {r.exc_text or ''}" for r in enregistrements)
    for interdit in interdits:
        assert interdit not in texte
    for enregistrement in enregistrements:
        if enregistrement.name.split(".")[0] not in JOURNAUX_EXCLUS:
            corps = f"{enregistrement.getMessage()} {enregistrement.exc_text or ''}"
            assert not MOTIF_JETON_43.search(corps), "jeton probable dans un journal"


@pytest.fixture
def site(tmp_path, hygiene_e2e, request):
    """Serveur uvicorn réel (fil dédié, 127.0.0.1, port libre), base temporaire, secrets aléatoires.

    Paramétrage indirect facultatif : `@pytest.mark.parametrize("site", [15], indirect=True)` fixe la
    tolérance du QR (0 par défaut).
    """
    tolerance = getattr(request, "param", 0)
    sock = _port_libre()
    port = sock.getsockname()[1]
    origine = f"http://localhost:{port}"
    cle = secrets.token_urlsafe(48)
    mdp = secrets.token_urlsafe(24)
    (tmp_path / "emargement.toml").write_text(
        f'[application]\nurl_publique = "{origine}"\n[emargement]\ntolerance_qr_minutes = {tolerance}\n'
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
    serveur = uvicorn.Server(uvicorn.Config(application, log_level="critical", access_log=False, lifespan="on"))
    fil = threading.Thread(target=serveur.run, kwargs={"sockets": [sock]}, daemon=True)
    fil.start()
    for _ in range(100):
        if serveur.started:
            break
        time.sleep(0.05)
    else:  # pragma: no cover
        pytest.fail("Le serveur de test n'a pas démarré.")
    hygiene_e2e.extend([cle, mdp])
    try:
        yield Site(origine, IDENTIFIANT, mdp, (cle, mdp), tmp_path / "e2e.sqlite3")
    finally:
        serveur.should_exit = True
        fil.join(timeout=10)
        sock.close()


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
    except Exception as erreur:  # navigateur absent ou non lançable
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
