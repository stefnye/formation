"""Garde (analyse du source) : images d'en-tête (logo, cachet) : lecteurs de `png`, envoi de fichier, Pillow (M31, F25 à F27, F33).

Règles sur tous les fichiers de `app/` :
(a) la colonne `png` de `images_entete` n'est lue (`SELECT`, `RETURNING`) que dans `lire_png` de
    `modeles/images_entete.py` ; le nom de la table n'apparaît ailleurs que dans ce modèle et dans `db.py` (schéma) ;
(b) `lire_png` n'est référencée que par `routes/parametres.py` et `routes/exports.py` (appel, import, alias, `getattr`) ;
(c) aucun attribut `.filename`, `.content_type`, `.headers` ni `.raw_headers` dans `app/routes/` (nom et type déclarés
    par le client ne sont jamais lus ; aucun en-tête écrit en octets bruts, M1b) ; pas non plus de `getattr(…, "filename")` ;
(d) dans `services/images_entete.py`, tout `Image.open` porte `formats=["PNG", "JPEG"]` littéral ; le module reste pur
    (aucun import de base, de réseau ni de système de fichiers, aucun `open(`) ;
(e) aucune affectation de `Image.MAX_IMAGE_PIXELS`, `ImageFile.LOAD_TRUNCATED_IMAGES` ni `PngImagePlugin.MAX_TEXT_*`
    hors de `services/signatures.py`.
(f) (X5b) `getexif`, `exif_transpose`, `_getexif` et `_getmp` n'apparaissent nulle part dans `app/` : ni nom, ni attribut,
    ni import (`from … import`), ni chaîne passée à `getattr` : Pillow journalise en DEBUG la valeur des étiquettes EXIF
    qu'ils lisent (modèle d'appareil, GPS) ; l'orientation est lue par `images_entete._orientation` seule.
(g) (X6) `UploadFile` n'apparaît que dans `app/routes/` : ni nom (annotation comprise), ni attribut, ni import, ni chaîne
    (annotation différée) ailleurs ; un fichier envoyé ne sort pas des routes en passant dans un service.
(i) (M1b) `ImageMath` de Pillow (CVE-2026-137940, risque accepté tant qu'il est inatteignable) n'apparaît nulle part
    dans `app/` : ni nom, ni attribut, ni import (module ou nom), ni chaîne passée à `getattr` ou `import_module`.
(h) (X6) liste EXACTE des appelants de `lire_png` : `routes/parametres.py` (route 45) et `routes/exports.py` (X6) l'appellent
    tous deux ; aucun autre fichier de `app/` ne l'appelle (la règle (b) interdit déjà de la référencer ailleurs).
Limites connues : une requête SQL construite par concaténation de morceaux ne contient plus le motif entier (les
requêtes sont des constantes, garde M6) ; un alias d'un appel (`f = lire_png`) est vu par le nom, pas suivi.
Chaque branche du détecteur a un témoin fautif qui ne passe que par elle (test_detecteur_*), et un témoin sain.
"""

import ast
import re
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parents[2] / "app"
MODELE = "modeles/images_entete.py"
SERVICE = "services/images_entete.py"
SIGNATURES = "services/signatures.py"
FONCTION_LECTURE = "lire_png"
FICHIERS_DE_LA_TABLE = {MODELE, "db.py"}
FICHIERS_LECTEURS = {"routes/parametres.py", "routes/exports.py"}
ATTRIBUTS_UPLOAD = {"filename", "content_type", "headers", "raw_headers"}
REGLAGES_PILLOW = {"MAX_IMAGE_PIXELS", "LOAD_TRUNCATED_IMAGES"}
MODULES_INTERDITS_AU_SERVICE = {"sqlite3", "os", "pathlib", "shutil", "socket", "urllib", "http", "requests", "httpx",
                                "fastapi", "starlette", "app"}

LECTURE_PNG = re.compile(r"\bSELECT\b[^;]*\bpng\b", re.IGNORECASE | re.DOTALL)
RETOUR_PNG = re.compile(r"\bRETURNING\b[^;]*(\bpng\b|\*)", re.IGNORECASE | re.DOTALL)
COMPTE_ETOILE = re.compile(r"\(\s*\*\s*\)")
SELECT_ETOILE_TABLE = re.compile(r"\bSELECT\b[^;]*\*[^;]*\bimages_entete\b", re.IGNORECASE | re.DOTALL)
TABLE = re.compile(r"\bimages_entete\b")

