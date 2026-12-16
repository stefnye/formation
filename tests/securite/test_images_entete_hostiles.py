"""T9 : images d'en-tête hostiles, par les routes réelles 43 (envoi), 45 (aperçu) et 34 (export PDF).

Conception : M31, M26, M27, F25 à F27, F31, F34, F36, F37. Aucun service n'est appelé directement : chaque image
passe par le formulaire d'envoi, est relue par l'aperçu et imprimée par l'export. `hygiene_sortie` est active
(conftest du dossier) : aucun journal ne doit porter le nom d'origine, le modèle d'appareil ni les coordonnées GPS.

Pour chaque cas, les données sont choisies pour distinguer les variantes fausses : octets de l'image envoyée
différents des octets servis (aperçu qui rend l'original), liste EXACTE des blocs PNG (retrait d'un seul bloc
connu), marqueurs distincts pour chaque vecteur (octets après IEND, texte, EXIF, profil ICC), pixel repère
conservé (aperçu vide ou image générique), orientation appliquée (EXIF lu mais non appliqué).
"""

from __future__ import annotations

import io
import random
import struct
import tempfile
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from PIL import Image, ImageCms, PngImagePlugin
from pypdf import PdfReader

from tests.conftest import (
    APPAREIL_IMAGE_TEST,
    GPS_LATITUDE_IMAGE_TEST,
    GPS_LONGITUDE_IMAGE_TEST,
    NOM_FICHIER_IMAGE_TEST,
)

ENVOI = "/formateur/parametres/images"
INSTANT = datetime(2027, 1, 11, 8, 5, tzinfo=timezone.utc)
SCRIPT = b"<script>alert(1)</script>"
HTML_APRES_IEND = SCRIPT + b"<html><body>MARQUEUR-APRES-IEND</body></html>"
TEXTE_PIEGE = "MARQUEUR-TEXTE-PNG"
ROUGE = (255, 0, 0)


# --- Fabrication d'images hostiles (Pillow, en mémoire : aucun fichier binaire versionné) -----------------


def image_reperee(taille=(64, 48)) -> Image.Image:
    """Image blanche dont le coin haut gauche (20 x 10) est rouge : un pixel repère à retrouver."""
    image = Image.new("RGB", taille, "white")
    image.paste(ROUGE, (0, 0, 20, 10))
    return image


def octets(image: Image.Image, format: str, **options) -> bytes:
    sortie = io.BytesIO()
    image.save(sortie, format=format, **options)
    return sortie.getvalue()


def blocs_png(donnees: bytes) -> tuple[list[str], bytes]:
    """Types des blocs d'un PNG, dans l'ordre, et octets restant après `IEND`."""
    assert donnees[:8] == b"\x89PNG\r\n\x1a\n"
    position, types = 8, []
    while position < len(donnees):
        (longueur,) = struct.unpack_from(">I", donnees, position)
        types.append(donnees[position + 4 : position + 8].decode("latin-1"))
        position += 12 + longueur
        if types[-1] == "IEND":
            break
    return types, donnees[position:]


def png_polyglotte_apres_iend() -> bytes:
    return octets(image_reperee(), "PNG") + HTML_APRES_IEND


def png_avec_tous_les_blocs_annexes() -> bytes:
    """tEXt, iTXt, zTXt, tIME, eXIf et iCCP, plus du HTML après IEND."""
    info = PngImagePlugin.PngInfo()
    info.add_text("Commentaire", TEXTE_PIEGE)
    info.add_itxt("Titre", TEXTE_PIEGE + "-ITXT", lang="fr")
    info.add_text("Auteur", TEXTE_PIEGE + "-ZTXT", zip=True)
    info.add(b"tIME", struct.pack(">HBBBBB", 2026, 12, 16, 10, 30, 0))
    exif = Image.Exif()
    exif[0x0110] = APPAREIL_IMAGE_TEST
    profil = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    donnees = octets(image_reperee(), "PNG", pnginfo=info, exif=exif, icc_profile=profil)
    types, _ = blocs_png(donnees)
    for attendu in ("tEXt", "iTXt", "zTXt", "tIME", "eXIf", "iCCP"):
        assert attendu in types, f"le témoin doit porter {attendu} (sinon le test passerait à vide)"
    return donnees + HTML_APRES_IEND


