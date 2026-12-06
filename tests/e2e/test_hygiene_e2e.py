"""Garde de la garde : `hygiene_e2e` échoue réellement sur chaque fuite (secrets factices, jeton, sortie).

Le conftest e2e est rejoué dans un dossier pytester. Les cas « fuite » doivent échouer, les témoins passer.
Un cas journalise depuis un autre fil (comme le serveur uvicorn des tests navigateur).
"""

from pathlib import Path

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