LECTURE_HORS_LECTEUR = "select_png_hors_lire_png"
RETOUR_HORS_LECTEUR = "returning_png_hors_lire_png"
TABLE_HORS_MODELE = "table_hors_modele"
LECTEUR_HORS_ROUTES = "lire_png_hors_routes_autorisees"
ATTRIBUT_UPLOAD = "attribut_d_upload_dans_routes"
GETATTR_UPLOAD = "getattr_d_upload_dans_routes"
OPEN_SANS_FORMATS = "image_open_sans_formats"
OPEN_FORMATS_AUTRES = "image_open_formats_non_litteraux"
OPEN_IMPORTE = "open_importe_de_pil"
SERVICE_IMPURE_IMPORT = "service_import_interdit"
SERVICE_IMPURE_OPEN = "service_open_fichier"
REGLAGE_AFFECTE = "reglage_global_de_pillow_affecte"
REGLAGE_SETATTR = "reglage_global_de_pillow_setattr"
EXIF_INTERDIT = "lecture_exif_de_pillow_interdite"
UPLOAD_HORS_ROUTES = "uploadfile_hors_routes"
NOM_UPLOAD = "UploadFile"
IMAGEMATH_INTERDIT = "imagemath_de_pillow_interdit"
NOM_IMAGEMATH = "ImageMath"
LECTEURS_EXIF_INTERDITS = {"getexif", "exif_transpose", "_getexif", "_getmp"}


def _chaine_est_reglage(nom: str) -> bool:
    return nom in REGLAGES_PILLOW or nom.startswith("MAX_TEXT_")


def _lit_png(chaine: str) -> bool:
    return bool(LECTURE_PNG.search(chaine) or SELECT_ETOILE_TABLE.search(COMPTE_ETOILE.sub("()", chaine)))


