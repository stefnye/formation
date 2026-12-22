"""Formations, demi-journées et ajout de candidats (routes 8 à 13 et 21 ; D3 à D9, D12, D13, D16 à D18).

Toutes les routes exigent la dépendance `formateur_requis` ; chaque POST passe ensuite par
`verifier_csrf`. Fonctions `def` (SQLite synchrone). Aucune donnée personnelle ni jeton journalisé.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from fastapi import APIRouter, Depends, Form, HTTPException, Path, Request
from fastapi.responses import RedirectResponse

from app import db, horloge
from app.modeles import candidats, demi_journees, formations
from app.routes import rendre
from app.securite.dependances import Contexte, formateur_requis, verifier_csrf
from app.services import affichage, conservation, saisie

routeur = APIRouter()

IdFormation = Path(ge=1, le=2**63 - 1)

MESSAGE_HOMONYMES = (
    "Deux candidats portent le même nom : indiquez à chacun son numéro dans la liste, "
    "ou faites-les signer en mode assisté."
)
LIBELLES_FORMATION = {"nom": "Nom de la formation", "date_debut": "Date de début", "date_fin": "Date de fin"}
LIBELLES_DEMI_JOURNEE = {"date": "Date", "creneau": "Créneau", "heure": "Heure de début"}
LIBELLES_CANDIDAT = {"nom": "Nom", "prenom": "Prénom"}


def message_d_erreur(erreur: saisie.ErreurSaisie, libelles: dict[str, str]) -> str:
    """« Libellé du champ : message fixe » (jamais la valeur saisie)."""
    libelle = libelles.get(erreur.champ)
    return f"{libelle} : {erreur.message}" if libelle else erreur.message


def lignes_candidats(liste: list[candidats.Candidat]) -> tuple[list[dict], bool]:
    """Candidats triés (D7) avec numéro d'homonyme et libellé public (D13), calculés sur la liste complète."""
    libelles = affichage.libelles_publics(liste)
    numeros = affichage.numeros_homonymes(liste)
    lignes = [
        {"candidat": c, "numero": numeros.get(c.id), "libelle": libelles[c.id]}
        for c in sorted(liste, key=affichage.cle_de_tri)
    ]
    return lignes, bool(numeros)


def page_formation(
    request: Request,
    contexte: Contexte,
    base: sqlite3.Connection,
    formation: formations.Formation,
    erreur: str | None = None,
    demi_journee: dict[str, str] | None = None,
    candidat: dict[str, str] | None = None,
    status_code: int = 200,
):
    """Page de détail ; `demi_journee` et `candidat` : valeurs saisies à réafficher (échappées par Jinja2)."""
    lignes, homonymes = lignes_candidats(candidats.lister_par_formation(base, formation.id))
    seances = [
        {"demi_journee": d, "verrouillee": demi_journees.a_des_emargements(base, d.id)}
        for d in demi_journees.lister_par_formation(base, formation.id)
    ]
    # Date de suppression automatique (Q36, G2) : `conservation.echeance`, comparée à la date de Paris.
    suppression_prevue = conservation.echeance(date.fromisoformat(formation.date_fin))
    return rendre(
        request,
        "formateur/formation.html",
        {
            "csrf": contexte.csrf,
            "formation": formation,
            "suppression_prevue": suppression_prevue,
            "suppression_atteinte": suppression_prevue <= horloge.aujourd_hui(),
            "seances": seances,
            "candidats": lignes,
            "homonymes": homonymes,
            "message_homonymes": MESSAGE_HOMONYMES,
            "erreur": erreur,
            "saisie_demi_journee": demi_journee or {},
            "saisie_candidat": candidat or {},
        },
        status_code=status_code,
    )


def page_formulaire(
    request: Request,
    contexte: Contexte,
    formation: formations.Formation | None,
    valeurs: dict[str, str],
    erreur: str | None = None,
    status_code: int = 200,
):
    return rendre(
        request,
        "formateur/formation_formulaire.html",
        {"csrf": contexte.csrf, "formation": formation, "valeurs": valeurs, "erreur": erreur},
        status_code=status_code,
    )


def formation_ou_404(base: sqlite3.Connection, formation_id: int) -> formations.Formation:
    formation = formations.lire(base, formation_id)
    if formation is None:
        raise HTTPException(status_code=404)
    return formation


# --- 8 : formulaire de création -----------------------------------------------------------------


@routeur.get("/formateur/formations/nouvelle")
def formulaire_creation(request: Request, contexte: Contexte = Depends(formateur_requis)):
    return page_formulaire(request, contexte, None, {})


# --- 9 : création -------------------------------------------------------------------------------


@routeur.post("/formateur/formations", dependencies=[Depends(formateur_requis), Depends(verifier_csrf)])
def creer_formation(
    request: Request,
    contexte: Contexte = Depends(formateur_requis),
    base: sqlite3.Connection = Depends(db.obtenir_connexion),
    nom: str = Form(""),
    date_debut: str = Form(""),
    date_fin: str = Form(""),
):
    valeurs = {"nom": nom, "date_debut": date_debut, "date_fin": date_fin}
    try:
        validee = saisie.formation(nom, date_debut, date_fin, horloge.aujourd_hui())
    except saisie.ErreurSaisie as erreur:
        return page_formulaire(
            request, contexte, None, valeurs, message_d_erreur(erreur, LIBELLES_FORMATION), status_code=400
        )
    formation = formations.creer(base, validee.nom, validee.date_debut, validee.date_fin)
    return RedirectResponse(f"/formateur/formations/{formation.id}", status_code=303)


# --- 10 : détail --------------------------------------------------------------------------------


