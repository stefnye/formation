"""Garde de la garde : `hygiene_sortie` échoue réellement sur chaque fuite qu'elle prétend détecter (D20).

Le conftest du projet est rejoué tel quel dans un dossier pytester ; chaque cas « fuite » doit produire une
erreur, chaque témoin doit passer. Ajoute une garde (analyse du source) : aucun test ne restreint le niveau
de journalisation au-dessus de DEBUG (la fixture deviendrait aveugle aux enregistrements filtrés). Et aucun
test n'efface les journaux ni ne consomme la sortie console (L7) : la garde passerait à vide.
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


# Seuls fichiers qui définissent ou éprouvent les gardes (chemins relatifs à tests/, exacts).
EXEMPTES_EFFACEMENT = frozenset({"conftest.py", "e2e/conftest.py", "test_hygiene_sortie.py"})


def racine_de(noeud: ast.expr) -> str | None:
    """Nom d'où part la chaîne d'attributs, d'indices et d'appels (`caplog.get_records("call")[0]` : `caplog`)."""
    while isinstance(noeud, (ast.Attribute, ast.Subscript, ast.Call)):
        noeud = noeud.func if isinstance(noeud, ast.Call) else noeud.value
    return noeud.id if isinstance(noeud, ast.Name) else None


# Lectures de `caplog` qui rendent une valeur neuve : les lier à un nom ne permet pas d'effacer les journaux.
COPIES_CAPLOG = frozenset({"caplog.text", "caplog.messages", "caplog.record_tuples"})


def lie_caplog(valeur: ast.expr | None) -> bool:
    """La valeur liée est `caplog` ou une partie vivante de `caplog` (attributs, indices et appel `get_records`).

    `get_records(phase)` rend la liste même que `hygiene_sortie` lit ; tout autre appel arrête la descente.

    Une tranche (`caplog.records[debut:]`) est une copie de la liste : acceptée.
    """
    if isinstance(valeur, ast.Subscript) and isinstance(valeur.slice, ast.Slice):
        return False
    if isinstance(valeur, (ast.Attribute, ast.Subscript)) and ast.unparse(valeur) in COPIES_CAPLOG:
        return False
    while True:
        if isinstance(valeur, (ast.Attribute, ast.Subscript)):
            valeur = valeur.value
        elif (
            isinstance(valeur, ast.Call)
            and isinstance(valeur.func, ast.Attribute)
            and valeur.func.attr == "get_records"
        ):
            valeur = valeur.func.value
        else:
            break
    return isinstance(valeur, ast.Name) and valeur.id == "caplog"


def effacements(source: str) -> list[str]:
    """Écritures qui neutralisent une garde.

    Refusés : `readouterr` (tout objet), `clear` / `reset` partant de `caplog`, `del` et affectation d'une cible
    partant de `caplog`, liaison à un nom (`=`, annotation, `:=`) de `caplog` ou d'une partie vivante de `caplog`
    (`r = caplog.records`, `h = caplog.handler`, `p = caplog.records[0]`). Les copies (`COPIES_CAPLOG`, tranche,
    résultat d'un appel comme `len(...)`) sont acceptées.

    Limites acceptées (15.22, décision 1 ; 15.24, décision 3) : la garde vise la réintroduction par mégarde, pas
    le détour. Elle ne suit pas une fonction d'aide qui reçoit `caplog` sous un autre nom de paramètre, ni
    `a, b = caplog, x`, `setattr`, ou `for r in ...` / `with ... as` : vus en relecture. La liaison du résultat
    d'un autre appel n'est pas suivie (`getattr(caplog, "records")`, aide qui rend la liste).
    """
    trouves = []
    for noeud in ast.walk(ast.parse(source)):
        fautif = False
        if isinstance(noeud, ast.Call) and isinstance(noeud.func, ast.Attribute):
            consomme = noeud.func.attr == "readouterr"
            efface = noeud.func.attr in {"clear", "reset"} and any(
                isinstance(n, ast.Name) and n.id == "caplog" for n in ast.walk(noeud.func.value)
            )
            fautif = consomme or efface
        elif isinstance(noeud, (ast.Attribute, ast.Subscript)):
            supprime = isinstance(noeud.ctx, ast.Del)
            affecte = isinstance(noeud.ctx, ast.Store)
            fautif = (supprime or affecte) and racine_de(noeud) == "caplog"
        elif isinstance(noeud, (ast.Assign, ast.AnnAssign, ast.NamedExpr)):
            fautif = lie_caplog(noeud.value)
        if fautif:
            trouves.append(ast.unparse(noeud))
    return trouves


def fichiers_effacant(racine: Path) -> tuple[list[str], dict[str, list[str]]]:
    """(fichiers contrôlés, fichiers fautifs) sous `racine`, hors exemptions."""
    controles, fautifs = [], {}
    for fichier in sorted(racine.rglob("*.py")):
        relatif = fichier.relative_to(racine).as_posix()
        if relatif in EXEMPTES_EFFACEMENT:
            continue
        controles.append(relatif)
        trouves = effacements(fichier.read_text(encoding="utf-8"))
        if trouves:
            fautifs[relatif] = trouves
    return controles, fautifs


@pytest.mark.parametrize(
    "appel",
    [
        "caplog.clear()",
        "caplog.records.clear()",
        'caplog.get_records("call").clear()',
        "caplog.handler.reset()",
        "capsys.readouterr()",
        "capfd.readouterr().err",
        # `del` d'une cible partant de `caplog`
        "del caplog.records[:]",
        'del caplog.get_records("call")[:]',
        # affectation d'une cible partant de `caplog`
        "caplog.records[:] = []",
        "caplog.handler.records = []",
        # liaison du nom `caplog` à un autre nom
        "c = caplog",
        "c: object = caplog",
        "f(c := caplog)",
        # liaison d'un attribut vivant de `caplog`
        "r = caplog.records",
        "h = caplog.handler",
        "r: list = caplog.records",
        "f(r := caplog.records)",
        # liaison d'un élément désigné par un indice
        "p = caplog.records[0]",
        # liaison de la liste vivante rendue par `get_records`
        'g = caplog.get_records("call")',
        'g: list = caplog.get_records("setup")',
        'f(g := caplog.get_records("teardown"))',
        'p = caplog.get_records("call")[0]',
    ],
)
def test_la_garde_d_effacement_reconnait_chaque_appel(appel):
    assert effacements(f"def test_x(caplog, capsys, capfd):\n    {appel}\n") != []


@pytest.mark.parametrize(
    "appel",
    [
        "liste.clear()",
        "client.cookies.clear()",
        "espion.reset()",
        "caplog.records[n:]",
        "caplog.set_level(10)",
        "debut = len(caplog.records)",
        "nouveaux = caplog.records[debut:]",
        "tous = caplog.records[:]",
        "n = len(caplog.records)",
        "copie = caplog.records.copy()",
        "texte = caplog.text",
        "messages = caplog.messages",
        "triplets = caplog.record_tuples",
        "r = journal.records",
        "del liste[len(caplog.records)]",
        "comptes[len(caplog.records)] = 1",
        "del liste[:]",
        "c = capsys",
        "f(caplog)",
        'g = list(caplog.get_records("call"))',
        'g = caplog.get_records("call")[:]',
        'g = caplog.get_records("call").copy()',
        'n = len(caplog.get_records("call"))',
        'g = journal.get_records("call")',
    ],
)
def test_la_garde_d_effacement_accepte_les_temoins(appel):
    assert effacements(f"def test_x(caplog):\n    {appel}\n") == []


def test_la_garde_d_effacement_n_exempte_que_les_trois_fichiers_des_gardes(tmp_path):
    fautif = "def test_x(caplog):\n    caplog.clear()\n"
    exemptes = ["conftest.py", "e2e/conftest.py", "test_hygiene_sortie.py"]
    controles_attendus = ["securite/conftest.py", "securite/test_x.py", "e2e/test_hygiene_sortie.py"]
    for relatif in exemptes + controles_attendus:
        (tmp_path / relatif).parent.mkdir(exist_ok=True)
        (tmp_path / relatif).write_text(fautif, encoding="utf-8")
    controles, fautifs = fichiers_effacant(tmp_path)
    assert controles == sorted(controles_attendus)
    assert sorted(fautifs) == sorted(controles_attendus)


def test_aucun_test_n_efface_les_journaux_ni_la_sortie():
    controles, fautifs = fichiers_effacant(RACINE_TESTS)
    assert len(controles) > 10
    assert "securite/test_compte_initial.py" in controles
    assert fautifs == {}
