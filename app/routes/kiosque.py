"""Mode kiosque (signature assistée), routes 27 à 33 (docs/conception.md 3, 4.3, 5.2, E13 à E17, E22 à E25).

Route 27 (entrée) : accès F ; routes 28 à 33 : accès K (session verrouillée en mode kiosque, et seulement elle).
Chaque POST passe par `verifier_csrf` (jeton synchroniseur de la session).

- **Aucune route K ne prend d'identifiant de demi-journée** : celle de la session fait foi (E15). Le candidat
  ne peut ni en choisir une autre, ni fixer le mode, l'heure ou la formation (champs parasites ignorés, E17).
- Les pages n'affichent que « NOM P. » (5.3) : jamais de signature, de prénom complet ni de lien hors kiosque
  hormis « Sortie formateur » (E14). Les refus sont rendus par des pages du kiosque (pas de lien de retour au
  tableau de bord).
- L'entrée et la sortie changent de session (rotation, E13 et E16) ; la sortie est protégée par le mot de passe,
  la limitation des tentatives (réservation avant argon2) et une transaction `BEGIN IMMEDIATE`.
- Le journal ne reçoit ni nom, ni identifiant, ni jeton, ni adresse IP.
"""

from __future__ import annotations

import logging
import sqlite3

from fastapi import APIRouter, Depends, Form, HTTPException, Path, Request
from fastapi.responses import RedirectResponse

from app import db, horloge
from app.modeles import candidats, demi_journees, emargements, formations, parametres
from app.modeles import formateur as modele_formateur
from app.routes import rendre
from app.routes.auth import MESSAGE_OCCUPE
from app.routes.demi_journees import RAISON_PAS_COMMENCEE, IdDemiJournee, page_detail, plage_assistee_de
from app.securite import limitation, mots_de_passe, sessions
from app.securite.dependances import (
    Contexte,
    configuration_de,
    formateur_requis,
    kiosque_requis,
    verifier_csrf,
)
from app.services import affichage, emargement, signatures

journal = logging.getLogger("emargement.kiosque")
routeur = APIRouter()

IdCandidat = Path(ge=1, le=2**63 - 1)

MESSAGE_DEJA = "Un émargement est déjà enregistré pour ce nom. Si ce n'est pas vous, prévenez le formateur."
MESSAGE_INTROUVABLE = "Ce nom est introuvable. Retournez à la liste."
MESSAGE_PLAGE_FERMEE = "La signature assistée est terminée pour cette formation."
MESSAGE_PAS_ENCORE = "La signature assistée n'est pas possible pour le moment."
MESSAGE_ENTREE_REFUSEE = "La signature assistée n'est pas possible maintenant : "
MESSAGE_MDP_FAUX = "Mot de passe incorrect."
MESSAGE_BLOQUE = "Trop de tentatives. Veuillez réessayer plus tard."


def _seance_de_la_session(base: sqlite3.Connection, contexte: Contexte):
    """Demi-journée et formation de la SESSION (jamais d'un paramètre de la requête)."""
    seance = demi_journees.lire(base, contexte.session.kiosque_demi_journee_id)
    formation = None if seance is None else formations.lire(base, seance.formation_id)
    if seance is None or formation is None:  # la clé étrangère supprime déjà la session : défense en profondeur
        raise HTTPException(status_code=404)
    return seance, formation


def _page_message(request: Request, message: str, status_code: int, avertissement: bool = True):
    return rendre(
        request,
        "kiosque/confirmation.html",
        {"message": message, "avertissement": avertissement},
        status_code=status_code,
    )


def _message_plage(seance, formation) -> str | None:
    """Message de plage fermée (E14), `None` si la plage est ouverte."""
    plage = plage_assistee_de(seance, formation, horloge.maintenant())
    if plage.ouverte:
        return None
    return MESSAGE_PAS_ENCORE if plage.raison == RAISON_PAS_COMMENCEE else MESSAGE_PLAGE_FERMEE


# --- 27 : entrée en mode assisté ----------------------------------------------------------------


