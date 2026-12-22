"""Garde (analyse du source) : un seul chemin d'écriture et deux lecteurs nommés des signatures (M10, M22).

Lecteurs autorisés de `signature_png` (13.1 F13) : `lire_signature` (route 26) et `pour_feuille` (routes 34 et 35),
dans `modeles/emargements.py` seulement ; `pour_feuille` n'est appelée que par `routes/exports.py`.
"""

import ast
import re
from pathlib import Path

RACINE = Path(__file__).resolve().parents[2] / "app"
INSERT = re.compile(r"INSERT\s+(OR\s+\w+\s+)?INTO\s+emargements\b", re.IGNORECASE)
LECTURE_SIGNATURE = re.compile(r"\bSELECT\b[^;]*\bsignature_png\b", re.IGNORECASE | re.DOTALL)
# `SELECT *`, `SELECT e.*`, `SELECT emargements.*` lisent aussi `signature_png` ; `COUNT(*)` non.
COMPTE_ETOILE = re.compile(r"\(\s*\*\s*\)")
SELECT_ETOILE = re.compile(r"\bSELECT\b[^;]*\*[^;]*\bemargements\b", re.IGNORECASE | re.DOTALL)
MODULE_MODELE = "emargements"
LECTEURS_AUTORISES = ["lire_signature", "pour_feuille"]  # liste nominative et exacte
APPELANTS_DE_POUR_FEUILLE = ["routes/exports.py"]
FICHIERS = sorted(RACINE.rglob("*.py"))


def _sources() -> dict[str, str]:
    fichiers = {str(f.relative_to(RACINE)): f.read_text(encoding="utf-8") for f in FICHIERS}
    assert len(fichiers) >= 20 and "modeles/emargements.py" in fichiers and "services/emargement.py" in fichiers
    return fichiers


def _chaines(source: str) -> list[str]:
    return [n.value for n in ast.walk(ast.parse(source)) if isinstance(n, ast.Constant) and isinstance(n.value, str)]


def insertions(source: str) -> bool:
    return any(INSERT.search(c) for c in _chaines(source))


def _lit_signature(chaine: str) -> bool:
    return bool(LECTURE_SIGNATURE.search(chaine) or SELECT_ETOILE.search(COMPTE_ETOILE.sub("()", chaine)))


def lectures_de_signature(source: str) -> list[str]:
    """Chaînes SQL qui lisent `signature_png`, nommée ou par `*` (constantes seulement : concaténation non vue)."""
    return [c for c in _chaines(source) if _lit_signature(c)]


def fonctions_lectrices(source: str) -> list[str]:
    """Noms des fonctions dont une constante SQL lit `signature_png` ; `<module>` hors de toute fonction."""
    arbre = ast.parse(source)
    noms = []
    for fonction in [n for n in ast.walk(arbre) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]:
        for n in ast.walk(fonction):
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and _lit_signature(n.value):
                noms.append(fonction.name)
    en_fonction = {id(n) for f in ast.walk(arbre) if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)) for n in ast.walk(f)}
    noms += ["<module>" for n in ast.walk(arbre) if isinstance(n, ast.Constant) and isinstance(n.value, str)
             and id(n) not in en_fonction and _lit_signature(n.value)]
    return sorted(noms)


def appels_de(source: str, nom: str) -> list[int]:
    """Lignes des appels de la fonction `nom` : `nom(...)` ou `x.nom(...)`, quelle que soit la forme d'import."""
    return [
        n.lineno
        for n in ast.walk(ast.parse(source))
        if isinstance(n, ast.Call)
        and ((isinstance(n.func, ast.Name) and n.func.id == nom) or (isinstance(n.func, ast.Attribute) and n.func.attr == nom))
    ]


def _noms_du_module_et_de_la_fonction(arbre: ast.AST) -> tuple[set[str], set[str], set[str]]:
    """Noms locaux du module modèle `emargements`, chemins pointés de ce module, noms locaux de sa fonction `inserer`."""
    modules, chemins, fonctions = {MODULE_MODELE}, set(), set()
    for n in ast.walk(arbre):
        if isinstance(n, ast.ImportFrom):
            module = (n.module or "").split(".")
            for a in n.names:
                if module[-1] == "modeles" or (n.module is None and n.level > 0):
                    if a.name == MODULE_MODELE:
                        modules.add(a.asname or a.name)  # from app.modeles import emargements [as x]
                if a.name == "modeles":
                    chemins.add(f"{a.asname or a.name}.{MODULE_MODELE}")  # from app import modeles [as m] : m.emargements.inserer
                elif module[-1] == MODULE_MODELE and a.name == "inserer":
                    fonctions.add(a.asname or a.name)  # from app.modeles.emargements import inserer [as f]
        elif isinstance(n, ast.Import):
            for a in n.names:
                if a.name.split(".")[-1] == MODULE_MODELE and "." in a.name:
                    if a.asname:
                        modules.add(a.asname)  # import app.modeles.emargements as x
                    else:
                        chemins.add(a.name)  # import app.modeles.emargements : app.modeles.emargements.inserer(...)
                elif a.name.split(".")[-1] == "modeles":
                    chemins.add(f"{a.asname or a.name}.{MODULE_MODELE}")  # import app.modeles [as m] : m.emargements.inserer
    return modules, chemins, fonctions