def png_avec_iccp_seul() -> bytes:
    profil = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    donnees = octets(image_reperee(), "PNG", icc_profile=profil)
    assert "iCCP" in blocs_png(donnees)[0]
    return donnees


def exif_indiscret() -> Image.Exif:
    exif = Image.Exif()
    exif[0x0110] = APPAREIL_IMAGE_TEST
    exif[0x0112] = 6  # orientation : à appliquer
    exif[0x010E] = f"GPS {GPS_LATITUDE_IMAGE_TEST},{GPS_LONGITUDE_IMAGE_TEST}"
    gps = exif.get_ifd(0x8825)
    gps[1], gps[2], gps[3], gps[4] = "N", (48.0, 51.0, 30.1), "E", (2.0, 17.0, 40.0)
    return exif


def jpeg_avec_exif_gps(**options) -> bytes:
    return octets(image_reperee((60, 30)), "JPEG", exif=exif_indiscret(), **options)


def jpeg_avec_exif_gps_et_html() -> bytes:
    return jpeg_avec_exif_gps() + HTML_APRES_IEND


# Un cas = (identifiant, octets envoyés, marqueurs qui ne doivent figurer ni dans l'aperçu ni dans le PDF,
# dimensions attendues après ré-encodage).
MARQUEURS_COMMUNS = (
    b"<script",
    b"alert(1)",
    b"<html",
    b"MARQUEUR-",
    b"Exif",
    b"iCCP",
    b"ICCBased",
    APPAREIL_IMAGE_TEST.encode(),
    GPS_LATITUDE_IMAGE_TEST.encode(),
    GPS_LONGITUDE_IMAGE_TEST.encode(),
    NOM_FICHIER_IMAGE_TEST.encode(),
    b"photo-cachet",
)
# Fabriqués à l'import : Pillow journalise (DEBUG) ce qu'il écrit, y compris le modèle d'appareil ; les tests
# n'en lisent que les journaux de la phase « call » (hygiene_sortie), qui doivent rester sans ces valeurs.
PNG_TOUS_BLOCS = png_avec_tous_les_blocs_annexes()
JPEG_EXIF_GPS = jpeg_avec_exif_gps()
CAS = [
    pytest.param(png_polyglotte_apres_iend(), (64, 48), id="polyglotte-png-html-apres-iend"),
    pytest.param(PNG_TOUS_BLOCS, (64, 48), id="png-tous-blocs-annexes-et-html"),
    pytest.param(png_avec_iccp_seul(), (64, 48), id="png-iccp"),
    pytest.param(JPEG_EXIF_GPS, (30, 60), id="jpeg-exif-gps-sans-jfif"),
    pytest.param(jpeg_avec_exif_gps(dpi=(72, 72)), (30, 60), id="jpeg-exif-gps-avec-jfif"),
    pytest.param(jpeg_avec_exif_gps_et_html(), (30, 60), id="jpeg-exif-gps-et-html-apres-eoi"),
]


# --- Aides de route --------------------------------------------------------------------------------------


@pytest.fixture
def scene(horloge_figee, donnees, client_dans_l_etat, application):
    """Formateur connecté (horloge figée avant la connexion), une formation, un matin sans émargement."""
    horloge_figee(INSTANT)
    client, csrf = client_dans_l_etat(application, "normal")
    return SimpleNamespace(client=client, csrf=csrf, d=donnees)


def envoyer(scene, nature: str, contenu: bytes, nom: str = NOM_FICHIER_IMAGE_TEST, type_: str = "text/html"):
    """Route 43 par le client de test, comme un formulaire `multipart` ; nom et type déclarés trompeurs."""
    return scene.client.post(
        f"{ENVOI}/{nature}",
        data={"csrf": scene.csrf},
        files={"fichier": (nom, contenu, type_)},
        follow_redirects=False,
    )


