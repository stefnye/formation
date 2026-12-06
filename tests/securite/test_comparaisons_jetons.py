"""Garde (analyse du source) : les jetons ne se comparent jamais avec `==` / `!=` (menace : attaque par mesure du temps)."""

import ast
import inspect
import re
from pathlib import Path

from app.securite import csrf

RACINE = Path(__file__).resolve().parents[2] / "app"
DOSSIERS = ("securite", "routes")
# Noms (variable, attribut, paramètre) désignant un secret ou un jeton comparé. Les hachages argon2
# stockés (`mdp_env_hash`...) n'en font pas partie : leur comparaison est un contrôle d'état
# (compare-and-swap en base), pas une vérification de secret fournie par un client.
MOTIF_JETON = re.compile(r"jeton|token|csrf|cookie|empreinte|secret", re.IGNORECASE)


def _noms(noeud):
    """Tous les identifiants (Name, Attribute) et chaînes d'index présents dans une expression."""
    for sous in ast.walk(noeud):
        if isinstance(sous, ast.Name):
            yield sous.id
        elif isinstance(sous, ast.Attribute):
            yield sous.attr
        elif isinstance(sous, ast.Constant) and isinstance(sous.value, str):
            yield sous.value


def comparaisons_de_jetons(source: str):
    """Numéros de ligne des comparaisons `==` / `!=` dont un opérande porte un nom de jeton."""
    trouvees = []
    for noeud in ast.walk(ast.parse(source)):
        if isinstance(noeud, ast.Compare) and any(isinstance(o, (ast.Eq, ast.NotEq)) for o in noeud.ops):
            operandes = [noeud.left, *noeud.comparators]
            if any(MOTIF_JETON.search(nom) for operande in operandes for nom in _noms(operande)):
                trouvees.append(noeud.lineno)
    return trouvees


def test_detecteur_reconnait_une_comparaison_de_jeton():
    assert comparaisons_de_jetons("if jeton_recu == contexte.csrf:\n    pass\n") == [1]
    assert comparaisons_de_jetons("ok = a.cookie != b\n") == [1]
    assert comparaisons_de_jetons("ok = a.etat == b.etat\n") == []
    assert comparaisons_de_jetons("ok = hmac.compare_digest(jeton, autre)\n") == []


def test_egaux_utilise_compare_digest():
    source = inspect.getsource(csrf.egaux)
    appels = [
        n for n in ast.walk(ast.parse(source)) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
    ]
    assert any(
        a.func.attr == "compare_digest" and isinstance(a.func.value, ast.Name) and a.func.value.id == "hmac"
        for a in appels
    )
    assert not any(isinstance(n, ast.Compare) for n in ast.walk(ast.parse(source)))


def test_aucune_comparaison_de_jeton_par_egalite_dans_securite_et_routes():
    fichiers = [f for d in DOSSIERS for f in sorted((RACINE / d).rglob("*.py"))]
    assert len(fichiers) >= 8  # le parcours n'est pas vide
    fautes = {}
    for fichier in fichiers:
        lignes = comparaisons_de_jetons(fichier.read_text(encoding="utf-8"))
        if lignes:
            fautes[str(fichier.relative_to(RACINE))] = lignes
    assert fautes == {}