class _Analyse(ast.NodeVisitor):
    def __init__(self, chemin: str) -> None:
        self.chemin = chemin
        self.pile: list[str] = []
        self.violations: list[str] = []
        self.appels_open = 0

    # contexte ---------------------------------------------------------------------------------------
    def visit_FunctionDef(self, n):
        self.pile.append(n.name)
        self.generic_visit(n)
        self.pile.pop()

    visit_AsyncFunctionDef = visit_FunctionDef

    def _dans_lecteur(self) -> bool:
        return self.chemin == MODELE and FONCTION_LECTURE in self.pile

    # (a) et (b) : chaînes et références --------------------------------------------------------------
    def visit_Constant(self, n):
        if isinstance(n.value, str):
            chaine = n.value
            if chaine in LECTEURS_EXIF_INTERDITS:  # (f) chaîne : getattr(image, "getexif")
                self.violations.append(EXIF_INTERDIT)
            if chaine.split(".")[-1] == NOM_IMAGEMATH:  # (i) chaîne : getattr(PIL, "ImageMath"), import_module
                self.violations.append(IMAGEMATH_INTERDIT)
            if chaine == NOM_UPLOAD and self._upload_interdit():  # (g) chaîne : annotation différée
                self.violations.append(UPLOAD_HORS_ROUTES)
            if not self._dans_lecteur():
                if _lit_png(chaine):
                    self.violations.append(LECTURE_HORS_LECTEUR)
                if RETOUR_PNG.search(chaine):
                    self.violations.append(RETOUR_HORS_LECTEUR)
            if TABLE.search(chaine) and self.chemin not in FICHIERS_DE_LA_TABLE:
                self.violations.append(TABLE_HORS_MODELE)
            if chaine == FONCTION_LECTURE and self._refuse_lecteur():
                self.violations.append(LECTEUR_HORS_ROUTES)

    def _upload_interdit(self) -> bool:
        return not self.chemin.startswith("routes/")

    def _refuse_lecteur(self) -> bool:
        return self.chemin != MODELE and self.chemin not in FICHIERS_LECTEURS

    def visit_Name(self, n):
        if n.id in LECTEURS_EXIF_INTERDITS:  # (f) nom
            self.violations.append(EXIF_INTERDIT)
        if n.id == NOM_IMAGEMATH:  # (i) nom
            self.violations.append(IMAGEMATH_INTERDIT)
        if n.id == NOM_UPLOAD and self._upload_interdit():  # (g) nom, annotation comprise
            self.violations.append(UPLOAD_HORS_ROUTES)
        if n.id == FONCTION_LECTURE and self._refuse_lecteur():
            self.violations.append(LECTEUR_HORS_ROUTES)

    # (c) ---------------------------------------------------------------------------------------------
    def visit_Attribute(self, n):
        if n.attr in LECTEURS_EXIF_INTERDITS:  # (f) attribut
            self.violations.append(EXIF_INTERDIT)
        if n.attr == NOM_IMAGEMATH:  # (i) attribut
            self.violations.append(IMAGEMATH_INTERDIT)
        if n.attr == NOM_UPLOAD and self._upload_interdit():  # (g) attribut
            self.violations.append(UPLOAD_HORS_ROUTES)
        if n.attr == FONCTION_LECTURE and self._refuse_lecteur():
            self.violations.append(LECTEUR_HORS_ROUTES)
        if self.chemin.startswith("routes/") and n.attr in ATTRIBUTS_UPLOAD:
            self.violations.append(ATTRIBUT_UPLOAD)
        self.generic_visit(n)

    def visit_Call(self, n: ast.Call):
        f = n.func
        if isinstance(f, ast.Name) and f.id == "getattr" and self.chemin.startswith("routes/"):
            if len(n.args) >= 2 and isinstance(n.args[1], ast.Constant) and n.args[1].value in ATTRIBUTS_UPLOAD:
                self.violations.append(GETATTR_UPLOAD)
        # (d)
        if self.chemin == SERVICE:
            if isinstance(f, ast.Attribute) and f.attr == "open" and isinstance(f.value, ast.Name) and f.value.id == "Image":
                self.appels_open += 1
                formats = next((k.value for k in n.keywords if k.arg == "formats"), None)
                if formats is None:
                    self.violations.append(OPEN_SANS_FORMATS)
                elif not (
                    isinstance(formats, ast.List)
                    and [e.value if isinstance(e, ast.Constant) else None for e in formats.elts] == ["PNG", "JPEG"]
                ):
                    self.violations.append(OPEN_FORMATS_AUTRES)
            elif isinstance(f, ast.Name) and f.id == "open":
                self.violations.append(SERVICE_IMPURE_OPEN)
        # (e)
        if isinstance(f, ast.Name) and f.id == "setattr" and len(n.args) >= 2:
            nom = n.args[1]
            if isinstance(nom, ast.Constant) and isinstance(nom.value, str) and _chaine_est_reglage(nom.value):
                if self.chemin != SIGNATURES:
                    self.violations.append(REGLAGE_SETATTR)
        self.generic_visit(n)

    # (e) ---------------------------------------------------------------------------------------------
    def _cibles(self, cibles):
        if self.chemin == SIGNATURES:
            return
        for c in cibles:
            for sous in ast.walk(c):
                if isinstance(sous, ast.Attribute) and _chaine_est_reglage(sous.attr):
                    self.violations.append(REGLAGE_AFFECTE)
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

    # imports : (b), (d) ------------------------------------------------------------------------------
    def visit_ImportFrom(self, n):
        if NOM_IMAGEMATH in (n.module or "").split("."):  # (i) from PIL.ImageMath import …
            self.violations.append(IMAGEMATH_INTERDIT)
        if any(a.name == NOM_IMAGEMATH for a in n.names):  # (i) from PIL import ImageMath
            self.violations.append(IMAGEMATH_INTERDIT)
        if any(a.name in LECTEURS_EXIF_INTERDITS for a in n.names):  # (f) import
            self.violations.append(EXIF_INTERDIT)
        if any(a.name == NOM_UPLOAD for a in n.names) and self._upload_interdit():  # (g) import
            self.violations.append(UPLOAD_HORS_ROUTES)
        if any(a.name == FONCTION_LECTURE for a in n.names) and self._refuse_lecteur():
            self.violations.append(LECTEUR_HORS_ROUTES)
        if self.chemin == SERVICE:
            module = (n.module or "").split(".")
            if module[0] == "PIL" and any(a.name == "open" for a in n.names):
                self.violations.append(OPEN_IMPORTE)
            if n.level == 0 and module[0] in MODULES_INTERDITS_AU_SERVICE:
                self.violations.append(SERVICE_IMPURE_IMPORT)

    def visit_Import(self, n):
        if any(NOM_IMAGEMATH in a.name.split(".") for a in n.names):  # (i) import PIL.ImageMath
            self.violations.append(IMAGEMATH_INTERDIT)
        if self.chemin == SERVICE and any(a.name.split(".")[0] in MODULES_INTERDITS_AU_SERVICE for a in n.names):
            self.violations.append(SERVICE_IMPURE_IMPORT)