def parametrer(scene, cachet: bool) -> None:
    reponse = scene.client.post(
        "/formateur/parametres",
        data={
            "csrf": scene.csrf,
            "nom_formateur": "Nom-Test",
            "organisme": "Organisme-Test",
            "case_signature_formateur": "oui",
            **({"cachet_sur_feuilles": "oui"} if cachet else {}),
        },
        follow_redirects=False,
    )
    assert reponse.status_code == 303


def apercu(scene, nature: str):
    return scene.client.get(f"{ENVOI}/{nature}.png")


def verifier_apercu_propre(reponse, envoye: bytes, dimensions: tuple[int, int]) -> bytes:
    """Contrôles sur les octets servis par la route 45 (M31) : renvoie ces octets."""
    assert reponse.status_code == 200
    assert reponse.headers["content-type"] == "image/png"
    assert reponse.headers["x-content-type-options"] == "nosniff"
    assert reponse.headers["cache-control"] == "no-store"
    assert reponse.headers["content-disposition"] == 'inline; filename="logo.png"' or reponse.headers[
        "content-disposition"
    ] == 'inline; filename="cachet.png"'
    servi = reponse.content
    assert servi != envoye  # le corps servi n'est jamais le corps envoyé (aucun renvoi de l'original)
    types, reste = blocs_png(servi)
    assert reste == b"", "aucun octet après IEND"
    assert types[0] == "IHDR" and types[-1] == "IEND"
    assert set(types[1:-1]) == {"IDAT"}, f"blocs servis : {types}"  # liste exacte : un seul bloc inconnu suffit à échouer
    for marqueur in MARQUEURS_COMMUNS:
        assert marqueur not in servi, marqueur
    for nom, valeur in reponse.headers.items():
        assert NOM_FICHIER_IMAGE_TEST not in valeur and "photo-cachet" not in valeur, nom
    image = Image.open(io.BytesIO(servi))
    assert image.format == "PNG" and image.mode == "RGB"
    assert image.size == dimensions  # orientation EXIF appliquée pour le JPEG (60 x 30 -> 30 x 60)
    for cle in ("icc_profile", "exif", "dpi", "transparency", "gamma"):
        assert cle not in image.info, cle
    image.load()
    return servi


def pixel_repere_conserve(servi: bytes, dimensions: tuple[int, int]) -> None:
    """Le contenu visuel survit (JPEG avec perte : tolérance) : coin rouge, bas droit blanc."""
    image = Image.open(io.BytesIO(servi)).convert("RGB")
    rouge = image.getpixel((0, 0)) if dimensions == (64, 48) else image.getpixel((dimensions[0] - 1, 0))
    assert rouge[0] > 200 and rouge[1] < 60 and rouge[2] < 60, rouge
    blanc = image.getpixel((dimensions[0] - 1, dimensions[1] - 1))
    assert min(blanc) > 200, blanc


def objets_decompresses(donnees: bytes) -> list[bytes]:
    """Le PDF brut, puis chaque objet du PDF (flux décompressés compris) : un contrôle d'octets ne s'arrête pas
    aux flux compressés."""
    lecteur = PdfReader(io.BytesIO(donnees))
    trouves = [donnees]
    for objets in lecteur.xref.values():
        for numero in objets:
            objet = lecteur.get_object(numero)
            if hasattr(objet, "get_data"):
                trouves.append(objet.get_data())
            trouves.append(repr(objet).encode("latin-1", "replace"))
    assert len(trouves) > 10, "le parcours des objets du PDF ne doit pas passer à vide"
    return trouves


def images_du_pdf(donnees: bytes) -> list[Image.Image]:
    return [i.image for page in PdfReader(io.BytesIO(donnees)).pages for i in page.images]


# --- 1. Octets servis par la route 45 ---------------------------------------------------------------------


