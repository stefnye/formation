"""Middleware ASGI : en-têtes de sécurité, limite de taille, contrôle de l'en-tête Origin.

Voir docs/conception.md 4.5 et 4.6. Aucune donnée de la requête n'est journalisée.
"""

from __future__ import annotations

from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.config import Configuration

TAILLE_MAX_REQUETE = 512 * 1024  # 512 Kio

CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
    "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
)

ENTETES_FIXES = {
    "Content-Security-Policy": CSP,
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    # pas no-referrer : Origin: null sur les POST de formulaire, refusé par le contrôle Origin ; voir conception 4.6
    "Referrer-Policy": "same-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Cross-Origin-Opener-Policy": "same-origin",
}

# HSTS : deux ans en ligne (B1) ; un an avec `hsts` seul (phase de test : retour arrière plus court).
# Ni includeSubDomains ni preload : le domaine du formateur peut porter d'autres sites.
HSTS_EN_LIGNE = "max-age=63072000"
HSTS_HORS_LIGNE = "max-age=31536000"

METHODES_SANS_EFFET = frozenset({"GET", "HEAD", "OPTIONS"})

_PAGES_ERREUR = {
    403: "Accès refusé. Si le problème persiste, prévenez le formateur.",
    413: "Requête trop volumineuse.",
}


# Envois d'image d'en-tête (logo, cachet) : seuls chemins dont la page 413 dit quoi faire.
# Égalité exacte sur le chemin (jamais un préfixe) ; le chemin choisit des constantes, il n'est jamais inséré.
CHEMINS_ENVOI_IMAGE = frozenset({"/formateur/parametres/images/logo", "/formateur/parametres/images/cachet"})
MESSAGE_IMAGE_TROP_LOURDE = "L'image dépasse 400 Kio."
_LIEN_RETOUR_PARAMETRES = '<p><a href="/formateur/parametres">Retour aux paramètres</a></p>'


class _RequeteTropVolumineuse(BaseException):
    """Corps au-delà de la limite, constaté pendant la lecture ; attrapée par le middleware, qui répond 413.

    Volontairement hors de `Exception` : FastAPI change en 400 toute `Exception` levée pendant qu'il analyse un
    formulaire (`fastapi/routing.py`), et la page 413 ne serait jamais servie (M15b).
    """


def _sans_cache(chemin: str) -> bool:
    return chemin in ("/connexion", "/formateur") or chemin.startswith(("/formateur/", "/e/"))


def _page_erreur(code: int, chemin: str) -> bytes:
    # Page statique minimale (aucune donnée de la requête) : le middleware s'exécute
    # avant le routage et ne dépend pas des gabarits. Le chemin ne fait que choisir
    # parmi des constantes.
    message = f"<p>{_PAGES_ERREUR[code]}</p>"
    if code == 413 and chemin in CHEMINS_ENVOI_IMAGE:
        message += f"<p>{MESSAGE_IMAGE_TROP_LOURDE}</p>{_LIEN_RETOUR_PARAMETRES}"
    return (
        '<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<link rel="stylesheet" href="/static/css/style.css">'
        f"<title>Erreur {code}</title></head><body><h1>Erreur {code}</h1>{message}</body></html>"
    ).encode()


def _valeur_hsts(configuration: Configuration) -> str | None:
    if configuration.en_ligne:
        return HSTS_EN_LIGNE
    return HSTS_HORS_LIGNE if configuration.hsts else None


class EntetesSecuriteMiddleware:
    def __init__(self, app: ASGIApp, configuration: Configuration) -> None:
        self.app = app
        self.origines = configuration.origines_autorisees
        self.hsts = _valeur_hsts(configuration)

    def _ajouter_entetes(self, message: Message, chemin: str) -> None:
        entetes = MutableHeaders(scope=message)
        for nom, valeur in ENTETES_FIXES.items():
            entetes[nom] = valeur
        if self.hsts is not None:
            entetes["Strict-Transport-Security"] = self.hsts
        if _sans_cache(chemin):
            entetes["Cache-Control"] = "no-store"

    async def _repondre(self, send: Send, code: int, chemin: str) -> None:
        corps = _page_erreur(code, chemin)
        debut: Message = {
            "type": "http.response.start",
            "status": code,
            "headers": [
                (b"content-type", b"text/html; charset=utf-8"),
                (b"content-length", str(len(corps)).encode()),
            ],
        }
        self._ajouter_entetes(debut, chemin)
        await send(debut)
        await send({"type": "http.response.body", "body": corps})

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        chemin = scope["path"]
        entetes_requete = Headers(scope=scope)

        # Contrôle Origin : toute requête susceptible de modifier des données.
        if scope["method"] not in METHODES_SANS_EFFET:
            origine = entetes_requete.get("origin")
            if origine is not None and origine not in self.origines:
                await self._repondre(send, 403, chemin)
                return

        # Taille : en-tête Content-Length, puis flux réel.
        declaree = entetes_requete.get("content-length")
        if declaree is not None:
            try:
                trop_gros = int(declaree) > TAILLE_MAX_REQUETE
            except ValueError:
                trop_gros = True
            if trop_gros:
                await self._repondre(send, 413, chemin)
                return

        recu = 0

        async def receive_limite() -> Message:
            nonlocal recu
            message = await receive()
            if message["type"] == "http.request":
                recu += len(message.get("body", b""))
                if recu > TAILLE_MAX_REQUETE:
                    raise _RequeteTropVolumineuse
            return message

        reponse_commencee = False

        async def send_avec_entetes(message: Message) -> None:
            nonlocal reponse_commencee
            if message["type"] == "http.response.start":
                reponse_commencee = True
                self._ajouter_entetes(message, chemin)
            await send(message)

        try:
            await self.app(scope, receive_limite, send_avec_entetes)
        except _RequeteTropVolumineuse:
            if reponse_commencee:
                # Trop tard pour répondre 413 : une `Exception` ordinaire, journalisée en 500 par le journal d'accès.
                raise RuntimeError("corps trop volumineux après le début de la réponse") from None
            await self._repondre(send, 413, chemin)
