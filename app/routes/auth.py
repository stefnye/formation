"""Connexion, déconnexion, changement du mot de passe (docs/conception.md 4.2 à 4.5).

Les routes sont des fonctions `def` (exécutées dans le pool de threads) : la vérification
argon2 est bloquante et ne doit jamais être appelée depuis une fonction `async def`.
Le journal ne contient ni identifiant, ni mot de passe, ni jeton, ni adresse IP.
"""

from __future__ import annotations

import logging
import sqlite3

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse

from app import db
from app.modeles import formateur as modele_formateur
from app.routes import rendre
from app.securite import csrf, limitation, mots_de_passe, sessions
from app.securite.dependances import (
    Contexte,
    Etat,
    configuration_de,
    contexte_session,
    formateur_ou_changement_mdp,
    session_quelconque,
    verifier_csrf,
)

journal = logging.getLogger("emargement.auth")
routeur = APIRouter()

MESSAGE_ECHEC_CONNEXION = "Identifiant ou mot de passe incorrect."
IDENTIFIANT_MAX = 64
MESSAGE_OCCUPE = (
    "Service momentanément occupé : rien n'a été vérifié et cette tentative n'est pas comptée. "
    "Réessayez dans quelques secondes avec le même formulaire."
)


class _MotDePasseDejaModifie(Exception):
    """Le hash en base n'est plus celui qui a été vérifié (course entre deux changements)."""


# --- Connexion ---------------------------------------------------------------------------------


def _entetes_pour(status_code: int) -> dict[str, str] | None:
    """Sur un 503, indique au client quand réessayer."""
    return mots_de_passe.ENTETES_OCCUPE if status_code == 503 else None


def _page_connexion(request: Request, erreur: str | None = None, status_code: int = 200):
    """Formulaire de connexion avec jeton CSRF signé (cookie `__Host-csrf` + champ caché)."""
    configuration = configuration_de(request)
    cookie = request.cookies.get(csrf.NOM_COOKIE_CONNEXION)
    if not csrf.cookie_connexion_valide(cookie):
        cookie = csrf.nouveau_cookie_connexion()
    reponse = rendre(
        request,
        "connexion.html",
        {"erreur": erreur, "csrf": csrf.champ_connexion(configuration.cle_secrete, cookie)},
        status_code=status_code,
        entetes=_entetes_pour(status_code),
    )
    reponse.set_cookie(
        csrf.NOM_COOKIE_CONNEXION,
        cookie,
        max_age=csrf.DUREE_COOKIE_CONNEXION,
        path="/",
        secure=True,
        httponly=True,
        samesite="strict",
    )
    return reponse


@routeur.get("/connexion")
def formulaire_connexion(request: Request, contexte: Contexte | None = Depends(contexte_session)):
    # Session kiosque valide : le formulaire (que le navigateur pourrait remplir) n'est jamais servi (M21, C7).
    if contexte is not None and contexte.etat is Etat.KIOSQUE:
        return RedirectResponse("/formateur/kiosque", status_code=303)
    return _page_connexion(request)


