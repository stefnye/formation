"""Jetons QR, URL d'émargement et image SVG du QR code (conception 5.1)."""

from __future__ import annotations

import secrets
from io import BytesIO

import qrcode
from qrcode.constants import ERROR_CORRECT_M
from qrcode.image.svg import SvgPathImage


def nouveau_jeton() -> str:
    """256 bits d'aléa cryptographique, 43 caractères URL-safe."""
    return secrets.token_urlsafe(32)


def url_emargement(url_publique: str, jeton: str) -> str:
    return f"{url_publique}/e/{jeton}"


def url_evaluation(url_publique: str, jeton: str) -> str:
    return f"{url_publique}/ev/{jeton}"


def svg(url: str) -> bytes:
    """QR code (correction d'erreur M, marge de 4 modules) en SVG : un seul tracé, sans script ni lien."""
    code = qrcode.QRCode(error_correction=ERROR_CORRECT_M, border=4)
    code.add_data(url)
    code.make(fit=True)
    image = code.make_image(image_factory=SvgPathImage)
    sortie = BytesIO()
    image.save(sortie)
    return sortie.getvalue()
