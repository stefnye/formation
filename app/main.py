"""Fabrique de l'application FastAPI (voir docs/conception.md, section 1)."""

from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager, suppress
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import db, lancement, routes, tache_purge
from app.config import Configuration, ErreurConfiguration, charger_configuration
from app.securite import compte_initial, journal_acces
from app.securite.attente import SalleAttenteArgon2Middleware
from app.securite.dependances import RedirectionRequise
from app.securite.entetes import EntetesSecuriteMiddleware
from app.securite.hotes import CHEMIN_SANTE, HotesAutorisesMiddleware
from app.securite.journal_acces import JournalAccesMiddleware
from app.services import affichage

DOSSIER_APP = Path(__file__).parent

# Messages génériques : aucune information interne ni donnée de la requête.
MESSAGES_ERREUR = {
    400: "Requête invalide.",
    403: "Accès refusé.",
    404: "Page introuvable.",
    405: "Action non autorisée.",
    409: "Cette action est impossible dans l'état actuel.",
    410: "Cette page n'est plus disponible.",
    413: "Requête trop volumineuse.",
    422: "Les données envoyées sont invalides.",
    429: "Trop de tentatives. Veuillez réessayer plus tard.",
    503: "Service momentanément occupé : réessayez dans un instant.",
}
MESSAGE_ERREUR_PAR_DEFAUT = "Une erreur est survenue."


def create_app(
    configuration: Configuration | None = None, env: Mapping[str, str] | None = None
) -> FastAPI:
    """Crée l'application ; sans argument, lit l'environnement et le fichier TOML."""
    if configuration is None:
        configuration = charger_configuration()
        journal_acces.configurer_affichage()  # lancement réel seulement : les tests n'attachent rien
        journal_acces.neutraliser_journal_uvicorn()  # même branche : jeton, requête et IP ne sortent jamais

    # En ligne, les options de sécurité d'uvicorn (adresse du client, journal d'accès) ne doivent pas dépendre de la
    # ligne de commande : seul le lanceur les garantit (15.15.5, décision 3). Refus avant toute écriture en base.
    if configuration.en_ligne and not lancement.PAR_LE_LANCEUR:
        raise ErreurConfiguration("« application.en_ligne » exige le lancement par « python -m app ».")
    # L'image lance avec « --exiger-en-ligne » : sans « en_ligne », l'adresse des visiteurs serait celle du frontal
    # (un seul compteur « IP » pour tous) et HSTS pourrait manquer (15.22.4). Refus avant toute écriture en base.
    if lancement.EN_LIGNE_EXIGE and not configuration.en_ligne:
        raise ErreurConfiguration(
            "Démarrage refusé : ce lancement (« --exiger-en-ligne », celui de l'image) exige "
            "« application.en_ligne = true » dans le fichier de configuration (voir emargement.exemple.toml)."
        )

    db.preparer_base(configuration.chemin_base)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # Création du compte / réinitialisation avant d'accepter la moindre requête.
        connexion = db.connecter(configuration.chemin_base)
        try:
            compte_initial.appliquer_au_demarrage(connexion, os.environ if env is None else env)
        finally:
            connexion.close()
        # Purge automatique (G7, G8, G17) : avant la première requête, puis chaque jour. Aucun réglage ne la
        # désactive (G9) ; elle ne dépend d'aucune branche de `create_app`. Un échec n'empêche pas de servir.
        await tache_purge.demarrer(configuration.chemin_base, app.state.purge)
        tache = asyncio.create_task(tache_purge.boucle(configuration.chemin_base, app.state.purge))
        app.state.tache_purge = tache
        try:
            yield
        finally:
            tache.cancel()  # arrêt propre : aucune purge pendant l'arrêt, aucune tâche laissée en attente
            with suppress(asyncio.CancelledError):
                await tache

    # redirect_slashes=False (M36) : aucune redirection n'est construite depuis l'en-tête Host ni le schéma vu par
    # le serveur ; une URL avec barre finale donne 404.
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan, redirect_slashes=False)
    app.state.configuration = configuration
    app.state.purge = tache_purge.EtatPurge()
    app.state.templates = Jinja2Templates(directory=str(DOSSIER_APP / "templates"))  # autoescape actif
    for nom_filtre in ("date_courte", "date_avec_jour", "creneau", "date_heure"):
        app.state.templates.env.filters[nom_filtre] = getattr(affichage, nom_filtre)  # chaînes brutes : Jinja2 échappe

    # Salle d'attente des routes argon2 (M15) : ajoutée en premier, donc la plus à l'intérieur ; son 503 passe par le
    # contrôle d'hôte, porte les en-têtes de sécurité et est journalisé.
    app.add_middleware(SalleAttenteArgon2Middleware)
    # Hôtes acceptés = hôtes des origines autorisées (M36) ; à l'intérieur des deux suivants, donc le refus
    # est journalisé (chemin masqué) et porte les en-têtes de sécurité. Page de refus constante (app/securite/hotes.py).
    app.add_middleware(HotesAutorisesMiddleware, origines=configuration.origines_autorisees)
    app.add_middleware(EntetesSecuriteMiddleware, configuration=configuration)
    app.add_middleware(JournalAccesMiddleware)  # ajouté après : s'exécute à l'extérieur (voit les 403 et 413)
    app.mount("/static", StaticFiles(directory=str(DOSSIER_APP / "static"), check_dir=False), name="static")

    def page_erreur(request: Request, code: int):
        return request.app.state.templates.TemplateResponse(
            request,
            "erreur.html",
            {
                "code": code,
                "message": MESSAGES_ERREUR.get(code, MESSAGE_ERREUR_PAR_DEFAUT),
                # Lien vers le tableau de bord seulement dans l'espace formateur (jamais /e/, /connexion, /static).
                "retour_formateur": request.url.path == "/formateur" or request.url.path.startswith("/formateur/"),
                # Sous le kiosque : retour à la liste du kiosque, jamais au tableau de bord (E14, C7).
                "retour_kiosque": request.url.path == "/formateur/kiosque"
                or request.url.path.startswith("/formateur/kiosque/"),
            },
            status_code=code,
        )

    @app.exception_handler(StarletteHTTPException)
    async def erreur_http(request: Request, exc: StarletteHTTPException):
        return page_erreur(request, exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def erreur_validation(request: Request, exc: RequestValidationError):
        return page_erreur(request, 422)

    @app.exception_handler(RedirectionRequise)
    async def redirection(request: Request, exc: RedirectionRequise):
        return RedirectResponse(exc.url, status_code=303)

    # Contrôle de santé (M13, Q52) : réponse constante, aucune session, aucune lecture ni écriture de données ;
    # exempté du contrôle d'hôte (app/securite/hotes.py). GET seulement : HEAD et POST répondent 405.
    # `async` (M13c) : le pool de fils est partagé avec l'émargement et argon2 ; saturé, il ferait échouer le contrôle
    # de santé et redémarrer l'application en pleine charge. Le corps reste un seul `return` : rien de bloquant ici.
    @app.get(CHEMIN_SANTE)
    async def sante() -> PlainTextResponse:
        return PlainTextResponse("ok", headers={"Cache-Control": "no-store"})

    routes.enregistrer(app)
    return app
