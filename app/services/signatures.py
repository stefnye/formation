"""Contrôle et ré-encodage des signatures PNG (conception 6.1, E1 à E4).

Ordre : préfixe et longueur de la chaîne (avant tout décodage) -> base64 strict -> taille décodée ->
octets magiques -> dimensions lues dans l'en-tête (avant `load()`) -> `verify()` -> réouverture et
`load()` -> au moins `ENCRE_MIN_PIXELS` pixels encrés -> ré-encodage en image neuve `LA` sans métadonnées.
Aucun journal : rien de ce module ne doit fuiter (ni la chaîne reçue, ni les octets).
"""

from __future__ import annotations

import base64
import binascii
import warnings
from io import BytesIO

from PIL import Image, ImageChops, PngImagePlugin

LARGEUR = 600
HAUTEUR = 200
TAILLE_MAX_SIGNATURE = 102400  # octets du PNG décodé (identique au CHECK SQL)
ENCRE_MIN_PIXELS = 240  # 0,2 % de 120 000 pixels
PREFIXE = "data:image/png;base64,"
# Longueur base64 de TAILLE_MAX_SIGNATURE octets : 4 * ceil(102400 / 3) = 136 536 caractères.
LONGUEUR_MAX_CHAMP = len(PREFIXE) + 4 * -(-TAILLE_MAX_SIGNATURE // 3)
MAGIQUE_PNG = b"\x89PNG\r\n\x1a\n"

MESSAGE_VIDE = "La signature est vide. Signez dans le cadre, puis validez."
MESSAGE_ILLISIBLE = "La signature n'a pas pu être lue. Effacez et signez de nouveau."

# Réglages de Pillow (E2) : une image géante ou un bloc de texte compressé ne peut rien amplifier.
Image.MAX_IMAGE_PIXELS = 1_000_000
PngImagePlugin.MAX_TEXT_CHUNK = 64 * 1024
PngImagePlugin.MAX_TEXT_MEMORY = 64 * 1024
# Ce filtre n'est PAS fiable : le greffon `warnings` de pytest le retire après la collecte, et toute
# bibliothèque qui appelle `catch_warnings` peut faire de même. La protection effective est le contrôle
# exact des dimensions (600 x 200) sur l'en-tête, avant `load()`. Le filtre n'est qu'une ceinture.
warnings.filterwarnings("error", category=Image.DecompressionBombWarning)


class ErreurSignature(Exception):
    """Signature refusée ; `code` vaut « vide » ou « illisible ». Le message ne contient aucune donnée."""

    def __init__(self, code: str) -> None:
        if code not in ("vide", "illisible"):
            raise ValueError("Code de signature inconnu.")
        self.code = code
        super().__init__(MESSAGE_VIDE if code == "vide" else MESSAGE_ILLISIBLE)


def _decoder(champ: str) -> bytes:
    if not isinstance(champ, str) or not champ.startswith(PREFIXE):
        raise ErreurSignature("illisible")
    if len(champ) > LONGUEUR_MAX_CHAMP:  # avant tout décodage : la chaîne décodée n'est jamais allouée
        raise ErreurSignature("illisible")
    try:
        octets = base64.b64decode(champ[len(PREFIXE):], validate=True)
    except (binascii.Error, ValueError):
        raise ErreurSignature("illisible") from None
    if len(octets) > TAILLE_MAX_SIGNATURE or not octets.startswith(MAGIQUE_PNG):
        raise ErreurSignature("illisible")
    return octets


def _ouvrir(octets: bytes) -> Image.Image:
    image = Image.open(BytesIO(octets), formats=["PNG"])
    if image.format != "PNG" or image.size != (LARGEUR, HAUTEUR):  # en-tête seulement : rien n'est décompressé
        raise ErreurSignature("illisible")
    return image


def _pixels_encres(rgba: Image.Image) -> int:
    """Pixels d'alpha >= 128 dont la luminance, sur fond blanc, est < 128."""
    fond = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
    luminance = Image.alpha_composite(fond, rgba).convert("L")
    masque_encre = luminance.point(lambda v: 255 if v < 128 else 0)
    masque_opaque = rgba.getchannel("A").point(lambda v: 255 if v >= 128 else 0)
    return ImageChops.darker(masque_encre, masque_opaque).histogram()[255]


def valider(champ: str) -> bytes:
    """Renvoie le PNG ré-encodé (`LA`, 600 x 200, sans métadonnées) ou lève `ErreurSignature`."""
    octets = _decoder(champ)
    try:
        _ouvrir(octets).verify()
        image = _ouvrir(octets)  # `verify()` rend l'objet inutilisable : réouverture
        image.load()
        rgba = image.convert("RGBA")
        encre = _pixels_encres(rgba)
        neuve = Image.new("LA", (LARGEUR, HAUTEUR))
        neuve.paste(rgba.convert("LA"))
        sortie = BytesIO()
        neuve.save(sortie, format="PNG", optimize=True)
    except ErreurSignature:
        raise
    except Exception:  # noqa: BLE001 - tout PNG que Pillow ne sait pas lire sainement est refusé
        raise ErreurSignature("illisible") from None
    if encre < ENCRE_MIN_PIXELS:
        raise ErreurSignature("vide")
    resultat = sortie.getvalue()
    if len(resultat) > TAILLE_MAX_SIGNATURE or not resultat.startswith(MAGIQUE_PNG):
        raise ErreurSignature("illisible")
    return resultat
