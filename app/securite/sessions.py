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
from app.modeles import formateur as modele_formateur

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
    expire_le: int | None = None,
) -> tuple[str, Session]:
    """Crée une session ; renvoie (jeton à placer dans le cookie, session). Purge les sessions expirées.

    `expire_le` n'est fourni que par l'entrée en kiosque, pour conserver l'expiration d'origine.
    """
    maintenant = horloge.horodatage()
    connexion.execute("DELETE FROM sessions WHERE expire_le < ?", (maintenant,))
    jeton = secrets.token_urlsafe(32)
    session = Session(
        jeton_hash=hacher_jeton(jeton),
        formateur_id=formateur_id,
        csrf=secrets.token_urlsafe(32),
        cree_le=maintenant,
        derniere_activite=maintenant,
        expire_le=maintenant + configuration.duree_max_heures * 3600 if expire_le is None else expire_le,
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
    session = Session(**{cle: ligne[cle] for cle in ligne.keys()})  # noqa: SIM118 - sqlite3.Row : « in » porte sur les valeurs, keys() est requis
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


# --- Mode kiosque (E13, E16) --------------------------------------------------------------------------


class ErreurSession(Exception):
    """Base des refus de bascule : l'appelant annule sa transaction."""


class SessionDejaSupprimee(ErreurSession):
    """La session à remplacer n'existe plus (déconnexion, sortie ou entrée simultanée) : rien n'est créé."""


class MotDePasseModifie(ErreurSession):
    """Le hash du mot de passe n'est plus celui qui a été vérifié (course avec un changement de mot de passe)."""


def basculer_en_kiosque(
    connexion: sqlite3.Connection, configuration: Configuration, session: Session, demi_journee_id: int
) -> tuple[str, Session]:
    """Remplace une session NORMALE par une nouvelle session kiosque (nouveau cookie, nouveau CSRF).

    À appeler dans la transaction de l'appelant. L'ancienne session est supprimée par un `DELETE`
    conditionnel (`rowcount` 1) : deux entrées simultanées ne créent pas deux sessions. La nouvelle
    session conserve l'`expire_le` d'origine : entrer en kiosque ne prolonge jamais la durée absolue.
    """
    supprimees = connexion.execute(
        "DELETE FROM sessions WHERE jeton_hash = ? AND kiosque_demi_journee_id IS NULL", (session.jeton_hash,)
    ).rowcount
    if supprimees != 1:
        raise SessionDejaSupprimee
    return creer(
        connexion,
        configuration,
        session.formateur_id,
        kiosque_demi_journee_id=demi_journee_id,
        expire_le=session.expire_le,
    )


def quitter_kiosque(
    connexion: sqlite3.Connection, configuration: Configuration, session: Session, hash_verifie: str
) -> tuple[str, Session]:
    """Remplace une session KIOSQUE par une session normale de durée pleine (rotation du cookie et du CSRF).

    À appeler dans la transaction de l'appelant, après vérification du mot de passe contre `hash_verifie`.
    Relecture du hash dans la transaction (course avec un changement de mot de passe) ; `DELETE` conditionnel
    de la session kiosque (`rowcount` 1) : deux sorties simultanées ne créent pas deux sessions.
    """
    compte = modele_formateur.lire(connexion)
    if compte is None or compte.mot_de_passe_hash != hash_verifie:
        raise MotDePasseModifie
    supprimees = connexion.execute(
        "DELETE FROM sessions WHERE jeton_hash = ? AND kiosque_demi_journee_id IS NOT NULL", (session.jeton_hash,)
    ).rowcount
    if supprimees != 1:
        raise SessionDejaSupprimee
    return creer(connexion, configuration, session.formateur_id)
