"""Demi-journées : détail, modification, suppression, page et image QR, régénération (routes 14 à 20).

Toutes les routes exigent `formateur_requis` ; chaque POST passe ensuite par `verifier_csrf`.
Fonctions `def` (SQLite synchrone). Le jeton QR n'apparaît que sur la page QR (18) et dans le SVG (19)
(D14) ; il n'est jamais journalisé. Aucune signature n'est lue ici (D8, étape 5).
"""

from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass
from datetime import datetime

from fastapi import APIRouter, Depends, Form, HTTPException, Path, Request
from fastapi.responses import RedirectResponse, Response

from app import db, horloge
from app.modeles import candidats, demi_journees, formations, jetons_qr
from app.routes import rendre
from app.routes.formations import LIBELLES_DEMI_JOURNEE, lignes_candidats, message_d_erreur
from app.securite.dependances import Contexte, configuration_de, formateur_requis, verifier_csrf
from app.services import fenetre, qr, saisie

journal = logging.getLogger("emargement.demi_journees")

routeur = APIRouter()

IdDemiJournee = Path(ge=1, le=2**63 - 1)

MODES = {"qr": "QR", "assiste": "Assisté"}
MESSAGE_DOUBLON = "Une demi-journée existe déjà pour cette date et ce créneau."
MESSAGE_VERROUILLEE_MODIFICATION = (
    "Modification impossible : des émargements sont enregistrés pour cette demi-journée."
)
MESSAGE_VERROUILLEE_SUPPRESSION = (
    "Suppression impossible : des émargements sont enregistrés pour cette demi-journée."
)


@dataclass(frozen=True)
class Plage:
    """État de la plage de signature assistée (fonction unique `fenetre.plage_assistee_ouverte`)."""

    ouverte: bool
    raison: str = ""  # complète « La signature assistée n'est pas possible… : » quand la plage est fermée


RAISON_PAS_COMMENCEE = "la demi-journée n'a pas encore commencé."
RAISON_TERMINEE = "la formation est terminée."


def plage_assistee_de(
    seance: demi_journees.DemiJournee, formation: formations.Formation, maintenant: datetime
) -> Plage:
    """Plage assistée de la demi-journée à l'instant donné ; l'affichage et le contrôle serveur ont la même source."""
    if fenetre.plage_assistee_ouverte(seance.date, seance.heure_debut, formation.date_fin, maintenant):
        return Plage(True)
    debut, _ = fenetre.plage_assistee(seance.date, seance.heure_debut, formation.date_fin)
    return Plage(False, RAISON_PAS_COMMENCEE if maintenant < debut else RAISON_TERMINEE)


def demi_journee_ou_404(base: sqlite3.Connection, demi_journee_id: int) -> demi_journees.DemiJournee:
    seance = demi_journees.lire(base, demi_journee_id)
    if seance is None:
        raise HTTPException(status_code=404)
    return seance


def formation_de(base: sqlite3.Connection, seance: demi_journees.DemiJournee) -> formations.Formation:
    formation = formations.lire(base, seance.formation_id)
    if formation is None:  # impossible (clé étrangère) : traité comme une demi-journée absente
        raise HTTPException(status_code=404)
    return formation


def page_formulaire(
    request: Request,
    contexte: Contexte,
    base: sqlite3.Connection,
    seance: demi_journees.DemiJournee,
    valeurs: dict[str, str],
    erreur: str | None = None,
    status_code: int = 200,
):
    return rendre(
        request,
        "formateur/demi_journee_formulaire.html",
        {
            "csrf": contexte.csrf,
            "demi_journee": seance,
            "formation": formation_de(base, seance),
            "verrouillee": demi_journees.a_des_emargements(base, seance.id),
            "valeurs": valeurs,
            "erreur": erreur,
        },
        status_code=status_code,
    )


def valeurs_de(seance: demi_journees.DemiJournee) -> dict[str, str]:
    return {"date": seance.date, "creneau": seance.creneau, "heure": seance.heure_debut}


# --- 14 : détail --------------------------------------------------------------------------------


