"""Garde (analyse du source) : aucun aléa non cryptographique, aucun jeton trop court dans `app/`."""

import ast
from pathlib import Path

RACINE = Path(__file__).resolve().parents[2] / "app"
TOKENS = {"token_hex", "token_urlsafe", "token_bytes"}
OCTETS_MINIMUM = 16  # 128 bits


def violations(source: str) -> list[str]:
    trouvees = []
    for noeud in ast.walk(ast.parse(source)):
        if isinstance(noeud, ast.Import):
            trouvees += [f"import {a.name}" for a in noeud.names if a.name.split(".")[0] == "random"]
        elif isinstance(noeud, ast.ImportFrom):
            if (noeud.module or "").split(".")[0] == "random":
                trouvees.append("from random")
            if noeud.module == "uuid" and any(a.name == "uuid1" for a in noeud.names):
                trouvees.append("from uuid import uuid1")
        elif isinstance(noeud, ast.Call):
            f = noeud.func
            nom = f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else None
            if nom == "uuid1":
                trouvees.append("uuid1")
            elif nom in TOKENS:
                argument = noeud.args[0] if noeud.args else next((k.value for k in noeud.keywords), None)
                if argument is None:
                    continue  # taille par défaut de la bibliothèque (32 octets)
                if not (isinstance(argument, ast.Constant) and isinstance(argument.value, int)):
                    trouvees.append(f"{nom} avec taille non constante")
                elif argument.value < OCTETS_MINIMUM:
                    trouvees.append(f"{nom}({argument.value})")
    return trouvees


def test_le_detecteur_reconnait_les_violations():
    assert violations("import random")
    assert violations("import random as r")
    assert violations("from random import choice")
    assert violations("import uuid\nuuid.uuid1()")
    assert violations("from uuid import uuid1")
    assert violations("import secrets\nsecrets.token_hex(15)")
    assert violations("import secrets\nsecrets.token_urlsafe(8)")
    assert violations("from secrets import token_bytes\ntoken_bytes(nbytes=4)")
    assert violations("import secrets\nsecrets.token_urlsafe(n)")


def test_le_detecteur_accepte_les_usages_corrects():
    assert violations("import secrets\nsecrets.token_urlsafe(32)") == []
    assert violations("import secrets\nsecrets.token_hex(16)") == []
    assert violations("import secrets\nsecrets.token_urlsafe()") == []
    assert violations("import uuid\nuuid.uuid4()") == []


def test_aucun_alea_faible_dans_l_application():
    fichiers = sorted(RACINE.rglob("*.py"))
    assert fichiers, "aucun fichier parcouru : la garde passerait à vide"
    assert any(f.name == "qr.py" for f in fichiers)
    fautes = {str(f.relative_to(RACINE)): v for f in fichiers if (v := violations(f.read_text(encoding="utf-8")))}
    assert fautes == {}