def analyser(source: str, chemin: str) -> _Analyse:
    analyse = _Analyse(chemin)
    analyse.visit(ast.parse(source))
    return analyse


def violations(source: str, chemin: str = "services/autre.py") -> set[str]:
    return set(analyser(source, chemin).violations)


# --- le code réel --------------------------------------------------------------------------------------


def _fichiers() -> dict[str, str]:
    fichiers = {f.relative_to(RACINE).as_posix(): f.read_text(encoding="utf-8") for f in sorted(RACINE.rglob("*.py"))}
    assert len(fichiers) >= 25 and MODELE in fichiers and SERVICE in fichiers and SIGNATURES in fichiers
    assert any(c.startswith("routes/") for c in fichiers) and "db.py" in fichiers  # le parcours ne passe pas à vide
    return fichiers


def test_app_respecte_la_garde_des_images_d_entete():
    fichiers = _fichiers()
    fautifs = {c: sorted(violations(s, c)) for c, s in fichiers.items() if violations(s, c)}
    assert fautifs == {}


def test_la_garde_voit_les_points_reels():
    """Le détecteur n'est pas aveugle : il compte ce qui existe réellement (un renommage les ferait disparaître)."""
    fichiers = _fichiers()
    assert "def lire_png(" in fichiers[MODELE]
    assert _lit_png("SELECT png FROM images_entete WHERE nature = ?")  # la requête réelle du lecteur est reconnue
    analyse = analyser(fichiers[SERVICE], SERVICE)
    assert analyse.appels_open >= 2 and analyse.violations == []
    assert analyser(fichiers[MODELE], MODELE).violations == []
    assert any("SELECT png" in c.value for c in ast.walk(ast.parse(fichiers[MODELE])) if isinstance(c, ast.Constant) and isinstance(c.value, str))


def test_les_reglages_de_pillow_ne_sont_affectes_que_par_signatures():
    fichiers = _fichiers()
    affectes = {c for c, s in fichiers.items() if re.search(r"(MAX_IMAGE_PIXELS|LOAD_TRUNCATED_IMAGES|MAX_TEXT_\w+)\s*[-+]?=", s)}
    assert affectes <= {SIGNATURES}
    assert SIGNATURES in affectes  # l'affectation existe : la règle (e) a un objet


# --- détecteur : un témoin fautif par branche, un témoin sain ---------------------------------------------------

LECTEUR_SAIN = (
    "def lire_png(connexion, nature):\n"
    "    return connexion.execute('SELECT png FROM images_entete WHERE nature = ?', (nature,)).fetchone()\n"
)
SERVICE_SAIN = (
    "from io import BytesIO\nfrom PIL import Image\n"
    "def f(o):\n    return Image.open(BytesIO(o), formats=['PNG', 'JPEG'])\n"
)


