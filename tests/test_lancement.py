"""Lanceur `python -m app` (M3b) : options d'uvicorn fixées dans le code, refus du mode en ligne sans lui.

Les serveurs réels sont des sous-processus sur `127.0.0.1`, arrêtés à la fin de chaque test. Les requêtes passent
par `http.client`, qui ne journalise rien (httpx écrirait l'adresse dans les journaux du test).
"""

from __future__ import annotations

import http.client
import os
import re
import socket
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlencode

import pytest

from app import lancement
from app.config import ErreurConfiguration, charger_configuration
from app.main import create_app
from tests.conftest import CLE_DE_TEST, IDENTIFIANT_TEST, MDP_AUTRE_TEST, MDP_INITIAL_TEST

pytestmark = pytest.mark.usefixtures("hygiene_sortie")

RACINE = Path(__file__).resolve().parents[1]
MESSAGE_REFUS_EN_LIGNE = "« application.en_ligne » exige le lancement par « python -m app »."
LIGNES_EN_LIGNE = 'en_ligne = true\nhsts = true\nadresses_proxy = ["172.30.0.0/24"]\n'
MESSAGE_REFUS_EXIGE = (
    "Démarrage refusé : ce lancement (« --exiger-en-ligne », celui de l'image) exige "
    "« application.en_ligne = true » dans le fichier de configuration (voir emargement.exemple.toml)."
)
CAS_HORS_LIGNE = pytest.mark.parametrize(
    ("url", "lignes"),
    [("http://127.0.0.1:8000", ""), ("https://emargement.exemple.fr", "hsts = true\n")],
    ids=["local", "https_hors_ligne"],
)


@pytest.fixture(autouse=True)
def drapeau_neutre(monkeypatch):
    """Chaque test part sans les drapeaux ; ceux que `principal` pose sont retirés à la fin."""
    monkeypatch.setattr(lancement, "PAR_LE_LANCEUR", False)
    monkeypatch.setattr(lancement, "EN_LIGNE_EXIGE", False)


@pytest.fixture
def appels_uvicorn(monkeypatch):
    """Espion de `uvicorn.run` : arguments et valeur du drapeau au moment de l'appel."""
    appels = []

    def espion(*args, **kwargs):
        appels.append((args, kwargs, lancement.PAR_LE_LANCEUR))

    monkeypatch.setattr(lancement.uvicorn, "run", espion)
    return appels


def _ecrire_toml(dossier: Path, url: str, lignes: str = "") -> Path:
    fichier = dossier / "emargement.toml"
    fichier.write_text(
        f'[application]\nurl_publique = "{url}"\n{lignes}[base]\nchemin = "{dossier / "lancement.sqlite3"}"\n',
        encoding="utf-8",
    )
    return fichier


def _configuration(dossier: Path, url: str, lignes: str = ""):
    fichier = _ecrire_toml(dossier, url, lignes)
    return charger_configuration({"EMARGEMENT_CLE_SECRETE": CLE_DE_TEST, "EMARGEMENT_CONFIG": str(fichier)})


# --- (a) arguments passés à uvicorn -------------------------------------------------------------


@pytest.mark.parametrize(
    ("option", "valeur"),
    [
        ("factory", True),
        ("host", "127.0.0.1"),
        ("port", 8000),
        ("workers", 1),
        ("proxy_headers", False),
        ("forwarded_allow_ips", ""),
        ("access_log", False),
        ("server_header", False),
    ],
)
def test_option_passee_a_uvicorn(appels_uvicorn, option, valeur):
    lancement.principal([])
    [(args, kwargs, _)] = appels_uvicorn
    assert args == ("app.main:create_app",)
    assert type(kwargs[option]) is type(valeur) and kwargs[option] == valeur


def test_aucune_autre_option_et_drapeau_pose_avant_uvicorn(appels_uvicorn):
    lancement.principal([])
    [(_, kwargs, drapeau)] = appels_uvicorn
    assert set(kwargs) == {
        "factory", "host", "port", "workers", "proxy_headers", "forwarded_allow_ips", "access_log", "server_header"
    }
    assert drapeau is True


