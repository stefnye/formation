"""Middleware ASGI : contrôle de l'en-tête Host (M2, M36 ; docs/conception.md 15.12).

Les hôtes acceptés sont ceux des origines autorisées (même source que le contrôle Origin). Un hôte refusé reçoit
une page française autonome, à texte constant : aucune donnée de la requête, aucune ressource, aucun lien.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from urllib.parse import urlsplit

from starlette.datastructures import Headers
from starlette.types import ASGIApp, Receive, Scope, Send

_PORT = re.compile(r"[0-9]{1,5}")

# Contrôle de santé (M13, conception 15.12.1) : seul chemin exempté, en égalité exacte. Le contrôle Docker interroge
# l'application avec un Host qui n'est pas celui de `url_publique` ; la réponse est constante, sans donnée ni
# redirection, donc l'hôte n'y joue aucun rôle.
CHEMIN_SANTE = "/sante"

# Constante unique : jamais construite à partir de la requête ni de la configuration. Aucune ressource externe
# (la feuille de style serait demandée à l'hôte refusé) ; aucun lien (il bouclerait ou serait faux).
PAGE_HOTE_REFUSE = (
    '<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8">'
    '<meta name="viewport" content="width=device-width, initial-scale=1">'
    "<title>Adresse non reconnue</title></head><body>"
    "<h1>Adresse non reconnue</h1>"
    "<p>Cette adresse ne correspond pas à celle de l'application d'émargement.</p>"
    "<p>Candidat : prévenez le formateur.</p>"
    "<p>Formateur : l'adresse ouverte doit être celle du réglage url_publique (ou d'une origine supplémentaire) ; "
    "voir la rubrique « Adresse non reconnue » du README.</p>"
    "</body></html>"
).encode()


def nom_d_hote(entete: str | None) -> str | None:
    """Nom d'hôte (minuscules) d'un en-tête Host, ou None si l'en-tête est absent ou mal formé.

    Le port n'est pas comparé (conception 15.12.4) mais sa syntaxe est contrôlée (1 à 5 chiffres).
    """
    if not entete:
        return None
    if entete.startswith("["):  # IPv6 : [::1] ou [::1]:8000
        fin = entete.find("]")
        if fin == -1:
            return None
        nom, reste = entete[1:fin], entete[fin + 1 :]
        if not nom:
            return None
        if reste and not (reste.startswith(":") and _PORT.fullmatch(reste[1:])):
            return None
        return nom.lower()
    if entete.count(":") > 1:
        return None
    nom, separateur, port = entete.partition(":")
    if separateur and not _PORT.fullmatch(port):
        return None
    if not nom:
        return None
    return nom.lower()


class HotesAutorisesMiddleware:
    def __init__(self, app: ASGIApp, origines: Iterable[str]) -> None:
        hotes = {urlsplit(o).hostname for o in origines}
        if not hotes or None in hotes:
            raise ValueError("Origines autorisées invalides : un hôte est absent.")
        self.app = app
        self.hotes = frozenset(hotes)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket") or (scope["type"] == "http" and scope["path"] == CHEMIN_SANTE):
            await self.app(scope, receive, send)
            return
        nom = nom_d_hote(Headers(scope=scope).get("host"))
        if nom is not None and nom in self.hotes:
            await self.app(scope, receive, send)
            return
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
            return
        await send(
            {
                "type": "http.response.start",
                "status": 400,
                "headers": [
                    (b"content-type", b"text/html; charset=utf-8"),
                    (b"content-length", str(len(PAGE_HOTE_REFUSE)).encode()),
                    (b"cache-control", b"no-store"),
                ],
            }
        )
        await send({"type": "http.response.body", "body": PAGE_HOTE_REFUSE})
