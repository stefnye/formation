"""Protection CSRF (docs/conception.md 4.5), sans bibliothèque tierce.

1. Jeton synchroniseur : un jeton aléatoire par session (`sessions.csrf`), champ caché `csrf`.
2. Jeton signé HMAC sans session, pour `/connexion` : cookie `__Host-csrf` aléatoire
   + champ = HMAC(clé, contexte | valeur du cookie).
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets

NOM_COOKIE_CONNEXION = "__Host-csrf"
DUREE_COOKIE_CONNEXION = 3600  # 1 h
CHAMP = "csrf"
_FORMAT_COOKIE = re.compile(r"^[A-Za-z0-9_-]{43}$")  # secrets.token_urlsafe(32)


def empreinte_hmac(cle: bytes, message: str) -> str:
    """HMAC-SHA256 hexadécimal ; sert aussi aux empreintes de la limitation."""
    return hmac.new(cle, message.encode("utf-8"), hashlib.sha256).hexdigest()


def egaux(a: str | None, b: str | None) -> bool:
    """Comparaison en temps constant ; faux si l'une des valeurs est absente ou vide."""
    if not a or not b:
        return False
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


def verifier_session(jeton_session: str, valeur_envoyee: str | None) -> bool:
    return egaux(jeton_session, valeur_envoyee)


def nouveau_cookie_connexion() -> str:
    return secrets.token_urlsafe(32)


def cookie_connexion_valide(cookie: str | None) -> bool:
    return isinstance(cookie, str) and _FORMAT_COOKIE.fullmatch(cookie) is not None


def champ_connexion(cle: bytes, cookie: str) -> str:
    """Valeur du champ caché associée à la valeur du cookie."""
    return empreinte_hmac(cle, f"connexion|{cookie}")


def verifier_connexion(cle: bytes, cookie: str | None, champ: str | None) -> bool:
    if not cookie_connexion_valide(cookie):
        return False
    return egaux(champ_connexion(cle, cookie), champ)