@routeur.post(
    "/formateur/demi-journees/{demi_journee_id}/kiosque",
    dependencies=[Depends(formateur_requis), Depends(verifier_csrf)],
)
def entrer_en_kiosque(
    request: Request,
    demi_journee_id: int = IdDemiJournee,
    contexte: Contexte = Depends(formateur_requis),
    base: sqlite3.Connection = Depends(db.obtenir_connexion),
):
    configuration = configuration_de(request)
    refus: str | None = None
    # Plage et bascule dans la même transaction : l'instant contrôlé est lu après l'obtention du verrou.
    with db.transaction(base):
        maintenant = horloge.maintenant()
        seance = demi_journees.lire(base, demi_journee_id)
        formation = None if seance is None else formations.lire(base, seance.formation_id)
        if seance is None or formation is None:
            raise HTTPException(status_code=404)
        plage = plage_assistee_de(seance, formation, maintenant)
        if not plage.ouverte:
            refus = plage.raison
        else:
            try:
                jeton, _ = sessions.basculer_en_kiosque(base, configuration, contexte.session, seance.id)
            except sessions.SessionDejaSupprimee:
                raise HTTPException(status_code=403) from None
    if refus is not None:
        return page_detail(request, contexte, base, seance, MESSAGE_ENTREE_REFUSEE + refus, status_code=409)
    journal.info("Mode assisté activé")
    reponse = RedirectResponse("/formateur/kiosque", status_code=303)
    sessions.poser_cookie(reponse, configuration, jeton)
    return reponse


# --- 28 : liste « NOM P. » ----------------------------------------------------------------------


@routeur.get("/formateur/kiosque")
def liste_noms(
    request: Request,
    contexte: Contexte = Depends(kiosque_requis),
    base: sqlite3.Connection = Depends(db.obtenir_connexion),
):
    seance, formation = _seance_de_la_session(base, contexte)
    lignes = []
    message = _message_plage(seance, formation)
    if message is None:
        liste = candidats.lister_par_formation(base, formation.id)
        libelles = affichage.libelles_publics(liste)  # calculé sur tous les candidats de la formation
        lignes = [{"id": c.id, "libelle": libelles[c.id]} for c in sorted(liste, key=affichage.cle_de_tri)]
    identite = parametres.lire_identite(base)  # F40 : sur cette liste seulement
    return rendre(
        request,
        "kiosque/liste_noms.html",
        {
            "formation": formation,
            "demi_journee": seance,
            "lignes": lignes,
            "message": message,
            "responsable": affichage.responsable(identite.nom_formateur, identite.organisme),
            "contact": identite.contact_donnees or None,
        },
    )


# --- 29 : page de signature ---------------------------------------------------------------------


def _page_signature(
    request: Request,
    contexte: Contexte,
    base: sqlite3.Connection,
    candidat_id: int,
    erreur: str | None = None,
    status_code: int = 200,
):
    """Refuse selon l'ordre : plage, candidat de la formation (404), déjà émargé (409, E11)."""
    seance, formation = _seance_de_la_session(base, contexte)
    message = _message_plage(seance, formation)
    if message is not None:
        return _page_message(request, message, 403)
    liste = candidats.lister_par_formation(base, formation.id)
    if not any(c.id == candidat_id for c in liste):  # inconnu ou d'une autre formation : même 404
        return _page_message(request, MESSAGE_INTROUVABLE, 404)
    if emargements.existe(base, candidat_id, seance.id):
        return _page_message(request, MESSAGE_DEJA, 409)
    return rendre(
        request,
        "kiosque/signer.html",
        {
            "candidat_id": candidat_id,
            "libelle": affichage.libelles_publics(liste)[candidat_id],
            "formation": formation,
            "demi_journee": seance,
            "csrf": contexte.csrf,
            "erreur": erreur,
        },
        status_code=status_code,
    )


@routeur.get("/formateur/kiosque/candidats/{candidat_id}")
def formulaire_signature(
    request: Request,
    candidat_id: int = IdCandidat,
    contexte: Contexte = Depends(kiosque_requis),
    base: sqlite3.Connection = Depends(db.obtenir_connexion),
):
    return _page_signature(request, contexte, base, candidat_id)


# --- 30 : enregistrement de la signature --------------------------------------------------------


@routeur.post(
    "/formateur/kiosque/candidats/{candidat_id}",
    dependencies=[Depends(kiosque_requis), Depends(verifier_csrf)],
)
def enregistrer_signature(
    request: Request,
    candidat_id: int = IdCandidat,
    contexte: Contexte = Depends(kiosque_requis),
    base: sqlite3.Connection = Depends(db.obtenir_connexion),
    signature: str = Form(""),
):
    # Seul `signature` est lu : `mode`, `signe_le`, `demi_journee_id`, `formation_id` sont ignorés (E17).
    try:
        png = signatures.valider(signature)
    except signatures.ErreurSignature as erreur:
        return _page_signature(request, contexte, base, candidat_id, erreur=str(erreur), status_code=400)

    # Demi-journée LUE DANS LA SESSION ; plage, candidat, doublon et écriture : une seule transaction, dans le service.
    resultat = emargement.enregistrer_assiste(base, contexte.session.kiosque_demi_journee_id, candidat_id, png)
    if resultat is emargement.Resultat.ENREGISTRE:
        return RedirectResponse("/formateur/kiosque/confirmation", status_code=303)
    if resultat is emargement.Resultat.DEJA_EMARGE:
        return _page_message(request, MESSAGE_DEJA, 409)
    if resultat is emargement.Resultat.FERME:
        return _page_message(request, MESSAGE_PLAGE_FERMEE, 403)  # la session reste en kiosque
    if resultat is emargement.Resultat.PAS_ENCORE_OUVERT:
        return _page_message(request, MESSAGE_PAS_ENCORE, 403)
    return _page_message(request, MESSAGE_INTROUVABLE, 404)  # candidat d'une autre formation, ou demi-journée disparue


