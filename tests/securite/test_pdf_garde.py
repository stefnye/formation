"""Garde (analyse du source) : construction du PDF sans injection de balisage ni ressource externe (M26, M27, F9).

Règles sur tous les fichiers de `app/` :
- `Paragraph(` n'est appelé que dans `pdf._paragraphe`, dont le premier argument est un appel à `escape` ;
- tout `Image(` de ReportLab reçoit un appel `io.BytesIO(...)` (jamais un chemin, une URL ni une variable) ;
- aucune affectation, modification ni `setattr` sur `rl_config` (réglage global, non fiable) ;
- aucun import de `pypdf` (bibliothèque de test seulement).
Limites connues : alias d'un appel (`p = Paragraph; p(...)`), `getattr`, `importlib` ne sont pas suivis ;
l'import de `Paragraph` ou `Image` de ReportLab sous un autre nom est refusé pour cette raison.
Chaque branche du détecteur a un témoin fautif qui ne passe que par elle (test_detecteur_*).
"""

import ast
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parents[2] / "app"
FICHIER_PDF = "services/pdf.py"
FONCTION_PARAGRAPHE = "_paragraphe"
METHODES_MODIFIANTES = {"append", "extend", "insert", "remove", "pop", "clear", "update", "setdefault", "add", "discard"}

P_HORS_AIDE = "paragraph_hors_paragraphe"
P_SANS_ESCAPE = "paragraphe_sans_escape"
I_CHEMIN = "image_chemin"
I_AUTRE = "image_pas_bytesio"
RL_AFFECTATION = "rl_config_affectation"
RL_SETATTR = "rl_config_setattr"
RL_METHODE = "rl_config_methode"
ALIAS = "alias_reportlab"
PYPDF = "import_pypdf"


def _nom_appele(f: ast.AST) -> str | None:
    if isinstance(f, ast.Name):
        return f.id
    if isinstance(f, ast.Attribute):
        return f.attr
    return None


def _morceaux(n: ast.AST) -> list[str]:
    """Composants d'une chaîne `a.b.c[...]` (de gauche à droite), vide si elle ne part pas d'un nom."""
    morceaux: list[str] = []
    while isinstance(n, (ast.Attribute, ast.Subscript)):
        if isinstance(n, ast.Attribute):
            morceaux.append(n.attr)
        n = n.value
    if isinstance(n, ast.Name):
        return [n.id, *reversed(morceaux)]
    return []


class _Analyse(ast.NodeVisitor):
    def __init__(self, chemin: str) -> None:
        self.chemin = chemin
        self.pile: list[str] = []
        self.violations: list[str] = []
        self.appels_paragraph = 0
        self.appels_image = 0

    def visit_FunctionDef(self, n):
        self.pile.append(n.name)
        self.generic_visit(n)
        self.pile.pop()

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_Call(self, n: ast.Call):
        nom = _nom_appele(n.func)
        if nom == "Paragraph":
            self.appels_paragraph += 1
            if not (self.chemin == FICHIER_PDF and self.pile and self.pile[-1] == FONCTION_PARAGRAPHE):
                self.violations.append(P_HORS_AIDE)
            premier = n.args[0] if n.args else None
            if not (isinstance(premier, ast.Call) and _nom_appele(premier.func) == "escape"):
                self.violations.append(P_SANS_ESCAPE)
        elif nom == "Image":
            self.appels_image += 1
            premier = n.args[0] if n.args else next((k.value for k in n.keywords if k.arg in ("filename", "file")), None)
            if isinstance(premier, ast.Constant):
                self.violations.append(I_CHEMIN)
            elif not (isinstance(premier, ast.Call) and _nom_appele(premier.func) == "BytesIO"):
                self.violations.append(I_AUTRE)
        elif nom == "setattr" and n.args and "rl_config" in _morceaux(n.args[0]):
            self.violations.append(RL_SETATTR)
        if isinstance(n.func, ast.Attribute) and n.func.attr in METHODES_MODIFIANTES:
            chemin = _morceaux(n.func.value)
            if "rl_config" in chemin[:-1]:  # `rl_config.x.append(...)` : au moins un attribut après `rl_config`
                self.violations.append(RL_METHODE)
        self.generic_visit(n)

    def _cibles(self, cibles):
        for c in cibles:
            for sous in ast.walk(c):
                if "rl_config" in _morceaux(sous) and isinstance(sous, (ast.Attribute, ast.Subscript)):
                    self.violations.append(RL_AFFECTATION)
                    return

    def visit_Assign(self, n):
        self._cibles(n.targets)
        self.generic_visit(n)

    def visit_AugAssign(self, n):
        self._cibles([n.target])
        self.generic_visit(n)

    def visit_AnnAssign(self, n):
        self._cibles([n.target])
        self.generic_visit(n)

    def visit_Import(self, n):
        if any(a.name.split(".")[0] == "pypdf" for a in n.names):
            self.violations.append(PYPDF)

    def visit_ImportFrom(self, n):
        module = n.module or ""
        if module.split(".")[0] == "pypdf":
            self.violations.append(PYPDF)
        if module.split(".")[0] == "reportlab" and any(
            a.name in ("Paragraph", "Image") and a.asname not in (None, a.name) for a in n.names
        ):
            self.violations.append(ALIAS)