def page_detail(
    request: Request,
    contexte: Contexte,
    base: sqlite3.Connection,
    seance: demi_journees.DemiJournee,
    erreur: str | None = None,
    status_code: int = 200,
):
    """Page 14 ; `erreur` affiche un refus (entrée en mode assisté impossible, route 27)."""
    formation = formation_de(base, seance)
    presences = {p.candidat_id: p for p in demi_journees.emargements(base, seance.id)}
    lignes, _ = lignes_candidats(candidats.lister_par_formation(base, formation.id))
    for ligne in lignes:
        presence = presences.get(ligne["candidat"].id)
        ligne["presence"] = presence
        ligne["mode"] = MODES.get(presence.mode) if presence else None
    return rendre(
        request,
        "formateur/demi_journee.html",
        {
            "csrf": contexte.csrf,
            "demi_journee": seance,
            "formation": formation,
            "lignes": lignes,
            "nombre_presents": len(presences),
            "plage": plage_assistee_de(seance, formation, horloge.maintenant()),
            "erreur": erreur,
        },
        status_code=status_code,
    )


@routeur.get("/formateur/demi-journees/{demi_journee_id}")
def detail_demi_journee(
    request: Request,
    demi_journee_id: int = IdDemiJournee,
    contexte: Contexte = Depends(formateur_requis),
    base: sqlite3.Connection = Depends(db.obtenir_connexion),
):
    return page_detail(request, contexte, base, demi_journee_ou_404(base, demi_journee_id))


# --- 15 : formulaire de modification ------------------------------------------------------------


@routeur.get("/formateur/demi-journees/{demi_journee_id}/modifier")
def formulaire_modification(
    request: Request,
    demi_journee_id: int = IdDemiJournee,
    contexte: Contexte = Depends(formateur_requis),
    base: sqlite3.Connection = Depends(db.obtenir_connexion),
):
    seance = demi_journee_ou_404(base, demi_journee_id)
    return page_formulaire(request, contexte, base, seance, valeurs_de(seance))


# --- 16 : modification --------------------------------------------------------------------------


@routeur.post(
    "/formateur/demi-journees/{demi_journee_id}/modifier",
    dependencies=[Depends(formateur_requis), Depends(verifier_csrf)],
)
def modifier_demi_journee(
    request: Request,
    demi_journee_id: int = IdDemiJournee,
    contexte: Contexte = Depends(formateur_requis),
    base: sqlite3.Connection = Depends(db.obtenir_connexion),
    date: str = Form(""),
    creneau: str = Form(""),
    heure: str = Form(""),
):
    seance = demi_journee_ou_404(base, demi_journee_id)
    valeurs = {"date": date, "creneau": creneau, "heure": heure}
    try:
        jour = saisie.date_iso(date, "date")
        creneau_valide = saisie.creneau(creneau)
        heure_valide = saisie.heure(heure)
        # Q21 : triplet identique à l'enregistré = rien à écrire (D8), donc rien à refuser.
        if (jour.isoformat(), creneau_valide, heure_valide) != (seance.date, seance.creneau, seance.heure_debut):
            saisie.creneau_et_heure(creneau_valide, heure_valide)
    except saisie.ErreurSaisie as erreur:
        return page_formulaire(
            request, contexte, base, seance, valeurs,
            message_d_erreur(erreur, LIBELLES_DEMI_JOURNEE), status_code=400,
        )
    resultat = demi_journees.modifier(base, demi_journee_id, jour, creneau_valide, heure_valide)
    if resultat is demi_journees.Resultat.ABSENTE:
        raise HTTPException(status_code=404)
    formation = formation_de(base, seance)
    messages = {
        demi_journees.Resultat.HORS_BORNES: saisie.message_hors_bornes(formation.date_debut, formation.date_fin),
        demi_journees.Resultat.DOUBLON: MESSAGE_DOUBLON,
        demi_journees.Resultat.VERROUILLEE: MESSAGE_VERROUILLEE_MODIFICATION,
    }
    if resultat in messages:
        return page_formulaire(request, contexte, base, seance, valeurs, messages[resultat], status_code=409)
    return RedirectResponse(f"/formateur/demi-journees/{demi_journee_id}", status_code=303)


# --- 17 : suppression ---------------------------------------------------------------------------


