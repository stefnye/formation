"""Routes de l'application. `enregistrer` branche tous les routeurs (docs/conception.md 3)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse


def rendre(
    request: Request,
    gabarit: str,
    contexte: dict[str, Any],
    status_code: int = 200,
    entetes: Mapping[str, str] | None = None,
) -> HTMLResponse:
    """Rend un gabarit Jinja2 (échappement automatique actif), avec d'éventuels en-têtes de réponse."""
    return request.app.state.templates.TemplateResponse(
        request, gabarit, contexte, status_code=status_code, headers=entetes
    )


def enregistrer(app: FastAPI) -> None:
    # Imports locaux : les routeurs importent `rendre` depuis ce paquet.
    from app.routes import (
        auth,
        candidats,
        demi_journees,
        emargements,
        evaluation_formateur,
        evaluation_publique,
        exports,
        formations,
        kiosque,
        parametres,
        public,
        tableau_de_bord,
    )

    app.include_router(auth.routeur)
    app.include_router(tableau_de_bord.routeur)
    app.include_router(formations.routeur)
    app.include_router(candidats.routeur)
    app.include_router(demi_journees.routeur)
    app.include_router(emargements.routeur)
    app.include_router(kiosque.routeur)
    app.include_router(exports.routeur)
    app.include_router(parametres.routeur)
    app.include_router(public.routeur)
    app.include_router(evaluation_formateur.routeur)
    app.include_router(evaluation_publique.routeur)
