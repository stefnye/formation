"""Middleware ASGI : salle d'attente des routes qui calculent argon2 (M1b, M15 ; docs/conception.md 15.13.3, 15.13.6).

Le sémaphore argon2 ne suffit pas : la file se forme avant lui, dans le pool de fils partagé avec l'émargement des
candidats. Ce middleware compte les POST en cours sur les trois routes argon2 et répond 503 tout de suite, sans fil,
sans calcul et sans tentative comptée, quand `PLACES` requêtes sont déjà en cours.

Une place n'est prise qu'une fois le corps reçu en entier (M1c, règle L5) : prise avant, quelques clients qui envoient
les en-têtes et jamais le corps tiendraient toutes les places sans limite de durée et sans rien coûter. La lecture est
bornée par un délai total (408) et une taille maximale (413), puis le corps est rejoué à l'application.

Les pages sont constantes : aucune donnée de la requête n'est insérée (le chemin ne fait que choisir le lien de retour)
et rien n'est journalisé ici.
"""

from __future__ import annotations

import anyio
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.securite.mots_de_passe import ENTETES_OCCUPE

PLACES = 4  # 2 calculs en cours + 2 en attente du sémaphore
DELAI_CORPS_S = 10.0  # délai total de lecture du corps, pas par morceau
# Le plus gros formulaire normal (trois mots de passe de 256 caractères encodés) fait moins de 30 Kio.
TAILLE_MAX_CORPS = 64 * 1024

# Chemin POST -> (lien de retour servi en GET, libellé). Égalité exacte sur le chemin, jamais un préfixe.
_RETOURS = {
    "/connexion": ("/connexion", "Retour à la connexion"),
    "/formateur/mot-de-passe": ("/formateur/mot-de-passe", "Retour au changement du mot de passe"),
    "/formateur/kiosque/sortie": ("/formateur/kiosque/sortie", "Retour à la sortie du mode assisté"),
}
CHEMINS_ARGON2 = frozenset(_RETOURS)


def _page(lien: str, libelle: str, titre: str, message: str) -> bytes:
    return (
        '<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<link rel="stylesheet" href="/static/css/style.css">'
        f"<title>{titre}</title></head><body><h1>{titre}</h1>"
        f"<p>{message}</p>"
        f'<p><a href="{lien}">{libelle}</a></p></body></html>'
    ).encode()


def _pages(titre: str, message: str) -> dict[str, bytes]:
    return {chemin: _page(lien, libelle, titre, message) for chemin, (lien, libelle) in _RETOURS.items()}


# Construites à l'import : 503 (salle pleine), 408 (corps trop lent), 413 (corps trop gros).
PAGES = _pages(
    "Service occupé",
    "Service momentanément occupé : rien n'a été vérifié et cette tentative n'est pas comptée. "
    "Réessayez dans quelques secondes.",
)
PAGES_DELAI = _pages(
    "Délai dépassé",
    "La demande n'est pas arrivée en entier à temps : rien n'a été vérifié et cette tentative n'est pas comptée. "
    "Réessayez.",
)
PAGES_TROP_GROS = _pages(
    "Demande trop volumineuse",
    "Demande trop volumineuse pour ce formulaire : rien n'a été vérifié et cette tentative n'est pas comptée.",
)

# 408 et 413 : le reste du corps ne sera pas lu, la connexion est fermée par l'application elle-même (sinon un client
# qui continue d'envoyer un octet de temps en temps la garderait ouverte).
_FERMER = {"Connection": "close"}


def _rejouer(corps: bytes, receive: Receive) -> Receive:
    """`receive` qui rend le corps déjà lu, une seule fois, puis les messages d'origine (déconnexion)."""
    rendu = False

    async def recevoir() -> Message:
        nonlocal rendu
        if rendu:
            return await receive()
        rendu = True
        return {"type": "http.request", "body": corps, "more_body": False}

    return recevoir


class SalleAttenteArgon2Middleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        self.en_cours = 0

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] != "POST" or scope["path"] not in CHEMINS_ARGON2:
            await self.app(scope, receive, send)
            return
        chemin = scope["path"]
        corps = bytearray()
        # Un seul délai pour toute la lecture. Aucune réponse n'est envoyée sous ce délai (elle serait interrompue).
        with anyio.move_on_after(DELAI_CORPS_S) as delai:
            while True:
                message = await receive()
                if message["type"] == "http.disconnect":
                    return  # plus personne à qui répondre
                corps += message.get("body", b"")
                if len(corps) > TAILLE_MAX_CORPS or not message.get("more_body", False):
                    break
        if delai.cancelled_caught:
            await self._refuser(send, 408, PAGES_DELAI[chemin], _FERMER)
            return
        if len(corps) > TAILLE_MAX_CORPS:
            await self._refuser(send, 413, PAGES_TROP_GROS[chemin], _FERMER)
            return
        # Contrôle et incrément sans `await` entre eux : une seule boucle d'événements, donc atomique.
        if self.en_cours >= PLACES:
            await self._refuser(send, 503, PAGES[chemin], ENTETES_OCCUPE)
            return
        self.en_cours += 1
        try:
            await self.app(scope, _rejouer(bytes(corps), receive), send)
        finally:  # exception, déconnexion du client et annulation comprises
            self.en_cours -= 1

    async def _refuser(self, send: Send, statut: int, corps: bytes, en_plus: dict[str, str]) -> None:
        entetes = [
            (b"content-type", b"text/html; charset=utf-8"),
            (b"content-length", str(len(corps)).encode()),
            (b"cache-control", b"no-store"),
        ]
        entetes += [(nom.lower().encode(), valeur.encode()) for nom, valeur in en_plus.items()]
        debut: Message = {"type": "http.response.start", "status": statut, "headers": entetes}
        await send(debut)
        await send({"type": "http.response.body", "body": corps})
