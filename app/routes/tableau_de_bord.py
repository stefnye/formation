"""Tableau de bord du formateur (page minimale à l'étape 2)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse

from app.routes import rendre
from app.securite.dependances import Contexte, formateur_requis

routeur = APIRouter()


@routeur.get("/")
def accueil() -> RedirectResponse:
    # /formateur redirige lui-même vers /connexion si besoin.
    return RedirectResponse("/formateur", status_code=303)


@routeur.get("/formateur")
def tableau_de_bord(request: Request, contexte: Contexte = Depends(formateur_requis)):
    return rendre(request, "formateur/tableau_de_bord.html", {"csrf": contexte.csrf})
