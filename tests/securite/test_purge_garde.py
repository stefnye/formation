"""Garde (analyse du source) : la purge est la seule suppression de formations, sans option ni dérive (M33 à M35 ; G3, G5, G13, G14).

Règles sur tous les fichiers de `app/` (chaînes littérales hors docstrings, noms et attributs) :
(a) `DELETE FROM formations` n'apparaît que dans `services/purge.py` (la suppression manuelle est refusée, Q13) ;
(b) aucun `VACUUM`, `auto_vacuum` ni `incremental_vacuum` (G13) ;
(c) liste blanche (G5) : chaque `foreign_keys` ou `secure_delete` suivi de `=` ou `(` dans une constante est suivi, dans la
    même constante, de `ON` (casse indifférente) ; toute autre valeur, ou aucune (f-chaîne, concaténation), est une violation ;
    SQLite lit comme OFF tout ce qui n'est ni `on`, `yes`, `true` ni un entier non nul (`'off'`, `-1`, `00`, `none`) ;
(d) aucun `date.today`, `datetime.now`, `datetime.utcnow`, `time.time` dans `services/purge.py` et `tache_purge.py`
    (tout passe par `horloge`, G14) ; l'absence de `tache_purge.py` est acceptée (créé par P2) ;
(e) `executer` (de `purge`) n'est référencée que par `app/tache_purge.py` : nom, attribut, import ou chaîne (`getattr`).
Chaque branche du détecteur a un témoin fautif qui ne passe que par elle (test_detecteur_*) et un témoin sain.
"""

import ast
import re
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parents[2] / "app"
PURGE = "services/purge.py"
TACHE = "tache_purge.py"

SUPPRESSION_FORMATIONS = re.compile(r"\bDELETE\s+FROM\s+formations\b", re.IGNORECASE)
VACUUM = re.compile(r"\bVACUUM\b", re.IGNORECASE)
AUTO_VACUUM = re.compile(r"\bauto_vacuum\b", re.IGNORECASE)
INCREMENTAL_VACUUM = re.compile(r"\bincremental_vacuum\b", re.IGNORECASE)
# Liste blanche : la seule valeur admise après `=` ou `(` est `ON` suivi d'une fin de mot ; une constante qui
# s'arrête après `=` (f-chaîne, concaténation) ne vérifie pas l'anticipation négative et est donc refusée.
CLES_ETRANGERES_OFF = re.compile(r"\bforeign_keys\s*[=(](?!\s*ON\b)", re.IGNORECASE)
SECURE_DELETE_FAIBLE = re.compile(r"\bsecure_delete\s*[=(](?!\s*ON\b)", re.IGNORECASE)

REGLES_CHAINES = {
    "suppression_de_formations_hors_purge": SUPPRESSION_FORMATIONS,
    "vacuum": VACUUM,
    "auto_vacuum": AUTO_VACUUM,
    "incremental_vacuum": INCREMENTAL_VACUUM,
    "cles_etrangeres_desactivees": CLES_ETRANGERES_OFF,
    "secure_delete_affaibli": SECURE_DELETE_FAIBLE,
}
HORLOGE_DIRECTE = "horloge_systeme_lue_directement"
EXECUTER_HORS_TACHE = "executer_hors_tache_purge"
FONCTIONS_HORLOGE = {"today": {"date", "datetime"}, "now": {"datetime"}, "utcnow": {"datetime"}, "time": {"time"}}
FICHIERS_SANS_HORLOGE_DIRECTE = {PURGE, TACHE}


