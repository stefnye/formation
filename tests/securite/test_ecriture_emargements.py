"""Garde (analyse du source) : un seul chemin d'écriture et un seul chemin de lecture des signatures (M10, M22)."""

import ast
import re
from pathlib import Path

RACINE = Path(__file__).resolve().parents[2] / "app"
INSERT = re.compile(r"INSERT\s+(OR\s+\w+\s+)?INTO\s+emargements\b", re.IGNORECASE)
LECTURE_SIGNATURE = re.compile(r"\bSELECT\b[^;]*\bsignature_png\b", re.IGNORECASE | re.DOTALL)
# Appel d'`inserer` d'un module `emargements` : `emargements.inserer(...)`.
FICHIERS = sorted(RACINE.rglob("*.py"))


def _sources() -> dict[str, str]:
    fichiers = {str(f.relative_to(RACINE)): f.read_text(encoding="utf-8") for f in FICHIERS}
    assert len(fichiers) >= 20 and "modeles/emargements.py" in fichiers and "services/emargement.py" in fichiers
    return fichiers


def _chaines(source: str) -> list[str]:
    return [n.value for n in ast.walk(ast.parse(source)) if isinstance(n, ast.Constant) and isinstance(n.value, str)]


def insertions(source: str) -> bool:
    return any(INSERT.search(c) for c in _chaines(source))


def lectures_de_signature(source: str) -> list[str]:
    """Chaînes SQL qui sélectionnent `signature_png` (concaténations de chaînes constantes incluses)."""
    return [c for c in _chaines(source) if LECTURE_SIGNATURE.search(c)]


def appels_inserer(source: str) -> list[int]:
    return [
        n.lineno
        for n in ast.walk(ast.parse(source))
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "inserer"
        and isinstance(n.func.value, ast.Name) and n.func.value.id == "emargements"
    ]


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
    assert appels_inserer("emargements.inserer(c, 1)") == [1]
    assert appels_inserer("autre.inserer(c, 1)") == []
    assert importe("from fastapi import Request", "fastapi", "starlette")
    assert importe("import starlette.requests", "fastapi", "starlette")
    assert not importe("from app import db", "fastapi", "starlette")


def test_insert_into_emargements_seulement_dans_le_modele():
    assert [nom for nom, source in _sources().items() if insertions(source)] == ["modeles/emargements.py"]


def test_inserer_n_est_appele_que_par_le_service():
    appelants = [nom for nom, source in _sources().items() if appels_inserer(source)]
    assert appelants == ["services/emargement.py"]


def test_signature_png_n_est_lue_que_par_lire_signature():
    lecteurs = {nom: lectures_de_signature(source) for nom, source in _sources().items() if lectures_de_signature(source)}
    assert list(lecteurs) == ["modeles/emargements.py"]
    assert len(lecteurs["modeles/emargements.py"]) == 1
    source = (RACINE / "modeles/emargements.py").read_text(encoding="utf-8")
    fonction = next(
        n for n in ast.walk(ast.parse(source)) if isinstance(n, ast.FunctionDef) and n.name == "lire_signature"
    )
    assert LECTURE_SIGNATURE.search(ast.get_source_segment(source, fonction))


def test_le_service_n_importe_ni_fastapi_ni_starlette():
    source = (RACINE / "services/emargement.py").read_text(encoding="utf-8")
    assert importe(source, "fastapi", "starlette") == []
