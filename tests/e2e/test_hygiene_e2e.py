"""Garde de la garde : `hygiene_e2e` échoue réellement sur chaque fuite (secrets factices, jeton, sortie).

Le conftest e2e est rejoué dans un dossier pytester. Les cas « fuite » doivent échouer, les témoins passer.
Un cas journalise depuis un autre fil (comme le serveur uvicorn des tests navigateur).
"""

import logging
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from tests.conftest import enregistrements_du_test
from tests.e2e.conftest import CHAINE_43_EXCEPTION, NOMS_CANDIDATS_E2E, controler_journaux

pytest_plugins = ["pytester"]

CONFTEST = Path(__file__).resolve().parent / "conftest.py"
J43 = "B" * 20 + "c" * 20 + "-_7"
SECRET = "secret-factice-e2e-xyz"

CAS = '''
import logging, sys, threading
import pytest
J = "{j}"
S = "{s}"

def depuis_un_fil(message):
    t = threading.Thread(target=lambda: logging.getLogger("emargement.x").info(message))
    t.start()
    t.join()

def test_fuite_secret_appel(hygiene_e2e):
    hygiene_e2e.append(S)
    logging.getLogger("emargement.x").info("v=%s", S)

@pytest.fixture
def journalise_en_preparation(hygiene_e2e):
    hygiene_e2e.append(S)
    logging.getLogger("emargement.x").info(S)

def test_fuite_secret_preparation(journalise_en_preparation):
    pass

@pytest.fixture
def journalise_au_demontage(hygiene_e2e):
    hygiene_e2e.append(S)
    yield
    logging.getLogger("emargement.x").info(S)

def test_fuite_secret_demontage(journalise_au_demontage):
    pass

def test_fuite_secret_depuis_un_fil(hygiene_e2e):
    hygiene_e2e.append(S)
    depuis_un_fil("v=" + S)

def test_fuite_secret_dans_une_trace(hygiene_e2e):
    hygiene_e2e.append(S)
    try:
        raise ValueError(S)
    except ValueError:
        logging.getLogger("emargement.x").exception("erreur")

def test_fuite_jeton_racine(hygiene_e2e):
    logging.getLogger().warning("jeton %s", J)

def test_fuite_jeton_depuis_un_fil(hygiene_e2e):
    depuis_un_fil("jeton " + J)

def test_fuite_sortie_standard(hygiene_e2e):
    print("debug")

def test_fuite_sortie_erreur(hygiene_e2e):
    sys.stderr.write("debug")

def test_temoin_propre(hygiene_e2e):
    hygiene_e2e.append(S)
    logging.getLogger("emargement.x").info("Connexion réussie")
    depuis_un_fil("Connexion réussie")

def test_temoin_httpx_exclu(hygiene_e2e):
    logging.getLogger("httpx").info("HTTP Request: GET https://x/e/%s", J)
'''

FUITES = {
    "test_fuite_secret_appel", "test_fuite_secret_preparation", "test_fuite_secret_demontage",
    "test_fuite_secret_depuis_un_fil", "test_fuite_secret_dans_une_trace", "test_fuite_jeton_racine",
    "test_fuite_jeton_depuis_un_fil", "test_fuite_sortie_standard", "test_fuite_sortie_erreur",
}


def test_hygiene_e2e_detecte_chaque_fuite(pytester):
    pytester.makeconftest(CONFTEST.read_text(encoding="utf-8"))
    pytester.makepyfile(test_cas=CAS.format(j=J43, s=SECRET))
    resultat = pytester.runpytest_inprocess("-p", "no:cacheprovider", "-rA")
    rapports = resultat.reprec.getreports("pytest_runtest_logreport")
    echoues = {r.nodeid.split("::")[-1] for r in rapports if r.failed}
    reussis = {r.nodeid.split("::")[-1] for r in rapports if r.when == "call" and r.passed} - echoues
    assert FUITES - echoues == set(), "fuites non détectées"
    assert {"test_temoin_propre", "test_temoin_httpx_exclu"} <= reussis


# --- journaux du serveur uvicorn (C6) ---


def test_exception_du_serveur_visible_et_refusee(site_erreur_serveur, caplog):
    """L'exception d'une route est journalisée par `uvicorn.error` (avec trace) ; le contrôle la refuse."""
    with pytest.raises(urllib.error.HTTPError) as erreur:
        urllib.request.urlopen(f"{site_erreur_serveur.origine}/erreur-test", timeout=10)  # noqa: S310 - URL du serveur de test local (http)
    assert erreur.value.code == 500
    for _ in range(100):  # uvicorn journalise après l'envoi de la réponse 500
        enregistrements = enregistrements_du_test(caplog)
        serveur = [r for r in enregistrements if r.name == "uvicorn.error" and r.exc_text]
        if serveur:
            break
        time.sleep(0.05)
    assert serveur, "journal d'erreur uvicorn invisible (log_config/log_level du site)"
    assert any(CHAINE_43_EXCEPTION in r.exc_text for r in serveur)
    with pytest.raises(AssertionError):
        controler_journaux(enregistrements, [])


def test_temoin_sans_jeton_passe():
    enregistrement = logging.LogRecord("uvicorn.error", logging.ERROR, __file__, 1, "Exception in ASGI application", None, None)
    enregistrement.exc_text = "RuntimeError: erreur ordinaire"
    controler_journaux([enregistrement], ["secret-factice"])


def test_le_site_ajoute_ses_secrets_et_les_donnees_fictives_aux_interdits(site, hygiene_e2e):
    """Branchement `_serveur` -> `hygiene_e2e` (R4d, mutation survivante) : sans lui, aucun test ne le voyait."""
    assert site.mot_de_passe_initial and site.identifiant and site.secrets_factices
    assert set(site.secrets_factices) <= set(hygiene_e2e)  # clé de session et mot de passe initial
    assert site.identifiant in hygiene_e2e
    assert {"DUPONT", "MARTIN", "Marie", "Paul"} <= set(hygiene_e2e)
    assert set(NOMS_CANDIDATS_E2E) <= set(hygiene_e2e)