def test_detecteur_temoins_sains():
    assert violations(LECTEUR_SAIN, MODELE) == set()
    assert violations(SERVICE_SAIN, SERVICE) == set()
    assert violations("lire_png(c, 'logo')\nm.lire_png(c, 'cachet')\nfrom app.modeles.images_entete import lire_png", "routes/parametres.py") == set()
    assert violations("from app.modeles.images_entete import lire_png", "routes/exports.py") == set()
    assert violations("SELECT nature, largeur, hauteur FROM images_entete".join(["x = '", "'"]), MODELE) == set()
    assert violations("x = 'SELECT COUNT(*) FROM images_entete'", MODELE) == set()
    assert violations("x = 'image/png'\ny = 'data:image/png;base64,'\nz = 'signature_png'", "routes/exports.py") == set()
    assert violations("Image.MAX_IMAGE_PIXELS = 1\nPngImagePlugin.MAX_TEXT_CHUNK = 2\nImageFile.LOAD_TRUNCATED_IMAGES = True", SIGNATURES) == set()
    assert violations("x = reponse.status\nrequete.url", "routes/parametres.py") == set()
    assert violations("y = autre.headers\nautre.filename", "securite/entetes.py") == set()  # hors routes/ : non visé
    assert violations("x = Image.MAX_IMAGE_PIXELS\nprint(ImageFile.LOAD_TRUNCATED_IMAGES)", "services/pdf.py") == set()  # lecture seule
    assert violations("import io\nfrom PIL import Image, ImageOps\nfrom dataclasses import dataclass\nfrom app.x import y".replace("from app.x import y", ""), SERVICE) == set()


def test_detecteur_select_png_hors_du_lecteur():
    q = "'SELECT png FROM images_entete WHERE nature = ?'"
    assert violations(f"def autre(c):\n    return c.execute({q})", MODELE) == {LECTURE_HORS_LECTEUR}  # autre fonction du modèle
    assert violations(f"x = {q}", MODELE) == {LECTURE_HORS_LECTEUR}  # niveau module
    assert violations(f"def lire_png(c):\n    return c.execute({q})", "services/autre.py") == {LECTURE_HORS_LECTEUR, TABLE_HORS_MODELE}
    assert violations(f"def lire_png(c):\n    return c.execute({q})", "db.py") == {LECTURE_HORS_LECTEUR}  # même nom, autre fichier
    assert violations("x = 'select\\n  largeur, PNG\\nfrom images_entete'", MODELE) == {LECTURE_HORS_LECTEUR}
    assert violations("x = 'SELECT length(png) FROM images_entete'", MODELE) == {LECTURE_HORS_LECTEUR}


def test_detecteur_select_etoile_de_la_table():
    assert violations("def f(c):\n    c.execute('SELECT * FROM images_entete')", MODELE) == {LECTURE_HORS_LECTEUR}
    assert violations("def f(c):\n    c.execute('SELECT i.* FROM images_entete i')", MODELE) == {LECTURE_HORS_LECTEUR}


def test_detecteur_returning_png():
    assert violations("def f(c):\n    c.execute('DELETE FROM images_entete WHERE nature = ? RETURNING png')", MODELE) == {RETOUR_HORS_LECTEUR}
    assert violations("def f(c):\n    c.execute('INSERT INTO images_entete (nature) VALUES (?) RETURNING *')", MODELE) == {RETOUR_HORS_LECTEUR}


def test_detecteur_table_nommee_hors_du_modele():
    assert violations("x = 'DELETE FROM images_entete'", "services/autre.py") == {TABLE_HORS_MODELE}
    assert violations("x = 'DELETE FROM images_entete'", "routes/parametres.py") == {TABLE_HORS_MODELE}
    assert violations("x = 'DELETE FROM images_entete'", "db.py") == set()


def test_detecteur_lire_png_hors_des_routes_autorisees():
    for chemin in ("routes/formations.py", "services/pdf.py", "modeles/parametres.py", "securite/sessions.py", "main.py"):
        assert violations("x = lire_png(c, 'logo')", chemin) == {LECTEUR_HORS_ROUTES}, chemin  # Name
    assert violations("x = images_entete.lire_png(c, 'logo')", "routes/kiosque.py") == {LECTEUR_HORS_ROUTES}  # Attribute
    assert violations("from app.modeles.images_entete import lire_png as lire", "routes/public.py") == {LECTEUR_HORS_ROUTES}  # import
    assert violations("from app.modeles import images_entete\nf = getattr(images_entete, 'lire_png')", "routes/public.py") == {LECTEUR_HORS_ROUTES}  # chaîne