def analyser(source: str, chemin: str) -> _Analyse:
    analyse = _Analyse(chemin)
    analyse.visit(ast.parse(source))
    return analyse


def violations(source: str, chemin: str = "services/autre.py") -> set[str]:
    return set(analyser(source, chemin).violations)


# --- le code réel --------------------------------------------------------------------------------


def _fichiers() -> dict[str, str]:
    fichiers = {str(f.relative_to(RACINE)): f.read_text(encoding="utf-8") for f in sorted(RACINE.rglob("*.py"))}
    assert len(fichiers) >= 20 and FICHIER_PDF in fichiers  # le parcours ne passe pas à vide
    return fichiers


def test_app_ne_construit_le_pdf_que_par_les_points_gardes():
    fichiers = _fichiers()
    fautifs = {chemin: sorted(violations(source, chemin)) for chemin, source in fichiers.items() if violations(source, chemin)}
    assert fautifs == {}


def test_la_garde_voit_les_appels_du_module_pdf():
    """Le détecteur n'est pas aveugle : il compte les appels réels (un nom changé les ferait disparaître)."""
    analyse = analyser(_fichiers()[FICHIER_PDF], FICHIER_PDF)
    assert analyse.appels_paragraph == 1  # dans `_paragraphe`, seul point d'entrée
    assert analyse.appels_image == 2 and analyse.violations == []  # signature, puis image d'en-tête (`_image_dans_cadre`)


def test_aucun_autre_fichier_n_appelle_paragraph_ni_image_reportlab():
    for chemin, source in _fichiers().items():
        if chemin != FICHIER_PDF:
            analyse = analyser(source, chemin)
            assert analyse.appels_paragraph == 0, chemin
            assert analyse.appels_image == 0, chemin


FICHIER_PDF_EVALUATION = "services/pdf_evaluation.py"


def appelle_paragraph_ou_image(source: str, chemin: str) -> bool:
    analyse = analyser(source, chemin)
    return analyse.appels_paragraph + analyse.appels_image > 0


def test_le_pdf_d_evaluation_n_appelle_ni_paragraph_ni_image():
    """Le texte libre de l'évaluation n'entre dans le PDF que par `pdf._paragraphe` (M40)."""
    source = _fichiers()[FICHIER_PDF_EVALUATION]
    assert not appelle_paragraph_ou_image(source, FICHIER_PDF_EVALUATION)
    assert "pdf._paragraphe(" in source  # témoin : le module imprime bien du texte


@pytest.mark.parametrize("source", ["Paragraph(escape(t), s)", "p.Paragraph(t, s)", "Image(io.BytesIO(b))"])
def test_detecteur_pdf_d_evaluation_temoin_fautif(source):
    assert appelle_paragraph_ou_image(source, FICHIER_PDF_EVALUATION)


def test_detecteur_pdf_d_evaluation_temoin_sain():
    assert not appelle_paragraph_ou_image("pdf._paragraphe(t, s)\nTable([[a]])", FICHIER_PDF_EVALUATION)


# --- détecteur : un témoin fautif par branche, un témoin sain -----------------------------------------


AIDE_SAINE = "def _paragraphe(texte, style):\n    return Paragraph(escape(texte), style)\n"