# --- 31 : confirmation --------------------------------------------------------------------------


@routeur.get("/formateur/kiosque/confirmation")
def confirmation(request: Request, contexte: Contexte = Depends(kiosque_requis)):
    return _page_message(request, "Émargement enregistré. Rendez l'appareil au formateur.", 200, avertissement=False)


# --- 32 et 33 : sortie du mode assisté ----------------------------------------------------------


def _page_sortie(request: Request, contexte: Contexte, erreur: str | None = None, status_code: int = 200):
    return rendre(
        request,
        "kiosque/sortie.html",
        {"csrf": contexte.csrf, "erreur": erreur},
        status_code=status_code,
        entetes=mots_de_passe.ENTETES_OCCUPE if status_code == 503 else None,
    )


@routeur.get("/formateur/kiosque/sortie")
def formulaire_sortie(request: Request, contexte: Contexte = Depends(kiosque_requis)):
    return _page_sortie(request, contexte)


@routeur.post("/formateur/kiosque/sortie", dependencies=[Depends(kiosque_requis), Depends(verifier_csrf)])
def sortir(
    request: Request,
    contexte: Contexte = Depends(kiosque_requis),
    base: sqlite3.Connection = Depends(db.obtenir_connexion),
    mot_de_passe: str = Form(""),
):
    configuration = configuration_de(request)
    compte = modele_formateur.lire(base)
    if compte is None:
        raise HTTPException(status_code=403)

    # Limitation commune aux trois portes (4.4) : contrôle ET échec enregistré d'avance, AVANT tout calcul argon2.
    # La clé « compte » est celle du compte (l'identifiant n'est jamais saisi ici).
    cles = limitation.construire_cles(configuration, compte.identifiant, limitation.ip_client(request, configuration))
    # Appareil reconnu (M9) : compteur propre à l'appareil. La sortie ne pose ni ne renouvelle ce cookie.
    reservation = limitation.reserver_tentative(base, cles, request.cookies.get(limitation.NOM_COOKIE_APPAREIL))
    if reservation is None:
        journal.warning("Sortie du mode assisté refusée : trop de tentatives")
        return _page_sortie(request, contexte, MESSAGE_BLOQUE, status_code=429)  # reste en kiosque

    hash_verifie = compte.mot_de_passe_hash
    try:
        correct = 0 < len(mot_de_passe) <= mots_de_passe.LONGUEUR_MAX and mots_de_passe.verifier(
            hash_verifie, mot_de_passe
        )
    except mots_de_passe.Occupe:  # aucune vérification : tentative non comptée, la session reste en kiosque
        limitation.abandonner_reservation(base, reservation)
        journal.warning("Sortie du mode assisté refusée : service occupé")
        return _page_sortie(request, contexte, MESSAGE_OCCUPE, status_code=503)
    if not correct:
        journal.info("Échec de sortie du mode assisté")  # l'échec est déjà enregistré par la réservation
        return _page_sortie(request, contexte, MESSAGE_MDP_FAUX, status_code=401)

    demi_journee_id = contexte.session.kiosque_demi_journee_id
    try:
        with db.transaction(base):
            # Relecture du hash, suppression CONDITIONNELLE de la session kiosque, nouvelle session normale,
            # compteur de l'appareil reconnu, ou du compte sinon, remis à zéro et seule la ligne IP
            # réservée retirée : tout ou rien (conventions « vérifier puis écrire » et C1).
            jeton, _ = sessions.quitter_kiosque(base, configuration, contexte.session, hash_verifie)
            limitation.confirmer_succes(base, cles, reservation)
    except sessions.MotDePasseModifie:
        journal.warning("Sortie du mode assisté abandonnée : mot de passe modifié entre-temps")
        return _page_sortie(request, contexte, MESSAGE_MDP_FAUX, status_code=401)
    except sessions.SessionDejaSupprimee:
        journal.warning("Sortie du mode assisté abandonnée : session déjà terminée")
        raise HTTPException(status_code=403) from None
    journal.info("Mode assisté quitté")
    reponse = RedirectResponse(f"/formateur/demi-journees/{demi_journee_id}", status_code=303)
    sessions.poser_cookie(reponse, configuration, jeton)
    return reponse
