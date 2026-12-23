"""Versions figées des dépendances (M6, M6b, M6d) : forme, couverture de pyproject.toml, spécificateurs,
dérive, fermeture des dépendances, séparation entre exécution et tests."""
import re
import tomllib
from importlib.metadata import PackageNotFoundError, requires, version
from itertools import pairwise
from pathlib import Path

import pytest
from packaging.requirements import Requirement

RACINE = Path(__file__).resolve().parent.parent
FICHIER = RACINE / "contraintes.txt"
FICHIER_TEST = RACINE / "contraintes-test.txt"
PYPROJECT = RACINE / "pyproject.toml"

LIGNE_EXACTE = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)==([0-9][A-Za-z0-9.!+_-]*)$")
EMPREINTE = re.compile(r"^--hash=sha256:[0-9a-f]{64}$")


def norm(nom):
    return re.sub(r"[-_.]+", "-", nom).lower()


def lire(texte, inclusion=None):
    """Retourne ({nom: version}, [erreurs de forme]) ; les lignes se terminant par « \\ » se prolongent.

    La seule option admise est « -r <inclusion> », une fois ; elle est exigée si inclusion est donnée.
    """
    versions, erreurs = {}, []
    inclusions = 0
    courant = None
    for brut in texte.splitlines():
        ligne = brut.strip()
        if not ligne or ligne.startswith("#"):
            continue
        suite = ligne.endswith("\\")
        ligne = ligne.rstrip("\\").strip()
        if inclusion and ligne == f"-r {inclusion}" and not suite:
            inclusions += 1
            courant = None
        elif ligne.startswith("--hash="):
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
    if inclusion and inclusions != 1:
        erreurs.append(f"« -r {inclusion} » attendu une fois, trouvé {inclusions}")
    for nom, (_, n) in versions.items():
        if n == 0:
            erreurs.append(f"aucune empreinte : {nom}")
    return {k: v[0] for k, v in versions.items()}, erreurs


def fusionner(texte_execution, texte_test):
    """({nom: version} des deux fichiers, erreurs) ; un paquet listé deux fois est une erreur."""
    execution, erreurs_execution = lire(texte_execution)
    test, erreurs_test = lire(texte_test, inclusion=FICHIER.name)
    doublons = [f"doublon entre les deux fichiers : {n}" for n in sorted(set(execution) & set(test))]
    return {**execution, **test}, erreurs_execution + erreurs_test + doublons


def declarations(texte_pyproject, avec_extras):
    projet = tomllib.loads(texte_pyproject)["project"]
    toutes = list(projet["dependencies"])
    if avec_extras:
        for extra in projet.get("optional-dependencies", {}).values():
            toutes += extra
    return toutes


def declarees(texte_pyproject, avec_extras=True):
    return {norm(Requirement(d).name) for d in declarations(texte_pyproject, avec_extras)}


def manquantes(texte_pyproject, versions, avec_extras=True):
    return sorted(declarees(texte_pyproject, avec_extras) - set(versions))


def insatisfaites(texte_pyproject, versions, avec_extras=True):
    """Déclarations de pyproject.toml dont la version figée manque ou sort du spécificateur."""
    ecarts = []
    for texte in declarations(texte_pyproject, avec_extras):
        e = Requirement(texte)
        figee = versions.get(norm(e.name))
        if figee is None:
            ecarts.append(f"{e} : absent")
        elif not e.specifier.contains(figee):
            ecarts.append(f"{e} : version figée {figee}")
    return ecarts


def actives(exigences, extras=()):
    """Exigences dont le marqueur est vrai ici, sans extra ou avec les extras demandés."""
    retenues = []
    for texte in exigences or []:
        e = Requirement(texte)
        if e.marker is None or any(e.marker.evaluate({"extra": x}) for x in ("", *extras)):
            retenues.append(e)
    return retenues