def test_detecteur_temoin_sain():
    assert violations(AIDE_SAINE, FICHIER_PDF) == set()
    assert violations("import io\nImage(io.BytesIO(octets), width=1, height=1)") == set()
    assert violations("from PIL import Image as ImagePIL\nImagePIL.open(x)\nImage(BytesIO(b))") == set()
    assert violations("from reportlab import rl_config\nx = rl_config.trustedSchemes\nprint(rl_config.invariant)") == set()
    assert violations("import reportlab.platypus as p\np.Image(io.BytesIO(b), width=1)") == set()
    assert violations("import pypdfx\nfrom pypdf2x import y") == set()


def test_detecteur_paragraph_hors_de_l_aide_dans_un_autre_fichier():
    # Appel correct (escape) : seule la branche « hors de l'aide » peut le refuser.
    assert violations("Paragraph(escape(nom), style)", "services/autre.py") == {P_HORS_AIDE}
    assert violations("p.Paragraph(escape(nom), style)", "services/autre.py") == {P_HORS_AIDE}


def test_detecteur_paragraph_dans_une_autre_fonction_du_module_pdf():
    assert violations("def autre():\n    return Paragraph(escape(t), s)\n", FICHIER_PDF) == {P_HORS_AIDE}
    assert violations("Paragraph(escape(t), s)", FICHIER_PDF) == {P_HORS_AIDE}  # niveau module : aucune fonction


def test_detecteur_paragraph_dans_une_fonction_du_meme_nom_d_un_autre_fichier():
    assert violations(AIDE_SAINE, "services/autre.py") == {P_HORS_AIDE}


def test_detecteur_paragraphe_sans_escape():
    assert violations("def _paragraphe(texte, style):\n    return Paragraph(texte, style)\n", FICHIER_PDF) == {P_SANS_ESCAPE}
    assert violations("def _paragraphe(texte, style):\n    return Paragraph(str(texte), style)\n", FICHIER_PDF) == {P_SANS_ESCAPE}
    assert violations("def _paragraphe(texte, style):\n    return Paragraph(text=escape(texte), style=style)\n", FICHIER_PDF) == {P_SANS_ESCAPE}


def test_detecteur_image_par_chemin():
    assert violations('Image("/chemin/signature.png", width=1)') == {I_CHEMIN}
    assert violations('Image(filename="/chemin.png")') == {I_CHEMIN}


def test_detecteur_image_par_variable_ou_autre_appel():
    assert violations("Image(chemin, width=1)") == {I_AUTRE}
    assert violations("Image(open(chemin, 'rb'))") == {I_AUTRE}
    assert violations("Image(width=1, height=1)") == {I_AUTRE}  # aucun argument source


def test_detecteur_rl_config_affectation():
    assert violations("rl_config.trustedSchemes = []") == {RL_AFFECTATION}
    assert violations("reportlab.rl_config.invariant = 0") == {RL_AFFECTATION}
    assert violations("from reportlab import rl_config\nrl_config.verbose += 1") == {RL_AFFECTATION}
    assert violations("rl_config.trustedHosts: list = []") == {RL_AFFECTATION}
    assert violations("rl_config.__dict__['x'] = 1") == {RL_AFFECTATION}
    assert violations("rl_config['trustedSchemes'] = []") == {RL_AFFECTATION}  # indexation directe : branche Subscript


def test_detecteur_rl_config_setattr():
    assert violations("setattr(rl_config, 'trustedSchemes', [])") == {RL_SETATTR}


def test_detecteur_rl_config_methode_modifiante():
    assert violations("rl_config.trustedSchemes.append('file')") == {RL_METHODE}
    assert violations("reportlab.rl_config.trustedHosts.update(x)") == {RL_METHODE}


def test_detecteur_import_pypdf():
    assert violations("import pypdf") == {PYPDF}
    assert violations("import pypdf.generic as g") == {PYPDF}
    assert violations("from pypdf import PdfReader") == {PYPDF}
    assert violations("from pypdf.generic import NameObject") == {PYPDF}


def test_detecteur_alias_reportlab():
    assert violations("from reportlab.platypus import Paragraph as P") == {ALIAS}
    assert violations("from reportlab.platypus import Image as Img, Table") == {ALIAS}
    assert violations("from reportlab.platypus import Paragraph as Paragraph") == set()  # même nom : pas un alias


@pytest.mark.parametrize(
    "source",
    ["x = 1", "def f():\n    return Paragraph", "print(rl_config)", "Image.open(chemin)", "PIL.Image.new('L', (1, 1))"],
)
def test_detecteur_pas_de_faux_positif_sur_du_code_voisin(source):
    assert violations(source) == set()
