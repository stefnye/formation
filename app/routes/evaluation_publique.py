"""Routes publiques de l'évaluation, 46 à 48 (docs/evaluation.md 1.2, 10.6 ; menaces M37 à M40, M42, M43, M45).

Accès « Q » : aucune session, aucun cookie ; le jeton d'évaluation de l'URL (distinct des jetons QR) est vérifié côté
serveur à chaque requête, la fenêtre aussi (au GET comme au POST), et le POST est protégé par un jeton CSRF signé (D9)
lié au jeton d'évaluation. Le candidat est choisi dans le formulaire et transmis dans le corps, jamais dans le
chemin (M39). Fonctions `def` (SQLite est synchrone).

Aucune réponse ne contient le contenu d'une autre réponse ni leur nombre ; la liste des noms (« NOM P. ») n'apparaît
que sur la page ouverte. Le journal ne reçoit ni nom, ni jeton, ni identifiant, ni texte.
"""

from __future__ import annotations

import logging
import re
import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse

from app import db, horloge
from app.modeles import candidats, demi_journees, evaluations, formations, parametres
from app.routes import rendre
from app.routes.public import jeton_valide  # même format (43 caractères URL-safe), même 404
from app.securite import csrf
from app.securite.dependances import configuration_de
from app.services import affichage, evaluation, fenetre

routeur = APIRouter()
journal = logging.getLogger("emargement.evaluation")

CHAMP_CANDIDAT = "candidat"
_IDENTIFIANT = re.compile(r"[1-9][0-9]{0,18}")  # chiffres ASCII seulement
_MAX_IDENTIFIANT = 2**63 - 1

MESSAGE_PAGE_EXPIREE = "La page a expiré : vos réponses sont conservées, renvoyez le formulaire."
MESSAGE_CHOIX_DU_NOM = "Choisissez votre nom dans la liste"
MESSAGE_A_CORRIGER = "Corrigez les réponses signalées ci-dessous puis renvoyez le formulaire."


async def champs_du_formulaire(request: Request) -> list[tuple[str, object]]:
    """Lecture du corps seulement (aucun fichier accepté, 1 000 champs au plus : au-delà, 400)."""
    formulaire = await request.form(max_files=0, max_fields=1000)
    return formulaire.multi_items()


def _valeurs_du_champ(champs: list[tuple[str, object]], nom_voulu: str) -> list[object]:
    return [valeur for nom, valeur in champs if nom == nom_voulu]


def _evaluation_ou_404(base: sqlite3.Connection, jeton: str) -> evaluations.Evaluation:
    trouvee = evaluations.lire_par_jeton(base, jeton_valide(jeton))
    if trouvee is None:
        raise HTTPException(status_code=404)
    return trouvee


def _formation_ou_404(base: sqlite3.Connection, formation_id: int) -> formations.Formation:
    formation = formations.lire(base, formation_id)
    if formation is None:  # impossible (clé étrangère)
        raise HTTPException(status_code=404)
    return formation


def _ouverte(base: sqlite3.Connection, trouvee: evaluations.Evaluation, formation: formations.Formation) -> bool:
    derniere = fenetre.derniere_demi_journee(demi_journees.lister_par_formation(base, trouvee.formation_id))
    return fenetre.evaluation_ouverte(trouvee, formation, derniere, horloge.maintenant())


def _page_fermee(request: Request):
    """403 sans liste de noms, sans nombre de réponses, sans identité."""
    return rendre(request, "evaluation/fermee.html", {}, status_code=403)


def _page_questionnaire(
    request: Request,
    base: sqlite3.Connection,
    jeton: str,
    formation: formations.Formation,
    *,
    valeurs: dict[str, str] | None = None,
    erreurs: dict[str, str] | None = None,
    choisi: int | None = None,
    bandeau: str | None = None,
    status_code: int = 200,
):
    """Questionnaire avec un champ signé neuf ; `valeurs` et `choisi` rétablissent une saisie refusée."""
    liste = candidats.lister_par_formation(base, formation.id)
    libelles = affichage.libelles_publics(liste)
    lignes = [{"id": c.id, "libelle": libelles[c.id]} for c in sorted(liste, key=affichage.cle_de_tri)]
    identite = parametres.lire_identite(base)
    expiration = int((horloge.maintenant() + csrf.DUREE_CHAMP_EVALUATION).timestamp())
    return rendre(
        request,
        "evaluation/questionnaire.html",
        {
            "jeton": jeton,
            "formation": formation,
            "lignes": lignes,
            "blocs": evaluation.QUESTIONNAIRE_V1,
            "valeurs": valeurs or {},
            "erreurs": erreurs or {},
            "choisi": choisi,
            "bandeau": bandeau,
            "nom_formateur": identite.nom_formateur.strip(),
            "organisme": identite.organisme.strip(),
            "responsable": affichage.responsable(identite.nom_formateur, identite.organisme),
            "contact": identite.contact_donnees or None,
            "csrf": csrf.champ_evaluation(configuration_de(request).cle_secrete, jeton, expiration),
        },
        status_code=status_code,
    )


