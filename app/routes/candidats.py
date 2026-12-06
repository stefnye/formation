"""Modification et suppression d'un candidat (routes 22 à 24 ; D8, D9, D16, D17).

Seuls le nom et le prénom sont modifiables : tout autre champ envoyé (dont `formation_id`) est ignoré.
"""

from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, Form, HTTPException, Path, Request
from fastapi.responses import RedirectResponse

from app import db
from app.modeles import candidats
from app.routes import rendre
from app.routes.formations import LIBELLES_CANDIDAT, message_d_erreur
from app.securite.dependances import Contexte, formateur_requis, verifier_csrf
from app.services import saisie

routeur = APIRouter()

IdCandidat = Path(ge=1, le=2**63 - 1)


def page_candidat(
    request: Request,
    contexte: Contexte,
    candidat: candidats.Candidat,
    valeurs: dict[str, str],
    erreur: str | None = None,
    status_code: int = 200,
):
    return rendre(
        request,
        "formateur/candidat_formulaire.html",
        {"csrf": contexte.csrf, "candidat": candidat, "valeurs": valeurs, "erreur": erreur},
        status_code=status_code,
    )


def candidat_ou_404(base: sqlite3.Connection, candidat_id: int) -> candidats.Candidat:
    candidat = candidats.lire(base, candidat_id)
    if candidat is None:
        raise HTTPException(status_code=404)
    return candidat


@routeur.get("/formateur/candidats/{candidat_id}/modifier")
def formulaire_candidat(
    request: Request,
    candidat_id: int = IdCandidat,
    contexte: Contexte = Depends(formateur_requis),
    base: sqlite3.Connection = Depends(db.obtenir_connexion),
):
    candidat = candidat_ou_404(base, candidat_id)
    return page_candidat(request, contexte, candidat, {"nom": candidat.nom, "prenom": candidat.prenom})


@routeur.post(
    "/formateur/candidats/{candidat_id}/modifier",
    dependencies=[Depends(formateur_requis), Depends(verifier_csrf)],
)
def modifier_candidat(
    request: Request,
    candidat_id: int = IdCandidat,
    contexte: Contexte = Depends(formateur_requis),
    base: sqlite3.Connection = Depends(db.obtenir_connexion),
    nom: str = Form(""),
    prenom: str = Form(""),
):
    candidat = candidat_ou_404(base, candidat_id)
    try:
        nom_valide = saisie.texte(nom, "nom", saisie.LONGUEUR_NOM)
        prenom_valide = saisie.texte(prenom, "prenom", saisie.LONGUEUR_NOM)
    except saisie.ErreurSaisie as erreur:
        return page_candidat(
            request, contexte, candidat, {"nom": nom, "prenom": prenom},
            message_d_erreur(erreur, LIBELLES_CANDIDAT), status_code=400,
        )
    if candidats.modifier(base, candidat_id, nom_valide, prenom_valide) is candidats.Resultat.ABSENT:
        raise HTTPException(status_code=404)
    return RedirectResponse(f"/formateur/formations/{candidat.formation_id}", status_code=303)


@routeur.post(
    "/formateur/candidats/{candidat_id}/supprimer",
    dependencies=[Depends(formateur_requis), Depends(verifier_csrf)],
)
def supprimer_candidat(
    request: Request,
    candidat_id: int = IdCandidat,
    contexte: Contexte = Depends(formateur_requis),
    base: sqlite3.Connection = Depends(db.obtenir_connexion),
    confirmation: str = Form(""),
):
    candidat = candidat_ou_404(base, candidat_id)
    valeurs = {"nom": candidat.nom, "prenom": candidat.prenom}
    try:
        saisie.confirmation(confirmation)
    except saisie.ErreurSaisie as erreur:
        return page_candidat(request, contexte, candidat, valeurs, erreur.message, status_code=400)
    resultat = candidats.supprimer(base, candidat_id)
    if resultat is candidats.Resultat.ABSENT:
        raise HTTPException(status_code=404)
    if resultat is candidats.Resultat.VERROUILLEE:
        return page_candidat(
            request, contexte, candidat, valeurs,
            "Suppression impossible : des émargements sont enregistrés pour ce candidat.", status_code=409,
        )
    return RedirectResponse(f"/formateur/formations/{candidat.formation_id}", status_code=303)