def test_detecteur_attributs_d_upload_dans_routes():
    for attribut in ("filename", "content_type", "headers"):
        assert violations(f"nom = fichier.{attribut}", "routes/parametres.py") == {ATTRIBUT_UPLOAD}, attribut
    # M1b : le contournement réel (en-tête posé en octets bruts) est vu ; hors routes/ il ne l'est pas
    contournement = "reponse.raw_headers.append((b'retry-after', b'5'))"
    assert violations(contournement, "routes/auth.py") == {ATTRIBUT_UPLOAD}
    assert violations(contournement, "securite/entetes.py") == set()
    assert violations("x = fichier.file.read(10)\nf = fichier.size", "routes/parametres.py") == set()


def test_detecteur_getattr_d_upload_dans_routes():
    assert violations("n = getattr(fichier, 'filename', '')", "routes/parametres.py") == {GETATTR_UPLOAD}
    assert violations("n = getattr(fichier, 'content_type')", "routes/exports.py") == {GETATTR_UPLOAD}
    assert violations("n = getattr(fichier, 'filename', '')", "services/autre.py") == set()
    assert violations("n = getattr(fichier, 'file')", "routes/parametres.py") == set()


def test_detecteur_image_open_sans_formats():
    assert violations("def f(o):\n    return Image.open(BytesIO(o))", SERVICE) == {OPEN_SANS_FORMATS}
    assert violations("def f(o):\n    return Image.open(BytesIO(o), 'r')", SERVICE) == {OPEN_SANS_FORMATS}


def test_detecteur_image_open_formats_non_litteraux():
    base = "def f(o):\n    return Image.open(BytesIO(o), formats={})"
    for formats in ("FORMATS", "['PNG']", "['PNG', 'JPEG', 'GIF']", "['JPEG', 'PNG']", "None", "('PNG', 'JPEG')", "['PNG', FORMAT]"):
        assert violations(base.format(formats), SERVICE) == {OPEN_FORMATS_AUTRES}, formats


def test_detecteur_image_open_dans_un_autre_fichier_n_est_pas_vise():
    assert violations("def f(o):\n    return Image.open(BytesIO(o))", "services/pdf.py") == set()


def test_detecteur_open_importe_de_pil_dans_le_service():
    assert violations("from PIL.Image import open as ouvrir", SERVICE) == {OPEN_IMPORTE}
    assert violations("from PIL import open", SERVICE) == {OPEN_IMPORTE}


@pytest.mark.parametrize("source", ["import sqlite3", "import os.path", "from sqlite3 import connect", "from app import db",
                                    "from app.modeles import parametres", "import socket", "from pathlib import Path",
                                    "from fastapi import Request", "import httpx", "from urllib.request import urlopen"])
def test_detecteur_service_impur_par_import(source):
    assert violations(source, SERVICE) == {SERVICE_IMPURE_IMPORT}
    assert violations(source, "services/autre.py") == set()


def test_detecteur_service_impur_par_open_de_fichier():
    assert violations("def f(c):\n    return open(c, 'rb').read()", SERVICE) == {SERVICE_IMPURE_OPEN}
    assert violations("def f(c):\n    return open(c, 'rb').read()", "services/autre.py") == set()


def test_detecteur_reglage_global_affecte():
    for source in ("Image.MAX_IMAGE_PIXELS = None", "PIL.Image.MAX_IMAGE_PIXELS = 10", "ImageFile.LOAD_TRUNCATED_IMAGES = True",
                   "PngImagePlugin.MAX_TEXT_CHUNK = 10**9", "PngImagePlugin.MAX_TEXT_MEMORY += 1",
                   "Image.MAX_IMAGE_PIXELS: int = 5", "ImageFile.LOAD_TRUNCATED_IMAGES, x = True, 1"):
        assert violations(source, "services/images_entete.py") == {REGLAGE_AFFECTE}, source
        assert violations(source, "routes/parametres.py") == {REGLAGE_AFFECTE}, source
    assert violations("Image.MAX_IMAGE_PIXELS = None", SIGNATURES) == set()


