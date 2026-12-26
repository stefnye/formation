"""Middleware ASGI : en-têtes de sécurité, limite de taille et délai de lecture du corps, contrôle de l'en-tête Origin.

Voir docs/conception.md 4.5 et 4.6. Aucune donnée de la requête n'est journalisée.
"""

from __future__ import annotations

import anyio
from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.config import Configuration

TAILLE_MAX_REQUETE = 512 * 1024  # 512 Kio
# Délai total (pas par morceau) pour recevoir le corps en entier, compté depuis l'entrée du middleware (M17, L14).
# Au-dessus des 10 s de la salle d'attente (ses pages restent servies), sous les 15 s du frontal (réponse vide).
DELAI_LECTURE_CORPS_S = 12.0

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
    408: (
        "La demande n'est pas arrivée en entier à temps : rien n'a été enregistré. "
        "Revenez à la page précédente et réessayez, de préférence avec une meilleure connexion."
    ),
    413: "Requête trop volumineuse.",
}
_TITRES_ERREUR = {408: "Délai dépassé"}  # les autres pages : « Erreur <code> »


# Envois d'image d'en-tête (logo, cachet) : seuls chemins dont les pages 413 et 408 ont un lien de retour.
# Égalité exacte sur le chemin (jamais un préfixe) ; le chemin choisit des constantes, il n'est jamais inséré.
CHEMINS_ENVOI_IMAGE = frozenset({"/formateur/parametres/images/logo", "/formateur/parametres/images/cachet"})
MESSAGE_IMAGE_TROP_LOURDE = "L'image dépasse 400 Kio."
_LIEN_RETOUR_PARAMETRES = '<p><a href="/formateur/parametres">Retour aux paramètres</a></p>'


class _DelaiCorpsDepasse(BaseException):
    """Corps non reçu en entier à temps ; attrapée par le middleware, qui répond 408.

    Hors de `Exception` pour la même raison que `_RequeteTropVolumineuse`.
    """


class _RequeteTropVolumineuse(BaseException):
    """Corps au-delà de la limite, constaté pendant la lecture ; attrapée par le middleware, qui répond 413.

    Volontairement hors de `Exception` : FastAPI change en 400 toute `Exception` levée pendant qu'il analyse un
    formulaire (`fastapi/routing.py`), et la page 413 ne serait jamais servie (M15b).
    """


def _sans_cache(chemin: str) -> bool:
    return chemin in ("/connexion", "/formateur") or chemin.startswith(("/formateur/", "/e/", "/ev/"))


def _page_erreur(code: int, chemin: str) -> bytes:
    # Page statique minimale (aucune donnée de la requête) : le middleware s'exécute
    # avant le routage et ne dépend pas des gabarits. Le chemin ne fait que choisir
    # parmi des constantes.
    message = f"<p>{_PAGES_ERREUR[code]}</p>"
    if chemin in CHEMINS_ENVOI_IMAGE:
        if code == 413:
            message += f"<p>{MESSAGE_IMAGE_TROP_LOURDE}</p>{_LIEN_RETOUR_PARAMETRES}"
        elif code == 408:
            message += _LIEN_RETOUR_PARAMETRES
    titre = _TITRES_ERREUR.get(code, f"Erreur {code}")
    return (
        '<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<link rel="stylesheet" href="/static/css/style.css">'
        f"<title>{titre}</title></head><body><h1>{titre}</h1>{message}</body></html>"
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

    async def _repondre(self, send: Send, code: int, chemin: str, en_plus: tuple[tuple[bytes, bytes], ...] = ()) -> None:
        corps = _page_erreur(code, chemin)
        debut: Message = {
            "type": "http.response.start",
            "status": code,
            "headers": [
                (b"content-type", b"text/html; charset=utf-8"),
                (b"content-length", str(len(corps)).encode()),
                *en_plus,
            ],
        }
        self._ajouter_entetes(debut, chemin)
        await send(debut)
        await send({"type": "http.response.body", "body": corps})

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        echeance = anyio.current_time() + DELAI_LECTURE_CORPS_S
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

        corps_complet = False

        async def receive_limite() -> Message:
            nonlocal recu, corps_complet
            if corps_complet:
                # Plus de borne : une réponse en flux attend ici `http.disconnect` aussi longtemps qu'elle dure.
                return await receive()
            with anyio.CancelScope(deadline=echeance) as delai:
                message = await receive()
            if delai.cancelled_caught:
                raise _DelaiCorpsDepasse
            if message["type"] == "http.request":
                recu += len(message.get("body", b""))
                if recu > TAILLE_MAX_REQUETE:
                    raise _RequeteTropVolumineuse
                corps_complet = not message.get("more_body", False)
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
        except _DelaiCorpsDepasse:
            if reponse_commencee:
                # Même règle que ci-dessous : `Exception` ordinaire, journalisée en 500.
                raise RuntimeError("corps trop lent après le début de la réponse") from None
            # Le reste du corps ne sera pas lu : la connexion est fermée.
            await self._repondre(send, 408, chemin, ((b"connection", b"close"),))
        except _RequeteTropVolumineuse:
            if reponse_commencee:
                # Trop tard pour répondre 413 : une `Exception` ordinaire, journalisée en 500 par le journal d'accès.
                raise RuntimeError("corps trop volumineux après le début de la réponse") from None
            await self._repondre(send, 413, chemin)