def parcourir(racines, exigences_de=requires):
    """Suit les Requires-Dist installés depuis racines [(nom, extras)] : liens (parent, enfant)."""
    a_voir = [(norm(nom), frozenset(extras)) for nom, extras in racines]
    vus, liens = set(), set()
    while a_voir:
        courant = a_voir.pop()
        if courant in vus:
            continue
        vus.add(courant)
        nom, extras = courant
        try:
            exigences = exigences_de(nom)
        except PackageNotFoundError:
            liens.add((nom, "(non installé)"))
            continue
        for e in actives(exigences, extras):
            liens.add((nom, norm(e.name)))
            a_voir.append((norm(e.name), frozenset(e.extras)))
    return liens


def manques_de_fermeture(versions, exigences_de=requires):
    """Dépendances (directes ou indirectes) d'un paquet listé qui ne sont pas listées."""
    liens = parcourir([(nom, ()) for nom in versions], exigences_de)
    return sorted(f"{parent} -> {enfant}" for parent, enfant in liens if enfant not in versions)


def superflus(texte_pyproject, versions, exigences_de=requires):
    """Paquets listés que les dépendances d'exécution de pyproject.toml n'exigent pas."""
    racines = [(Requirement(d).name, Requirement(d).extras)
               for d in declarations(texte_pyproject, avec_extras=False)]
    atteints = {norm(nom) for nom, _ in racines}
    atteints |= {enfant for _, enfant in parcourir(racines, exigences_de)}
    return sorted(set(versions) - atteints)


def commandes_audit(texte):
    """Fichiers nommés par -r dans chaque commande pip-audit écrite en commentaire.

    Les lignes de commentaire se terminant par « \\ » se prolongent.
    """
    commandes, courante = [], None
    for brut in texte.splitlines():
        ligne = brut.strip()
        contenu = ligne.lstrip("#").strip() if ligne.startswith("#") else ""
        if courante is None:
            if not contenu.startswith("pip-audit -"):
                continue
            courante = ""
        courante += " " + contenu.rstrip("\\")
        if not contenu.endswith("\\"):
            commandes.append(courante.split())
            courante = None
    if courante is not None:
        commandes.append(courante.split())
    return [[fichier for option, fichier in pairwise(mots) if option == "-r"]
            for mots in commandes]


AUDIT_COMPLET = [[FICHIER.name, FICHIER_TEST.name]]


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


@pytest.fixture(scope="module")
def contenu_test():
    assert FICHIER_TEST.is_file()
    return FICHIER_TEST.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def pyproject():
    return PYPROJECT.read_text(encoding="utf-8")


def test_forme_versions_exactes_et_empreintes(contenu):
    versions, erreurs = lire(contenu)
    assert len(versions) > 20
    assert erreurs == []


def test_forme_du_fichier_de_test(contenu, contenu_test):
    test, _ = lire(contenu_test, inclusion=FICHIER.name)
    assert len(test) > 8
    assert fusionner(contenu, contenu_test)[1] == []


def test_pyproject_couvert(contenu, contenu_test, pyproject):
    execution, _ = lire(contenu)
    tout, _ = fusionner(contenu, contenu_test)
    assert len(declarees(pyproject, avec_extras=False)) >= 8
    assert len(declarees(pyproject)) >= 12
    assert manquantes(pyproject, execution, avec_extras=False) == []
    assert manquantes(pyproject, tout) == []


def test_specificateurs_satisfaits_par_les_versions_figees(contenu, contenu_test, pyproject):
    execution, _ = lire(contenu)
    tout, _ = fusionner(contenu, contenu_test)
    assert len(declarations(pyproject, avec_extras=False)) >= 8
    assert len(declarations(pyproject, avec_extras=True)) >= 12
    assert insatisfaites(pyproject, execution, avec_extras=False) == []
    assert insatisfaites(pyproject, tout) == []


def test_versions_installees_conformes(contenu, contenu_test):
    versions, _ = fusionner(contenu, contenu_test)
    assert derives(versions) == []