@routeur.post("/connexion")
def connexion(
    request: Request,
    base: sqlite3.Connection = Depends(db.obtenir_connexion),
    contexte: Contexte | None = Depends(contexte_session),
    identifiant: str = Form(""),
    mot_de_passe: str = Form(""),
    jeton_csrf: str = Form("", alias=csrf.CHAMP),
):
    configuration = configuration_de(request)

    # 1. CSRF (double soumission signée) : avant tout autre traitement.
    if not csrf.verifier_connexion(
        configuration.cle_secrete, request.cookies.get(csrf.NOM_COOKIE_CONNEXION), jeton_csrf
    ):
        raise HTTPException(status_code=403)

    # 1 bis. Session kiosque valide : refus sans vérifier le mot de passe ni réserver de tentative ;
    #        la sortie passe par la route 33 (M21, C7). Lecture seule : aucune écriture ne suit ce contrôle.
    if contexte is not None and contexte.etat is Etat.KIOSQUE:
        journal.warning("Connexion refusée : session kiosque")
        raise HTTPException(status_code=403)

    # 2. Limitation : refus AVANT tout calcul argon2, même avec le bon mot de passe.
    cles = limitation.construire_cles(configuration, identifiant, limitation.ip_client(request, configuration))
    appareil = request.cookies.get(limitation.NOM_COOKIE_APPAREIL)
    reservation = limitation.reserver_tentative(base, cles, appareil)  # contrôle + échec enregistré, atomique
    if reservation is None:
        journal.warning("Connexion refusée : trop de tentatives")
        raise HTTPException(status_code=429)

    # 3. Vérification. Un seul calcul argon2 dans tous les cas (hash factice si l'identifiant est
    #    inconnu) : même durée, même message. Les entrées hors bornes sont des échecs sans calcul.
    #    Plus de place de calcul libre (flot de connexions, B2) : 503 sans calcul, tentative non comptée.
    compte = modele_formateur.lire(base)
    reussite = False
    try:
        if 0 < len(identifiant) <= IDENTIFIANT_MAX and 0 < len(mot_de_passe) <= mots_de_passe.LONGUEUR_MAX:
            identifiant_connu = compte is not None and csrf.egaux(identifiant, compte.identifiant)
            empreinte = compte.mot_de_passe_hash if identifiant_connu else None
            if empreinte is not None:
                reussite = mots_de_passe.verifier(empreinte, mot_de_passe)
            else:
                mots_de_passe.verifier_factice(mot_de_passe)
    except mots_de_passe.Occupe:
        limitation.abandonner_reservation(base, reservation)
        journal.warning("Connexion refusée : service occupé")
        return _page_connexion(request, MESSAGE_OCCUPE, status_code=503)

    if not reussite:  # l'échec est déjà enregistré par la réservation
        journal.info("Échec de connexion")
        return _page_connexion(request, MESSAGE_ECHEC_CONNEXION, status_code=401)

    # 4. Succès : rehachage éventuel, nouvelle session (le cookie présent avant la connexion
    #    n'est jamais réutilisé et sa session est supprimée), compteur de l'appareil reconnu, ou du
    #    compte sinon, remis à zéro ; seule la ligne IP réservée est retirée.
    nouvelle_empreinte = None
    if mots_de_passe.a_rehacher(compte.mot_de_passe_hash):
        try:
            nouvelle_empreinte = mots_de_passe.hacher(mot_de_passe)
        except mots_de_passe.Occupe:
            journal.info("Rehachage reporté : service occupé")  # la connexion réussit, le rehachage aura lieu plus tard
    try:
        with db.transaction(base):
            # Relecture dans la transaction (BEGIN IMMEDIATE) : si le hash n'est plus celui qui a été
            # vérifié (changement de mot de passe pendant le calcul argon2), aucune session n'est créée.
            courant = modele_formateur.lire(base)
            if courant is None or courant.mot_de_passe_hash != compte.mot_de_passe_hash:
                raise _MotDePasseDejaModifie
            if nouvelle_empreinte is not None and not modele_formateur.remplacer_mot_de_passe_si_inchange(
                base, compte.mot_de_passe_hash, nouvelle_empreinte
            ):
                raise _MotDePasseDejaModifie
            sessions.supprimer(base, request.cookies.get(sessions.NOM_COOKIE))
            jeton, _ = sessions.creer(base, configuration, formateur_id=1)
            limitation.confirmer_succes(base, cles, reservation)
            nouvel_appareil = limitation.renouveler_appareil(base, 1, appareil)
    except _MotDePasseDejaModifie:
        # La réservation de tentative reste comptée comme un échec.
        journal.warning("Connexion abandonnée : mot de passe modifié entre-temps")
        return _page_connexion(request, MESSAGE_ECHEC_CONNEXION, status_code=401)
    journal.info("Connexion réussie")

    destination = "/formateur/mot-de-passe" if courant.doit_changer_mdp else "/formateur"
    reponse = RedirectResponse(destination, status_code=303)
    sessions.poser_cookie(reponse, configuration, jeton)
    limitation.poser_cookie_appareil(reponse, nouvel_appareil)
    reponse.delete_cookie(csrf.NOM_COOKIE_CONNEXION, path="/", secure=True, httponly=True, samesite="strict")
    return reponse


# --- Déconnexion -------------------------------------------------------------------------------


@routeur.post("/deconnexion", dependencies=[Depends(session_quelconque), Depends(verifier_csrf)])
def deconnexion(request: Request, base: sqlite3.Connection = Depends(db.obtenir_connexion)):
    sessions.supprimer(base, request.cookies.get(sessions.NOM_COOKIE))
    reponse = RedirectResponse("/connexion", status_code=303)
    sessions.effacer_cookie(reponse)
    return reponse


# --- Changement du mot de passe ----------------------------------------------------------------


def _page_mot_de_passe(
    request: Request, jeton_csrf: str, etat: Etat, erreur: str | None = None, succes: str | None = None,
    status_code: int = 200,
):
    return rendre(
        request,
        "formateur/mot_de_passe.html",
        {
            "csrf": jeton_csrf,
            "erreur": erreur,
            "succes": succes,
            "obligatoire": etat is Etat.MOT_DE_PASSE_A_CHANGER,
        },
        status_code=status_code,
        entetes=_entetes_pour(status_code),
    )


@routeur.get("/formateur/mot-de-passe")
def formulaire_mot_de_passe(request: Request, contexte: Contexte = Depends(formateur_ou_changement_mdp)):
    return _page_mot_de_passe(request, contexte.csrf, contexte.etat)