def test_hote_et_port_transmis_depuis_la_ligne_de_commande(appels_uvicorn, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["app", "--host", "0.0.0.0", "--port", "8001"])
    lancement.principal()
    [(_, kwargs, _)] = appels_uvicorn
    assert (kwargs["host"], kwargs["port"]) == ("0.0.0.0", 8001)


@pytest.mark.parametrize("port", ["1", "65535"])
def test_bornes_du_port_acceptees(appels_uvicorn, port):
    lancement.principal(["--port", port])
    assert appels_uvicorn[0][1]["port"] == int(port)


@pytest.mark.parametrize(
    "argv",
    [
        ["--reload"],
        ["--workers", "2"],
        ["--proxy-headers"],
        ["--forwarded-allow-ips", "*"],
        ["--forwarded-allow-ips=*"],
        ["--access-log"],
        ["--help"],
        ["-h"],
        ["autre"],
        ["--po", "8001"],
        ["--host"],
        ["--host", ""],
        ["--port", "0"],
        ["--port", "65536"],
        ["--port", "-1"],
        ["--port", "+80"],
        ["--port", "8_000"],
        ["--port", "abc"],
        ["--exiger"],
        ["--exiger-en-lign"],
        ["--exiger-en-ligne=non"],
        ["--exiger-en-ligne="],
        ["--exiger-en-ligne", "oui"],
        ["--exiger-en-ligne", "--reload"],
    ],
    ids=repr,
)
def test_toute_autre_option_refusee_message_constant(appels_uvicorn, argv):
    with pytest.raises(SystemExit) as refus:
        lancement.principal(argv)
    assert refus.value.code == lancement.MESSAGE_ARGUMENTS
    assert appels_uvicorn == [] and lancement.PAR_LE_LANCEUR is False and lancement.EN_LIGNE_EXIGE is False


@pytest.mark.parametrize(("argv", "exige"), [([], False), (["--exiger-en-ligne"], True)], ids=["sans", "avec"])
def test_exigence_en_ligne_posee_avant_uvicorn(monkeypatch, argv, exige):
    vus = []
    monkeypatch.setattr(lancement.uvicorn, "run", lambda *a, **k: vus.append(lancement.EN_LIGNE_EXIGE))
    lancement.principal(argv)
    assert vus == [exige]


def test_exigence_en_ligne_combinee_a_hote_et_port(appels_uvicorn):
    lancement.principal(["--host", "0.0.0.0", "--exiger-en-ligne", "--port", "8001"])
    [(_, kwargs, _)] = appels_uvicorn
    assert (kwargs["host"], kwargs["port"]) == ("0.0.0.0", 8001)
    assert lancement.EN_LIGNE_EXIGE is True


# --- (b) refus du mode en ligne sans le lanceur -------------------------------------------------


def test_en_ligne_sans_lanceur_refuse_sans_creer_la_base(tmp_path):
    configuration = _configuration(tmp_path, "https://emargement.exemple.fr", LIGNES_EN_LIGNE)
    with pytest.raises(ErreurConfiguration) as refus:
        create_app(configuration)
    assert str(refus.value) == MESSAGE_REFUS_EN_LIGNE
    assert not configuration.chemin_base.exists()


def test_en_ligne_avec_lanceur_demarre(tmp_path, monkeypatch):
    configuration = _configuration(tmp_path, "https://emargement.exemple.fr", LIGNES_EN_LIGNE)
    monkeypatch.setattr(lancement, "PAR_LE_LANCEUR", True)
    assert create_app(configuration).state.configuration is configuration


@CAS_HORS_LIGNE
def test_hors_ligne_sans_lanceur_demarre(tmp_path, url, lignes):
    configuration = _configuration(tmp_path, url, lignes)
    assert create_app(configuration).state.configuration is configuration


@CAS_HORS_LIGNE
def test_en_ligne_exige_et_absent_refuse_sans_creer_la_base(tmp_path, monkeypatch, url, lignes):
    configuration = _configuration(tmp_path, url, lignes)
    monkeypatch.setattr(lancement, "PAR_LE_LANCEUR", True)  # seul le refus de l'exigence reste en cause
    monkeypatch.setattr(lancement, "EN_LIGNE_EXIGE", True)
    with pytest.raises(ErreurConfiguration) as refus:
        create_app(configuration)
    assert str(refus.value) == MESSAGE_REFUS_EXIGE  # message constant : aucune valeur lue n'est reprise
    assert not configuration.chemin_base.exists()


