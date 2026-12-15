"""Paramètres de l'en-tête des feuilles PDF (routes 41 et 42 ; conception F12, F22).

Routes F : `formateur_requis`, puis `verifier_csrf` pour le POST. Fonctions `def` (SQLite synchrone).
Le journal ne contient aucune valeur saisie.
"""

from __future__ import annotations

import logging
import sqlite3

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse

from app import db
from app.modeles import parametres
from app.routes import rendre
from app.securite.dependances import Contexte, formateur_requis, verifier_csrf
from app.services import saisie

routeur = APIRouter()
journal = logging.getLogger("emargement.parametres")

LIBELLES = {"nom_formateur": "Nom du formateur", "organisme": "Organisme"}
LONGUEUR_NOM_FORMATEUR = 120
LONGUEUR_ORGANISME = 200
MESSAGE_CASE = "La case de signature n'est pas valide."
MESSAGE_ENREGISTRE = "Paramètres enregistrés."


def page(
    request: Request,
    contexte: Contexte,
    valeurs: dict[str, object],
    erreur: str | None = None,
    enregistre: bool = False,
    status_code: int = 200,
):
    return rendre(
        request,
        "formateur/parametres.html",
        {
            "csrf": contexte.csrf,
            "valeurs": valeurs,
            "erreur": erreur,
            "message": MESSAGE_ENREGISTRE if enregistre else None,
        },
        status_code=status_code,
    )


def _valeurs(courants: parametres.Parametres) -> dict[str, object]:
    return {
        "nom_formateur": courants.nom_formateur,
        "organisme": courants.organisme,
        "case_signature_formateur": courants.case_signature_formateur,
    }


# --- 41 : page des paramètres -------------------------------------------------------------------


@routeur.get("/formateur/parametres")
def page_parametres(
    request: Request,
    enregistre: str | None = None,
    contexte: Contexte = Depends(formateur_requis),
    base: sqlite3.Connection = Depends(db.obtenir_connexion),
):
    # Le paramètre d'URL ne sert que de drapeau : seule la valeur exacte « 1 » affiche le message fixe.
    return page(request, contexte, _valeurs(parametres.lire(base)), enregistre=(enregistre == "1"))


# --- 42 : enregistrement ------------------------------------------------------------------------


@routeur.post("/formateur/parametres", dependencies=[Depends(formateur_requis), Depends(verifier_csrf)])
def enregistrer_parametres(
    request: Request,
    contexte: Contexte = Depends(formateur_requis),
    base: sqlite3.Connection = Depends(db.obtenir_connexion),
    nom_formateur: str = Form(""),
    organisme: str = Form(""),
    # liste : une valeur vide ou répétée reste visible (un `str` facultatif transformerait « » en absence)
    case_signature_formateur: list[str] = Form(default_factory=list),
):
    valeurs = {
        "nom_formateur": nom_formateur,
        "organisme": organisme,
        "case_signature_formateur": case_signature_formateur == ["oui"],
    }
    try:
        nom_valide = saisie.texte_facultatif(nom_formateur, "nom_formateur", LONGUEUR_NOM_FORMATEUR)
        organisme_valide = saisie.texte_facultatif(organisme, "organisme", LONGUEUR_ORGANISME)
        if case_signature_formateur not in ([], ["oui"]):
            raise saisie.ErreurSaisie("case_signature_formateur", MESSAGE_CASE)
    except saisie.ErreurSaisie as erreur:
        libelle = LIBELLES.get(erreur.champ)
        message = f"{libelle} : {erreur.message}" if libelle else erreur.message
        return page(request, contexte, valeurs, message, status_code=400)
    parametres.modifier(base, nom_valide, organisme_valide, case_signature_formateur == ["oui"])
    journal.info("Paramètres des feuilles enregistrés")
    return RedirectResponse("/formateur/parametres?enregistre=1", status_code=303)