@pytest.mark.parametrize("nature", ["logo", "cachet"])
@pytest.mark.parametrize("contenu, dimensions", CAS)
def test_apercu_ne_sert_que_du_png_reencode_sans_les_contenus_hostiles(scene, connexion, nature, contenu, dimensions):
    assert envoyer(scene, nature, contenu).status_code == 303
    servi = verifier_apercu_propre(apercu(scene, nature), contenu, dimensions)
    pixel_repere_conserve(servi, dimensions)
    # La base ne garde que ces mêmes octets : l'original n'est conservé nulle part.
    stockes = connexion.execute("SELECT png FROM images_entete WHERE nature = ?", (nature,)).fetchone()[0]
    assert stockes == servi
    for marqueur in MARQUEURS_COMMUNS:
        assert marqueur not in stockes, marqueur


def test_le_nom_d_origine_et_le_type_declare_n_apparaissent_dans_aucune_reponse(scene):
    reponse = envoyer(scene, "logo", JPEG_EXIF_GPS)
    assert reponse.status_code == 303
    for texte in (reponse.text, reponse.headers.get("location", "")):
        assert NOM_FICHIER_IMAGE_TEST not in texte and "photo-cachet" not in texte
    page = scene.client.get("/formateur/parametres?enregistre=1")
    assert NOM_FICHIER_IMAGE_TEST not in page.text and "photo-cachet" not in page.text
    reponse_apercu = apercu(scene, "logo")
    assert NOM_FICHIER_IMAGE_TEST not in str(reponse_apercu.headers)
    assert reponse_apercu.headers["content-disposition"] == 'inline; filename="logo.png"'


def test_un_second_envoi_remplace_le_premier_sans_en_garder_de_trace(scene):
    """Le polyglotte puis une image saine : l'aperçu ne sert que la seconde (aucun reste de la première)."""
    assert envoyer(scene, "logo", png_polyglotte_apres_iend()).status_code == 303
    sain = octets(Image.new("RGB", (40, 40), (0, 0, 255)), "PNG")
    assert envoyer(scene, "logo", sain).status_code == 303
    servi = apercu(scene, "logo").content
    assert Image.open(io.BytesIO(servi)).convert("RGB").getpixel((0, 0)) == (0, 0, 255)
    assert b"MARQUEUR-APRES-IEND" not in servi and b"<script" not in servi


# --- 2. Images du PDF exporté (route 34) ----------------------------------------------------------------------


def exporter_demi_journee(scene) -> bytes:
    reponse = scene.client.get(f"/formateur/demi-journees/{scene.d.matin.id}/feuille.pdf")
    assert reponse.status_code == 200 and reponse.headers["content-type"] == "application/pdf"
    return reponse.content


@pytest.mark.parametrize("contenu, dimensions", CAS)
def test_images_du_pdf_sans_les_contenus_hostiles_et_identiques_a_l_apercu(scene, contenu, dimensions):
    """Logo hostile et cachet hostile imprimés : le PDF ne porte que les pixels ré-encodés."""
    assert envoyer(scene, "logo", contenu).status_code == 303
    assert envoyer(scene, "cachet", cachet_hostile()).status_code == 303
    parametrer(scene, cachet=True)
    servi_logo = apercu(scene, "logo").content
    servi_cachet = apercu(scene, "cachet").content
    pdf = exporter_demi_journee(scene)
    for objet in objets_decompresses(pdf):
        for marqueur in MARQUEURS_COMMUNS:
            assert marqueur not in objet, marqueur
    assert b"/URI" not in pdf and b"/Annots" not in pdf and b"/JavaScript" not in pdf and b"/EmbeddedFile" not in pdf
    images = images_du_pdf(pdf)
    assert len(images) == 2, "un logo et un cachet, rien d'autre (aucune signature : feuille vierge)"
    pixels_pdf = sorted(i.convert("RGB").tobytes() for i in images)
    pixels_servis = sorted(Image.open(io.BytesIO(s)).convert("RGB").tobytes() for s in (servi_logo, servi_cachet))
    assert pixels_pdf == pixels_servis  # le PDF imprime exactement les pixels de l'aperçu, ni plus ni moins
    for image in images:
        assert image.mode == "RGB" and max(image.size) <= 600