def test_en_ligne_exige_et_present_demarre(tmp_path, monkeypatch):
    configuration = _configuration(tmp_path, "https://emargement.exemple.fr", LIGNES_EN_LIGNE)
    monkeypatch.setattr(lancement, "PAR_LE_LANCEUR", True)
    monkeypatch.setattr(lancement, "EN_LIGNE_EXIGE", True)
    assert create_app(configuration).state.configuration is configuration


# --- (c) vrai serveur ---------------------------------------------------------------------------


def _port_libre() -> int:
    with socket.socket() as prise:
        prise.bind(("127.0.0.1", 0))
        return prise.getsockname()[1]


def _commande(avec_lanceur: bool, port: int, options: tuple[str, ...] = ()) -> list[str]:
    if avec_lanceur:
        return [sys.executable, "-m", "app", "--port", str(port), *options]
    return [sys.executable, "-m", "uvicorn", "app.main:create_app", "--factory", "--port", str(port)]


def _environnement(fichier: Path) -> dict[str, str]:
    env = {nom: valeur for nom, valeur in os.environ.items() if not nom.startswith(("EMARGEMENT_", "FORMATEUR_"))}
    env.update(
        EMARGEMENT_CLE_SECRETE=CLE_DE_TEST,
        EMARGEMENT_CONFIG=str(fichier),
        FORMATEUR_IDENTIFIANT=IDENTIFIANT_TEST,
        FORMATEUR_MOT_DE_PASSE_INITIAL=MDP_INITIAL_TEST,
        FORWARDED_ALLOW_IPS="*",  # le réglage hostile : uvicorn lancé sans option croit alors tout `X-Forwarded-For`
    )
    return env


def _requete(port: int, methode: str, chemin: str, corps: str | None = None, entetes: dict[str, str] | None = None):
    connexion = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    try:
        connexion.request(methode, chemin, body=corps, headers=entetes or {})
        reponse = connexion.getresponse()
        return reponse.status, reponse.headers, reponse.read().decode("utf-8")
    finally:
        connexion.close()


@contextmanager
def _serveur(
    dossier: Path, avec_lanceur: bool, lignes: str = "", url: str | None = None, options: tuple[str, ...] = ()
):
    """Démarre le serveur en sous-processus, attend `/sante`, puis l'arrête ; rend le port et le fichier de sortie."""
    port = _port_libre()
    fichier = _ecrire_toml(dossier, url or f"http://127.0.0.1:{port}", lignes)
    sortie = dossier / "serveur.log"
    with sortie.open("wb") as flux:
        processus = subprocess.Popen(  # noqa: S603 - interpréteur courant et arguments fixés par le test
            _commande(avec_lanceur, port, options), cwd=RACINE, env=_environnement(fichier), stdout=flux, stderr=flux
        )
        try:
            limite = time.monotonic() + 30
            while True:
                assert processus.poll() is None, sortie.read_text(encoding="utf-8")
                try:
                    if _requete(port, "GET", "/sante")[0] == 200:
                        break
                except OSError:
                    pass
                assert time.monotonic() < limite, "serveur non démarré"
                time.sleep(0.1)
            yield port, sortie
        finally:
            processus.terminate()
            try:
                processus.wait(timeout=10)
            except subprocess.TimeoutExpired:
                processus.kill()
                processus.wait()


def _vingt_et_une_connexions(port: int) -> list[int]:
    """21 échecs de connexion, identifiant et `X-Forwarded-For` différents à chaque fois ; rend les statuts."""
    statut, entetes, page = _requete(port, "GET", "/connexion")
    assert statut == 200
    # Cookie `Secure` renvoyé à la main : la page est ici en http.
    cookie = entetes["set-cookie"].split(";", 1)[0]
    jeton = re.search(r'name="csrf" value="([^"]*)"', page).group(1)
    statuts = []
    for numero in range(21):
        corps = urlencode(
            {"identifiant": f"{IDENTIFIANT_TEST}-{numero}", "mot_de_passe": MDP_AUTRE_TEST, "csrf": jeton}
        )
        statuts.append(
            _requete(
                port,
                "POST",
                "/connexion",
                corps,
                {
                    "Content-Type": "application/x-www-form-urlencoded",
                    "Cookie": cookie,
                    "Origin": f"http://127.0.0.1:{port}",
                    "X-Forwarded-For": f"203.0.113.{numero + 1}",
                },
            )[0]
        )
    return statuts