@routeur.get("/formateur/formations/{formation_id}")
def detail_formation(
    request: Request,
    formation_id: int = IdFormation,
    contexte: Contexte = Depends(formateur_requis),
    base: sqlite3.Connection = Depends(db.obtenir_connexion),
):
    return page_formation(request, contexte, base, formation_ou_404(base, formation_id))


# --- 11 : formulaire de modification ------------------------------------------------------------


@routeur.get("/formateur/formations/{formation_id}/modifier")
def formulaire_modification(
    request: Request,
    formation_id: int = IdFormation,
    contexte: Contexte = Depends(formateur_requis),
    base: sqlite3.Connection = Depends(db.obtenir_connexion),
):
    formation = formation_ou_404(base, formation_id)
    valeurs = {"nom": formation.nom, "date_debut": formation.date_debut, "date_fin": formation.date_fin}
    return page_formulaire(request, contexte, formation, valeurs)


# --- 12 : modification --------------------------------------------------------------------------


@routeur.post(
    "/formateur/formations/{formation_id}/modifier",
    dependencies=[Depends(formateur_requis), Depends(verifier_csrf)],
)
def modifier_formation(
    request: Request,
    formation_id: int = IdFormation,
    contexte: Contexte = Depends(formateur_requis),
    base: sqlite3.Connection = Depends(db.obtenir_connexion),
    nom: str = Form(""),
    date_debut: str = Form(""),
    date_fin: str = Form(""),
):
    formation = formation_ou_404(base, formation_id)
    valeurs = {"nom": nom, "date_debut": date_debut, "date_fin": date_fin}
    try:
        validee = saisie.formation(nom, date_debut, date_fin, horloge.aujourd_hui())
    except saisie.ErreurSaisie as erreur:
        return page_formulaire(
            request, contexte, formation, valeurs, message_d_erreur(erreur, LIBELLES_FORMATION), status_code=400
        )
    resultat = formations.modifier(base, formation_id, validee.nom, validee.date_debut, validee.date_fin)
    if resultat.statut is formations.Statut.ABSENTE:
        raise HTTPException(status_code=404)
    if resultat.statut is formations.Statut.HORS_BORNES:
        message = (
            f"{resultat.hors_bornes} demi-journée(s) se trouveraient hors des nouvelles dates : "
            "aucune modification n'a été enregistrée."
        )
        return page_formulaire(request, contexte, formation, valeurs, message, status_code=409)
    return RedirectResponse(f"/formateur/formations/{formation_id}", status_code=303)


# --- 13 : ajout d'une demi-journée --------------------------------------------------------------


@routeur.post(
    "/formateur/formations/{formation_id}/demi-journees",
    dependencies=[Depends(formateur_requis), Depends(verifier_csrf)],
)
def ajouter_demi_journee(
    request: Request,
    formation_id: int = IdFormation,
    contexte: Contexte = Depends(formateur_requis),
    base: sqlite3.Connection = Depends(db.obtenir_connexion),
    date: str = Form(""),
    creneau: str = Form(""),
    heure: str = Form(""),
):
    formation = formation_ou_404(base, formation_id)
    valeurs = {"date": date, "creneau": creneau, "heure": heure}
    try:
        jour = saisie.date_iso(date, "date")
        creneau_valide = saisie.creneau(creneau)
        heure_valide = saisie.heure(heure)
        saisie.creneau_et_heure(creneau_valide, heure_valide)
    except saisie.ErreurSaisie as erreur:
        return page_formation(
            request, contexte, base, formation, message_d_erreur(erreur, LIBELLES_DEMI_JOURNEE),
            demi_journee=valeurs, status_code=400,
        )
    resultat = demi_journees.creer(base, formation_id, jour, creneau_valide, heure_valide)
    if resultat.resultat is demi_journees.Resultat.ABSENTE:
        raise HTTPException(status_code=404)
    if resultat.resultat is demi_journees.Resultat.HORS_BORNES:
        message = saisie.message_hors_bornes(formation.date_debut, formation.date_fin)
    elif resultat.resultat is demi_journees.Resultat.DOUBLON:
        message = "Une demi-journée existe déjà pour cette date et ce créneau."
    else:
        return RedirectResponse(f"/formateur/formations/{formation_id}", status_code=303)
    return page_formation(request, contexte, base, formation, message, demi_journee=valeurs, status_code=409)


# --- 21 : ajout d'un candidat -------------------------------------------------------------------


@routeur.post(
    "/formateur/formations/{formation_id}/candidats",
    dependencies=[Depends(formateur_requis), Depends(verifier_csrf)],
)
def ajouter_candidat(
    request: Request,
    formation_id: int = IdFormation,
    contexte: Contexte = Depends(formateur_requis),
    base: sqlite3.Connection = Depends(db.obtenir_connexion),
    nom: str = Form(""),
    prenom: str = Form(""),
):
    formation = formation_ou_404(base, formation_id)
    try:
        nom_valide = saisie.texte(nom, "nom", saisie.LONGUEUR_NOM)
        prenom_valide = saisie.texte(prenom, "prenom", saisie.LONGUEUR_NOM)
    except saisie.ErreurSaisie as erreur:
        return page_formation(
            request, contexte, base, formation, message_d_erreur(erreur, LIBELLES_CANDIDAT),
            candidat={"nom": nom, "prenom": prenom}, status_code=400,
        )
    if candidats.creer(base, formation_id, nom_valide, prenom_valide) is None:
        raise HTTPException(status_code=404)  # formation supprimée entre-temps
    return RedirectResponse(f"/formateur/formations/{formation_id}", status_code=303)
