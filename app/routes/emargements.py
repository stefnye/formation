"""Côté formateur : « Marquer absent » (route 25) et image de la signature (route 26) (E18 à E20).

Les deux routes exigent `formateur_requis` ; le POST passe ensuite par `verifier_csrf`. Fonctions `def`.
L'image de signature n'est servie que par la route 26 (jamais sur une page publique ni kiosque, 6.1).
Aucun historique : la suppression est définitive (CLAUDE.md, point 7) et ne journalise aucun identifiant.
"""

from __future__ import annotations

import logging
import sqlite3

from fastapi import APIRouter, Depends, Form, HTTPException, Path, Request
from fastapi.responses import RedirectResponse, Response

from app import db
from app.modeles import demi_journees, emargements
from app.routes.demi_journees import page_detail
from app.securite.dependances import Contexte, formateur_requis, verifier_csrf
from app.services import saisie

journal = logging.getLogger("emargement.emargements")

routeur = APIRouter()

IdEmargement = Path(ge=1, le=2**63 - 1)


def demi_journee_de(base: sqlite3.Connection, emargement_id: int) -> int | None:
    """Identifiant de la demi-journée de l'émargement (jamais la signature)."""
    ligne = base.execute("SELECT demi_journee_id FROM emargements WHERE id = ?", (emargement_id,)).fetchone()
    return None if ligne is None else ligne[0]


# --- 25 : « Marquer absent » --------------------------------------------------------------------


@routeur.post(
    "/formateur/emargements/{emargement_id}/supprimer",
    dependencies=[Depends(formateur_requis), Depends(verifier_csrf)],
)
def marquer_absent(
    request: Request,
    emargement_id: int = IdEmargement,
    contexte: Contexte = Depends(formateur_requis),
    base: sqlite3.Connection = Depends(db.obtenir_connexion),
    confirmation: str = Form(""),
):
    demi_journee_id = demi_journee_de(base, emargement_id)
    if demi_journee_id is None:
        raise HTTPException(status_code=404)
    try:
        saisie.confirmation(confirmation)
    except saisie.ErreurSaisie as erreur:
        seance = demi_journees.lire(base, demi_journee_id)
        if seance is None:
            raise HTTPException(status_code=404)
        return page_detail(request, contexte, base, seance, erreur.message, status_code=400)
    if not emargements.supprimer(base, emargement_id):
        raise HTTPException(status_code=404)
    journal.info("Émargement supprimé")  # ni identifiant de candidat, ni identifiant d'émargement
    return RedirectResponse(f"/formateur/demi-journees/{demi_journee_id}", status_code=303)


# --- 26 : image de la signature -----------------------------------------------------------------


@routeur.get("/formateur/emargements/{emargement_id}/signature.png", dependencies=[Depends(formateur_requis)])
def image_signature(
    emargement_id: int = IdEmargement,
    base: sqlite3.Connection = Depends(db.obtenir_connexion),
):
    octets = emargements.lire_signature(base, emargement_id)
    if octets is None:
        raise HTTPException(status_code=404)
    return Response(
        content=octets,
        media_type="image/png",
        headers={
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
            "Content-Disposition": "inline",
        },
    )