@routeur.post("/formateur/mot-de-passe", dependencies=[Depends(formateur_ou_changement_mdp), Depends(verifier_csrf)])
def changer_mot_de_passe(
    request: Request,
    contexte: Contexte = Depends(formateur_ou_changement_mdp),
    base: sqlite3.Connection = Depends(db.obtenir_connexion),
    actuel: str = Form("", alias="mot_de_passe_actuel"),
    nouveau: str = Form("", alias="nouveau_mot_de_passe"),
    confirmation: str = Form(""),
):
    configuration = configuration_de(request)
    compte = modele_formateur.lire(base)
    if compte is None:
        raise HTTPException(status_code=403)

    # Ordre (4.2) : CSRF (dépendance) -> blocage -> ancien mot de passe -> confirmation -> règles -> différent.
    cles = limitation.construire_cles(configuration, compte.identifiant, limitation.ip_client(request, configuration))
    appareil = request.cookies.get(limitation.NOM_COOKIE_APPAREIL)
    reservation = limitation.reserver_tentative(base, cles, appareil)
    if reservation is None:
        journal.warning("Changement de mot de passe refusé : trop de tentatives")
        raise HTTPException(status_code=429)

    def refuser(message: str, status_code: int = 400):
        return _page_mot_de_passe(request, contexte.csrf, contexte.etat, erreur=message, status_code=status_code)

    try:
        actuel_correct = len(actuel) <= mots_de_passe.LONGUEUR_MAX and mots_de_passe.verifier(
            compte.mot_de_passe_hash, actuel
        )
    except mots_de_passe.Occupe:  # aucune vérification n'a eu lieu : tentative non comptée
        limitation.abandonner_reservation(base, reservation)
        journal.warning("Changement de mot de passe refusé : service occupé")
        return refuser(MESSAGE_OCCUPE, status_code=503)
    if not actuel_correct:
        # échec déjà enregistré par la réservation (compte comme un échec de connexion)
        journal.info("Échec de vérification du mot de passe actuel")
        return refuser("Mot de passe actuel incorrect.")
    with db.transaction(base):
        limitation.annuler_reservation(base, reservation)  # ancien mot de passe correct : pas un échec
    if nouveau != confirmation:
        return refuser("La confirmation ne correspond pas au nouveau mot de passe.")
    try:
        mots_de_passe.valider_nouveau_mot_de_passe(nouveau, compte.identifiant)
    except mots_de_passe.ErreurMotDePasse as erreur:
        return refuser(str(erreur))
    if nouveau == actuel:
        return refuser("Le nouveau mot de passe doit être différent du mot de passe actuel.")

    try:
        empreinte = mots_de_passe.hacher(nouveau)
    except mots_de_passe.Occupe:  # rien n'est écrit ; l'ancien mot de passe reste en vigueur
        journal.warning("Changement de mot de passe refusé : service occupé")
        return refuser(MESSAGE_OCCUPE, status_code=503)
    try:
        with db.transaction(base):
            # Mise à jour conditionnelle : si le mot de passe a changé entre la lecture et l'écriture
            # (changements simultanés), rien n'est écrit et la requête échoue proprement.
            modifies = base.execute(
                "UPDATE formateur SET mot_de_passe_hash = ?, doit_changer_mdp = 0 "
                "WHERE id = 1 AND mot_de_passe_hash = ?",
                (empreinte, compte.mot_de_passe_hash),
            ).rowcount  # mdp_env_hash inchangé
            if modifies != 1:
                raise _MotDePasseDejaModifie
            sessions.supprimer_toutes(base, contexte.session.formateur_id)  # y compris la session courante
            # Tous les appareils sont oubliés ; celui qui vient de prouver l'ancien mot de passe est renouvelé
            # s'il était reconnu.
            reconnu = limitation.appareil_reconnu(base, appareil)
            limitation.oublier_appareils(base, contexte.session.formateur_id)
            nouvel_appareil = (
                limitation.renouveler_appareil(base, contexte.session.formateur_id, None) if reconnu else None
            )
            jeton, session = sessions.creer(base, configuration, contexte.session.formateur_id)
    except _MotDePasseDejaModifie:
        journal.warning("Changement de mot de passe abandonné : mot de passe déjà modifié")
        return refuser("Le mot de passe a été modifié entre-temps. Veuillez réessayer.", status_code=409)
    journal.info("Mot de passe modifié")
    reponse = _page_mot_de_passe(request, session.csrf, Etat.NORMAL, succes="Mot de passe modifié.")
    sessions.poser_cookie(reponse, configuration, jeton)
    if nouvel_appareil is not None:
        limitation.poser_cookie_appareil(reponse, nouvel_appareil)
    return reponse