def _chemin_pointe(n: ast.AST) -> str | None:
    morceaux = []
    while isinstance(n, ast.Attribute):
        morceaux.append(n.attr)
        n = n.value
    if isinstance(n, ast.Name):
        return ".".join([n.id, *reversed(morceaux)])
    return None


def appels_inserer(source: str) -> list[int]:
    """Lignes des appels de `inserer` du modèle, quelle que soit la forme d'import (module, alias, nom importé)."""
    arbre = ast.parse(source)
    modules, chemins, fonctions = _noms_du_module_et_de_la_fonction(arbre)
    lignes = []
    for n in ast.walk(arbre):
        if not isinstance(n, ast.Call):
            continue
        if isinstance(n.func, ast.Name) and n.func.id in fonctions:
            lignes.append(n.lineno)
        elif isinstance(n.func, ast.Attribute) and n.func.attr == "inserer":
            if isinstance(n.func.value, ast.Name) and n.func.value.id in modules:  # noqa: SIM114 - branches distinctes du détecteur, gardées séparées
                lignes.append(n.lineno)
            elif _chemin_pointe(n.func.value) in chemins:
                lignes.append(n.lineno)
    return lignes


def importe(source: str, *noms: str) -> list[str]:
    trouves = []
    for n in ast.walk(ast.parse(source)):
        if isinstance(n, ast.Import):
            trouves += [a.name for a in n.names if a.name.split(".")[0] in noms]
        elif isinstance(n, ast.ImportFrom) and n.module and n.module.split(".")[0] in noms:
            trouves.append(n.module)
    return trouves