def cachet_hostile() -> bytes:
    """Autre image, de pixels distincts de tous les logos (ReportLab fusionne les images identiques)."""
    return octets(Image.new("RGB", (50, 50), (0, 160, 0)), "PNG") + HTML_APRES_IEND


def test_pdf_sans_cachet_quand_la_case_est_decochee_meme_avec_un_cachet_hostile(scene):
    assert envoyer(scene, "cachet", PNG_TOUS_BLOCS).status_code == 303
    parametrer(scene, cachet=False)
    pdf = exporter_demi_journee(scene)
    assert images_du_pdf(pdf) == []
    for objet in objets_decompresses(pdf):
        for marqueur in MARQUEURS_COMMUNS:
            assert marqueur not in objet, marqueur


# --- 3. Aucun fichier temporaire pendant un envoi de 400 Kio -------------------------------------------------


def png_proche_de_400_kio() -> bytes:
    alea = random.Random(9)
    cote = 365
    brut = bytes(alea.randrange(256) for _ in range(cote * cote * 3))
    donnees = octets(Image.frombytes("RGB", (cote, cote), brut), "PNG", compress_level=0)
    # sans compression : 365 x 365 x 3 = 399 675 octets de pixels + en-têtes, sous les 409 600 octets de la route
    assert 390_000 < len(donnees) <= 409_600, len(donnees)
    return donnees


def test_aucun_fichier_temporaire_n_est_cree_pendant_un_envoi_de_400_kio(scene, monkeypatch, tmp_path):
    """Dossier temporaire privé listé avant et après, et toute création de fichier temporaire espionnée
    (sous Linux, `TemporaryFile` n'a pas de nom visible : seul l'espion le voit)."""
    dossier = tmp_path / "tmp-prive"
    dossier.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(dossier))
    assert tempfile.gettempdir() == str(dossier)
    contenu = png_proche_de_400_kio()
    creations: list[str] = []
    for nom in ("TemporaryFile", "NamedTemporaryFile", "mkstemp", "mkdtemp"):
        reel = getattr(tempfile, nom)

        def espion(*args, _reel=reel, _nom=nom, **kwargs):
            creations.append(_nom)
            return _reel(*args, **kwargs)

        monkeypatch.setattr(tempfile, nom, espion)

    # Témoin de l'espion : un tampon qui déborde crée bien un fichier, et l'espion le voit.
    with tempfile.SpooledTemporaryFile(max_size=10) as tampon:
        tampon.write(b"x" * 100)
    assert creations == ["TemporaryFile"]
    creations.clear()
    assert list(dossier.iterdir()) == []

    avant = sorted(p.name for p in dossier.iterdir())
    reponse = envoyer(scene, "logo", contenu)
    apres = sorted(p.name for p in dossier.iterdir())
    assert reponse.status_code == 303
    assert creations == [], "un fichier temporaire a été créé pendant l'envoi"
    assert avant == apres == []
    assert apercu(scene, "logo").status_code == 200  # l'envoi a bien abouti (l'essai n'est pas à vide)


def test_un_envoi_refuse_ne_cree_pas_non_plus_de_fichier_temporaire(scene, monkeypatch, tmp_path):
    dossier = tmp_path / "tmp-prive"
    dossier.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(dossier))
    creations: list[str] = []
    reel = tempfile.TemporaryFile

    def espion(*args, **kwargs):
        creations.append("TemporaryFile")
        return reel(*args, **kwargs)

    monkeypatch.setattr(tempfile, "TemporaryFile", espion)
    reponse = envoyer(scene, "logo", b"\x89PNG\r\n\x1a\n" + bytes(450 * 1024))  # entre 400 Kio et la limite du middleware
    assert reponse.status_code == 400
    assert creations == [] and list(dossier.iterdir()) == []

