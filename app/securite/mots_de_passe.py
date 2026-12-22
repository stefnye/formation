"""Hachage argon2id et règles des mots de passe (docs/conception.md 4.1).

Aucune valeur (mot de passe, identifiant, empreinte) n'apparaît dans les messages
d'erreur ni dans les journaux.
"""

from __future__ import annotations

import secrets
import threading
from collections.abc import Iterator
from contextlib import contextmanager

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

# Attente maximale d'une place (M1, constat B2) : au-delà, `Occupe` et aucun calcul. Sans ce délai, un
# flot de connexions occuperait tous les fils du pool (partagé avec l'émargement des candidats).
DELAI_ATTENTE_S = 2.0

# En-têtes d'un 503 « service occupé » (routes et salle d'attente) : quand réessayer.
ENTETES_OCCUPE = {"Retry-After": "5"}

# Hash factice pré-calculé (mot de passe aléatoire jeté) : temps identique pour un identifiant inconnu.
_HASH_FACTICE = _HASHER.hash(secrets.token_urlsafe(32))


class Occupe(Exception):
    """Aucune place de calcul argon2 libre dans le délai : rien n'a été calculé ni vérifié."""


@contextmanager
def _place() -> Iterator[None]:
    """Prend une place du sémaphore, sans attente prolongée ; lève `Occupe` si le délai est dépassé."""
    if not _SEMAPHORE.acquire(timeout=DELAI_ATTENTE_S):
        raise Occupe
    try:
        yield
    finally:
        _SEMAPHORE.release()


class ErreurMotDePasse(ValueError):
    """Mot de passe non conforme ; le message ne contient jamais la valeur."""


def hacher(mot_de_passe: str) -> str:
    """Empreinte argon2id (sel aléatoire à chaque appel). Lève `Occupe` si aucune place n'est libre."""
    with _place():
        return _HASHER.hash(mot_de_passe)


def verifier(empreinte: str, mot_de_passe: str) -> bool:
    """Vrai si le mot de passe correspond ; faux pour toute erreur de vérification ou empreinte invalide.

    Lève `Occupe` (sans calcul) si aucune place n'est libre : ce n'est ni un succès ni un échec.
    """
    try:
        with _place():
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
