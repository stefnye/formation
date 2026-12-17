"""Tableau de bord du formateur : liste des formations (route 7, D7)."""

from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse

from app import db, horloge
from app.modeles import formations
from app.routes import rendre
from app.securite.dependances import Contexte, configuration_de, formateur_requis
from app.services import conservation

routeur = APIRouter()


@routeur.get("/")
def accueil() -> RedirectResponse:
    # /formateur redirige lui-même vers /connexion si besoin.
    return RedirectResponse("/formateur", status_code=303)


@routeur.get("/formateur")
def tableau_de_bord(
    request: Request,
    contexte: Contexte = Depends(formateur_requis),
    base: sqlite3.Connection = Depends(db.obtenir_connexion),
):
    liste = formations.lister(base)
    # Rappel de suppression automatique (Q13, G19) : date de Paris, échéance de `conservation.echeance` (G2).
    rappels = conservation.formations_a_rappeler(
        liste, horloge.aujourd_hui(), configuration_de(request).rappel_jours
    )
    return rendre(
        request,
        "formateur/tableau_de_bord.html",
        {
            "csrf": contexte.csrf,
            "formations": liste,
            "rappels": rappels,
            # Alerte d'échec de la purge (Q35) : le seul champ lu est `en_echec`, jamais la cause.
            "purge_en_echec": request.app.state.purge.en_echec,
        },
    )