@pytest.mark.parametrize(
    ("avec_lanceur", "dernier_statut"), [(True, 429), (False, 401)], ids=["lanceur", "temoin_uvicorn_direct"]
)
def test_vrai_serveur_x_forwarded_for_ne_change_pas_l_adresse_limitee(tmp_path, avec_lanceur, dernier_statut):
    """Avec le lanceur, une seule clé d'adresse (la vraie) ; témoin : uvicorn direct croit l'en-tête."""
    with _serveur(tmp_path, avec_lanceur) as (port, sortie):
        statuts = _vingt_et_une_connexions(port)
    assert statuts == [401] * 20 + [dernier_statut]
    texte = sortie.read_text(encoding="utf-8")
    assert "POST /connexion 401" in texte  # le serveur a bien écrit son journal : le contrôle suivant n'est pas à vide
    for interdit in (IDENTIFIANT_TEST, MDP_AUTRE_TEST, MDP_INITIAL_TEST, CLE_DE_TEST, "203.0.113."):
        assert interdit not in texte


def test_vrai_serveur_en_ligne_demarre_par_le_lanceur(tmp_path):
    """Le drapeau posé par `python -m app` est bien celui que lit `create_app` dans le processus réel."""
    with _serveur(tmp_path, True, LIGNES_EN_LIGNE, "https://emargement.exemple.fr") as (port, _):
        statut, entetes, corps = _requete(port, "GET", "/sante")
    assert (statut, corps) == (200, "ok")
    assert entetes.get_all("server") is None  # server_header=False


def test_vrai_serveur_en_ligne_refuse_par_uvicorn_direct(tmp_path):
    fichier = _ecrire_toml(tmp_path, "https://emargement.exemple.fr", LIGNES_EN_LIGNE)
    resultat = subprocess.run(  # noqa: S603 - interpréteur courant et arguments fixés par le test
        _commande(False, _port_libre()),
        cwd=RACINE,
        env=_environnement(fichier),
        capture_output=True,
        text=True,
        timeout=30,
        check=False,  # l'échec est attendu
    )
    assert resultat.returncode != 0
    assert MESSAGE_REFUS_EN_LIGNE in resultat.stderr
    assert CLE_DE_TEST not in resultat.stderr


@pytest.mark.parametrize(
    ("options", "lignes", "url"),
    [
        (("--exiger-en-ligne",), LIGNES_EN_LIGNE, "https://emargement.exemple.fr"),
        ((), "", None),
    ],
    ids=["option_et_en_ligne", "temoin_sans_option_hors_ligne"],
)
def test_vrai_serveur_exigence_en_ligne_demarre(tmp_path, options, lignes, url):
    with _serveur(tmp_path, True, lignes, url, options) as (port, _):
        statut, _, corps = _requete(port, "GET", "/sante")
    assert (statut, corps) == (200, "ok")


def test_vrai_serveur_exigence_en_ligne_refuse_hors_ligne(tmp_path):
    """Dans le processus réel : l'option de l'image fait sortir le lanceur, sans créer la base."""
    port = _port_libre()
    fichier = _ecrire_toml(tmp_path, f"http://127.0.0.1:{port}")
    resultat = subprocess.run(  # noqa: S603 - interpréteur courant et arguments fixés par le test
        _commande(True, port, ("--exiger-en-ligne",)),
        cwd=RACINE,
        env=_environnement(fichier),
        capture_output=True,
        text=True,
        timeout=30,  # un serveur qui démarre quand même fait échouer le test ici
        check=False,  # l'échec est attendu
    )
    assert resultat.returncode != 0
    assert MESSAGE_REFUS_EXIGE in resultat.stderr
    assert CLE_DE_TEST not in resultat.stderr and MDP_INITIAL_TEST not in resultat.stderr
    assert not (tmp_path / "lancement.sqlite3").exists()