def test_fermeture_des_dependances_d_execution(contenu):
    versions, _ = lire(contenu)
    assert len(parcourir([(nom, ()) for nom in versions])) > 20
    assert manques_de_fermeture(versions) == []


def test_fermeture_des_dependances_de_test(contenu, contenu_test):
    versions, _ = fusionner(contenu, contenu_test)
    assert ("pytest", "pluggy") in parcourir([(nom, ()) for nom in versions])
    assert manques_de_fermeture(versions) == []


def test_aucun_paquet_de_test_dans_l_execution(contenu, contenu_test, pyproject):
    execution, _ = lire(contenu)
    test, _ = lire(contenu_test, inclusion=FICHIER.name)
    assert {"pytest", "httpx", "playwright", "pypdf"} <= set(test)
    assert {"pytest", "httpx", "playwright", "pypdf"}.isdisjoint(execution)
    assert superflus(pyproject, execution) == []


def test_commande_d_audit_nomme_les_deux_fichiers(contenu, contenu_test):
    # pip-audit ne suit pas la ligne « -r » : un seul fichier nommé n'audite pas l'ensemble.
    assert commandes_audit(contenu) == AUDIT_COMPLET
    assert commandes_audit(contenu_test) == AUDIT_COMPLET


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


PY_SPECIFICATEURS = ('[project]\nname="x"\ndependencies=["Jinja2>=3,<4"]\n'
                    '[project.optional-dependencies]\ntest=["pypdf~=7.2"]\nnavigateur=["playwright>=1.63"]\n')
VERSIONS_SAINES = {"jinja2": "3.1.6", "pypdf": "7.3.0", "playwright": "1.63.0"}


def test_temoin_specificateurs_sains():
    assert insatisfaites(PY_SPECIFICATEURS, VERSIONS_SAINES) == []


@pytest.mark.parametrize("nom,version_figee,attendu", [
    ("jinja2", "4.0", ["Jinja2<4,>=3 : version figée 4.0"]),           # dépendance d'exécution
    ("pypdf", "6.21.0", ["pypdf~=7.2 : version figée 6.21.0"]),        # premier extra
    ("playwright", "1.62.0", ["playwright>=1.63 : version figée 1.62.0"]),  # extra suivant
])
def test_temoin_specificateur_incompatible(nom, version_figee, attendu):
    assert insatisfaites(PY_SPECIFICATEURS, {**VERSIONS_SAINES, nom: version_figee}) == attendu


@pytest.mark.parametrize("nom,attendu", [
    ("jinja2", ["Jinja2<4,>=3 : absent"]),
    ("pypdf", ["pypdf~=7.2 : absent"]),
])
def test_temoin_specificateur_dependance_absente(nom, attendu):
    versions = {k: v for k, v in VERSIONS_SAINES.items() if k != nom}
    assert insatisfaites(PY_SPECIFICATEURS, versions) == attendu


def test_temoin_derive_de_version():
    assert derives({"pytest": "0.0.1"}) != []
    assert derives({"paquet-inexistant-m6": "1"}) != []
    assert derives({"pytest": version("pytest")}) == []


def test_temoin_derive_et_doublon_entre_fichiers():
    execution = BON
    sain = f"-r contraintes.txt\npytest==2.0 \\\n{H}\n"
    assert fusionner(execution, sain) == ({"fastapi": "1.0", "pytest": "2.0"}, [])
    assert fusionner(execution, sain + BON)[1] == ["doublon entre les deux fichiers : fastapi"]


def test_temoin_inclusion_acceptee():
    assert lire(f"-r contraintes.txt\n{BON}", inclusion="contraintes.txt") == ({"fastapi": "1.0"}, [])


@pytest.mark.parametrize("option", [
    "-r autre.txt",
    "-c contraintes.txt",
    "-e .",
    "--index-url https://exemple.invalid/simple",
    "--extra-index-url https://exemple.invalid/simple",
    "--trusted-host exemple.invalid",
    "--no-binary :all:",
])
def test_temoin_autre_option_refusee(option):
    assert lire(f"-r contraintes.txt\n{option}\n{BON}", inclusion="contraintes.txt")[1] != []


