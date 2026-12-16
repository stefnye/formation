"""Contrôle et ré-encodage du logo et du cachet de l'en-tête (conception F25 à F27, M31).

Module pur : aucun accès à la base, au réseau ni au disque, aucun journal (la route journalise la nature et le
code seuls). Ordre des contrôles (F26) : taille -> ouverture limitée à PNG et JPEG -> format -> dimensions lues
dans l'en-tête, AVANT `load()` -> une seule image -> mode -> `load()` dans un `try`. Le résultat est une image
NEUVE (RGB sur fond blanc) ré-encodée en PNG sans métadonnée : le fichier d'origine n'est jamais conservé.

Aucun réglage global de Pillow n'est modifié ici (`MAX_IMAGE_PIXELS`, filtre `warnings`, etc. ne sont pas
fiables) : la protection effective est le contrôle explicite des dimensions.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field
from io import BytesIO

from PIL import Image

TAILLE_MAX_IMAGE = 409_600  # 400 Kio : fichier reçu (la route lit au plus TAILLE_MAX_IMAGE + 1 octet)
COTE_MIN = 16
COTE_MAX = 4000
PIXELS_MAX = 1_000_000
COTE_STOCKE_MAX = 600
TAILLE_MAX_STOCKEE = 1_200_000  # octets du PNG stocké (identique au CHECK SQL)
NATURES = ("logo", "cachet")

MAGIQUE_PNG = b"\x89PNG\r\n\x1a\n"
_FORMATS_ACCEPTES = {"PNG", "JPEG", "MPO"}
_MODES_ACCEPTES = {"1", "L", "LA", "P", "RGB", "RGBA"}

MESSAGES = {
    "format": "Format non accepté : envoyez une image PNG ou JPEG.",
    "taille": "L'image dépasse 400 Kio.",
    "dimensions": (
        "L'image est trop grande : 1 million de pixels au plus (par exemple 1000 × 1000), "
        "16 à 4000 pixels de côté."
    ),
    "illisible": "L'image n'a pas pu être lue.",
}


class ErreurImage(Exception):
    """Image refusée ; `code` ∈ {format, taille, dimensions, illisible}. Le message ne contient aucune valeur."""

    def __init__(self, code: str) -> None:
        if code not in MESSAGES:
            raise ValueError("Code d'image inconnu.")
        self.code = code
        super().__init__(MESSAGES[code])


@dataclass(frozen=True)
class ImageValidee:
    """PNG ré-encodé (RGB, 600 × 600 au plus, sans métadonnée) prêt à être stocké."""

    png: bytes = field(repr=False)  # un logo peut représenter une personne
    largeur: int
    hauteur: int


def _ouvrir(octets: bytes) -> Image.Image:
    """Ouverture limitée à PNG et JPEG ; l'en-tête seul est lu."""
    try:
        return Image.open(BytesIO(octets), formats=["PNG", "JPEG"])
    except (Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise ErreurImage("dimensions") from None
    except Exception:  # noqa: BLE001 - tout ce que Pillow ne sait pas ouvrir sainement est « format »
        raise ErreurImage("format") from None


# Marqueurs JPEG admis avant le premier SOS (X5c) : ceux que `JpegImagePlugin._open` lit aussi avec une longueur
# (SOF C0 à C7 et C9 à CF, DHT, DAC, DQT, DNL, DRI, DHP, EXP, APPn, COM). Tout autre marqueur est refusé : un filtre
# qui recopie ce qu'il ne comprend pas doit comprendre exactement ce que comprend le lecteur qu'il protège.
MARQUEURS_A_LONGUEUR = frozenset(
    [*range(0xC0, 0xC8), *range(0xC9, 0xD0), *range(0xDB, 0xF0), 0xFE]
)


def _retirer_app1_app2(octets: bytes) -> tuple[bytes, bytes | None]:
    """Pour un JPEG : octets SANS segments APP1 et APP2, et charge du premier APP1 « Exif\\0\\0 » (ou `None`).

    Pillow lit l'EXIF dès l'ouverture d'un JPEG sans densité JFIF et d'un MPO (APP2) et journalise alors en DEBUG
    la valeur des étiquettes (X5b) : ces segments sont retirés AVANT `Image.open`. Parcours borné par la longueur
    des octets, jusqu'au premier `SOS` (le reste est recopié tel quel), liste fermée de marqueurs (X5c).
    Structure invalide ou marqueur hors liste -> `ErreurImage("illisible")`.
    Octets qui ne commencent pas par `FF D8` : rendus tels quels (PNG et autres).
    """
    if octets[:2] != b"\xff\xd8":
        return octets, None
    n = len(octets)
    sortie = [octets[:2]]
    exif = None
    pos = 2
    while True:
        if pos >= n or octets[pos] != 0xFF:
            raise ErreurImage("illisible")
        while pos + 1 < n and octets[pos + 1] == 0xFF:
            pos += 1  # octets de remplissage
        if pos + 1 >= n:
            raise ErreurImage("illisible")
        marqueur = octets[pos + 1]
        if marqueur == 0xDA:  # SOS : seul marqueur qui termine le parcours, le reste tel quel
            sortie.append(octets[pos:])
            break
        if marqueur not in MARQUEURS_A_LONGUEUR:  # SOI, EOI, TEM, RSTn, JPG, JPGn, 00, 02 à BF : refus
            raise ErreurImage("illisible")
        if pos + 4 > n:
            raise ErreurImage("illisible")
        (longueur,) = struct.unpack_from(">H", octets, pos + 2)
        if longueur < 2 or pos + 2 + longueur > n:
            raise ErreurImage("illisible")
        segment = octets[pos : pos + 2 + longueur]
        if marqueur in (0xE1, 0xE2):
            if marqueur == 0xE1 and exif is None and segment[4:10] == b"Exif\x00\x00":
                exif = segment[4:]
        else:
            sortie.append(segment)
        pos += 2 + longueur
    return b"".join(sortie), exif


def _controler_en_tete(image: Image.Image) -> None:
    """Contrôles (3) à (6) de F26, sur l'en-tête : rien n'est encore décompressé."""
    if image.format not in _FORMATS_ACCEPTES:
        raise ErreurImage("format")
    largeur, hauteur = image.size
    if not (COTE_MIN <= largeur <= COTE_MAX and COTE_MIN <= hauteur <= COTE_MAX):
        raise ErreurImage("dimensions")
    if largeur * hauteur > PIXELS_MAX:
        raise ErreurImage("dimensions")
    if image.format == "MPO":
        image.seek(0)  # première image seule (JPEG multi-images des téléphones)
    elif getattr(image, "n_frames", 1) != 1:  # PNG animé
        raise ErreurImage("format")
    if image.mode not in _MODES_ACCEPTES and not (image.mode == "CMYK" and image.format in ("JPEG", "MPO")):
        raise ErreurImage("format")  # PNG 16 bits, modes I et F, etc.


_TRANSPOSITIONS = {
    2: Image.Transpose.FLIP_LEFT_RIGHT,
    3: Image.Transpose.ROTATE_180,
    4: Image.Transpose.FLIP_TOP_BOTTOM,
    5: Image.Transpose.TRANSPOSE,
    6: Image.Transpose.ROTATE_270,
    7: Image.Transpose.TRANSVERSE,
    8: Image.Transpose.ROTATE_90,
}


def _orientation(exif: object) -> int:
    """Valeur 1 à 8 de l'étiquette « Orientation » (0x0112) de l'IFD0 d'un bloc EXIF, 1 si absente ou illisible.

    Lecture minimale et bornée, faite ici plutôt que par `Image.getexif()` : Pillow journalise en DEBUG la VALEUR
    de chaque étiquette qu'il lit (modèle d'appareil, GPS : constaté avec Pillow 13.0.0) et ouvrirait un analyseur
    TIFF complet sur des octets hostiles. Rien d'autre que l'orientation n'est lu.
    """
    if not isinstance(exif, (bytes, bytearray)):
        return 1
    donnees = bytes(exif[6:] if exif[:6] == b"Exif\x00\x00" else exif)
    if len(donnees) < 8 or donnees[:4] not in (b"II*\x00", b"MM\x00*"):
        return 1
    ordre = "<" if donnees[:2] == b"II" else ">"
    try:
        (debut,) = struct.unpack_from(ordre + "I", donnees, 4)
        (nombre,) = struct.unpack_from(ordre + "H", donnees, debut)
        for i in range(min(nombre, 256)):
            etiquette, type_, compte = struct.unpack_from(ordre + "HHI", donnees, debut + 2 + 12 * i)
            if etiquette == 0x0112:
                if type_ != 3 or compte != 1:
                    return 1
                (valeur,) = struct.unpack_from(ordre + "H", donnees, debut + 2 + 12 * i + 8)
                return valeur if 1 <= valeur <= 8 else 1
    except struct.error:
        return 1
    return 1


def _reencoder(image: Image.Image, exif_jpeg: bytes | None = None) -> bytes:
    """Orientation EXIF appliquée, puis image NEUVE : rien de `info` (EXIF, ICC, dpi) ne survit.

    JPEG : l'EXIF a été retiré des octets, son bloc est transmis à part (`exif_jpeg`) ; PNG : `info["exif"]`.
    """
    image.load()
    orientation = _orientation(exif_jpeg if exif_jpeg is not None else image.info.get("exif"))
    droite = image.transpose(_TRANSPOSITIONS[orientation]) if orientation in _TRANSPOSITIONS else image
    rgba = droite.convert("RGBA")
    neuve = Image.new("RGB", rgba.size, "white")
    neuve.paste(rgba, mask=rgba.getchannel("A"))
    neuve.thumbnail((COTE_STOCKE_MAX, COTE_STOCKE_MAX), Image.Resampling.LANCZOS)  # jamais agrandie
    sortie = BytesIO()
    neuve.save(sortie, format="PNG")  # ni pnginfo, ni exif, ni icc_profile, ni dpi
    return sortie.getvalue()


def _relire(png: bytes) -> tuple[int, int]:
    """Relecture du résultat ; un échec est un défaut de programme (`RuntimeError`), pas un refus."""
    if len(png) > TAILLE_MAX_STOCKEE or not png.startswith(MAGIQUE_PNG):
        raise RuntimeError("Image d'en-tête ré-encodée hors limites.")
    image = Image.open(BytesIO(png), formats=["PNG", "JPEG"])
    largeur, hauteur = image.size
    if image.format != "PNG" or image.mode != "RGB" or not (1 <= largeur <= COTE_STOCKE_MAX) or not (
        1 <= hauteur <= COTE_STOCKE_MAX
    ):
        raise RuntimeError("Image d'en-tête ré-encodée hors limites.")
    return largeur, hauteur


def valider(octets: bytes) -> ImageValidee:
    """Renvoie l'image ré-encodée ou lève `ErreurImage` ; aucune autre exception ne sort d'un fichier hostile."""
    if len(octets) > TAILLE_MAX_IMAGE:
        raise ErreurImage("taille")
    octets, exif_jpeg = _retirer_app1_app2(octets)  # X5b : avant toute ouverture par Pillow
    image = _ouvrir(octets)
    try:
        _controler_en_tete(image)
        png = _reencoder(image, exif_jpeg)
    except ErreurImage:
        raise
    except Exception:  # noqa: BLE001 - tronqué, bloc corrompu, texte démesuré, bombe : refus sans détail
        raise ErreurImage("illisible") from None
    largeur, hauteur = _relire(png)
    return ImageValidee(png, largeur, hauteur)
