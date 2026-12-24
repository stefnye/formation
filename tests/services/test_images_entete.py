"""Contrôle et ré-encodage du logo et du cachet (X5 ; F25 à F27, M31). Toutes les images sont fabriquées ici."""

import logging
import random
import struct
import warnings
import zlib
from io import BytesIO
from typing import ClassVar

import pytest
from PIL import Image, ImageFile

from app.services import images_entete as ie
from app.services.images_entete import ErreurImage, ImageValidee, valider
from tests.conftest import APPAREIL_IMAGE_TEST, GPS_LATITUDE_IMAGE_TEST, GPS_LONGITUDE_IMAGE_TEST

MAGIQUE = b"\x89PNG\r\n\x1a\n"


def test_aucun_journal_meme_de_pillow_a_la_lecture_d_un_jpeg_indiscret(caplog):
    """Lire l'EXIF par `getexif()` ferait journaliser à Pillow, en DEBUG, le modèle d'appareil et le GPS."""
    caplog.set_level(logging.DEBUG)
    valider(JPEG_INDISCRET)
    valider(JPEG_INDISCRET_DPI)
    valider(MPO_INDISCRET)
    valider(png((64, 48)))
    with pytest.raises(ErreurImage):
        valider(b"x")
    assert [r.name for r in caplog.get_records("call") if "Tiff" in r.name or "Exif" in r.name] == []
    texte = " ".join(r.getMessage() for r in caplog.get_records("call"))
    assert APPAREIL_IMAGE_TEST not in texte and GPS_LATITUDE_IMAGE_TEST not in texte


# --- fabrique ----------------------------------------------------------------------------------------------------


def enregistrer(image, format, **options):
    sortie = BytesIO()
    image.save(sortie, format=format, **options)
    return sortie.getvalue()


def png(taille=(64, 48), mode="RGB", couleur="red", **options):
    return enregistrer(Image.new(mode, taille, couleur), "PNG", **options)


def jpeg(taille=(64, 48), mode="RGB", couleur="red", **options):
    return enregistrer(Image.new(mode, taille, couleur), "JPEG", **options)


def bruit(taille=(200, 200), graine=1):
    """Image de bruit : ne se compresse pas, donc un fichier tronqué perd de vraies données."""
    alea = random.Random(graine)
    return Image.frombytes("RGB", taille, bytes(alea.randrange(256) for _ in range(taille[0] * taille[1] * 3)))


def morceaux_png(donnees: bytes) -> list[tuple[bytes, bytes]]:
    assert donnees.startswith(MAGIQUE)
    resultat, i = [], 8
    while i < len(donnees):
        (longueur,) = struct.unpack(">I", donnees[i : i + 4])
        resultat.append((donnees[i + 4 : i + 8], donnees[i + 8 : i + 8 + longueur]))
        i += 12 + longueur
    return resultat


def bloc(type_: bytes, donnees: bytes) -> bytes:
    return struct.pack(">I", len(donnees)) + type_ + donnees + struct.pack(">I", zlib.crc32(type_ + donnees))


def assembler(morceaux, apres=b"") -> bytes:
    return MAGIQUE + b"".join(bloc(t, d) for t, d in morceaux) + apres


def types_png(donnees: bytes) -> list[str]:
    return [t.decode() for t, _ in morceaux_png(donnees)]


def avec_en_tete(donnees: bytes, largeur: int, hauteur: int) -> bytes:
    """PNG dont l'en-tête IHDR annonce d'autres dimensions (données d'image inchangées, donc incohérentes)."""
    morceaux = morceaux_png(donnees)
    assert morceaux[0][0] == b"IHDR"
    ihdr = struct.pack(">II", largeur, hauteur) + morceaux[0][1][8:]
    return assembler([(b"IHDR", ihdr), *morceaux[1:]])


def insere_avant_idat(donnees: bytes, supplementaires) -> bytes:
    morceaux = morceaux_png(donnees)
    i = next(n for n, (t, _) in enumerate(morceaux) if t == b"IDAT")
    return assembler(morceaux[:i] + list(supplementaires) + morceaux[i:])


def insere_apres_idat(donnees: bytes, supplementaires) -> bytes:
    morceaux = morceaux_png(donnees)
    fin = max(n for n, (t, _) in enumerate(morceaux) if t == b"IDAT") + 1
    return assembler(morceaux[:fin] + list(supplementaires) + morceaux[fin:])


def ouvrir(resultat: ImageValidee) -> Image.Image:
    image = Image.open(BytesIO(resultat.png))
    image.load()
    return image


def refus(octets: bytes) -> str:
    with pytest.raises(ErreurImage) as e:
        valider(octets)
    return e.value.code


@pytest.fixture
def espion_load(monkeypatch):
    """Enregistre tout appel à `load()` d'une image (PNG et JPEG héritent de `ImageFile.ImageFile.load`)."""
    appels = []
    original = ImageFile.ImageFile.load

    def espion(self, *a, **k):
        appels.append(self.size)
        raise RuntimeError("load() ne devait pas être appelé")

    monkeypatch.setattr(ImageFile.ImageFile, "load", espion)
    espion.original = original
    return appels


# --- 1. corpus M31 refusé, code exact par cas ----------------------------------------------------------------------


def _tiff():
    return enregistrer(Image.new("RGB", (64, 48), "red"), "TIFF")


FORMATS_REFUSES = {
    "gif": enregistrer(Image.new("P", (64, 48)), "GIF"),
    "bmp": enregistrer(Image.new("RGB", (64, 48)), "BMP"),
    "tiff": _tiff(),
    "webp": enregistrer(Image.new("RGB", (64, 48)), "WEBP"),
    "ico": enregistrer(Image.new("RGBA", (32, 32)), "ICO"),
    "svg": b'<svg xmlns="http://www.w3.org/2000/svg" width="64" height="48"><script>alert(1)</script></svg>',
    "pdf": b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n",
    "html": b"<!DOCTYPE html><html><body><script>alert(1)</script></body></html>",
    "vide": b"",
    "texte": b"ceci n'est pas une image",
}