def _docstrings(arbre: ast.AST) -> set[int]:
    ids = set()
    for noeud in ast.walk(arbre):
        if isinstance(noeud, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            corps = noeud.body
            if corps and isinstance(corps[0], ast.Expr) and isinstance(corps[0].value, ast.Constant):
                ids.add(id(corps[0].value))
    return ids


def _nom_terminal(noeud: ast.expr) -> str | None:
    if isinstance(noeud, ast.Name):
        return noeud.id
    if isinstance(noeud, ast.Attribute):
        return noeud.attr
    return None


def violations(sources: dict[str, str]) -> list[str]:
    """`sources` : chemin relatif à `app/` -> code. Renvoie « règle:fichier:ligne »."""
    trouvees = []
    for fichier, source in sources.items():
        arbre = ast.parse(source)
        docstrings = _docstrings(arbre)
        for noeud in ast.walk(arbre):
            ligne = getattr(noeud, "lineno", 0)
            if isinstance(noeud, ast.Constant) and isinstance(noeud.value, str) and id(noeud) not in docstrings:
                for regle, motif in REGLES_CHAINES.items():
                    if motif.search(noeud.value) and not (regle == "suppression_de_formations_hors_purge" and fichier == PURGE):
                        trouvees.append(f"{regle}:{fichier}:{ligne}")
                if noeud.value == "executer" and fichier != TACHE:  # getattr(purge, "executer")
                    trouvees.append(f"{EXECUTER_HORS_TACHE}:{fichier}:{ligne}")
            if fichier in FICHIERS_SANS_HORLOGE_DIRECTE and isinstance(noeud, ast.Attribute):
                if noeud.attr in FONCTIONS_HORLOGE and _nom_terminal(noeud.value) in FONCTIONS_HORLOGE[noeud.attr]:
                    trouvees.append(f"{HORLOGE_DIRECTE}:{fichier}:{ligne}")
            if fichier != TACHE:
                if (isinstance(noeud, ast.Name) and noeud.id == "executer") or (
                    isinstance(noeud, ast.Attribute) and noeud.attr == "executer"
                ):
                    trouvees.append(f"{EXECUTER_HORS_TACHE}:{fichier}:{ligne}")
                if isinstance(noeud, ast.ImportFrom) and any(a.name == "executer" for a in noeud.names):
                    trouvees.append(f"{EXECUTER_HORS_TACHE}:{fichier}:{ligne}")
    return sorted(set(trouvees))


def sources_de_app() -> dict[str, str]:
    return {
        str(chemin.relative_to(RACINE)): chemin.read_text(encoding="utf-8")
        for chemin in sorted(RACINE.rglob("*.py"))
        if "__pycache__" not in chemin.parts
    }


def regles(sources: dict[str, str]) -> set[str]:
    return {v.split(":")[0] for v in violations(sources)}


# --- le code réel --------------------------------------------------------------------------------
def test_le_code_de_app_respecte_la_garde():
    sources = sources_de_app()
    assert len(sources) > 20 and PURGE in sources  # la garde ne passe pas à vide
    assert violations(sources) == []


def test_la_suppression_de_formations_existe_dans_purge_seulement():
    """Le motif (a) est réellement présent dans `purge.py` : sinon la règle ne garderait rien."""
    sources = sources_de_app()
    avec = [f for f, s in sources.items() if SUPPRESSION_FORMATIONS.search(s)]
    assert avec == [PURGE]


# --- témoins : un fautif par branche, un sain -----------------------------------------------------
SAIN_PURGE = (
    '"""Docstring qui cite DELETE FROM formations, VACUUM et date.today sans conséquence."""\n'
    "from app import horloge\n"
    "def f(c):\n"
    "    c.execute('DELETE FROM formations WHERE date_fin < ?', (1,))\n"
    "    c.execute('PRAGMA foreign_keys = ON')\n"
    "    c.execute('PRAGMA secure_delete = ON')\n"
    "    return horloge.aujourd_hui()\n"
)
SAIN_TACHE = "from app.services import purge\ndef g(c):\n    return purge.executer(c)\n"
SAIN_AUTRE = "import time\nfrom datetime import date\ndef h():\n    return date(2026, 1, 1), time.sleep(0)\n"


def test_temoin_sain():
    assert violations({PURGE: SAIN_PURGE, TACHE: SAIN_TACHE, "routes/x.py": SAIN_AUTRE}) == []


@pytest.mark.parametrize(
    "instruction",
    [
        "PRAGMA foreign_keys = ON",
        "PRAGMA foreign_keys=on",
        "PRAGMA foreign_keys(ON)",
        "PRAGMA secure_delete = ON",
        "PRAGMA secure_delete=on",
        "PRAGMA secure_delete(ON)",
        "PRAGMA main.secure_delete = ON",
        "PRAGMA secure_delete",  # lecture seule
        "PRAGMA foreign_keys",
        "PRAGMA main.secure_delete",
    ],
)
def test_temoins_sains_de_la_liste_blanche(instruction):
    code = f"def f(c):\n    return c.execute({instruction!r})"
    assert violations({PURGE: SAIN_PURGE, "db.py": code}) == []


def test_temoin_sain_sans_tache_purge():
    """`tache_purge.py` n'existe pas encore (P2) : la garde l'accepte."""
    assert violations({PURGE: SAIN_PURGE, "routes/x.py": SAIN_AUTRE}) == []


@pytest.mark.parametrize(
    "regle,fichier,code",
    [
        ("suppression_de_formations_hors_purge", "routes/x.py", "def f(c):\n    c.execute('DELETE FROM formations WHERE id = ?', (1,))"),
        ("suppression_de_formations_hors_purge", "modeles/formations.py", "def f(c):\n    c.execute('delete  from\\nformations')"),
        ("vacuum", "db.py", "def f(c):\n    c.execute('VACUUM')"),
        ("auto_vacuum", "db.py", "def f(c):\n    c.execute('PRAGMA auto_vacuum = FULL')"),
        ("incremental_vacuum", "services/purge.py", "def f(c):\n    c.execute('PRAGMA incremental_vacuum')"),
        ("cles_etrangeres_desactivees", "db.py", "def f(c):\n    c.execute('PRAGMA foreign_keys = OFF')"),
        ("cles_etrangeres_desactivees", "db.py", "def f(c):\n    c.execute('PRAGMA foreign_keys=0')"),
        ("cles_etrangeres_desactivees", "db.py", "def f(c):\n    c.execute('PRAGMA foreign_keys(false)')"),
        ("secure_delete_affaibli", "db.py", "def f(c):\n    c.execute('PRAGMA secure_delete = OFF')"),
        ("secure_delete_affaibli", "db.py", "def f(c):\n    c.execute('PRAGMA secure_delete=FAST')"),
        ("secure_delete_affaibli", "db.py", "def f(c):\n    c.execute('PRAGMA secure_delete(0)')"),
        # liste blanche : valeurs que SQLite lit comme OFF ou comme un effacement partiel
        ("secure_delete_affaibli", "db.py", "def f(c):\n    c.execute(\"PRAGMA secure_delete = 'off'\")"),
        ("secure_delete_affaibli", "db.py", 'def f(c):\n    c.execute("PRAGMA secure_delete = \\"off\\"")'),
        ("secure_delete_affaibli", "db.py", "def f(c):\n    c.execute('PRAGMA secure_delete = -1')"),
        ("secure_delete_affaibli", "db.py", "def f(c):\n    c.execute('PRAGMA secure_delete = 00')"),
        ("secure_delete_affaibli", "db.py", "def f(c):\n    c.execute('PRAGMA secure_delete = none')"),
        ("secure_delete_affaibli", "db.py", "def f(c):\n    c.execute(\"PRAGMA secure_delete = 'fast'\")"),
        ("secure_delete_affaibli", "db.py", "def f(c):\n    c.execute('PRAGMA secure_delete = FAST')"),
        ("secure_delete_affaibli", "db.py", "def f(c, v):\n    c.execute(f'PRAGMA secure_delete = {v}')"),  # constante close après `=`
        ("secure_delete_affaibli", "db.py", "def f(c, v):\n    c.execute('PRAGMA secure_delete = ' + v)"),
        ("secure_delete_affaibli", "db.py", "def f(c):\n    c.execute('PRAGMA secure_delete = ONE')"),  # fin de mot
        ("cles_etrangeres_desactivees", "db.py", "def f(c):\n    c.execute(\"PRAGMA foreign_keys = 'off'\")"),
        ("cles_etrangeres_desactivees", "db.py", 'def f(c):\n    c.execute("PRAGMA foreign_keys = \\"off\\"")'),
        ("cles_etrangeres_desactivees", "db.py", "def f(c):\n    c.execute('PRAGMA foreign_keys = -1')"),
        ("cles_etrangeres_desactivees", "db.py", "def f(c):\n    c.execute('PRAGMA foreign_keys = 00')"),
        ("cles_etrangeres_desactivees", "db.py", "def f(c):\n    c.execute('PRAGMA foreign_keys = none')"),
        ("cles_etrangeres_desactivees", "db.py", "def f(c):\n    c.execute('PRAGMA foreign_keys = FAST')"),
        ("cles_etrangeres_desactivees", "db.py", "def f(c, v):\n    c.execute(f'PRAGMA foreign_keys = {v}')"),
        ("cles_etrangeres_desactivees", "db.py", "def f(c, v):\n    c.execute('PRAGMA foreign_keys = ' + v)"),
    ],
)
def test_detecteur_motifs_de_chaine(regle, fichier, code):
    sources = {PURGE: SAIN_PURGE}
    sources[fichier] = code  # le témoin fautif remplace le témoin sain s'il porte le même nom de fichier
    assert regle in regles(sources)


@pytest.mark.parametrize(
    "code",
    [
        "import datetime\ndef f():\n    return datetime.date.today()",
        "from datetime import date\ndef f():\n    return date.today()",
        "from datetime import datetime\ndef f():\n    return datetime.now()",
        "from datetime import datetime\ndef f():\n    return datetime.utcnow()",
        "import time\ndef f():\n    return time.time()",
        "import datetime\ndef f():\n    return datetime.datetime.now()",
        "from datetime import date\nf = date.today",  # référence sans appel
    ],
)
@pytest.mark.parametrize("fichier", [PURGE, TACHE])
def test_detecteur_horloge_directe(fichier, code):
    assert HORLOGE_DIRECTE in regles({fichier: code})


def test_horloge_directe_toleree_hors_de_la_purge():
    assert violations({"routes/x.py": "from datetime import date\ndef f():\n    return date.today()"}) == []


@pytest.mark.parametrize(
    "code",
    [
        "from app.services import purge\ndef f(c):\n    return purge.executer(c)",  # attribut
        "from app.services.purge import executer\ndef f(c):\n    return executer(c)",  # import et nom
        "from app.services.purge import executer as e",  # import seul, alias
        "def f(purge, c):\n    return getattr(purge, 'executer')(c)",  # chaîne
        "def f(executer, c):\n    return executer(c)",  # nom seul (paramètre)
    ],
)
def test_detecteur_executer_hors_tache(code):
    assert EXECUTER_HORS_TACHE in regles({"routes/x.py": code})


def test_executer_autorise_dans_la_tache_seulement():
    assert violations({TACHE: SAIN_TACHE}) == []
    assert violations({"main.py": SAIN_TACHE}) != []


def test_import_de_la_definition_dans_purge_n_est_pas_une_violation():
    """La définition `def executer` de `purge.py` n'est ni un nom ni un attribut référencé."""
    assert violations({PURGE: "def executer(chemin):\n    return None\n"}) == []