@routeur.post(
    "/formateur/demi-journees/{demi_journee_id}/supprimer",
    dependencies=[Depends(formateur_requis), Depends(verifier_csrf)],
)
def supprimer_demi_journee(
    request: Request,
    demi_journee_id: int = IdDemiJournee,
    contexte: Contexte = Depends(formateur_requis),
    base: sqlite3.Connection = Depends(db.obtenir_connexion),
    confirmation: str = Form(""),
):
    seance = demi_journee_ou_404(base, demi_journee_id)
    try:
        saisie.confirmation(confirmation)
    except saisie.ErreurSaisie as erreur:
        return page_formulaire(request, contexte, base, seance, valeurs_de(seance), erreur.message, status_code=400)
    resultat = demi_journees.supprimer(base, demi_journee_id)
    if resultat is demi_journees.Resultat.ABSENTE:
        raise HTTPException(status_code=404)
    if resultat is demi_journees.Resultat.VERROUILLEE:
        return page_formulaire(
            request, contexte, base, seance, valeurs_de(seance), MESSAGE_VERROUILLEE_SUPPRESSION, status_code=409
        )
    return RedirectResponse(f"/formateur/formations/{seance.formation_id}", status_code=303)


# --- 18 : page QR -------------------------------------------------------------------------------


def jeton_ou_404(base: sqlite3.Connection, demi_journee_id: int) -> str:
    jeton = jetons_qr.lire_par_demi_journee(base, demi_journee_id)
    if jeton is None:
        raise HTTPException(status_code=404)
    return jeton.jeton


@routeur.get("/formateur/demi-journees/{demi_journee_id}/qr")
def page_qr(
    request: Request,
    demi_journee_id: int = IdDemiJournee,
    contexte: Contexte = Depends(formateur_requis),
    base: sqlite3.Connection = Depends(db.obtenir_connexion),
):
    seance = demi_journee_ou_404(base, demi_journee_id)
    configuration = configuration_de(request)
    url = qr.url_emargement(configuration.url_publique, jeton_ou_404(base, demi_journee_id))
    debut, fin = fenetre.fenetre_qr(seance.date, seance.heure_debut, configuration.tolerance_qr_minutes)
    ouverture = debut.astimezone(horloge.FUSEAU)
    fermeture = fin.astimezone(horloge.FUSEAU)
    return rendre(
        request,
        "formateur/qr.html",
        {
            "csrf": contexte.csrf,
            "demi_journee": seance,
            "formation": formation_de(base, seance),
            "url": url,
            "ouverture_date": ouverture.date().isoformat(),
            "ouverture_heure": ouverture.strftime("%H:%M"),
            "fermeture_heure": fermeture.strftime("%H:%M"),
            "tolerance": configuration.tolerance_qr_minutes,
        },
    )


# --- 19 : image SVG -----------------------------------------------------------------------------


@routeur.get("/formateur/demi-journees/{demi_journee_id}/qr.svg", dependencies=[Depends(formateur_requis)])
def image_qr(
    request: Request,
    demi_journee_id: int = IdDemiJournee,
    base: sqlite3.Connection = Depends(db.obtenir_connexion),
):
    demi_journee_ou_404(base, demi_journee_id)
    url = qr.url_emargement(configuration_de(request).url_publique, jeton_ou_404(base, demi_journee_id))
    return Response(content=qr.svg(url), media_type="image/svg+xml")


# --- 20 : régénération --------------------------------------------------------------------------


@routeur.post(
    "/formateur/demi-journees/{demi_journee_id}/qr/regenerer",
    dependencies=[Depends(formateur_requis), Depends(verifier_csrf)],
)
def regenerer_qr(
    demi_journee_id: int = IdDemiJournee,
    base: sqlite3.Connection = Depends(db.obtenir_connexion),
):
    demi_journee_ou_404(base, demi_journee_id)
    if jetons_qr.regenerer(base, demi_journee_id) is None:
        raise HTTPException(status_code=404)
    journal.info("QR régénéré")  # ni jeton, ni identifiant
    return RedirectResponse(f"/formateur/demi-journees/{demi_journee_id}/qr", status_code=303)
