"""Dépendances FastAPI d'accès (docs/conception.md 3 et 4.5).

Une seule fonction `exiger` porte la table des états de session :

| État de la session      | Routes autorisées            | Autre route /formateur/*              |
| aucune / expirée        | aucune                       | GET -> 303 /connexion ; POST -> 403   |
| mot de passe à changer  | routes M et /deconnexion     | GET -> 303 /formateur/mot-de-passe    |
| kiosque                 | routes K et /deconnexion     | GET -> 303 /formateur/kiosque         |
| normal                  | routes F, M et /deconnexion  |                                       |

L'état « kiosque » est reconnu par la colonne `kiosque_demi_journee_id` : une session kiosque n'est
jamais traitée comme une session normale. Les routes K (`kiosque_requis`) n'acceptent QUE cet état ;
aucune route K ne prend d'identifiant de demi-journée (celle de la session fait foi). Toutes les
dépendances sont synchrones (accès SQLite, exécutées dans le pool de threads).
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from enum import Enum

from fastapi import Depends, Form, HTTPException, Request

from app import db
from app.config import Configuration
from app.modeles import formateur as modele_formateur
from app.securite import csrf, sessions


class Etat(Enum):
    NORMAL = "normal"
    MOT_DE_PASSE_A_CHANGER = "mot_de_passe_a_changer"
    KIOSQUE = "kiosque"


REDIRECTION_PAR_ETAT = {
    Etat.NORMAL: "/formateur",  # une route réservée au kiosque, atteinte en mode normal
    Etat.MOT_DE_PASSE_A_CHANGER: "/formateur/mot-de-passe",
    Etat.KIOSQUE: "/formateur/kiosque",
}
URL_CONNEXION = "/connexion"


class RedirectionRequise(Exception):
    """Levée par les dépendances ; convertie en redirection 303 par le gestionnaire d'exceptions."""

    def __init__(self, url: str) -> None:
        super().__init__(url)
        self.url = url


@dataclass(frozen=True)
class Contexte:
    session: sessions.Session
    etat: Etat

    @property
    def csrf(self) -> str:
        return self.session.csrf


def configuration_de(request: Request) -> Configuration:
    return request.app.state.configuration


def contexte_session(
    request: Request, connexion: sqlite3.Connection = Depends(db.obtenir_connexion)
) -> Contexte | None:
    """Session du cookie si elle est valide (et le compte existe), sinon None. Ne refuse jamais."""
    jeton = request.cookies.get(sessions.NOM_COOKIE)
    session = sessions.lire(connexion, configuration_de(request), jeton)
    if session is None:
        return None
    compte = modele_formateur.lire(connexion)
    if compte is None:  # ne peut pas arriver (clé étrangère) ; refus par prudence
        return None
    if session.kiosque_demi_journee_id is not None:
        etat = Etat.KIOSQUE
    elif compte.doit_changer_mdp:
        etat = Etat.MOT_DE_PASSE_A_CHANGER
    else:
        etat = Etat.NORMAL
    return Contexte(session=session, etat=etat)


def _refuser(request: Request, url: str):
    if request.method in ("GET", "HEAD"):
        raise RedirectionRequise(url)
    raise HTTPException(status_code=403)


def exiger(*etats_autorises: Etat):
    """Fabrique une dépendance qui n'accepte que les états listés."""
    autorises = frozenset(etats_autorises)

    def dependance(request: Request, contexte: Contexte | None = Depends(contexte_session)) -> Contexte:
        if contexte is None:
            _refuser(request, URL_CONNEXION)
        if contexte.etat not in autorises:
            _refuser(request, REDIRECTION_PAR_ETAT[contexte.etat])
        return contexte

    return dependance


# F : formateur en mode normal.
formateur_requis = exiger(Etat.NORMAL)
# M : formateur authentifié, y compris si le mot de passe doit être changé.
formateur_ou_changement_mdp = exiger(Etat.NORMAL, Etat.MOT_DE_PASSE_A_CHANGER)
# K : session verrouillée en mode kiosque (signature assistée), et seulement elle.
kiosque_requis = exiger(Etat.KIOSQUE)
# Déconnexion : toute session valide (la sortie du kiosque passe aussi par là).
session_quelconque = exiger(Etat.NORMAL, Etat.MOT_DE_PASSE_A_CHANGER, Etat.KIOSQUE)

DEPENDANCES_D_ACCES = (formateur_requis, formateur_ou_changement_mdp, kiosque_requis, session_quelconque)


def verifier_csrf(
    contexte: Contexte | None = Depends(contexte_session),
    csrf_envoye: str = Form("", alias=csrf.CHAMP),
) -> None:
    """Jeton synchroniseur : à placer APRÈS la dépendance d'accès sur toute route POST authentifiée."""
    if contexte is None or not csrf.verifier_session(contexte.csrf, csrf_envoye):
        raise HTTPException(status_code=403)
