"""Journal d'accès applicatif (docs/conception.md 4.7, E21).

Une ligne par requête : méthode, chemin masqué, statut, durée. Jamais l'IP, la chaîne de requête,
les en-têtes ni le corps. Le jeton QR (`/e/{jeton}`) est un secret : masqué quelle que soit sa longueur.
"""

from __future__ import annotations

import logging
import re
import time
from typing import TextIO

from starlette.types import ASGIApp, Message, Receive, Scope, Send

journal = logging.getLogger("emargement.acces")

FORMAT_AFFICHAGE = "%(asctime)s %(levelname)s %(name)s %(message)s"
_MARQUE = "_emargement_affichage"
_SEGMENT_SECRET = re.compile(r"[A-Za-z0-9_-]{20,}")
_CARACTERES_DE_CONTROLE = re.compile(r"[\x00-\x1f\x7f-\x9f]")
LONGUEUR_MAX_CHEMIN = 200


def masquer_chemin(chemin: str) -> str:
    """Masque les segments qui peuvent porter un secret ; neutralise les caractères de contrôle."""
    segments = chemin.split("/")
    for i, segment in enumerate(segments):
        if i == 2 and segments[1] == "e" and segment:
            segments[i] = "***"  # jeton QR, même mal recopié, quelle que soit sa longueur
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

        def ecrire(code: int) -> None:
            nonlocal journalise
            if journalise:
                return
            journalise = True
            duree_ms = int((time.monotonic() - debut) * 1000)
            journal.info("%s %s %d %d ms", scope["method"], masquer_chemin(scope["path"]), code, duree_ms)

        async def send_observe(message: Message) -> None:
            nonlocal statut
            if message["type"] == "http.response.start":
                statut = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, send_observe)
        except Exception:
            ecrire(500)
            raise
        ecrire(statut)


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
