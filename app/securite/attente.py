"""Middleware ASGI : salle d'attente des routes qui calculent argon2 (M1b, M15 ; docs/conception.md 15.13.3, 15.13.6).

Le sémaphore argon2 ne suffit pas : la file se forme avant lui, dans le pool de fils partagé avec l'émargement des
candidats. Ce middleware compte les POST en cours sur les trois routes argon2 et répond 503 tout de suite, sans fil,
sans calcul et sans tentative comptée, quand `PLACES` requêtes sont déjà en cours. La page est constante : aucune
donnée de la requête n'est insérée (le chemin ne fait que choisir le lien de retour) et rien n'est journalisé ici.
"""

from __future__ import annotations

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.securite.mots_de_passe import ENTETES_OCCUPE

PLACES = 4  # 2 calculs en cours + 2 en attente du sémaphore

# Chemin POST -> (lien de retour servi en GET, libellé). Égalité exacte sur le chemin, jamais un préfixe.
_RETOURS = {
    "/connexion": ("/connexion", "Retour à la connexion"),
    "/formateur/mot-de-passe": ("/formateur/mot-de-passe", "Retour au changement du mot de passe"),
    "/formateur/kiosque/sortie": ("/formateur/kiosque/sortie", "Retour à la sortie du mode assisté"),
}
CHEMINS_ARGON2 = frozenset(_RETOURS)


def _page(lien: str, libelle: str) -> bytes:
    return (
        '<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<link rel="stylesheet" href="/static/css/style.css">'
        "<title>Service occupé</title></head><body><h1>Service occupé</h1>"
        "<p>Service momentanément occupé : rien n'a été vérifié et cette tentative n'est pas comptée. "
        "Réessayez dans quelques secondes.</p>"
        f'<p><a href="{lien}">{libelle}</a></p></body></html>'
    ).encode("utf-8")


PAGES = {chemin: _page(lien, libelle) for chemin, (lien, libelle) in _RETOURS.items()}  # construites à l'import


class SalleAttenteArgon2Middleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        self.en_cours = 0

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] != "POST" or scope["path"] not in CHEMINS_ARGON2:
            await self.app(scope, receive, send)
            return
        # Contrôle et incrément sans `await` entre eux : une seule boucle d'événements, donc atomique.
        if self.en_cours >= PLACES:
            await self._refuser(send, PAGES[scope["path"]])
            return
        self.en_cours += 1
        try:
            await self.app(scope, receive, send)
        finally:  # exception, déconnexion du client et annulation comprises
            self.en_cours -= 1

    async def _refuser(self, send: Send, corps: bytes) -> None:
        entetes = [
            (b"content-type", b"text/html; charset=utf-8"),
            (b"content-length", str(len(corps)).encode()),
            (b"cache-control", b"no-store"),
        ]
        entetes += [(nom.lower().encode(), valeur.encode()) for nom, valeur in ENTETES_OCCUPE.items()]
        debut: Message = {"type": "http.response.start", "status": 503, "headers": entetes}
        await send(debut)
        await send({"type": "http.response.body", "body": corps})