@pytest.mark.parametrize("nom", sorted(FORMATS_REFUSES))
def test_formats_refuses_code_format(nom):
    assert refus(FORMATS_REFUSES[nom]) == "format"


def test_un_octet_de_trop_code_taille():
    rempli = jpeg((64, 48)) + b"\x00" * (ie.TAILLE_MAX_IMAGE + 1 - len(jpeg((64, 48))))
    assert len(rempli) == ie.TAILLE_MAX_IMAGE + 1
    assert refus(rempli) == "taille"
    assert refus(b"\x00" * (ie.TAILLE_MAX_IMAGE + 1)) == "taille"  # taille jugée avant le format


def test_exactement_400_kio_est_accepte():
    base = jpeg((64, 48))
    exact = base + b"\x00" * (ie.TAILLE_MAX_IMAGE - len(base))  # octets ajoutés après la fin du JPEG
    assert len(exact) == ie.TAILLE_MAX_IMAGE == 400 * 1024
    resultat = valider(exact)
    assert len(resultat.png) < len(exact)  # les octets ajoutés ne survivent pas


def test_png_tronque_code_illisible():
    donnees = enregistrer(bruit(), "PNG")
    tronque = donnees[: len(donnees) * 6 // 10]
    assert types_png(donnees)[-1] == "IEND" and len(tronque) > 200
    assert refus(tronque) == "illisible"


def test_jpeg_tronque_code_illisible():
    donnees = enregistrer(bruit(), "JPEG", quality=95)
    assert refus(donnees[: len(donnees) * 6 // 10]) == "illisible"


def test_png_anime_deux_images_code_format():
    donnees = enregistrer(
        Image.new("RGB", (64, 48), "red"), "PNG", save_all=True, append_images=[Image.new("RGB", (64, 48), "blue")]
    )
    assert Image.open(BytesIO(donnees)).n_frames == 2
    assert refus(donnees) == "format"


def test_png_16_bits_code_format():
    donnees = enregistrer(Image.new("I;16", (64, 48), 700), "PNG")
    assert Image.open(BytesIO(donnees)).mode == "I;16"
    assert refus(donnees) == "format"


@pytest.mark.parametrize("mode", ["PA", "F", "RGBX", "YCbCr", "HSV"])
def test_modes_hors_liste_refuses_par_le_controle_du_mode(mode, monkeypatch):
    """Le contrôle de mode juge le mode lu dans l'en-tête, même si le décodeur en produit un autre."""
    donnees = png()
    reel = Image.open

    def ouvre_en_mode(*a, **k):
        image = reel(*a, **k)
        image.im  # noqa: B018 - l'image est ouverte ; seul le mode annoncé change
        image._mode = mode
        return image

    monkeypatch.setattr(ie.Image, "open", ouvre_en_mode)
    assert refus(donnees) == "format"


@pytest.mark.parametrize("taille", [(20_000, 20_000), (100_000, 100_000), (4001, 200), (200, 4001), (4001, 10), (10, 15)])
def test_dimensions_annoncees_hors_limites_code_dimensions_sans_load(espion_load, taille):
    """En-tête forgé ou réel : refus AVANT toute décompression (`load()` jamais appelé)."""
    donnees = avec_en_tete(png((64, 48)), *taille)
    assert refus(donnees) == "dimensions"
    assert espion_load == []


@pytest.mark.parametrize("taille", [(4001, 200), (200, 4001), (4001, 10), (10, 15), (15, 100), (100, 15), (1001, 1000), (2000, 600)])
def test_dimensions_reelles_hors_limites_code_dimensions_sans_load(espion_load, taille):
    assert refus(png(taille)) == "dimensions"
    assert espion_load == []


def test_dimensions_controlees_meme_sans_aucune_limite_de_pillow(espion_load, monkeypatch):
    """Les réglages globaux de Pillow ne sont pas fiables : le contrôle explicite suffit à lui seul."""
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", None)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for taille in ((20_000, 20_000), (1001, 1000)):
            assert refus(avec_en_tete(png((64, 48)), *taille)) == "dimensions"
    assert espion_load == []


def test_avertissement_de_bombe_traite_comme_une_erreur_de_dimensions(espion_load):
    with warnings.catch_warnings():
        warnings.simplefilter("error")  # le filtre est global et peut être posé ou retiré par n'importe qui
        assert refus(png((1001, 1000))) == "dimensions"
    assert espion_load == []


def _zTXt(octets_decompresses: int) -> tuple[bytes, bytes]:
    return b"zTXt", b"Comment\x00\x00" + zlib.compress(b"A" * octets_decompresses, 9)


@pytest.mark.parametrize("position", ["avant_idat", "apres_idat"])
def test_ztxt_de_10_mio_refuse_sans_exception_hors_erreur_image(position):
    morceau = _zTXt(10 * 1024 * 1024)
    assert len(morceau[1]) < 20_000  # petit fichier, énorme texte une fois décompressé
    base = png((64, 48))
    donnees = (insere_avant_idat if position == "avant_idat" else insere_apres_idat)(base, [morceau])
    assert len(donnees) < ie.TAILLE_MAX_IMAGE
    assert refus(donnees) in {"format", "illisible"}


def test_nombreux_blocs_texte_refuses_sans_exception_hors_erreur_image():
    morceaux = [_zTXt(900_000)] * 60  # 54 Mo décompressés au total, mais chaque bloc sous la limite individuelle
    donnees = insere_apres_idat(png((64, 48)), morceaux)
    assert len(donnees) < ie.TAILLE_MAX_IMAGE
    try:
        valider(donnees)
    except ErreurImage:
        pass  # refus
    # sinon : accepté et ré-encodé sans texte (vérifié par les tests de métadonnées)


def test_fuzz_aucune_exception_hors_erreur_image():
    alea = random.Random(7)
    sources = [png((64, 48)), enregistrer(bruit((80, 60)), "PNG"), jpeg((64, 48)), enregistrer(bruit((80, 60)), "JPEG")]
    for source in sources:
        for _ in range(60):
            donnees = bytearray(source)
            for _ in range(alea.randrange(1, 6)):
                donnees[alea.randrange(len(donnees))] = alea.randrange(256)
            if alea.random() < 0.5:
                donnees = donnees[: alea.randrange(1, len(donnees))]
            try:
                resultat = valider(bytes(donnees))
            except ErreurImage as e:
                assert e.code in {"format", "taille", "dimensions", "illisible"}
            else:
                assert ouvrir(resultat).size == (resultat.largeur, resultat.hauteur)


def test_messages_fixes_sans_valeur():
    assert {c: str(ErreurImage(c)) for c in ("format", "taille", "dimensions", "illisible")} == {
        "format": "Format non accepté : envoyez une image PNG ou JPEG.",
        "taille": "L'image dépasse 400 Kio.",
        "dimensions": "L'image est trop grande : 1 million de pixels au plus (par exemple 1000 × 1000), "
        "16 à 4000 pixels de côté.",
        "illisible": "L'image n'a pas pu être lue.",
    }
    with pytest.raises(ValueError):
        ErreurImage("autre")


def test_le_format_est_controle_meme_si_l_ouverture_ignore_la_liste_des_formats(monkeypatch):
    """Défense en profondeur : `formats=` retiré seul ne laisserait pas passer un TIFF (le contrôle de `format` le refuse)."""
    reel = Image.open

    def ignore_formats(fp, mode="r", formats=None):
        return reel(fp, mode)

    monkeypatch.setattr(ie.Image, "open", ignore_formats)
    for nom in ("tiff", "gif", "bmp", "webp", "ico"):
        assert Image.open(BytesIO(FORMATS_REFUSES[nom])).format.lower() in {"tiff", "gif", "bmp", "webp", "ico"}
        assert refus(FORMATS_REFUSES[nom]) == "format", nom


# --- 2. acceptés ----------------------------------------------------------------------------------------------------


def _p_transparent():
    image = Image.new("P", (32, 32), 0)
    image.putpalette([255, 0, 0, 0, 0, 255] + [0] * 250)
    image.putpixel((20, 20), 1)
    return enregistrer(image, "PNG", transparency=0)


def _la():
    image = Image.new("LA", (32, 32), (0, 0))
    image.putpixel((20, 20), (0, 255))
    return enregistrer(image, "PNG")


def _rgba():
    image = Image.new("RGBA", (32, 32), (255, 0, 0, 0))
    image.putpixel((20, 20), (0, 0, 255, 255))
    return enregistrer(image, "PNG")


@pytest.mark.parametrize("fabrique", [_p_transparent, _la, _rgba], ids=["P", "LA", "RGBA"])
def test_png_avec_transparence_devient_rgb_sur_fond_blanc(fabrique):
    resultat = valider(fabrique())
    image = ouvrir(resultat)
    assert image.mode == "RGB" and image.size == (32, 32)
    assert image.getpixel((2, 2)) == (255, 255, 255)  # pixel transparent lu blanc
    assert image.getpixel((20, 20)) != (255, 255, 255)  # pixel opaque conservé


@pytest.mark.parametrize("mode", ["1", "L", "RGB", "CMYK"])
def test_jpeg_et_png_de_chaque_mode_admis(mode):
    couleur = {"1": 0, "L": 100, "RGB": (10, 20, 30), "CMYK": (0, 0, 0, 255)}[mode]
    if mode in ("RGB", "L", "CMYK"):
        resultat = valider(enregistrer(Image.new(mode, (40, 30), couleur), "JPEG"))
        assert ouvrir(resultat).mode == "RGB" and (resultat.largeur, resultat.hauteur) == (40, 30)
    if mode in ("1", "L", "RGB"):
        assert ouvrir(valider(enregistrer(Image.new(mode, (40, 30), couleur), "PNG"))).mode == "RGB"


def test_cmyk_en_png_n_existe_pas_et_cmyk_jpeg_noir_reste_sombre():
    resultat = valider(enregistrer(Image.new("CMYK", (40, 30), (0, 0, 0, 255)), "JPEG"))
    pixel = ouvrir(resultat).getpixel((5, 5))
    assert max(pixel) < 80


def test_mpo_deux_images_premiere_seule():
    donnees = enregistrer(
        Image.new("RGB", (50, 40), (255, 0, 0)), "MPO", save_all=True, append_images=[Image.new("RGB", (50, 40), (0, 0, 255))]
    )
    sonde = Image.open(BytesIO(donnees))
    assert sonde.format == "MPO" and sonde.n_frames == 2
    resultat = valider(donnees)
    rouge, _, bleu = ouvrir(resultat).getpixel((10, 10))
    assert rouge > 200 and bleu < 60


@pytest.mark.parametrize(
    "taille, attendu",
    [((1000, 1000), (600, 600)), ((1200, 300), (600, 150)), ((300, 200), (300, 200)), ((16, 16), (16, 16)),
     ((4000, 250), (600, 38)), ((250, 4000), (37, 600)), ((600, 600), (600, 600)), ((601, 20), (600, 20))],
)
def test_reduction_sans_jamais_agrandir(taille, attendu):
    resultat = valider(png(taille))
    assert (resultat.largeur, resultat.hauteur) == attendu
    assert ouvrir(resultat).size == attendu


def test_l_image_stockee_respecte_les_limites_de_stockage():
    resultat = valider(enregistrer(bruit((400, 300), graine=3), "PNG"))
    assert len(resultat.png) <= ie.TAILLE_MAX_STOCKEE and resultat.png.startswith(MAGIQUE)


# --- 3. métadonnées -------------------------------------------------------------------------------------------------


ICC_FAUX = b"\x00\x00\x02\x0cICC-PROFIL-SECRET-TEST" + bytes(range(200))


def jpeg_indiscret(**options) -> bytes:
    exif = Image.Exif()
    exif[0x0110] = APPAREIL_IMAGE_TEST  # modèle d'appareil
    exif[0x0112] = 6  # orientation : à tourner de 90° dans le sens horaire
    exif[0x010E] = f"GPS {GPS_LATITUDE_IMAGE_TEST},{GPS_LONGITUDE_IMAGE_TEST}"
    gps = exif.get_ifd(0x8825)
    gps[1], gps[2], gps[3], gps[4] = "N", (48.0, 51.0, 30.1), "E", (2.0, 17.0, 40.0)
    image = Image.new("RGB", (60, 30), "white")
    image.paste((255, 0, 0), (0, 0, 20, 10))  # repère rouge en haut à gauche
    return enregistrer(image, "JPEG", exif=exif, icc_profile=ICC_FAUX, quality=95, **options)


# Fabriqués à l'import : Pillow journalise (DEBUG) les valeurs qu'il écrit.
# JPEG_INDISCRET est SANS `dpi=` (forme courante d'une photo de téléphone : pas de densité JFIF, Pillow lit alors
# l'EXIF dès l'ouverture, X5b) ; JPEG_INDISCRET_DPI porte la densité.
JPEG_INDISCRET = jpeg_indiscret()
JPEG_INDISCRET_DPI = jpeg_indiscret(dpi=(300, 300))


def mpo_indiscret() -> bytes:
    exif = Image.Exif()
    exif[0x0110] = APPAREIL_IMAGE_TEST
    exif[0x0112] = 6
    gps = exif.get_ifd(0x8825)
    gps[1], gps[2], gps[3], gps[4] = "N", (48.0, 51.0, 30.1), "E", (2.0, 17.0, 40.0)
    image = Image.new("RGB", (60, 30), "white")
    image.paste((255, 0, 0), (0, 0, 20, 10))
    return enregistrer(image, "MPO", save_all=True, append_images=[Image.new("RGB", (60, 30), "blue")], exif=exif)


MPO_INDISCRET = mpo_indiscret()
SECONDE_IMAGE_TEST = "Seconde-Image-Secret-Test"


def mpo_seconde_image_indiscrete() -> bytes:
    """MPO de Pillow + seconde image JPEG portant son propre EXIF (valeur distincte), après l'EOI de la première."""
    exif = Image.Exif()
    exif[0x0110] = SECONDE_IMAGE_TEST
    seconde = enregistrer(Image.new("RGB", (60, 30), "blue"), "JPEG", exif=exif)
    return MPO_INDISCRET + seconde


MPO_SECONDE_INDISCRETE = mpo_seconde_image_indiscrete()


@pytest.mark.parametrize("donnees", [JPEG_INDISCRET, JPEG_INDISCRET_DPI, MPO_INDISCRET], ids=["sans_dpi", "avec_dpi", "mpo"])
def test_le_jpeg_de_test_porte_bien_les_metadonnees(donnees):
    assert APPAREIL_IMAGE_TEST.encode() in donnees
    assert ie._orientation(ie._retirer_app1_app2(donnees)[1]) == 6  # (pas de getexif : il journalise les valeurs)
    if donnees is not MPO_INDISCRET:
        assert b"ICC-PROFIL-SECRET-TEST" in donnees
    assert (b"JFIF\x00\x01\x01\x01" in donnees) == (donnees is JPEG_INDISCRET_DPI)  # densité JFIF en ppp ou non


@pytest.mark.parametrize("donnees", [JPEG_INDISCRET, JPEG_INDISCRET_DPI], ids=["sans_dpi", "avec_dpi"])
def test_jpeg_exif_gps_icc_orientation_tout_disparait_et_l_image_est_tournee(donnees):
    resultat = valider(donnees)
    for marque in (APPAREIL_IMAGE_TEST, GPS_LATITUDE_IMAGE_TEST, GPS_LONGITUDE_IMAGE_TEST, "GPS", "ICC-PROFIL"):
        assert marque.encode() not in resultat.png
    assert types_png(resultat.png)[0] == "IHDR" and types_png(resultat.png)[-1] == "IEND"
    assert set(types_png(resultat.png)) == {"IHDR", "IDAT", "IEND"}
    image = ouvrir(resultat)
    for cle in ("exif", "icc_profile", "dpi"):
        assert cle not in image.info
    assert image.getexif().get(0x0112) is None and len(image.getexif()) == 0
    # Orientation 6 appliquée : 60 x 30 devient 30 x 60 ; le repère rouge passe en haut à DROITE.
    assert image.size == (30, 60) == (resultat.largeur, resultat.hauteur)
    rouge, vert, _ = image.getpixel((24, 5))
    assert rouge > 200 and vert < 80
    assert min(image.getpixel((3, 5))) > 200


def test_png_tous_les_blocs_de_metadonnees_et_html_apres_iend():
    base = png((64, 48))
    html = b"<html><script>alert('HTML-APRES-IEND')</script></html>" * 25
    assert len(html) > 1024
    supplementaires = [
        (b"tEXt", b"Comment\x00" + APPAREIL_IMAGE_TEST.encode()),
        (b"iTXt", b"Title\x00\x00\x00fr\x00titre\x00" + GPS_LATITUDE_IMAGE_TEST.encode()),
        (b"zTXt", b"Author\x00\x00" + zlib.compress(GPS_LONGITUDE_IMAGE_TEST.encode())),
        (b"tIME", struct.pack(">HBBBBB", 2026, 12, 15, 10, 0, 0)),
        (b"iCCP", b"profil\x00\x00" + zlib.compress(ICC_FAUX)),
        (b"eXIf", b"MM\x00*\x00\x00\x00\x08\x00\x00\x00\x00\x00\x00" + APPAREIL_IMAGE_TEST.encode()),
        (b"pHYs", struct.pack(">IIB", 11811, 11811, 1)),
    ]
    donnees = insere_avant_idat(base, supplementaires) + html
    contenu = types_png(donnees)
    assert {"tEXt", "iTXt", "zTXt", "tIME", "iCCP", "eXIf"} <= set(contenu)  # le fichier d'essai les porte bien
    resultat = valider(donnees)
    assert set(types_png(resultat.png)) == {"IHDR", "IDAT", "IEND"}
    assert types_png(resultat.png)[0] == "IHDR" and types_png(resultat.png)[-1] == "IEND"
    for marque in (b"HTML-APRES-IEND", b"<script", APPAREIL_IMAGE_TEST.encode(), GPS_LATITUDE_IMAGE_TEST.encode(),
                   GPS_LONGITUDE_IMAGE_TEST.encode(), b"ICC-PROFIL"):
        assert marque not in resultat.png
    image = ouvrir(resultat)
    assert {"exif", "icc_profile", "dpi"}.isdisjoint(image.info)


def test_octets_ajoutes_apres_la_fin_du_jpeg_disparaissent():
    donnees = jpeg((64, 48)) + b"<html>polyglotte-jpeg</html>"
    assert b"polyglotte-jpeg" not in valider(donnees).png


# --- 4. déterminisme ------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("fabrique", [lambda: png((120, 80)), lambda: JPEG_INDISCRET, _rgba])
def test_memes_octets_pour_la_meme_entree(fabrique):
    donnees = fabrique()
    assert valider(donnees).png == valider(donnees).png


# --- ImageValidee, relecture, aucun réglage global ----------------------------------------------------------------------


def test_repr_de_l_image_validee_sans_octets():
    resultat = valider(png((64, 48)))
    assert resultat.png and "png" not in repr(resultat) and repr(resultat.png[:12]) not in repr(resultat)
    assert repr(resultat) == f"ImageValidee(largeur={resultat.largeur}, hauteur={resultat.hauteur})"


def test_la_relecture_du_resultat_est_un_defaut_de_programme_pas_un_refus(monkeypatch):
    grosse = png((700, 700))
    monkeypatch.setattr(ie, "_reencoder", lambda image, exif=None: grosse)
    with pytest.raises(RuntimeError):
        valider(png((64, 48)))
    monkeypatch.undo()
    monkeypatch.setattr(ie, "TAILLE_MAX_STOCKEE", 100)
    with pytest.raises(RuntimeError):
        valider(png((64, 48)))
    monkeypatch.undo()
    monkeypatch.setattr(ie, "_reencoder", lambda image, exif=None: enregistrer(Image.new("L", (30, 30)), "PNG"))
    with pytest.raises(RuntimeError):
        valider(png((64, 48)))


def test_aucun_reglage_global_de_pillow_modifie():
    from PIL import PngImagePlugin

    avant = (Image.MAX_IMAGE_PIXELS, ImageFile.LOAD_TRUNCATED_IMAGES, PngImagePlugin.MAX_TEXT_CHUNK,
             PngImagePlugin.MAX_TEXT_MEMORY, list(warnings.filters))
    valider(png((64, 48)))
    with pytest.raises(ErreurImage):
        valider(b"pas une image")
    assert (Image.MAX_IMAGE_PIXELS, ImageFile.LOAD_TRUNCATED_IMAGES, PngImagePlugin.MAX_TEXT_CHUNK,
            PngImagePlugin.MAX_TEXT_MEMORY, list(warnings.filters)) == avant


def test_constantes_de_la_conception():
    assert (ie.TAILLE_MAX_IMAGE, ie.COTE_MIN, ie.COTE_MAX, ie.PIXELS_MAX, ie.COTE_STOCKE_MAX, ie.TAILLE_MAX_STOCKEE) == (
        409_600, 16, 4000, 1_000_000, 600, 1_200_000)
    assert ie.NATURES == ("logo", "cachet")


def test_cohérence_des_limites_d_envoi_f31():
    from starlette.formparsers import MultiPartParser

    from app.securite import entetes

    assert ie.TAILLE_MAX_IMAGE + 16 * 1024 <= entetes.TAILLE_MAX_REQUETE <= MultiPartParser.spool_max_size


# --- orientation EXIF lue par le module (sans `getexif`) --------------------------------------------------------


def _jpeg_orientation(valeur, ordre="<"):
    image = Image.new("RGB", (60, 30), "white")
    image.paste((255, 0, 0), (0, 0, 20, 10))
    image.paste((0, 0, 255), (40, 20, 60, 30))
    exif = Image.Exif()
    exif[0x0112] = valeur
    return enregistrer(image, "JPEG", exif=exif, quality=100, subsampling=0)


@pytest.mark.parametrize("valeur", range(1, 9))
def test_les_huit_orientations_comme_la_reference_de_pillow(valeur):
    from PIL import ImageChops, ImageOps

    donnees = _jpeg_orientation(valeur)
    attendu = ImageOps.exif_transpose(Image.open(BytesIO(donnees))).convert("RGB")
    obtenu = ouvrir(valider(donnees))
    assert obtenu.size == attendu.size == ((30, 60) if valeur >= 5 else (60, 30))
    assert ImageChops.difference(obtenu, attendu).getbbox() is None  # identique pixel par pixel


def test_orientation_en_gros_boutiste():
    exif = b"Exif\x00\x00MM\x00*\x00\x00\x00\x08\x00\x01\x01\x12\x00\x03\x00\x00\x00\x01\x00\x06\x00\x00\x00\x00\x00\x00"
    assert ie._orientation(exif) == 6
    assert ie._orientation(exif.replace(b"\x00\x06\x00\x00", b"\x00\x09\x00\x00")) == 1  # valeur hors 1 à 8
    assert ie._orientation(exif.replace(b"\x00\x03\x00\x00\x00\x01", b"\x00\x04\x00\x00\x00\x01")) == 1  # mauvais type
    assert ie._orientation(exif.replace(b"\x00\x03\x00\x00\x00\x01", b"\x00\x03\x00\x00\x00\x02")) == 1  # mauvais compte


@pytest.mark.parametrize("exif", [None, "texte", b"", b"Exif\x00\x00", b"II*\x00", b"II*\x00\xff\xff\xff\xff\x00\x00",
                                  b"II*\x00\x08\x00\x00\x00\xff\xff", b"XX*\x00" + b"\x00" * 40,
                                  b"II*\x00\x08\x00\x00\x00\x01\x00\x12\x01\x03\x00\x01\x00\x00\x00"])
def test_exif_hostile_ou_tronque_donne_l_orientation_neutre(exif):
    assert ie._orientation(exif) == 1


def test_exif_hostile_dans_un_jpeg_n_empeche_pas_le_ré_encodage():
    donnees = bytearray(_jpeg_orientation(6))
    i = donnees.index(b"Exif\x00\x00")
    donnees[i + 6 : i + 20] = b"\xff" * 14  # en-tête TIFF détruit
    resultat = valider(bytes(donnees))
    assert (resultat.largeur, resultat.hauteur) == (60, 30)  # non tourné, accepté


# --- X5b : segments APP1 et APP2 retirés AVANT l'ouverture par Pillow ------------------------------------------------

DONNEES_INDISCRETES = [JPEG_INDISCRET, JPEG_INDISCRET_DPI, MPO_INDISCRET, MPO_SECONDE_INDISCRETE]
IDENTIFIANTS = ["jpeg_sans_dpi", "jpeg_avec_dpi", "mpo", "mpo_seconde_image_exif_distinct"]


@pytest.mark.parametrize("donnees", DONNEES_INDISCRETES, ids=IDENTIFIANTS)
def test_aucun_enregistrement_ni_valeur_de_test_dans_les_journaux_debug(caplog, donnees):
    caplog.set_level(logging.DEBUG)
    valider(donnees)
    enregistrements = list(caplog.get_records("call"))
    assert [r.name for r in enregistrements if r.name.startswith("PIL.TiffImagePlugin")] == []
    texte = " ".join(r.getMessage() for r in enregistrements)
    for valeur in (APPAREIL_IMAGE_TEST, GPS_LATITUDE_IMAGE_TEST, GPS_LONGITUDE_IMAGE_TEST, SECONDE_IMAGE_TEST):
        assert valeur not in texte


@pytest.mark.parametrize("donnees", DONNEES_INDISCRETES, ids=IDENTIFIANTS)
def test_aucun_analyseur_tiff_n_est_ouvert_pendant_valider(monkeypatch, donnees):
    from PIL import TiffImagePlugin

    appels = []
    original = TiffImagePlugin.ImageFileDirectory_v2.load
    monkeypatch.setattr(
        TiffImagePlugin.ImageFileDirectory_v2, "load", lambda self, *a, **k: appels.append(1) or original(self, *a, **k)
    )
    resultat = valider(donnees)
    assert appels == [] and (resultat.largeur, resultat.hauteur) == (30, 60)  # orientation 6 toujours appliquée


def _segments(donnees: bytes) -> list[tuple[int, bytes]]:
    """(marqueur, segment entier) jusqu'à SOS."""
    resultat, i = [], 2
    while donnees[i + 1] != 0xDA:
        (n,) = struct.unpack(">H", donnees[i + 2 : i + 4])
        resultat.append((donnees[i + 1], donnees[i : i + 2 + n]))
        i += 2 + n
    return resultat


@pytest.mark.parametrize("donnees", DONNEES_INDISCRETES, ids=IDENTIFIANTS)
def test_le_retrait_enleve_app1_et_app2_et_garde_le_reste(donnees):
    avant = {m for m, _ in _segments(donnees)}
    assert 0xE1 in avant and (0xE2 in avant or donnees is not MPO_INDISCRET)
    net, exif = ie._retirer_app1_app2(donnees)
    apres = _segments(net)
    assert {m for m, _ in apres} & {0xE1, 0xE2} == set()
    assert [s for m, s in apres] == [s for m, s in _segments(donnees) if m not in (0xE1, 0xE2)]  # reste identique
    assert net[net.index(b"\xff\xda") :] == donnees[donnees.index(b"\xff\xda") :]  # données après SOS intactes
    assert exif is not None and exif.startswith(b"Exif\x00\x00") and ie._orientation(exif) == 6
    assert APPAREIL_IMAGE_TEST.encode() not in net[: net.index(b"\xff\xda")]  # (un MPO garde sa 2e image après EOI)


def test_le_mpo_porte_bien_un_app2_avant_le_retrait():
    assert 0xE2 in {m for m, _ in _segments(MPO_INDISCRET)}
    net, _ = ie._retirer_app1_app2(MPO_INDISCRET)
    assert Image.open(BytesIO(net)).format == "JPEG"  # devenu un JPEG d'une image


def test_seul_le_premier_app1_exif_fournit_l_orientation():
    def app1(charge: bytes) -> bytes:
        return b"\xff\xe1" + struct.pack(">H", len(charge) + 2) + charge

    tiff = lambda v: (b"II*\x00\x08\x00\x00\x00\x01\x00\x12\x01\x03\x00\x01\x00\x00\x00" + struct.pack("<H", v) + b"\x00\x00\x00\x00\x00\x00")  # noqa: E731 - fabrique locale d'un TIFF où seule l'orientation varie
    base = jpeg((64, 48))
    xmp = app1(b"http://ns.adobe.com/xap/1.0/\x00<x/>")
    deux = base[:2] + xmp + app1(b"Exif\x00\x00" + tiff(3)) + app1(b"Exif\x00\x00" + tiff(8)) + base[2:]
    net, exif = ie._retirer_app1_app2(deux)
    assert ie._orientation(exif) == 3 and b"xap" not in net and net == base  # XMP (APP1) retiré aussi


def test_app0_app14_tables_et_remplissage_sont_recopies_ou_admis():
    base = jpeg((64, 48))
    avec_remplissage = base[:2] + b"\xff\xff\xff" + base[2:]
    assert ie._retirer_app1_app2(avec_remplissage)[0] == base  # le remplissage FF est admis (et non recopié)
    assert valider(base).largeur == 64
    net, _ = ie._retirer_app1_app2(base)
    assert net == base  # APP0, tables, SOF : recopiés tels quels


@pytest.mark.parametrize("marqueur", [0x01, 0xD0, 0xD3, 0xD7, 0xD8, 0xD9])
def test_tem_rst_soi_et_eoi_avant_sos_sont_refus_illisible(marqueur):
    base = jpeg((64, 48))
    donnees = base[:2] + b"\xff" + bytes([marqueur]) + base[2:]
    assert refus(donnees) == "illisible"
    with pytest.raises(ErreurImage):
        ie._retirer_app1_app2(donnees)


def test_cmyk_adobe_app14_conserve_reste_sombre():
    donnees = enregistrer(Image.new("CMYK", (40, 30), (0, 0, 0, 255)), "JPEG")
    assert 0xEE in {m for m, _ in _segments(donnees)}  # APP14 d'Adobe présent
    assert 0xEE in {m for m, _ in _segments(ie._retirer_app1_app2(donnees)[0])}
    assert max(ouvrir(valider(donnees)).getpixel((5, 5))) < 80


def test_les_octets_qui_ne_sont_pas_un_jpeg_sont_rendus_tels_quels():
    for donnees in (png((64, 48)), b"", b"\xff", b"GIF89a", b"\xff\xd9"):
        assert ie._retirer_app1_app2(donnees) == (donnees, None)


def _jpeg_avec(apres_soi: bytes) -> bytes:
    return b"\xff\xd8" + apres_soi


STRUCTURES_HOSTILES = {
    "longueur_0": _jpeg_avec(b"\xff\xe1\x00\x00" + b"Exif\x00\x00" + b"\xff\xda\x00\x02"),
    "longueur_1": _jpeg_avec(b"\xff\xe2\x00\x01" + b"\xff\xda\x00\x02"),
    "longueur_au_dela_de_la_fin": _jpeg_avec(b"\xff\xe1\xff\xff" + b"Exif\x00\x00" * 4),
    "longueur_au_dela_d_un_octet": _jpeg_avec(b"\xff\xe0\x00\x0b" + b"JFIF\x00"),
    "longueur_tronquee": _jpeg_avec(b"\xff\xe1\x00"),
    "octet_autre_que_ff": _jpeg_avec(b"\x00\xe1\x00\x02\xff\xda\x00\x02"),
    "octet_autre_que_ff_apres_segment": _jpeg_avec(b"\xff\xe0\x00\x02" + b"\x12\x34"),
    "coupe_avant_sos": _jpeg_avec(b"\xff\xe0\x00\x04\x00\x00"),
    "coupe_apres_soi": _jpeg_avec(b""),
    "coupe_apres_ff": _jpeg_avec(b"\xff"),
    "dix_mille_segments_vides": _jpeg_avec(b"\xff\xfe\x00\x02" * 10_000),
    "remplissage_sans_fin": _jpeg_avec(b"\xff" * 5000),
}


@pytest.mark.parametrize("nom", sorted(STRUCTURES_HOSTILES))
def test_structures_jpeg_hostiles_code_illisible_sans_autre_exception(nom):
    donnees = STRUCTURES_HOSTILES[nom]
    assert len(donnees) <= ie.TAILLE_MAX_IMAGE
    with pytest.raises(ErreurImage) as e:
        ie._retirer_app1_app2(donnees)
    assert e.value.code == "illisible"
    assert refus(donnees) == "illisible"


def test_la_longueur_d_un_segment_est_controlee_avant_toute_copie():
    """Un APP1 déclaré plus long que les octets restants est refusé, il n'est pas lu en silence (borne exacte)."""
    base = jpeg((64, 48))
    exact = base[:2] + b"\xff\xe1\x00\x06ABCD" + base[2:]
    assert ie._retirer_app1_app2(exact)[0] == base
    trop_long = base[:2] + b"\xff\xe1\x00\x07ABCD" + base[2:]  # un octet de plus que déclaré : avale le FF suivant
    assert refus(trop_long) == "illisible"
    seul = b"\xff\xd8\xff\xe1\x00\x06ABCD"
    assert refus(seul + b"") == "illisible"  # fin atteinte sans SOS ni EOI
    assert refus(b"\xff\xd8\xff\xe1\x00\x07ABCD") == "illisible"  # segment dépasse la fin de 1 octet


def test_la_taille_est_controlee_avant_le_parcours_des_segments():
    assert refus(b"\xff\xd8" + b"\xff\xfe\x00\x02" * (ie.TAILLE_MAX_IMAGE // 4)) == "taille"


def test_aucune_tranche_ne_depasse_la_fin_des_octets_la_longueur_est_controlee_avant_la_copie():
    """Garde structurelle (espion) : la borne de longueur et l'échec ultérieur « octet autre que FF » se recouvrent
    (sans le contrôle, le refus vient quand même au tour suivant) ; seul l'espion sépare les deux protections."""

    class Espion(bytes):
        tranches: ClassVar[list] = []

        def __getitem__(self, cle):
            if isinstance(cle, slice):
                Espion.tranches.append((cle.start, cle.stop, len(self)))
            return bytes.__getitem__(self, cle)

    base = jpeg((64, 48))
    for donnees in (base[:2] + b"\xff\xe1\x00\x07ABCD", base[:2] + b"\xff\xe1\xff\xffABCD", base[:2] + b"\xff\xe1\x00\x06ABCD"):
        Espion.tranches = []
        suite = Espion(donnees)
        try:
            ie._retirer_app1_app2(suite)
        except ErreurImage:
            pass
        assert all(stop is None or stop <= taille for _, stop, taille in Espion.tranches), (donnees, Espion.tranches)
    assert any(stop is not None and stop > 2 for _, stop, _ in Espion.tranches)  # dernier cas (valide) : l'espion voit des tranches


# --- X5c : le parcours lit exactement les marqueurs que lit Pillow (liste fermée avant SOS) --------------------------


def test_les_marqueurs_admis_sont_ceux_que_pillow_lit_avec_une_longueur():
    from PIL import JpegImagePlugin

    de_pillow = {cle & 0xFF for cle, (_, _, gestionnaire) in JpegImagePlugin.MARKER.items() if gestionnaire is not None}
    assert de_pillow - {0xDA} == set(ie.MARQUEURS_A_LONGUEUR)  # SOS (« Skip ») termine le parcours, il n'est pas admis
    assert 0xDA not in ie.MARQUEURS_A_LONGUEUR
    assert {0xC8, 0x00, 0x01, 0xD8, 0xD9, *range(0xD0, 0xD8), *range(0xF0, 0xFE)}.isdisjoint(ie.MARQUEURS_A_LONGUEUR)
    assert {0xC0, 0xC4, 0xDB, 0xDD, 0xE0, 0xE1, 0xE2, 0xEE, 0xFE} <= set(ie.MARQUEURS_A_LONGUEUR)


def _app1_cache() -> bytes:
    exif = Image.Exif()
    exif[0x0110] = APPAREIL_IMAGE_TEST
    gps = exif.get_ifd(0x8825)
    gps[1], gps[2], gps[3], gps[4] = "N", (48.0, 51.0, 30.1), "E", (2.0, 17.0, 40.0)
    charge = b"Exif\x00\x00" + exif.tobytes()
    return b"\xff\xe1" + struct.pack(">H", len(charge) + 2) + charge


# Fabriqués à l'import (Pillow journalise ce qu'il écrit, pas ce que le test contrôle) : JPEG SANS densité JFIF.
BASE_SANS_DENSITE = jpeg((64, 48), couleur="green")
APP1_CACHE = _app1_cache()
assert b"JFIF\x00\x01\x01\x01" not in BASE_SANS_DENSITE  # Pillow lit alors l'EXIF dès l'ouverture


def _forme(nom):
    """`FF D8`, marqueur `m` dont la « longueur » couvre un APP1 Exif, puis le JPEG ordinaire ; ou EOI avant l'APP1."""
    base, app1 = BASE_SANS_DENSITE, APP1_CACHE
    if nom == "eoi_avant_sos":
        return base[:2] + b"\xff\xd9" + app1 + base[2:]
    return base[:2] + b"\xff" + bytes([nom]) + struct.pack(">H", len(app1) + 2) + app1 + base[2:]


@pytest.mark.parametrize("forme", [*range(0xFF), "eoi_avant_sos"], ids=[f"{m:02X}" for m in range(0xFF)] + ["eoi_avant_sos"])
def test_differentiel_aucun_marqueur_ne_cache_un_app1_a_pillow(caplog, monkeypatch, forme):
    """Pour chaque octet `m` de 00 à FE et la forme « EOI avant SOS » : aucune valeur de test en DEBUG, aucun
    enregistrement TIFF, aucun appel à l'analyseur TIFF ; l'issue est « accepté » ou `illisible`, rien d'autre."""
    from PIL import TiffImagePlugin

    appels = []
    original = TiffImagePlugin.ImageFileDirectory_v2.load
    monkeypatch.setattr(
        TiffImagePlugin.ImageFileDirectory_v2, "load", lambda self, *a, **k: appels.append(1) or original(self, *a, **k)
    )
    donnees = _forme(forme)
    caplog.set_level(logging.DEBUG)
    try:
        valider(donnees)
    except ErreurImage as e:
        assert e.code in ("illisible", "format")  # refus par le parcours ou par Pillow ; aucune autre exception
    enregistrements = list(caplog.get_records("call"))
    assert appels == []
    assert [r.name for r in enregistrements if r.name.startswith("PIL.TiffImagePlugin")] == []
    texte = " ".join(r.getMessage() for r in enregistrements)
    for valeur in (APPAREIL_IMAGE_TEST, GPS_LATITUDE_IMAGE_TEST, GPS_LONGITUDE_IMAGE_TEST):
        assert valeur not in texte


def test_le_differentiel_couvre_des_formes_acceptees_et_refusees():
    """Garde du différentiel : les formes ne sont pas toutes refusées (sinon le test ne prouverait rien du retrait)."""
    resultats = {}
    for forme in (0xE1, 0xE2, 0xFE, 0x00, 0xD9, "eoi_avant_sos"):
        try:
            valider(_forme(forme))
            resultats[forme] = "accepte"
        except ErreurImage as e:
            resultats[forme] = e.code
    assert resultats[0xE1] == "accepte" and resultats[0xE2] == "accepte" and resultats[0xFE] == "accepte"
    assert resultats[0x00] == resultats[0xD9] == resultats["eoi_avant_sos"] == "illisible"
