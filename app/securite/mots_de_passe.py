"""Hachage argon2id et règles des mots de passe (docs/conception.md 4.1).

Aucune valeur (mot de passe, identifiant, empreinte) n'apparaît dans les messages
d'erreur ni dans les journaux.
"""

from __future__ import annotations

import secrets
import threading

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError

LONGUEUR_MIN = 12
LONGUEUR_MAX = 256

# Profil RFC 9106 « faible mémoire », paramètres explicites (une montée de version
# de la bibliothèque ne doit pas les changer silencieusement).
_HASHER = PasswordHasher(
    time_cost=3, memory_cost=65536, parallelism=4, hash_len=32, salt_len=16, type=Type.ID
)

# 64 Mio par vérification : au plus 2 en parallèle.
_SEMAPHORE = threading.BoundedSemaphore(2)

# Hash factice pré-calculé (mot de passe aléatoire jeté) : temps identique pour un identifiant inconnu.
_HASH_FACTICE = _HASHER.hash(secrets.token_urlsafe(32))


class ErreurMotDePasse(ValueError):
    """Mot de passe non conforme ; le message ne contient jamais la valeur."""


def hacher(mot_de_passe: str) -> str:
    """Empreinte argon2id (sel aléatoire à chaque appel)."""
    with _SEMAPHORE:
        return _HASHER.hash(mot_de_passe)


def verifier(empreinte: str, mot_de_passe: str) -> bool:
    """Vrai si le mot de passe correspond ; faux pour toute erreur de vérification ou empreinte invalide."""
    try:
        with _SEMAPHORE:
            return _HASHER.verify(empreinte, mot_de_passe)
    except (VerificationError, InvalidHashError, UnicodeError):
        return False


def verifier_factice(mot_de_passe: str) -> bool:
    """Vérifie contre le hash factice (toujours faux en pratique) : même coût qu'une vraie vérification."""
    return verifier(_HASH_FACTICE, mot_de_passe)


def a_rehacher(empreinte: str) -> bool:
    """Vrai si l'empreinte n'utilise pas les paramètres courants."""
    return _HASHER.check_needs_rehash(empreinte)


def valider_nouveau_mot_de_passe(mot_de_passe: str, identifiant: str) -> None:
    """Règle unique : 12 à 256 caractères, différent de l'identifiant. Lève ErreurMotDePasse."""
    if not isinstance(mot_de_passe, str) or not LONGUEUR_MIN <= len(mot_de_passe) <= LONGUEUR_MAX:
        raise ErreurMotDePasse(
            f"Le mot de passe doit comporter entre {LONGUEUR_MIN} et {LONGUEUR_MAX} caractères."
        )
    try:
        mot_de_passe.encode("utf-8")
    except UnicodeEncodeError:
        raise ErreurMotDePasse("Le mot de passe contient des caractères non pris en charge.") from None
    if mot_de_passe == identifiant:
        raise ErreurMotDePasse("Le mot de passe doit être différent de l'identifiant.")
