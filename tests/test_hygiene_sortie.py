"""Garde de la garde : `hygiene_sortie` échoue réellement sur chaque fuite qu'elle prétend détecter (D20).

Le conftest du projet est rejoué tel quel dans un dossier pytester ; chaque cas « fuite » doit produire une
erreur, chaque témoin doit passer. Ajoute une garde (analyse du source) : aucun test ne restreint le niveau
de journalisation au-dessus de DEBUG (la fixture deviendrait aveugle aux enregistrements filtrés).
"""

import ast
import logging
from pathlib import Path

import pytest

pytest_plugins = ["pytester"]

RACINE_TESTS = Path(__file__).resolve().parent
CONFTEST = RACINE_TESTS / "conftest.py"
J43 = "A" * 20 + "b" * 20 + "-_9"

CAS = '''
import logging, sys
import pytest
from conftest import IDENTIFIANT_TEST, NOM_CANDIDAT_TEST
pytestmark = pytest.mark.usefixtures("hygiene_sortie")
J = "{j}"

def test_fuite_identifiant_appel():
    logging.getLogger("emargement.x").info("id=%s", IDENTIFIANT_TEST)

@pytest.fixture
def journalise_en_preparation():
    logging.getLogger("emargement.x").info(IDENTIFIANT_TEST)
    yield

def test_fuite_identifiant_preparation(journalise_en_preparation):
    pass

@pytest.fixture
def journalise_au_demontage():
    yield
    logging.getLogger("emargement.x").info(IDENTIFIANT_TEST)

def test_fuite_identifiant_demontage(journalise_au_demontage):
    pass

def test_fuite_dans_une_trace():
    try:
        raise ValueError(NOM_CANDIDAT_TEST)
    except ValueError:
        logging.getLogger("emargement.x").exception("erreur")

def test_fuite_jeton_emargement():
    logging.getLogger("emargement.qr").info("jeton %s", J)

def test_fuite_jeton_racine():
    logging.getLogger().warning("jeton %s", J)

def test_fuite_jeton_dans_une_trace():
    try:
        raise ValueError(J)
    except ValueError:
        logging.getLogger("emargement.x").exception("erreur")

def test_fuite_sortie_standard():
    print("debug")

def test_fuite_sortie_erreur():
    sys.stderr.write("debug")

def test_temoin_propre():
    logging.getLogger("emargement.x").info("Connexion réussie")

def test_temoin_httpx_exclu():
    logging.getLogger("httpx").info("HTTP Request: GET https://testserver/e/%s", J)
'''


def test_hygiene_sortie_detecte_chaque_fuite(pytester):
    pytester.makeconftest(CONFTEST.read_text(encoding="utf-8"))
    pytester.makepyfile(test_cas=CAS.format(j=J43))
    resultat = pytester.runpytest_inprocess("-p", "no:cacheprovider", "-rA")
    fuites = {
        "test_fuite_identifiant_appel", "test_fuite_identifiant_preparation", "test_fuite_identifiant_demontage",
        "test_fuite_dans_une_trace", "test_fuite_jeton_emargement", "test_fuite_jeton_racine",
        "test_fuite_jeton_dans_une_trace", "test_fuite_sortie_standard", "test_fuite_sortie_erreur",
    }
    rapports = resultat.reprec.getreports("pytest_runtest_logreport")
    echoues = {r.nodeid.split("::")[-1] for r in rapports if r.failed}
    reussis = {r.nodeid.split("::")[-1] for r in rapports if r.when == "call" and r.passed} - echoues
    assert fuites - echoues == set(), "fuites non détectées"
    assert {"test_temoin_propre", "test_temoin_httpx_exclu"} <= reussis


ADRESSES_TEMOINS = ["203.0.113.9", "172.30.0.2", "192.0.2.1", "2001:db8::1"]

CAS_ADRESSE = '''
import logging
import pytest

pytestmark = pytest.mark.usefixtures("hygiene_sortie")

def test_fuite():
    logging.getLogger("emargement.x").info("client %s", "{adresse}")

def test_temoin():
    logging.getLogger("emargement.x").info("client %s", "198.51.100.7")
'''


@pytest.mark.parametrize("adresse", ADRESSES_TEMOINS)
def test_hygiene_sortie_refuse_les_adresses_de_test(pytester, adresse):
    """La fuite du sous-essai est voulue : ce fichier n'active pas `hygiene_sortie`, rien n'est à effacer."""
    pytester.makeconftest(CONFTEST.read_text(encoding="utf-8"))
    pytester.makepyfile(test_cas_adresse=CAS_ADRESSE.format(adresse=adresse))
    resultat = pytester.runpytest_inprocess("-p", "no:cacheprovider", "-rA")
    rapports = resultat.reprec.getreports("pytest_runtest_logreport")
    echoues = {r.nodeid.split("::")[-1] for r in rapports if r.failed}
    reussis = {r.nodeid.split("::")[-1] for r in rapports if r.when == "call" and r.passed} - echoues
    assert echoues == {"test_fuite"}
    assert "test_temoin" in reussis


def niveaux_restreints(source: str) -> list[str]:
    """`at_level` / `set_level` dont le niveau n'est pas DEBUG (ou NOTSET / 0 / 10) : constantes uniquement."""
    trouves = []
    for noeud in ast.walk(ast.parse(source)):
        if isinstance(noeud, ast.Call) and isinstance(noeud.func, ast.Attribute) and noeud.func.attr in {
            "at_level", "set_level", "setLevel",
        }:
            niveau = noeud.args[0] if noeud.args else next((k.value for k in noeud.keywords if k.arg == "level"), None)
            if isinstance(niveau, ast.Attribute):
                nom = niveau.attr
            elif isinstance(niveau, ast.Name):
                nom = niveau.id
            elif isinstance(niveau, ast.Constant):
                nom = niveau.value
            else:
                nom = None
            if isinstance(nom, str):
                valeur = logging.getLevelName(nom.upper()) if nom.upper() in logging.getLevelNamesMapping() else None
            else:
                valeur = nom
            if not isinstance(valeur, int) or valeur > logging.DEBUG:
                trouves.append(ast.unparse(noeud))
    return trouves


def test_la_garde_de_niveau_reconnait_les_restrictions():
    assert niveaux_restreints('caplog.at_level("WARNING", logger="x")') != []
    assert niveaux_restreints("caplog.set_level(logging.INFO)") != []
    assert niveaux_restreints("caplog.set_level(30)") != []
    assert niveaux_restreints("caplog.set_level(niveau)") != []
    assert niveaux_restreints("caplog.set_level(logging.DEBUG)") == []
    assert niveaux_restreints('caplog.at_level("DEBUG")') == []


def test_aucun_test_ne_restreint_le_niveau_des_journaux():
    fichiers = sorted(RACINE_TESTS.rglob("*.py"))
    assert len(fichiers) > 10
    fautifs = {}
    for fichier in fichiers:
        trouves = niveaux_restreints(fichier.read_text(encoding="utf-8"))
        if trouves:
            fautifs[str(fichier.relative_to(RACINE_TESTS))] = trouves
    assert fautifs == {}
