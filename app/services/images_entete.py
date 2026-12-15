"""Contrôle et ré-encodage du logo et du cachet de l'en-tête (conception F25 à F27, M31).

Module pur : aucun accès à la base, au réseau ni au disque, aucun journal (la route journalise la nature et le
code seuls). Ordre des contrôles (F26) : taille -> ouverture limitée à PNG et JPEG -> format -> dimensions lues
dans l'en-tête, AVANT `load()` -> une seule image -> mode -> `load()` dans un `try`. Le résultat est une image
NEUVE (RGB sur fond blanc) ré-encodée en PNG sans métadonnée : le fichier d'origine n'est jamais conservé.

Aucun réglage global de Pillow n'est modifié ici (`MAX_IMAGE_PIXELS`, filtre `warnings`, etc. ne sont pas
fiables) : la protection effective est le contrôle explicite des dimensions.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from io import BytesIO

from PIL import Image, ImageOps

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


def _reencoder(image: Image.Image) -> bytes:
    """Orientation EXIF appliquée, puis image NEUVE : rien de `info` (EXIF, ICC, dpi) ne survit."""
    image.load()
    droite = ImageOps.exif_transpose(image)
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
    image = _ouvrir(octets)
    try:
        _controler_en_tete(image)
        png = _reencoder(image)
    except ErreurImage:
        raise
    except Exception:  # noqa: BLE001 - tronqué, bloc corrompu, texte démesuré, bombe : refus sans détail
        raise ErreurImage("illisible") from None
    largeur, hauteur = _relire(png)
    return ImageValidee(png, largeur, hauteur)