@pytest.mark.parametrize("texte", [
    BON,  # inclusion absente
    f"-r contraintes.txt\n-r contraintes.txt\n{BON}",
    # Le témoin « -r » doit être seul fautif : sinon le compte ou la ligne suivante suffit à refuser.
    f"-r contraintes.txt --no-binary :all:\n{BON}",
    f"-r contraintes.txt \\\n{BON}",
])
def test_temoin_inclusion_fautive(texte):
    assert lire(texte, inclusion="contraintes.txt")[1] != []


def test_temoin_inclusion_refusee_dans_le_fichier_d_execution():
    assert lire(f"-r contraintes.txt\n{BON}")[1] != []


def exigences_factices(graphe):
    def exigences_de(nom):
        if nom not in graphe:
            raise PackageNotFoundError(nom)
        return graphe[nom]
    return exigences_de


GRAPHE = {
    "a": ["B_x>=1", 'c; python_version < "3"', 'd; extra == "essai"'],
    "b-x": None,
    "e": ["f[essai]"],
    "f": ['g; extra == "essai"'],
    "g": [],
}


def test_temoin_fermeture_saine():
    # Marqueur faux et extra non demandé ignorés ; nom normalisé ; extra demandé suivi.
    exigences_de = exigences_factices(GRAPHE)
    assert manques_de_fermeture({"a": "1", "b-x": "1"}, exigences_de) == []
    assert manques_de_fermeture({"e": "1", "f": "1", "g": "1"}, exigences_de) == []


@pytest.mark.parametrize("versions,attendu", [
    ({"a": "1"}, ["a -> b-x"]),                      # dépendance directe absente
    ({"e": "1", "f": "1"}, ["f -> g"]),              # extra demandé par une exigence
    ({"absent": "1"}, ["absent -> (non installé)"]),
])
def test_temoin_fermeture_fautive(versions, attendu):
    assert manques_de_fermeture(versions, exigences_factices(GRAPHE)) == attendu


def test_temoin_paquet_superflu():
    py = ('[project]\nname="x"\ndependencies=["a","e>=1"]\n'
          '[project.optional-dependencies]\ntest=["t"]\n')
    exigences_de = exigences_factices({**GRAPHE, "t": []})
    sain = dict.fromkeys(["a", "b-x", "e", "f", "g"], "1")
    assert superflus(py, sain, exigences_de) == []
    assert superflus(py, {**sain, "t": "1"}, exigences_de) == ["t"]


def test_temoin_extra_demande_par_pyproject():
    py = '[project]\nname="x"\ndependencies=["f[essai]"]\n'
    assert superflus(py, {"f": "1", "g": "1"}, exigences_factices(GRAPHE)) == []


AUDIT_SAIN = ("#   pip-audit --require-hashes -r contraintes.txt \\\n"
              "#       -r contraintes-test.txt --ignore-vuln X\n"
              "# pip-audit ne suit pas la ligne -r : les deux fichiers sont nommés.\n")


def test_temoin_commande_d_audit_saine():
    assert commandes_audit(AUDIT_SAIN) == AUDIT_COMPLET


@pytest.mark.parametrize("fautif", [
    "#   pip-audit --require-hashes -r contraintes-test.txt\n",
    "#   pip-audit --require-hashes -r contraintes.txt\n",
    # La suite de la commande n'est pas prolongée : le second fichier n'en fait pas partie.
    "#   pip-audit -r contraintes.txt\n#       -r contraintes-test.txt\n",
    # Une seconde commande partielle ne doit pas être masquée par une première complète.
    AUDIT_SAIN + "#   pip-audit -r contraintes-test.txt\n",
    "# aucune commande\n",
])
def test_temoin_commande_d_audit_fautive(fautif):
    assert commandes_audit(fautif) != AUDIT_COMPLET
