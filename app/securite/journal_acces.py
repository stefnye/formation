"""Journal d'accès applicatif (docs/conception.md 4.7, E21).

Une ligne par requête : méthode, chemin masqué, statut, durée. Jamais l'IP, la chaîne de requête,
les en-têtes ni le corps. Le jeton QR (`/e/{jeton}`) et le jeton d'évaluation (`/ev/{jeton}`) sont des secrets :
masqués quelle que soit leur longueur.

Statut 499 (J1, convention « client parti avant la réponse ») : le client s'est déconnecté avant le début de la
réponse. Sans lui, un flot de déconnexions remplirait le journal de faux 500 (ou 400 : FastAPI répond ainsi, dans le
vide, à un formulaire interrompu) et masquerait les vrais. Seule une déconnexion lue par l'application est connue.
Une exception de l'application reste un 500, même si le client est parti.
"""

from __future__ import annotations

import logging
import re
import time
from typing import TextIO

from starlette.requests import ClientDisconnect
from starlette.types import ASGIApp, Message, Receive, Scope, Send

journal = logging.getLogger("emargement.acces")

FORMAT_AFFICHAGE = "%(asctime)s %(levelname)s %(name)s %(message)s"
_MARQUE = "_emargement_affichage"
_SEGMENT_SECRET = re.compile(r"[A-Za-z0-9_-]{20,}")
_CARACTERES_DE_CONTROLE = re.compile(r"[\x00-\x1f\x7f-\x9f]")
LONGUEUR_MAX_CHEMIN = 200
CLIENT_PARTI = 499


def masquer_chemin(chemin: str) -> str:
    """Masque les segments qui peuvent porter un secret ; neutralise les caractères de contrôle."""
    segments = chemin.split("/")
    for i, segment in enumerate(segments):
        if i == 2 and segments[1] == "e" and segment:
            segments[i] = "***"  # jeton QR, même mal recopié, quelle que soit sa longueur
        elif i == 2 and segments[1] == "ev" and segment:
            segments[i] = "***"  # jeton d'évaluation, mêmes règles
        elif _SEGMENT_SECRET.fullmatch(segment):
            segments[i] = "***"
    masque = _CARACTERES_DE_CONTROLE.sub("?", "/".join(segments))
    return masque[:LONGUEUR_MAX_CHEMIN]


class JournalAccesMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        debut = time.monotonic()
        statut = 500
        journalise = False
        reponse_commencee = False
        parti_avant_reponse = False

        def ecrire(code: int) -> None:
            nonlocal journalise
            if journalise:
                return
            journalise = True
            duree_ms = int((time.monotonic() - debut) * 1000)
            journal.info("%s %s %d %d ms", scope["method"], masquer_chemin(scope["path"]), code, duree_ms)

        async def receive_observe() -> Message:
            nonlocal parti_avant_reponse
            message = await receive()
            # Après le début de la réponse, `http.disconnect` est la fin normale de l'échange.
            if message["type"] == "http.disconnect" and not reponse_commencee:
                parti_avant_reponse = True
            return message

        async def send_observe(message: Message) -> None:
            nonlocal statut, reponse_commencee
            if message["type"] == "http.response.start":
                statut = message["status"]
                reponse_commencee = True
            await send(message)

        try:
            await self.app(scope, receive_observe, send_observe)
        except ClientDisconnect:  # corps lu hors formulaire FastAPI, ou flux interrompu : pas une panne
            ecrire(statut if reponse_commencee else CLIENT_PARTI)
            raise
        except Exception:
            ecrire(500)
            raise
        ecrire(CLIENT_PARTI if parti_avant_reponse else statut)


def configurer_affichage(flux: TextIO | None = None) -> None:
    """Affiche le journal `emargement` (INFO) sur `flux` (stderr par défaut) ; idempotent."""
    racine = logging.getLogger("emargement")
    if any(getattr(h, _MARQUE, False) for h in racine.handlers):
        return
    gestionnaire = logging.StreamHandler(flux)
    gestionnaire.setLevel(logging.INFO)
    gestionnaire.setFormatter(logging.Formatter(FORMAT_AFFICHAGE))
    setattr(gestionnaire, _MARQUE, True)
    racine.addHandler(gestionnaire)
    racine.setLevel(logging.INFO)


def neutraliser_journal_uvicorn() -> None:
    """Désactive `uvicorn.access` : il écrit le chemin complet (jeton QR), la chaîne de requête et l'IP.

    Appelée au lancement réel seulement, en plus de `--no-access-log` : une option oubliée ne doit pas
    suffire à écrire le jeton dans les journaux (C6b).
    """
    logging.getLogger("uvicorn.access").disabled = True
