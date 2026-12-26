"""Protection CSRF (docs/conception.md 4.5), sans bibliothèque tierce.

1. Jeton synchroniseur : un jeton aléatoire par session (`sessions.csrf`), champ caché `csrf`.
2. Jeton signé HMAC sans session, pour `/connexion` : cookie `__Host-csrf` aléatoire
   + champ = HMAC(clé, contexte | valeur du cookie).
3. Jeton signé public sans cookie, pour `/e/…` (E8) : champ = « expiration.HMAC(clé, emargement | jeton QR |
   candidat | expiration) », lié au jeton QR et au candidat, valable jusqu'à la fin de la fenêtre du QR.
4. Jeton signé public de l'évaluation, pour `/ev/…` (D9) : « expiration.HMAC(clé, evaluation | jeton d'évaluation |
   expiration) », lié au jeton d'évaluation seul (le candidat est choisi dans le formulaire), valable 2 h.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from datetime import datetime, timedelta
from enum import Enum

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


class Verification(Enum):
    VALIDE = "valide"
    EXPIRE = "expire"
    INVALIDE = "invalide"


_FORMAT_EMARGEMENT = re.compile(r"[0-9]{10,11}\.[0-9a-f]{64}")  # `fullmatch` : aucune fin de ligne tolérée
DUREE_MAX_CHAMP_EMARGEMENT = timedelta(minutes=90)  # 60 min + tolérance maximale de 30 min


def _signature_emargement(cle: bytes, jeton: str, candidat_id: int, expiration: int) -> str:
    return empreinte_hmac(cle, f"emargement|{jeton}|{candidat_id}|{expiration}")


def champ_emargement(cle: bytes, jeton: str, candidat_id: int, expiration: int) -> str:
    """Champ caché de la page de signature ; `expiration` en secondes Unix (fin de la fenêtre, tolérance comprise)."""
    return f"{expiration}.{_signature_emargement(cle, jeton, candidat_id, expiration)}"


def verifier_emargement(
    cle: bytes, jeton: str, candidat_id: int, champ: str | None, maintenant: datetime
) -> Verification:
    """Format strict, puis HMAC (temps constant), puis expiration ; l'expiration n'est jugée que sur un champ authentique."""
    if maintenant.tzinfo is None:  # `timestamp()` d'un instant naïf prendrait l'heure locale
        raise ValueError("instant sans fuseau horaire")
    if not isinstance(champ, str) or _FORMAT_EMARGEMENT.fullmatch(champ) is None:
        return Verification.INVALIDE
    texte_expiration, _, _ = champ.partition(".")
    expiration = int(texte_expiration)
    if not egaux(champ, champ_emargement(cle, jeton, candidat_id, expiration)):
        return Verification.INVALIDE
    instant = maintenant.timestamp()
    if expiration <= instant:
        return Verification.EXPIRE
    if expiration > instant + DUREE_MAX_CHAMP_EMARGEMENT.total_seconds():
        return Verification.INVALIDE
    return Verification.VALIDE


DUREE_CHAMP_EVALUATION = timedelta(hours=2)


def _signature_evaluation(cle: bytes, jeton: str, expiration: int) -> str:
    return empreinte_hmac(cle, f"evaluation|{jeton}|{expiration}")


def champ_evaluation(cle: bytes, jeton: str, expiration: int) -> str:
    """Champ caché du questionnaire ; `expiration` en secondes Unix."""
    return f"{expiration}.{_signature_evaluation(cle, jeton, expiration)}"


def verifier_evaluation(cle: bytes, jeton: str, champ: str | None, maintenant: datetime) -> Verification:
    """Comme `verifier_emargement` : format strict, HMAC en temps constant, puis expiration d'un champ authentique."""
    if maintenant.tzinfo is None:  # `timestamp()` d'un instant naïf prendrait l'heure locale
        raise ValueError("instant sans fuseau horaire")
    if not isinstance(champ, str) or _FORMAT_EMARGEMENT.fullmatch(champ) is None:
        return Verification.INVALIDE
    texte_expiration, _, _ = champ.partition(".")
    expiration = int(texte_expiration)
    if not egaux(champ, champ_evaluation(cle, jeton, expiration)):
        return Verification.INVALIDE
    instant = maintenant.timestamp()
    if expiration <= instant:
        return Verification.EXPIRE
    if expiration > instant + DUREE_CHAMP_EVALUATION.total_seconds():
        return Verification.INVALIDE
    return Verification.VALIDE