def _candidat_de_la_formation(base: sqlite3.Connection, formation_id: int, valeur: object) -> int | None:
    """Identifiant du candidat choisi, ou `None` (mal formé, inconnu ou d'une autre formation : même refus)."""
    if not isinstance(valeur, str) or _IDENTIFIANT.fullmatch(valeur) is None or int(valeur) > _MAX_IDENTIFIANT:
        return None
    identifiant = int(valeur)
    if not any(c.id == identifiant for c in candidats.lister_par_formation(base, formation_id)):
        return None
    return identifiant


# --- 46 : questionnaire -------------------------------------------------------------------------


@routeur.get("/ev/{jeton}")
def questionnaire(request: Request, jeton: str, base: sqlite3.Connection = Depends(db.obtenir_connexion)):
    trouvee = _evaluation_ou_404(base, jeton)
    formation = _formation_ou_404(base, trouvee.formation_id)
    if not _ouverte(base, trouvee, formation):
        return _page_fermee(request)
    return _page_questionnaire(request, base, jeton, formation)


# --- 47 : envoi de la réponse -------------------------------------------------------------------


@routeur.post("/ev/{jeton}")
def envoyer_reponse(
    request: Request,
    jeton: str,
    champs: list[tuple[str, object]] = Depends(champs_du_formulaire),
    base: sqlite3.Connection = Depends(db.obtenir_connexion),
):
    # Ordre : jeton (404), fenêtre (403), champ signé, candidat, réponses, puis l'écriture dans le modèle.
    trouvee = _evaluation_ou_404(base, jeton)
    formation = _formation_ou_404(base, trouvee.formation_id)
    if not _ouverte(base, trouvee, formation):
        return _page_fermee(request)

    signes = _valeurs_du_champ(champs, csrf.CHAMP)
    choisis = _valeurs_du_champ(champs, CHAMP_CANDIDAT)
    reste = [(nom, valeur) for nom, valeur in champs if nom not in (csrf.CHAMP, CHAMP_CANDIDAT)]
    if len(signes) != 1 or len(choisis) > 1:  # aucun nom choisi : traité plus bas, avec son message
        raise HTTPException(status_code=400)
    verification = csrf.verifier_evaluation(
        configuration_de(request).cle_secrete, jeton, signes[0], horloge.maintenant()
    )
    if verification is csrf.Verification.INVALIDE:
        raise HTTPException(status_code=403)

    validation = evaluation.valider(reste)
    candidat_id = _candidat_de_la_formation(base, formation.id, choisis[0] if choisis else None)

    def refuser(bandeau: str, erreurs: dict[str, str] | None = None):
        return _page_questionnaire(
            request,
            base,
            jeton,
            formation,
            valeurs=validation.valeurs,
            erreurs=erreurs,
            choisi=candidat_id,
            bandeau=bandeau,
            status_code=400,
        )

    if verification is csrf.Verification.EXPIRE:
        return refuser(MESSAGE_PAGE_EXPIREE)
    if candidat_id is None:
        return refuser(MESSAGE_CHOIX_DU_NOM)
    if validation.reponse is None:
        generale = validation.erreurs.get(evaluation.ERREUR_GENERALE, MESSAGE_A_CORRIGER)
        return refuser(generale, validation.erreurs)

    resultat = evaluations.enregistrer_reponse(base, jeton, candidat_id, validation.reponse)
    if resultat is evaluations.Resultat.ENREGISTREE:
        journal.info("Réponse d'évaluation enregistrée")  # aucun identifiant (M39)
        return RedirectResponse(f"/ev/{jeton}/merci", status_code=303)
    if resultat is evaluations.Resultat.DEJA_REPONDU:
        return rendre(request, "evaluation/deja_repondu.html", {}, status_code=409)
    if resultat is evaluations.Resultat.FERMEE:  # close entre le contrôle ci-dessus et le verrou d'écriture
        return _page_fermee(request)
    if resultat is evaluations.Resultat.CANDIDAT_INCONNU:  # supprimé entre-temps
        candidat_id = None
        return refuser(MESSAGE_CHOIX_DU_NOM)
    raise HTTPException(status_code=404)  # jeton régénéré entre-temps


# --- 48 : remerciement ---------------------------------------------------------------------------


@routeur.get("/ev/{jeton}/merci")
def merci(request: Request, jeton: str, base: sqlite3.Connection = Depends(db.obtenir_connexion)):
    _evaluation_ou_404(base, jeton)  # tout jeton existant, évaluation ouverte ou non (comme la confirmation)
    return rendre(request, "evaluation/merci.html", {})
