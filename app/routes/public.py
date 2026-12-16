"""Routes publiques d'émargement par QR code, 36 à 39 (docs/conception.md 3, 5.1, E5 à E12, E22 à E25).

Accès « Q » : aucune session, aucun cookie ; le jeton QR de l'URL est vérifié côté serveur à chaque
requête, la fenêtre temporelle aussi, et le POST est protégé par un jeton CSRF signé (E8) lié au jeton QR
et au candidat. Fonctions `def` (SQLite et Pillow sont synchrones).

Aucune réponse ne contient de signature, de prénom complet (libellés « NOM P. » seulement, 5.3), ni le jeton
ailleurs que dans les `action` et liens de la page. Jeton ou identifiant mal formé ou inconnu : 404
générique (E9), jamais 422 ; aucune réponse ne distingue « mal formé » de « inconnu ».
Le journal ne reçoit ni nom, ni jeton, ni identifiant (le service journalise seulement le mode).
"""

from __future__ import annotations

import re
import sqlite3
from datetime import datetime

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse

from app import db, horloge
from app.modeles import candidats, demi_journees, emargements, formations, jetons_qr, parametres
from app.routes import rendre
from app.securite import csrf
from app.securite.dependances import configuration_de
from app.services import affichage, emargement, fenetre, signatures

routeur = APIRouter()

_JETON = re.compile(r"[A-Za-z0-9_-]{43}")  # `fullmatch` : aucune fin de ligne tolérée
_IDENTIFIANT = re.compile(r"[1-9][0-9]{0,18}")  # chiffres ASCII seulement
_MAX_IDENTIFIANT = 2**63 - 1


def jeton_valide(jeton: str) -> str:
    """Format du jeton QR (43 caractères URL-safe) ; sinon 404, comme un jeton inconnu."""
    if _JETON.fullmatch(jeton) is None:
        raise HTTPException(status_code=404)
    return jeton


def identifiant_valide(valeur: str) -> int:
    """Identifiant de candidat : entier ≥ 1 et ≤ 2^63 − 1 ; sinon 404 (jamais 422 sur le public)."""
    if _IDENTIFIANT.fullmatch(valeur) is None or int(valeur) > _MAX_IDENTIFIANT:
        raise HTTPException(status_code=404)
    return int(valeur)


def page_fermee(request: Request, pas_encore_ouvert: bool, heure_ouverture: str | None = None):
    """403 sans aucune liste de noms (E10)."""
    return rendre(
        request,
        "public/fermee.html",
        {"pas_encore_ouvert": pas_encore_ouvert, "heure_ouverture": heure_ouverture},
        status_code=403,
    )


def page_deja_emarge(request: Request, jeton: str):
    """409 (E11) : sans canvas, sans signature, sans nom."""
    return rendre(request, "public/deja_emarge.html", {"jeton": jeton}, status_code=409)


def seance_ou_404(base: sqlite3.Connection, jeton: str) -> demi_journees.DemiJournee:
    seance = jetons_qr.trouver(base, jeton)
    if seance is None:
        raise HTTPException(status_code=404)
    return seance


def refus_de_fenetre(request: Request, seance: demi_journees.DemiJournee, maintenant: datetime):
    """Page « fermé » ou « pas encore ouvert » si la fenêtre n'est pas ouverte, sinon `None`."""
    tolerance = configuration_de(request).tolerance_qr_minutes
    debut, _ = fenetre.fenetre_qr(seance.date, seance.heure_debut, tolerance)
    if fenetre.qr_ouvert(seance.date, seance.heure_debut, tolerance, maintenant):
        return None
    if maintenant < debut:
        return page_fermee(request, True, debut.astimezone(horloge.FUSEAU).strftime("%H:%M"))
    return page_fermee(request, False)


def formation_ou_404(base: sqlite3.Connection, seance: demi_journees.DemiJournee) -> formations.Formation:
    formation = formations.lire(base, seance.formation_id)
    if formation is None:  # impossible (clé étrangère)
        raise HTTPException(status_code=404)
    return formation


def page_signature(
    request: Request,
    base: sqlite3.Connection,
    jeton: str,
    candidat_id: int,
    erreur: str | None = None,
    status_code: int = 200,
):
    """Page de signature (canvas vide) ; refuse selon l'ordre jeton, fenêtre, candidat, déjà émargé (E5, E11)."""
    seance = seance_ou_404(base, jeton)
    maintenant = horloge.maintenant()
    refus = refus_de_fenetre(request, seance, maintenant)
    if refus is not None:
        return refus
    liste = candidats.lister_par_formation(base, seance.formation_id)
    cible = next((c for c in liste if c.id == candidat_id), None)
    if cible is None:  # inconnu ou d'une autre formation : même 404
        raise HTTPException(status_code=404)
    if emargements.existe(base, candidat_id, seance.id):
        return page_deja_emarge(request, jeton)
    configuration = configuration_de(request)
    _, fin = fenetre.fenetre_qr(seance.date, seance.heure_debut, configuration.tolerance_qr_minutes)
    champ = csrf.champ_emargement(configuration.cle_secrete, jeton, candidat_id, int(fin.timestamp()))
    return rendre(
        request,
        "public/signer.html",
        {
            "jeton": jeton,
            "candidat_id": candidat_id,
            "libelle": affichage.libelles_publics(liste)[candidat_id],
            "formation": formation_ou_404(base, seance),
            "demi_journee": seance,
            "csrf": champ,
            "erreur": erreur,
        },
        status_code=status_code,
    )


