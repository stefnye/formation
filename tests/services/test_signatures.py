"""Signatures PNG (M11, E1 à E4) : contrôle avant décodage, ré-encodage, signature vide."""

import base64
import struct
import zlib
from io import BytesIO

import pytest
from PIL import Image, PngImagePlugin

from app.services import signatures
from app.services.signatures import ErreurSignature, valider
from tests.conftest import CHAMP_SIGNATURE_TEST, PNG_CANVAS_TEST, champ_signature

PREFIXE = "data:image/png;base64,"


def _png(image: Image.Image, **options) -> bytes:
    sortie = BytesIO()
    image.save(sortie, format="PNG", **options)
    return sortie.getvalue()


def _canvas(pixels_encres: int = 600, alpha: int = 255, gris: int = 0, fond=(0, 0, 0, 0), taille=(600, 200)):
    """Canvas dont `pixels_encres` pixels (première ligne, puis suivantes) portent la couleur d'encre."""
    image = Image.new("RGBA", taille, fond)
    largeur = taille[0]
    for i in range(min(pixels_encres, taille[0] * taille[1])):
        image.putpixel((i % largeur, i // largeur), (gris, gris, gris, alpha))
    return image


def _chunks(png: bytes) -> list[bytes]:
    """Types des blocs d'un PNG."""
    assert png.startswith(b"\x89PNG\r\n\x1a\n")
    types, position = [], 8
    while position < len(png):
        longueur, type_ = struct.unpack(">I4s", png[position:position + 8])
        types.append(type_)
        position += 12 + longueur
    return types


def _bloc(type_: bytes, donnees: bytes) -> bytes:
    return struct.pack(">I", len(donnees)) + type_ + donnees + struct.pack(">I", zlib.crc32(type_ + donnees))


def _png_brut(largeur: int, hauteur: int) -> bytes:
    """PNG à l'en-tête forgé : dimensions annoncées sans données d'image correspondantes."""
    ihdr = struct.pack(">IIBBBBB", largeur, hauteur, 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + _bloc(b"IHDR", ihdr) + _bloc(b"IDAT", zlib.compress(b"\0")) + _bloc(b"IEND", b"")


def _refuse(champ, code="illisible"):
    with pytest.raises(ErreurSignature) as erreur:
        valider(champ)
    assert erreur.value.code == code
    return erreur.value


# --- acceptation et ré-encodage (E4) ---
def test_signature_valide_reencodee():
    resultat = valider(CHAMP_SIGNATURE_TEST)
    assert resultat != PNG_CANVAS_TEST
    image = Image.open(BytesIO(resultat))
    assert (image.format, image.mode, image.size) == ("PNG", "LA", (600, 200))
    assert not set(_chunks(resultat)) & {b"tEXt", b"zTXt", b"iTXt", b"eXIf", b"iCCP"}
    assert len(resultat) <= signatures.TAILLE_MAX_SIGNATURE


def test_les_metadonnees_recues_ne_sont_pas_conservees():
    infos = PngImagePlugin.PngInfo()
    infos.add_text("Commentaire", "contenu-cache-a-supprimer")
    infos.add_itxt("Autre", "autre-contenu-cache")
    exif = Image.Exif()
    exif[0x010E] = "description-exif-cachee"
    recu = _png(_canvas(), pnginfo=infos, exif=exif)
    assert b"contenu-cache-a-supprimer" in recu and b"eXIf" in _chunks(recu)  # le témoin contient bien les blocs
    resultat = valider(champ_signature(recu))
    assert b"contenu-cache" not in resultat and b"autre-contenu" not in resultat and b"exif-cachee" not in resultat
    assert not set(_chunks(resultat)) & {b"tEXt", b"zTXt", b"iTXt", b"eXIf"}


@pytest.mark.parametrize("mode", ["L", "RGB", "P", "1"])
def test_autres_modes_acceptes_et_ramenes_a_la_(mode):
    dessin = _canvas(fond=(255, 255, 255, 255), pixels_encres=600).convert(mode)
    resultat = valider(champ_signature(_png(dessin)))
    assert Image.open(BytesIO(resultat)).mode == "LA"


def test_png_avec_transparence_de_palette():
    palette = Image.new("P", (600, 200), 0)
    palette.putpalette([255, 255, 255, 0, 0, 0] + [0] * 756)
    for i in range(600):
        palette.putpixel((i, 5), 1)
    resultat = valider(champ_signature(_png(palette, transparency=0)))
    assert Image.open(BytesIO(resultat)).mode == "LA"


# --- champ : préfixe, longueur, base64 (E1) ---
@pytest.mark.parametrize(
    "champ",
    [
        "data:image/jpeg;base64," + base64.b64encode(PNG_CANVAS_TEST).decode(),
        base64.b64encode(PNG_CANVAS_TEST).decode(),  # préfixe absent
        " " + CHAMP_SIGNATURE_TEST,
        "DATA:image/png;base64," + base64.b64encode(PNG_CANVAS_TEST).decode(),
        "",
        PREFIXE,
        PREFIXE + "!!!!",
        PREFIXE + "abc",  # remplissage incorrect
    ],
)
def test_champs_mal_formes_refuses(champ):
    _refuse(champ)


def test_base64_avec_espace_ou_retour_a_la_ligne_refuse():
    for parasite in (" ", "\n", "\r\n", "\t"):
        champ = CHAMP_SIGNATURE_TEST[:200] + parasite + CHAMP_SIGNATURE_TEST[200:]
        _refuse(champ)  # `b64decode` sans `validate=True` ignorerait ce caractère
    _refuse(CHAMP_SIGNATURE_TEST + "\n")


def test_champ_trop_long_refuse_sans_decodage(monkeypatch):
    def interdit(*args, **kwargs):
        raise AssertionError("décodage tenté sur un champ trop long")

    monkeypatch.setattr(signatures.base64, "b64decode", interdit)
    assert signatures.LONGUEUR_MAX_CHAMP == 22 + 136_536
    _refuse(PREFIXE + "A" * 136_537)
    _refuse(PREFIXE + "A" * 5_000_000)


def test_longueur_maximale_du_champ_acceptee_a_la_limite():
    # PNG valide complété par des octets de queue : exactement 102 400 octets (limite) puis 102 401 (refusé).
    base = valider(CHAMP_SIGNATURE_TEST)
    limite = base + b"\0" * (signatures.TAILLE_MAX_SIGNATURE - len(base))
    assert len(limite) == signatures.TAILLE_MAX_SIGNATURE
    assert valider(champ_signature(limite))
    _refuse(champ_signature(limite + b"\0"))


# --- octets décodés : taille, format (E1) ---
def test_png_de_102401_octets_refuse():
    recu = PNG_CANVAS_TEST + b"\0" * (102_401 - len(PNG_CANVAS_TEST))
    assert len(recu) == 102_401
    _refuse(champ_signature(recu))


def test_taille_decodee_controlee_independamment_de_la_longueur_du_champ(monkeypatch):
    """Si la borne de longueur du champ était relâchée, la borne en octets décodés doit encore refuser."""
    monkeypatch.setattr(signatures, "LONGUEUR_MAX_CHAMP", 10_000_000)
    recu = PNG_CANVAS_TEST + b"\0" * (102_401 - len(PNG_CANVAS_TEST))
    _refuse(champ_signature(recu))


@pytest.mark.parametrize(
    "octets",
    [
        b"\xff\xd8\xff\xe0" + b"\0" * 200,  # JPEG
        b"GIF89a" + b"\0" * 200,
        b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>',
        b"<html><script>alert(1)</script></html>",
        b"\x89PNG\r\n\x1a\n<html><script>alert(1)</script></html>",  # HTML derrière les octets magiques
        b"\x89PNG\r\n\x1a\n",
        b"",
        PNG_CANVAS_TEST[: len(PNG_CANVAS_TEST) // 2],  # tronqué
    ],
)
def test_contenus_non_png_refuses(octets):
    _refuse(champ_signature(octets))


def test_png_qui_ne_decode_pas_refuse():
    recu = bytearray(PNG_CANVAS_TEST)
    i = recu.index(b"IDAT") + 8
    recu[i:i + 20] = b"\xff" * 20  # données d'image corrompues
    _refuse(champ_signature(bytes(recu)))


# --- dimensions (E2) ---
@pytest.mark.parametrize("taille", [(599, 200), (600, 201), (601, 200), (300, 100), (1200, 400), (1, 1)])
def test_dimensions_autres_que_600_x_200_refusees(taille):
    _refuse(champ_signature(_png(_canvas(taille=taille, pixels_encres=400))))


def test_dimensions_controlees_avant_load(monkeypatch):
    def interdit(self, *args, **kwargs):
        raise AssertionError("load() appelé avant le contrôle des dimensions")

    monkeypatch.setattr(PngImagePlugin.PngImageFile, "load", interdit)
    _refuse(champ_signature(_png(_canvas(taille=(599, 200), pixels_encres=400))))
    _refuse(champ_signature(_png_brut(10_000, 10_000)))
    _refuse(champ_signature(_png_brut(1_500, 1_000)))  # entre 1 et 2 millions de pixels : avertissement de Pillow


def test_en_tete_forge_10000_x_10000_refuse():
    _refuse(champ_signature(_png_brut(10_000, 10_000)))
    _refuse(champ_signature(_png_brut(2**31 - 1, 2**31 - 1)))


def test_bloc_ztxt_de_1_mio_decompresse_refuse():
    infos = PngImagePlugin.PngInfo()
    infos.add_text("bombe", "a" * 1_048_576, zip=True)
    recu = _png(_canvas(), pnginfo=infos)
    assert len(recu) < signatures.TAILLE_MAX_SIGNATURE  # petit une fois compressé : seule la limite de Pillow protège
    _refuse(champ_signature(recu))


def test_reglages_de_pillow():
    assert Image.MAX_IMAGE_PIXELS == 1_000_000
    assert PngImagePlugin.MAX_TEXT_CHUNK == 64 * 1024
    assert PngImagePlugin.MAX_TEXT_MEMORY == 64 * 1024


# --- signature vide (E3) ---
def test_canvas_transparent_vide(outils):
    erreur = _refuse(outils.signature_vide(), "vide")
    assert str(erreur) == "La signature est vide. Signez dans le cadre, puis validez."


def test_seuil_d_encre_239_refuse_240_accepte():
    assert signatures.ENCRE_MIN_PIXELS == 240
    _refuse(champ_signature(_png(_canvas(pixels_encres=239))), "vide")
    assert valider(champ_signature(_png(_canvas(pixels_encres=240))))
    assert valider(champ_signature(_png(_canvas(pixels_encres=241))))


def test_encre_peu_opaque_ne_compte_pas():
    _refuse(champ_signature(_png(_canvas(pixels_encres=400, alpha=127))), "vide")
    assert valider(champ_signature(_png(_canvas(pixels_encres=400, alpha=128))))


def test_encre_trop_claire_ne_compte_pas():
    _refuse(champ_signature(_png(_canvas(pixels_encres=400, gris=128))), "vide")
    assert valider(champ_signature(_png(_canvas(pixels_encres=400, gris=127))))


def test_png_opaque_blanc_refuse():
    _refuse(champ_signature(_png(Image.new("RGB", (600, 200), "white"))), "vide")
    _refuse(champ_signature(_png(Image.new("RGBA", (600, 200), (255, 255, 255, 255)))), "vide")


def test_png_opaque_avec_trait_noir_accepte():
    dessin = _canvas(pixels_encres=400, fond=(255, 255, 255, 255))
    resultat = valider(champ_signature(_png(dessin)))
    assert Image.open(BytesIO(resultat)).size == (600, 200)


def test_png_entierement_noir_et_transparent_vide():
    """Pixels noirs mais alpha 0 (fond transparent noir) : aucune encre."""
    _refuse(champ_signature(_png(Image.new("RGBA", (600, 200), (0, 0, 0, 0)))), "vide")


# --- messages et journaux ---
def test_les_messages_ne_contiennent_aucune_donnee(caplog):
    champ = PREFIXE + "SECRET-RECU-" + "A" * 20
    erreur = _refuse(champ)
    assert str(erreur) == "La signature n'a pas pu être lue. Effacez et signez de nouveau."
    assert "SECRET" not in str(erreur) and "SECRET" not in repr(erreur)
    assert erreur.__cause__ is None
    assert erreur.__suppress_context__ is True  # `from None` : aucune trace de l'entrée
    assert caplog.records == []


def test_code_inconnu_refuse():
    with pytest.raises(ValueError):
        ErreurSignature("autre")


def test_aucun_journal_dans_le_module():
    source = signatures.__loader__.get_source(signatures.__name__)
    assert "logging" not in source and "print(" not in source
