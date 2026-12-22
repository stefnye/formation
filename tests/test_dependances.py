"""Versions figées des dépendances (M6) : forme, couverture de pyproject.toml, dérive."""
import re
import tomllib
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parent.parent
FICHIER = RACINE / "contraintes.txt"
PYPROJECT = RACINE / "pyproject.toml"

LIGNE_EXACTE = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)==([0-9][A-Za-z0-9.!+_-]*)$")
EMPREINTE = re.compile(r"^--hash=sha256:[0-9a-f]{64}$")


def norm(nom):
    return re.sub(r"[-_.]+", "-", nom).lower()


def lire(texte):
    """Retourne ({nom: version}, [erreurs de forme]) ; les lignes se terminant par « \\ » se prolongent."""
    versions, erreurs = {}, []
    courant = None
    for brut in texte.splitlines():
        ligne = brut.strip()
        if not ligne or ligne.startswith("#"):
            continue
        suite = ligne.endswith("\\")
        ligne = ligne.rstrip("\\").strip()
        if ligne.startswith("--hash="):
            if courant is None or not EMPREINTE.match(ligne):
                erreurs.append(f"empreinte invalide : {ligne[:40]}")
            else:
                versions[courant][1] += 1
        else:
            m = LIGNE_EXACTE.match(ligne)
            if not m:
                erreurs.append(f"ligne sans version exacte : {ligne}")
                courant = None
            else:
                courant = norm(m.group(1))
                if courant in versions:
                    erreurs.append(f"doublon : {courant}")
                versions[courant] = [m.group(2), 0]
        if not suite:
            courant = None
    for nom, (_, n) in versions.items():
        if n == 0:
            erreurs.append(f"aucune empreinte : {nom}")
    return {k: v[0] for k, v in versions.items()}, erreurs


def declarees(texte_pyproject):
    projet = tomllib.loads(texte_pyproject)["project"]
    toutes = list(projet["dependencies"])
    for extra in projet.get("optional-dependencies", {}).values():
        toutes += extra
    return {norm(re.split(r"[<>=!~\[; ]", d, maxsplit=1)[0]) for d in toutes}


def manquantes(texte_pyproject, versions):
    return sorted(declarees(texte_pyproject) - set(versions))


def derives(versions):
    """Paquets dont la version installée diffère du fichier (ou absents)."""
    ecarts = []
    for nom, voulue in versions.items():
        try:
            installee = version(nom)
        except PackageNotFoundError:
            ecarts.append(f"{nom} absent")
            continue
        if installee != voulue:
            ecarts.append(f"{nom} {installee} != {voulue}")
    return ecarts


@pytest.fixture(scope="module")
def contenu():
    assert FICHIER.is_file()
    return FICHIER.read_text(encoding="utf-8")


def test_forme_versions_exactes_et_empreintes(contenu):
    versions, erreurs = lire(contenu)
    assert len(versions) > 20
    assert erreurs == []


def test_pyproject_couvert(contenu):
    versions, _ = lire(contenu)
    assert len(declarees(PYPROJECT.read_text(encoding="utf-8"))) >= 8
    assert manquantes(PYPROJECT.read_text(encoding="utf-8"), versions) == []


def test_versions_installees_conformes(contenu):
    versions, _ = lire(contenu)
    assert derives(versions) == []


# --- Témoins fautifs : chaque contrôle doit échouer sur un fichier fautif connu ---

H = "    --hash=sha256:" + "a" * 64
BON = f"fastapi==1.0 \\\n{H}\n"


def test_temoin_temoin_sain():
    versions, erreurs = lire(BON)
    assert versions == {"fastapi": "1.0"} and erreurs == []


@pytest.mark.parametrize("fautif", [
    f"fastapi>=1.0 \\\n{H}\n",
    f"fastapi~=1.0 \\\n{H}\n",
    f"fastapi \\\n{H}\n",
    f"fastapi==1.* \\\n{H}\n",
    "fastapi==1.0\n",
    "fastapi==1.0 \\\n    --hash=sha256:abc\n",
    BON + BON,
])
def test_temoin_forme_fautive(fautif):
    assert lire(fautif)[1] != []


def test_temoin_dependance_manquante():
    py = '[project]\nname="x"\ndependencies=["fastapi>=0.1","Jinja2>=3"]\n[project.optional-dependencies]\ntest=["pytest>=8"]\n'
    assert manquantes(py, {"fastapi": "1", "jinja2": "3"}) == ["pytest"]
    assert manquantes(py, {"fastapi": "1", "jinja2": "3", "pytest": "8"}) == []


def test_temoin_derive_de_version():
    assert derives({"pytest": "0.0.1"}) != []
    assert derives({"paquet-inexistant-m6": "1"}) != []
    assert derives({"pytest": version("pytest")}) == []