# --- 36 : liste des noms ------------------------------------------------------------------------


@routeur.get("/e/{jeton}")
def liste_noms(request: Request, jeton: str, base: sqlite3.Connection = Depends(db.obtenir_connexion)):
    jeton = jeton_valide(jeton)
    seance = seance_ou_404(base, jeton)
    refus = refus_de_fenetre(request, seance, horloge.maintenant())
    if refus is not None:
        return refus
    liste = candidats.lister_par_formation(base, seance.formation_id)
    libelles = affichage.libelles_publics(liste)  # calculé sur tous les candidats de la formation
    lignes = [{"id": c.id, "libelle": libelles[c.id]} for c in sorted(liste, key=affichage.cle_de_tri)]
    identite = parametres.lire_identite(base)  # F40 : sur cette liste seulement, jamais sur les autres pages
    return rendre(
        request,
        "public/liste_noms.html",
        {
            "jeton": jeton,
            "formation": formation_ou_404(base, seance),
            "demi_journee": seance,
            "lignes": lignes,
            "responsable": affichage.responsable(identite.nom_formateur, identite.organisme),
            "contact": identite.contact_donnees or None,
        },
    )


# --- 37 : page de signature ---------------------------------------------------------------------


@routeur.get("/e/{jeton}/candidats/{candidat_id}")
def formulaire_signature(
    request: Request, jeton: str, candidat_id: str, base: sqlite3.Connection = Depends(db.obtenir_connexion)
):
    return page_signature(request, base, jeton_valide(jeton), identifiant_valide(candidat_id))


# --- 38 : enregistrement de la signature --------------------------------------------------------


@routeur.post("/e/{jeton}/candidats/{candidat_id}")
def enregistrer_signature(
    request: Request,
    jeton: str,
    candidat_id: str,
    base: sqlite3.Connection = Depends(db.obtenir_connexion),
    champ_csrf: str = Form("", alias=csrf.CHAMP),
    signature: str = Form(""),
):
    # Seuls `csrf` et `signature` sont lus : `mode`, `signe_le`, `demi_journee_id`, `formation_id` sont ignorés.
    jeton = jeton_valide(jeton)
    cid = identifiant_valide(candidat_id)
    configuration = configuration_de(request)

    # 1. CSRF signé (bon marché) : Pillow n'est jamais exposé à qui n'a pas obtenu la page de signature.
    verification = csrf.verifier_emargement(configuration.cle_secrete, jeton, cid, champ_csrf, horloge.maintenant())
    if verification is csrf.Verification.INVALIDE:
        raise HTTPException(status_code=403)
    if verification is csrf.Verification.EXPIRE:
        return page_fermee(request, False)

    # 2. Validation du PNG, hors transaction.
    try:
        png = signatures.valider(signature)
    except signatures.ErreurSignature as erreur:
        return page_signature(request, base, jeton, cid, erreur=str(erreur), status_code=400)

    # 3. Contrôles dépendant de la base et écriture : une seule transaction, dans le service.
    resultat = emargement.enregistrer_qr(base, configuration, jeton, cid, png)
    if resultat is emargement.Resultat.ENREGISTRE:
        return RedirectResponse(f"/e/{jeton}/confirmation", status_code=303)
    if resultat is emargement.Resultat.DEJA_EMARGE:
        return page_deja_emarge(request, jeton)
    if resultat is emargement.Resultat.FERME:
        return page_fermee(request, False)
    if resultat is emargement.Resultat.PAS_ENCORE_OUVERT:  # horloge reculée entre le CSRF et le verrou
        return page_fermee(request, True, None)
    raise HTTPException(status_code=404)  # jeton inconnu (régénéré) ou candidat inconnu


# --- 39 : confirmation --------------------------------------------------------------------------


@routeur.get("/e/{jeton}/confirmation")
def confirmation(request: Request, jeton: str, base: sqlite3.Connection = Depends(db.obtenir_connexion)):
    seance_ou_404(base, jeton_valide(jeton))  # tout jeton existant, fenêtre ouverte ou non (E10)
    return rendre(request, "public/confirmation.html", {})