def test_detecteur_reglage_global_par_setattr():
    assert violations("setattr(Image, 'MAX_IMAGE_PIXELS', None)", "services/pdf.py") == {REGLAGE_SETATTR}
    assert violations("setattr(ImageFile, 'LOAD_TRUNCATED_IMAGES', True)", "services/pdf.py") == {REGLAGE_SETATTR}
    assert violations("setattr(PngImagePlugin, 'MAX_TEXT_CHUNK', 1)", "services/pdf.py") == {REGLAGE_SETATTR}
    assert violations("setattr(Image, 'MAX_IMAGE_PIXELS', None)", SIGNATURES) == set()
    assert violations("setattr(objet, 'autre', 1)", "services/pdf.py") == set()


@pytest.mark.parametrize("source", ["x = 1", "def lire(c):\n    return 'SELECT nature FROM images'", "Image.new('RGB', (1, 1))",
                                    "lire_png_autre(c)", "x = 'png'"])
def test_detecteur_pas_de_faux_positif_sur_du_code_voisin(source):
    assert violations(source, "routes/parametres.py") == set()
    assert violations(source, "services/autre.py") == set()


# --- (f) : lecteurs EXIF de Pillow interdits dans app/ (X5b) --------------------------------------------------------


def test_la_garde_f_voit_le_code_reel_et_le_lecteur_borne_reste_autorise():
    fichiers = _fichiers()
    assert "def _orientation(" in fichiers[SERVICE] and "def _retirer_app1_app2(" in fichiers[SERVICE]
    assert EXIF_INTERDIT not in {v for c, s in fichiers.items() for v in violations(s, c)}


NOMS_EXIF = ["_getexif", "_getmp", "exif_transpose", "getexif"]  # en dur : retirer un nom de la garde doit échouer


def test_la_garde_f_interdit_exactement_les_quatre_noms():
    assert sorted(LECTEURS_EXIF_INTERDITS) == NOMS_EXIF


def test_detecteur_f_temoin_sain():
    assert violations("im.info.get('exif')\norientation = _orientation(exif)\nImageOps.autre(im)", SERVICE) == set()
    assert violations("from PIL.ImageOps import contain\nx = 'getexif_non'", "services/pdf.py") == set()


def test_detecteur_f_nom():  # branche visit_Name seule
    assert violations("exif_transpose(im)", "services/pdf.py") == {EXIF_INTERDIT}
    assert violations("x = getexif", "routes/parametres.py") == {EXIF_INTERDIT}


@pytest.mark.parametrize("nom", NOMS_EXIF)
def test_detecteur_f_attribut(nom):  # branche visit_Attribute seule
    assert violations(f"im.{nom}()", "services/pdf.py") == {EXIF_INTERDIT}
    assert violations(f"ImageOps.{nom}(im)", SERVICE) == {EXIF_INTERDIT}


@pytest.mark.parametrize("nom", NOMS_EXIF)
def test_detecteur_f_import(nom):  # branche visit_ImportFrom seule
    assert violations(f"from PIL.ImageOps import {nom}", "services/pdf.py") == {EXIF_INTERDIT}
    assert violations(f"from PIL.ImageOps import {nom} as autre", "routes/parametres.py") == {EXIF_INTERDIT}


@pytest.mark.parametrize("nom", NOMS_EXIF)
def test_detecteur_f_chaine_de_getattr(nom):  # branche visit_Constant seule
    assert violations(f"getattr(im, '{nom}')()", "services/pdf.py") == {EXIF_INTERDIT}


# --- (g) : UploadFile réservé aux routes (X6) -------------------------------------------------------------------


def test_detecteur_g_temoins_sains():
    assert violations("from fastapi import File, UploadFile\ndef f(fichier: UploadFile | None = File(None)): ...", "routes/parametres.py") == set()
    assert violations("import starlette\nx = starlette.datastructures.UploadFile", "routes/exports.py") == set()
    assert violations("def f(x: 'UploadFile'): ...", "routes/parametres.py") == set()
    assert violations("x = 'UploadFile_autre'\nUploadFiles = 1", "services/autre.py") == set()  # noms voisins


def test_detecteur_g_import():  # branche visit_ImportFrom seule
    assert violations("from fastapi import UploadFile", "services/autre.py") == {UPLOAD_HORS_ROUTES}
    assert violations("from starlette.datastructures import UploadFile as U", "modeles/autre.py") == {UPLOAD_HORS_ROUTES}


