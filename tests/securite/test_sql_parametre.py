"""Garde M6 (analyse du source) : toute requête SQL de `app/` est un texte fixe, les valeurs passent en paramètres `?`.

Le premier argument de `execute`, `executemany` et `executescript` ne peut être construit qu'à partir de
littéraux de chaîne, de constantes de module elles-mêmes fixes, de `+`, de f-chaînes et de `.format(...)`
dont toutes les parties sont fixes. Aucune variable locale, aucun paramètre, aucun `%`.
Seule exception nommée : `db.initialiser_schema` (script du fichier `schema.sql` du dépôt).
"""

import ast
from pathlib import Path

RACINE = Path(__file__).resolve().parents[2] / "app"
METHODES_SQL = {"execute", "executemany", "executescript"}
EXCEPTIONS = {("db.py", "initialiser_schema")}  # schéma lu dans app/schema.sql (fichier du dépôt, aucune entrée)


def _constantes_de_module(arbre: ast.Module) -> dict[str, ast.expr]:
    constantes = {}
    for noeud in arbre.body:
        if isinstance(noeud, ast.Assign) and len(noeud.targets) == 1 and isinstance(noeud.targets[0], ast.Name):
            constantes[noeud.targets[0].id] = noeud.value
        elif isinstance(noeud, ast.AnnAssign) and isinstance(noeud.target, ast.Name) and noeud.value is not None:
            constantes[noeud.target.id] = noeud.value
    return constantes


def _fixe(noeud: ast.expr, constantes: dict[str, ast.expr], vus: frozenset = frozenset()) -> bool:
    if isinstance(noeud, ast.Constant):
        return isinstance(noeud.value, str)
    if isinstance(noeud, ast.Name):
        if noeud.id in vus or noeud.id not in constantes:
            return False  # variable locale, paramètre, ou nom importé : refusé
        return _fixe(constantes[noeud.id], constantes, vus | {noeud.id})
    if isinstance(noeud, ast.BinOp) and isinstance(noeud.op, ast.Add):
        return _fixe(noeud.left, constantes, vus) and _fixe(noeud.right, constantes, vus)
    if isinstance(noeud, ast.JoinedStr):
        return all(
            _fixe(v.value, constantes, vus) if isinstance(v, ast.FormattedValue) else _fixe(v, constantes, vus)
            for v in noeud.values
        )
    if (
        isinstance(noeud, ast.Call)
        and isinstance(noeud.func, ast.Attribute)
        and noeud.func.attr == "format"
    ):
        return _fixe(noeud.func.value, constantes, vus) and all(
            _fixe(a, constantes, vus) for a in [*noeud.args, *(k.value for k in noeud.keywords)]
        )
    return False


def violations(source: str, fichier: str = "x.py") -> list[str]:
    arbre = ast.parse(source)
    constantes = _constantes_de_module(arbre)
    proprietaire = {}
    for fonction in ast.walk(arbre):  # parents avant enfants : la fonction la plus interne l'emporte
        if isinstance(fonction, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for noeud in ast.walk(fonction):
                proprietaire[noeud] = fonction.name
    trouvees = []
    for noeud in ast.walk(arbre):
        if not (
            isinstance(noeud, ast.Call)
            and isinstance(noeud.func, ast.Attribute)
            and noeud.func.attr in METHODES_SQL
        ):
            continue
        nom_fonction = proprietaire.get(noeud, "<module>")
        if (fichier, nom_fonction) in EXCEPTIONS:
            continue
        requete = noeud.args[0] if noeud.args else next((k.value for k in noeud.keywords if k.arg == "sql"), None)
        if requete is None or not _fixe(requete, constantes):
            trouvees.append(f"{nom_fonction}:{noeud.lineno}")
    return sorted(set(trouvees))


def test_le_detecteur_reconnait_les_requetes_construites():
    assert violations('def f(c, nom):\n    c.execute(f"SELECT * FROM t WHERE nom = \'{nom}\'")')
    assert violations('def f(c, nom):\n    c.execute("SELECT * FROM t WHERE nom = \'" + nom + "\'")')
    assert violations('def f(c, nom):\n    c.execute("SELECT * FROM t WHERE nom = \'%s\'" % nom)')
    assert violations('def f(c, nom):\n    c.execute("SELECT * FROM t WHERE nom = {}".format(nom))')
    assert violations('def f(c, table):\n    c.execute(f"SELECT * FROM {table}")')
    assert violations('def f(c, r):\n    c.executemany(r, [])')
    assert violations('def f(c, s):\n    c.executescript(s)')
    assert violations('from ailleurs import REQ\ndef f(c):\n    c.execute(REQ)')
    assert violations('def f(c, x):\n    requete = "SELECT " + x\n    c.execute(requete)')
    assert violations('A = B\nB = A\ndef f(c):\n    c.execute(A)')  # cycle


def test_le_detecteur_accepte_les_requetes_fixes():
    assert violations('def f(c, v):\n    c.execute("SELECT * FROM t WHERE id = ?", (v,))') == []
    assert violations('COL = "id, nom"\ndef f(c, v):\n    c.execute(f"SELECT {COL} FROM t WHERE id = ?", (v,))') == []
    assert violations('E = "EXISTS (SELECT 1 FROM e WHERE e.x = {table}.id)"\n'
                      'def f(c, v):\n    c.execute("DELETE FROM t WHERE id = ? AND NOT " + E.format(table="t"), (v,))') == []
    assert violations('def f(c):\n    c.executemany("INSERT INTO t VALUES (?)", [(1,)])') == []


def test_aucune_requete_sql_construite_dans_l_application():
    fichiers = sorted(RACINE.rglob("*.py"))
    assert fichiers, "aucun fichier parcouru : la garde passerait à vide"
    appels = sum(
        1
        for f in fichiers
        for n in ast.walk(ast.parse(f.read_text(encoding="utf-8")))
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in METHODES_SQL
    )
    assert appels > 50, "trop peu d'appels SQL trouvés : la garde ne voit pas le code"
    fautes = {
        str(f.relative_to(RACINE)): v
        for f in fichiers
        if (v := violations(f.read_text(encoding="utf-8"), f.name))
    }
    assert fautes == {}