# --- détecteurs : ils échouent sur un cas fautif connu et passent sur un témoin ---
def test_detecteurs():
    assert insertions('c.execute("INSERT INTO emargements (a) VALUES (1)")')
    assert insertions('c.execute("insert  or ignore into emargements (a) VALUES (1)")')
    assert not insertions('c.execute("INSERT INTO candidats (a) VALUES (1)")')
    assert lectures_de_signature('c.execute("SELECT signature_png FROM emargements WHERE id = ?")')
    assert lectures_de_signature('c.execute("SELECT id, " + "signature_png FROM emargements")') == []  # non constante
    assert lectures_de_signature('c.execute("SELECT id, signature_png FROM emargements")')
    assert not lectures_de_signature('c.execute("SELECT id, candidat_id FROM emargements")')
    # lecture par `*` : cas fautifs, puis témoins
    assert lectures_de_signature('c.execute("SELECT * FROM emargements WHERE id = ?")')
    assert lectures_de_signature('c.execute("select  *  from emargements")')
    assert lectures_de_signature('c.execute("SELECT e.* FROM emargements e")')
    assert lectures_de_signature('c.execute("SELECT emargements.* FROM emargements")')
    assert lectures_de_signature('c.execute("SELECT * FROM candidats c JOIN emargements e ON e.candidat_id = c.id")')
    assert not lectures_de_signature('c.execute("SELECT COUNT(*) FROM emargements")')
    assert not lectures_de_signature('c.execute("SELECT count( * ) FROM emargements WHERE id = ?")')
    assert not lectures_de_signature('c.execute("SELECT * FROM candidats")')
    # appels d'`inserer` : toutes les formes d'import
    assert appels_inserer("emargements.inserer(c, 1)") == [1]
    assert appels_inserer("from app.modeles import emargements\nemargements.inserer(c, 1)") == [2]
    assert appels_inserer("from app.modeles.emargements import inserer\ninserer(c, 1)") == [2]
    assert appels_inserer("from app.modeles.emargements import inserer as ins\nins(c, 1)") == [2]
    assert appels_inserer("from app.modeles import emargements as em\nem.inserer(c, 1)") == [2]
    assert appels_inserer("import app.modeles.emargements as em\nem.inserer(c, 1)") == [2]
    assert appels_inserer("import app.modeles.emargements\napp.modeles.emargements.inserer(c, 1)") == [2]
    assert appels_inserer("from ..modeles import emargements as em\nem.inserer(c, 1)") == [2]
    assert appels_inserer("from . import emargements as em\nem.inserer(c, 1)") == [2]
    assert appels_inserer("from . import emargements\nemargements.inserer(c, 1)") == [2]
    assert appels_inserer("from app import modeles\nmodeles.emargements.inserer(c, 1)") == [2]
    assert appels_inserer("from app import modeles as m\nm.emargements.inserer(c, 1)") == [2]
    assert appels_inserer("from . import modeles\nmodeles.emargements.inserer(c, 1)") == [2]
    assert appels_inserer("import app.modeles as m\nm.emargements.inserer(c, 1)") == [2]
    assert appels_inserer("import app.modeles\napp.modeles.emargements.inserer(c, 1)") == [2]
    assert appels_inserer("from . import candidats as em\nem.inserer(c, 1)") == []
    assert appels_inserer("from . import candidats\ncandidats.inserer(c, 1)") == []
    assert appels_inserer("from app import modeles\nmodeles.candidats.inserer(c, 1)") == []
    assert appels_inserer("from app import modeles as m\nm.candidats.inserer(c, 1)") == []
    assert appels_inserer("from app import outils as modeles_autres\nmodeles_autres.emargements.inserer(c, 1)") == []
    assert appels_inserer("autre.inserer(c, 1)") == []
    assert appels_inserer("from app.modeles import candidats as em\nem.inserer(c, 1)") == []
    assert appels_inserer("from app.modeles.candidats import inserer\ninserer(c, 1)") == []
    assert appels_inserer("def inserer(c): pass\ninserer(1)") == []
    # lecteurs nommés : un troisième lecteur, ou un lecteur hors de la liste, est vu
    deux = (
        'def lire_signature(c):\n    c.execute("SELECT signature_png FROM emargements WHERE id = ?")\n'
        'def pour_feuille(c):\n    c.execute("SELECT candidat_id, signature_png FROM emargements")\n'
    )
    assert fonctions_lectrices(deux) == LECTEURS_AUTORISES
    assert fonctions_lectrices(deux + 'def exporter(c):\n    c.execute("SELECT * FROM emargements")\n') == [
        "exporter", "lire_signature", "pour_feuille"
    ]
    assert fonctions_lectrices('def pour_feuille_bis(c):\n    c.execute("SELECT signature_png FROM emargements")\n') == [
        "pour_feuille_bis"
    ]
    assert fonctions_lectrices('def pour_feuille(c):\n    c.execute("SELECT candidat_id FROM emargements")\n') == []
    assert fonctions_lectrices('Q = "SELECT signature_png FROM emargements"') == ["<module>"]
    # appels de `pour_feuille` : toutes les formes, et aucun faux positif
    assert appels_de("emargements.pour_feuille(c, 1)", "pour_feuille") == [1]
    assert appels_de("from app.modeles.emargements import pour_feuille\npour_feuille(c, 1)", "pour_feuille") == [2]
    assert appels_de("em.lire_signature(c, 1)", "pour_feuille") == []
    assert appels_de("x = pour_feuille", "pour_feuille") == []  # référence sans appel
    assert importe("from fastapi import Request", "fastapi", "starlette")
    assert importe("import starlette.requests", "fastapi", "starlette")
    assert not importe("from app import db", "fastapi", "starlette")


def test_insert_into_emargements_seulement_dans_le_modele():
    assert [nom for nom, source in _sources().items() if insertions(source)] == ["modeles/emargements.py"]


def test_inserer_n_est_appele_que_par_le_service():
    appelants = [nom for nom, source in _sources().items() if appels_inserer(source)]
    assert appelants == ["services/emargement.py"]


def test_signature_png_n_est_lue_que_par_les_deux_lecteurs_nommes():
    lecteurs = {nom: lectures_de_signature(source) for nom, source in _sources().items() if lectures_de_signature(source)}
    assert list(lecteurs) == ["modeles/emargements.py"]
    assert len(lecteurs["modeles/emargements.py"]) == len(LECTEURS_AUTORISES) == 2  # une requête par lecteur
    source = (RACINE / "modeles/emargements.py").read_text(encoding="utf-8")
    assert fonctions_lectrices(source) == LECTEURS_AUTORISES
    for nom in LECTEURS_AUTORISES:
        fonction = next(n for n in ast.walk(ast.parse(source)) if isinstance(n, ast.FunctionDef) and n.name == nom)
        assert LECTURE_SIGNATURE.search(ast.get_source_segment(source, fonction)), nom


def test_pour_feuille_n_est_appelee_que_par_les_routes_d_export():
    appelants = [nom for nom, source in _sources().items() if appels_de(source, "pour_feuille")]
    assert appelants == APPELANTS_DE_POUR_FEUILLE


def test_le_service_n_importe_ni_fastapi_ni_starlette():
    source = (RACINE / "services/emargement.py").read_text(encoding="utf-8")
    assert importe(source, "fastapi", "starlette") == []
