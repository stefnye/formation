"""Sessions en base, cookie opaque (docs/conception.md 4.3).

Le cookie contient un jeton aléatoire de 256 bits ; la base ne conserve que son SHA-256.
Aucune fonction de ce module ne journalise de valeur. Les transactions sont gérées par
l'appelant (les fonctions n'ouvrent pas de transaction : elles peuvent être regroupées
avec d'autres écritures, par exemple au changement de mot de passe).
"""

from __future__ import annotations

import hashlib
import secrets
import sqlite3
from dataclasses import dataclass, field

from app import horloge
from app.config import Configuration

NOM_COOKIE = "__Host-session"
TAILLE_MAX_JETON = 128  # un jeton valide en fait 43 ; au-delà, inutile de consulter la base
MISE_A_JOUR_ACTIVITE_SECONDES = 60  # `derniere_activite` n'est écrite qu'une fois par minute


@dataclass(frozen=True)
class Session:
    jeton_hash: str = field(repr=False)
    formateur_id: int
    csrf: str = field(repr=False)
    cree_le: int
    derniere_activite: int
    expire_le: int
    kiosque_demi_journee_id: int | None = None


def hacher_jeton(jeton: str) -> str:
    return hashlib.sha256(jeton.encode("utf-8")).hexdigest()


def creer(
    connexion: sqlite3.Connection,
    configuration: Configuration,
    formateur_id: int,
    kiosque_demi_journee_id: int | None = None,
) -> tuple[str, Session]:
    """Crée une session ; renvoie (jeton à placer dans le cookie, session). Purge les sessions expirées."""
    maintenant = horloge.horodatage()
    connexion.execute("DELETE FROM sessions WHERE expire_le < ?", (maintenant,))
    jeton = secrets.token_urlsafe(32)
    session = Session(
        jeton_hash=hacher_jeton(jeton),
        formateur_id=formateur_id,
        csrf=secrets.token_urlsafe(32),
        cree_le=maintenant,
        derniere_activite=maintenant,
        expire_le=maintenant + configuration.duree_max_heures * 3600,
        kiosque_demi_journee_id=kiosque_demi_journee_id,
    )
    connexion.execute(
        "INSERT INTO sessions (jeton_hash, formateur_id, csrf, cree_le, derniere_activite, expire_le, "
        "kiosque_demi_journee_id) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            session.jeton_hash,
            session.formateur_id,
            session.csrf,
            session.cree_le,
            session.derniere_activite,
            session.expire_le,
            session.kiosque_demi_journee_id,
        ),
    )
    return jeton, session


def lire(connexion: sqlite3.Connection, configuration: Configuration, jeton: str | None) -> Session | None:
    """Session valide correspondant au jeton du cookie, sinon None.

    Une session expirée (inactivité ou durée maximale) est supprimée. Une session kiosque
    utilise la durée d'inactivité du mode kiosque et n'est jamais « rétrogradée » : elle
    est supprimée à l'expiration.
    """
    if not isinstance(jeton, str) or not jeton or len(jeton) > TAILLE_MAX_JETON:
        return None
    ligne = connexion.execute(
        "SELECT jeton_hash, formateur_id, csrf, cree_le, derniere_activite, expire_le, "
        "kiosque_demi_journee_id FROM sessions WHERE jeton_hash = ?",
        (hacher_jeton(jeton),),
    ).fetchone()
    if ligne is None:
        return None
    session = Session(**{cle: ligne[cle] for cle in ligne.keys()})
    maintenant = horloge.horodatage()
    inactivite_minutes = (
        configuration.inactivite_minutes
        if session.kiosque_demi_journee_id is None
        else configuration.kiosque_inactivite_minutes
    )
    if maintenant > session.expire_le or maintenant - session.derniere_activite > inactivite_minutes * 60:
        connexion.execute("DELETE FROM sessions WHERE jeton_hash = ?", (session.jeton_hash,))
        return None
    if maintenant - session.derniere_activite >= MISE_A_JOUR_ACTIVITE_SECONDES:
        connexion.execute(
            "UPDATE sessions SET derniere_activite = ? WHERE jeton_hash = ?", (maintenant, session.jeton_hash)
        )
    return session


def supprimer(connexion: sqlite3.Connection, jeton: str | None) -> None:
    """Supprime la session correspondant au jeton (sans effet si le jeton est absent ou inconnu)."""
    if isinstance(jeton, str) and jeton and len(jeton) <= TAILLE_MAX_JETON:
        connexion.execute("DELETE FROM sessions WHERE jeton_hash = ?", (hacher_jeton(jeton),))


def supprimer_toutes(connexion: sqlite3.Connection, formateur_id: int) -> None:
    """Supprime toutes les sessions du formateur (kiosque comprises)."""
    connexion.execute("DELETE FROM sessions WHERE formateur_id = ?", (formateur_id,))


def poser_cookie(reponse, configuration: Configuration, jeton: str) -> None:
    """Cookie de session : HttpOnly, Secure, SameSite=Strict, Path=/, sans Domain (préfixe __Host-)."""
    reponse.set_cookie(
        NOM_COOKIE,
        jeton,
        max_age=configuration.duree_max_heures * 3600,
        path="/",
        secure=True,
        httponly=True,
        samesite="strict",
    )


def effacer_cookie(reponse) -> None:
    reponse.delete_cookie(NOM_COOKIE, path="/", secure=True, httponly=True, samesite="strict")