def test_detecteur_g_annotation_nom():  # branche visit_Name seule (aucun import dans le témoin)
    assert violations("def f(fichier: UploadFile): ...", "services/autre.py") == {UPLOAD_HORS_ROUTES}
    assert violations("x: UploadFile | None = None", "main.py") == {UPLOAD_HORS_ROUTES}


def test_detecteur_g_attribut():  # branche visit_Attribute seule
    assert violations("def f(x: fastapi.UploadFile): ...", "services/autre.py") == {UPLOAD_HORS_ROUTES}
    assert violations("x = datastructures.UploadFile", "securite/autre.py") == {UPLOAD_HORS_ROUTES}


def test_detecteur_g_chaine():  # branche visit_Constant seule (annotation différée)
    assert violations("def f(x: 'UploadFile'): ...", "services/autre.py") == {UPLOAD_HORS_ROUTES}


def test_la_garde_g_voit_le_code_reel():
    fichiers = _fichiers()
    assert "UploadFile" in fichiers["routes/parametres.py"]  # l'usage légitime existe : la règle a un objet
    assert not any(UPLOAD_HORS_ROUTES in violations(s, c) for c, s in fichiers.items())


# --- (h) : liste exacte des appelants de lire_png (X6) -------------------------------------------------------------


def appelle_lire_png(source: str) -> bool:
    """Vrai si le source contient un APPEL de `lire_png` (nom ou attribut) ; un import ou une chaîne ne comptent pas."""
    for noeud in ast.walk(ast.parse(source)):
        if isinstance(noeud, ast.Call):
            f = noeud.func
            if (isinstance(f, ast.Name) and f.id == FONCTION_LECTURE) or (isinstance(f, ast.Attribute) and f.attr == FONCTION_LECTURE):
                return True
    return False


def test_detecteur_h_appelants():
    assert appelle_lire_png("x = lire_png(c, 'logo')") and appelle_lire_png("images_entete.lire_png(c, 'logo')")
    assert not appelle_lire_png("from app.modeles.images_entete import lire_png")
    assert not appelle_lire_png("x = 'lire_png(c)'\nlire_png_autre(c)")


def test_les_deux_routes_et_elles_seules_appellent_lire_png():
    fichiers = _fichiers()
    appelants = {c for c, s in fichiers.items() if appelle_lire_png(s)}
    assert appelants == FICHIERS_LECTEURS == {"routes/parametres.py", "routes/exports.py"}


# --- (i) : ImageMath interdit dans app/ (M1b, CVE-2026-137940) ------------------------------------------------------


def test_la_garde_i_ne_trouve_rien_dans_le_code_reel():
    fichiers = _fichiers()
    assert IMAGEMATH_INTERDIT not in {v for c, s in fichiers.items() for v in violations(s, c)}


def test_detecteur_i_temoin_sain():
    assert violations("from PIL import Image, ImageOps, ImageDraw\nx = 'ImageMathematique'\nImageMathUtile = 1", "services/pdf.py") == set()


def test_detecteur_i_nom():  # branche visit_Name seule
    assert violations("ImageMath.eval('a', a=x)", "services/pdf.py") == {IMAGEMATH_INTERDIT}


def test_detecteur_i_attribut():  # branche visit_Attribute seule
    assert violations("PIL.ImageMath.eval('a', a=x)", "services/pdf.py") == {IMAGEMATH_INTERDIT}


def test_detecteur_i_nom_importe():  # branche visit_ImportFrom, noms importés
    assert violations("from PIL import ImageMath as m", "services/pdf.py") == {IMAGEMATH_INTERDIT}


def test_detecteur_i_module_d_import_from():  # branche visit_ImportFrom, module
    assert violations("from PIL.ImageMath import unsafe_eval as e", "services/pdf.py") == {IMAGEMATH_INTERDIT}


def test_detecteur_i_import():  # branche visit_Import seule
    assert violations("import PIL.ImageMath as m", "services/pdf.py") == {IMAGEMATH_INTERDIT}


@pytest.mark.parametrize("source", ["getattr(PIL, 'ImageMath')", "importlib.import_module('PIL.ImageMath')"])
def test_detecteur_i_chaine(source):  # branche visit_Constant seule
    assert violations(source, "services/pdf.py") == {IMAGEMATH_INTERDIT}
