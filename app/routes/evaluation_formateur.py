"""Routes formateur de l'évaluation, 49 à 56 et « suspendre » (docs/evaluation.md 11 et 13.7 ; M39, M41, M42, M43,
M44, M46, M47).

Toutes les routes exigent `formateur_requis` ; chaque POST passe ensuite par `verifier_csrf`. Fonctions `def`
(SQLite synchrone). Le contenu des réponses n'est lu qu'une fois `close_le` posé ; aucune page ne nomme un candidat
ni ne désigne qui a répondu. Aucune route ne rouvre une évaluation close. Le journal ne reçoit rien d'ici.
Exports : après la clôture seulement ; ordre des contrôles : accès, formation, clôture, nombre de réponses (avant
toute lecture des réponses), sémaphore d'export commun avec l'émargement, lecture, construction (M28, M42, M47).
"""

from __future__ import annotations

import base64
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date

from fastapi import APIRouter, Depends, Form, HTTPException, Path, Request
from fastapi.responses import RedirectResponse, Response

from app import db, horloge
from app.modeles import evaluations, formations, parametres
from app.routes import exports, rendre
from app.securite.dependances import Contexte, configuration_de, formateur_requis, verifier_csrf
from app.services import csv_evaluation, evaluation, fenetre, pdf_evaluation, qr

routeur = APIRouter()

IdFormation = Path(ge=1, le=2**63 - 1)
IdReponse = Path(pattern="^[0-9a-f]{32}$")
PROTEGE = [Depends(formateur_requis), Depends(verifier_csrf)]

MESSAGE_CLOSE = "L'évaluation est close : elle ne peut plus être rouverte."
MESSAGE_HORS_PERIODE = "L'évaluation s'ouvre pendant la formation, du {debut} au {fin}."
MESSAGE_AUCUNE_A_CLORE = "Aucune évaluation à clore."
MESSAGE_CONFIRMER_CLOTURE = "Cochez la case pour confirmer la clôture."
MESSAGE_CONFIRMER_SUPPRESSION = "Cochez la case pour confirmer la suppression."
MESSAGE_PAS_ENCORE_CLOSE = "Les réponses ne se suppriment qu'après la clôture."
MESSAGE_REGENERATION_CLOSE = "L'évaluation est close : le QR code ne se régénère plus."
MESSAGE_EXPORT_AVANT_CLOTURE = "Les résultats ne s'exportent qu'après la clôture de l'évaluation."
MESSAGE_EXPORT_TROP_VOLUMINEUX = (
    "Export impossible au-delà de {maximum} réponses : consultez les résultats sur la page « Évaluation »."
)


def _formation_ou_404(base: sqlite3.Connection, formation_id: int) -> formations.Formation:
    formation = formations.lire(base, formation_id)
    if formation is None:
        raise HTTPException(status_code=404)
    return formation


def _jour_mois(date_iso: str) -> str:
    return date.fromisoformat(date_iso).strftime("%d/%m")


def _etat(evaluation_lue: evaluations.Evaluation | None, formation: formations.Formation) -> str:
    """`non_ouverte`, `periode_passee` (jamais ouverte, après le dernier jour), `suspendue`, `ouverte`, `a_venir`
    (ouverte avant le premier jour), `terminee` (non close, après le dernier jour) ou `close`.

    La fenêtre est celle de `fenetre.evaluation_ouverte`, seule définition de l'état « ouverte » ; la date du jour à
    Paris ne sert qu'à dire de quel côté de la période on est (Q81). Rien n'est enregistré : une date de fin reportée
    fait revenir les états d'avant la fin.
    """
    if evaluation_lue is not None and evaluation_lue.close_le is not None:
        return "close"
    maintenant = horloge.maintenant()
    periode_passee = maintenant.astimezone(horloge.FUSEAU).date() > date.fromisoformat(formation.date_fin)
    if evaluation_lue is None:
        return "periode_passee" if periode_passee else "non_ouverte"
    if periode_passee:
        return "terminee"
    if not evaluation_lue.ouverte:
        return "suspendue"
    if fenetre.evaluation_ouverte(evaluation_lue, formation, maintenant):
        return "ouverte"
    return "a_venir"


def _fiche(reponse: evaluations.ReponseEnregistree) -> list[tuple[str, str]]:
    """(libellé, réponse en clair) de chaque question, dans l'ordre du questionnaire."""
    lignes = []
    for question in evaluation.QUESTIONS:
        valeur = getattr(reponse, question.code)
        if question.choix:
            libelles = {choix.valeur: choix.libelle for choix in question.choix}
            texte = "" if valeur is None else libelles[str(valeur)]
        else:
            texte = valeur
        libelle = f"{question.lettre}. {question.libelle}" if question.lettre else question.libelle
        lignes.append((libelle, texte or "Sans réponse"))
    return lignes


def _page(
    request: Request,
    contexte: Contexte,
    base: sqlite3.Connection,
    formation: formations.Formation,
    erreur: str | None = None,
    status_code: int = 200,
    avec_resultats: bool = True,
):
    """Page 49, relue après tout refus : ses boutons suivent l'état présent, jamais celui de la requête.

    `avec_resultats=False` (export refusé pour son volume) : les réponses ne sont pas lues ; un lien les affiche.
    """
    lue = evaluations.lire_par_formation(base, formation.id)
    etat = _etat(lue, formation)
    donnees = {
        "csrf": contexte.csrf,
        "formation": formation,
        "etat": etat,
        "existe": lue is not None,
        "debut": _jour_mois(formation.date_debut),
        "fin": _jour_mois(formation.date_fin),
        "nombre": evaluations.nombre_reponses(base, formation.id),
        "erreur": erreur,
        "avec_resultats": avec_resultats,
    }
    if etat == "close" and avec_resultats:  # le contenu n'est lu qu'ici et par les exports, après clôture (M39)
        reponses = evaluations.lister_reponses(base, formation.id)
        donnees["synthese"] = evaluation.synthese(reponses)
        donnees["blocs"] = evaluation.QUESTIONNAIRE_V1
        donnees["fiches"] = [{"id": r.id.hex(), "lignes": _fiche(r)} for r in reponses]
        donnees["peu_de_reponses"] = (
            evaluation.MESSAGE_PETIT_EFFECTIF if len(reponses) < evaluation.SEUIL_PETIT_EFFECTIF else None
        )
    return rendre(request, "formateur/evaluation.html", donnees, status_code=status_code)


def _retour(formation_id: int) -> RedirectResponse:
    return RedirectResponse(f"/formateur/formations/{formation_id}/evaluation", status_code=303)


# --- 49 : page « Évaluation » -------------------------------------------------------------------


@routeur.get("/formateur/formations/{formation_id}/evaluation")
def page_evaluation(
    request: Request,
    formation_id: int = IdFormation,
    contexte: Contexte = Depends(formateur_requis),
    base: sqlite3.Connection = Depends(db.obtenir_connexion),
):
    return _page(request, contexte, base, _formation_ou_404(base, formation_id))


# --- 50 : ouvrir (et reprendre) -----------------------------------------------------------------


@routeur.post("/formateur/formations/{formation_id}/evaluation/ouvrir", dependencies=PROTEGE)
def ouvrir_evaluation(
    request: Request,
    formation_id: int = IdFormation,
    contexte: Contexte = Depends(formateur_requis),
    base: sqlite3.Connection = Depends(db.obtenir_connexion),
):
    formation = _formation_ou_404(base, formation_id)
    resultat = evaluations.ouvrir(base, formation_id, horloge.maintenant())
    if resultat is evaluations.ResultatOuverture.ABSENTE:
        raise HTTPException(status_code=404)
    if resultat is evaluations.ResultatOuverture.HORS_PERIODE:
        message = MESSAGE_HORS_PERIODE.format(
            debut=_jour_mois(formation.date_debut), fin=_jour_mois(formation.date_fin)
        )
        return _page(request, contexte, base, formation, message, status_code=409)
    if resultat is evaluations.ResultatOuverture.CLOSE:
        return _page(request, contexte, base, formation, MESSAGE_CLOSE, status_code=409)
    return _retour(formation_id)


# --- suspendre ----------------------------------------------------------------------------------


@routeur.post("/formateur/formations/{formation_id}/evaluation/suspendre", dependencies=PROTEGE)
def suspendre_evaluation(
    request: Request,
    formation_id: int = IdFormation,
    contexte: Contexte = Depends(formateur_requis),
    base: sqlite3.Connection = Depends(db.obtenir_connexion),
):
    formation = _formation_ou_404(base, formation_id)
    resultat = evaluations.suspendre(base, formation_id)
    if resultat is evaluations.ResultatSuspension.ABSENTE:
        raise HTTPException(status_code=404)
    if resultat is evaluations.ResultatSuspension.CLOSE:
        return _page(request, contexte, base, formation, MESSAGE_CLOSE, status_code=409)
    return _retour(formation_id)


# --- 51 : QR grand format -----------------------------------------------------------------------


@routeur.get("/formateur/formations/{formation_id}/evaluation/qr")
def page_qr_evaluation(
    request: Request,
    formation_id: int = IdFormation,
    contexte: Contexte = Depends(formateur_requis),
    base: sqlite3.Connection = Depends(db.obtenir_connexion),
):
    formation = _formation_ou_404(base, formation_id)
    lue = evaluations.lire_par_formation(base, formation_id)
    if lue is None:
        raise HTTPException(status_code=404)
    url = qr.url_evaluation(configuration_de(request).url_publique, lue.jeton)
    return rendre(
        request,
        "formateur/evaluation_qr.html",
        {
            "csrf": contexte.csrf,
            "formation": formation,
            "url": url,
            # image dans la page (CSP `img-src data:`) : aucune route d'image, le jeton reste hors des URL servies
            "image": base64.b64encode(qr.svg(url)).decode("ascii"),
        },
    )


# --- 52 : régénérer le QR -----------------------------------------------------------------------


@routeur.post("/formateur/formations/{formation_id}/evaluation/qr/regenerer", dependencies=PROTEGE)
def regenerer_qr_evaluation(
    request: Request,
    formation_id: int = IdFormation,
    contexte: Contexte = Depends(formateur_requis),
    base: sqlite3.Connection = Depends(db.obtenir_connexion),
):
    formation = _formation_ou_404(base, formation_id)
    if evaluations.regenerer_jeton(base, formation_id) is None:
        if evaluations.lire_par_formation(base, formation_id) is None:
            raise HTTPException(status_code=404)
        return _page(request, contexte, base, formation, MESSAGE_REGENERATION_CLOSE, status_code=409)
    return _retour(formation_id)


# --- 53 : clore ---------------------------------------------------------------------------------


@routeur.post("/formateur/formations/{formation_id}/evaluation/clore", dependencies=PROTEGE)
def clore_evaluation(
    request: Request,
    formation_id: int = IdFormation,
    contexte: Contexte = Depends(formateur_requis),
    base: sqlite3.Connection = Depends(db.obtenir_connexion),
    confirmation: str = Form(""),
):
    formation = _formation_ou_404(base, formation_id)
    if confirmation != "oui":
        return _page(request, contexte, base, formation, MESSAGE_CONFIRMER_CLOTURE, status_code=400)
    if evaluations.clore(base, formation_id, int(horloge.maintenant().timestamp())) is None:
        return _page(request, contexte, base, formation, MESSAGE_AUCUNE_A_CLORE, status_code=409)
    return _retour(formation_id)


# --- 54 : supprimer une réponse entière ---------------------------------------------------------


@routeur.post(
    "/formateur/formations/{formation_id}/evaluation/reponses/{reponse_id}/supprimer", dependencies=PROTEGE
)
def supprimer_reponse_evaluation(
    request: Request,
    formation_id: int = IdFormation,
    reponse_id: str = IdReponse,
    contexte: Contexte = Depends(formateur_requis),
    base: sqlite3.Connection = Depends(db.obtenir_connexion),
    confirmation: str = Form(""),
):
    formation = _formation_ou_404(base, formation_id)
    if confirmation != "oui":
        return _page(request, contexte, base, formation, MESSAGE_CONFIRMER_SUPPRESSION, status_code=400)
    lue = evaluations.lire_par_formation(base, formation_id)
    if lue is None or lue.close_le is None:  # une évaluation close le reste : pas de course possible
        return _page(request, contexte, base, formation, MESSAGE_PAS_ENCORE_CLOSE, status_code=409)
    if not evaluations.supprimer_reponse(base, formation_id, bytes.fromhex(reponse_id)):
        raise HTTPException(status_code=404)
    return _retour(formation_id)


# --- 55 et 56 : exports PDF et CSV (après clôture seulement) -------------------------------------


def _refus_export(
    request: Request, contexte: Contexte, base: sqlite3.Connection, formation: formations.Formation
):
    """Page de refus (409), ou `None` si l'export est permis. Aucune réponse n'est lue ici : on les compte."""
    lue = evaluations.lire_par_formation(base, formation.id)
    if lue is None or lue.close_le is None:  # une évaluation close le reste : pas de course possible
        return _page(request, contexte, base, formation, MESSAGE_EXPORT_AVANT_CLOTURE, status_code=409)
    maximum = pdf_evaluation.MAX_REPONSES_EXPORT
    if evaluations.nombre_reponses(base, formation.id) > maximum:  # après clôture, le nombre ne peut que baisser
        message = MESSAGE_EXPORT_TROP_VOLUMINEUX.format(maximum=maximum)
        return _page(request, contexte, base, formation, message, status_code=409, avec_resultats=False)
    return None


@contextmanager
def _un_export_a_la_fois() -> Iterator[None]:
    """Sémaphore commun aux exports d'émargement et d'évaluation (D8, M28) ; 503 après l'attente maximale."""
    if not exports.SEMAPHORE_EXPORT.acquire(timeout=exports.ATTENTE_EXPORT_S):
        raise HTTPException(status_code=503)
    try:
        yield
    finally:
        exports.SEMAPHORE_EXPORT.release()


def _telechargement(contenu: bytes, type_mime: str, formation_id: int, extension: str) -> Response:
    """Nom sans intitulé ni nom de personne (M47) ; `no-store` : middleware (préfixe /formateur)."""
    nom = f"evaluation-formation-{formation_id}.{extension}"
    return Response(
        content=contenu, media_type=type_mime, headers={"Content-Disposition": f'attachment; filename="{nom}"'}
    )


@routeur.get("/formateur/formations/{formation_id}/evaluation.pdf")
def exporter_evaluation_pdf(
    request: Request,
    formation_id: int = IdFormation,
    contexte: Contexte = Depends(formateur_requis),
    base: sqlite3.Connection = Depends(db.obtenir_connexion),
):
    formation = _formation_ou_404(base, formation_id)
    refus = _refus_export(request, contexte, base, formation)
    if refus is not None:
        return refus
    with _un_export_a_la_fois():
        reponses = evaluations.lister_reponses(base, formation_id)
        reglages = parametres.lire(base)
        entete = pdf_evaluation.Entete(
            formation.nom, formation.date_debut, formation.date_fin, reglages.nom_formateur, reglages.organisme
        )
        contenu = pdf_evaluation.construire(entete, evaluation.synthese(reponses), reponses, horloge.maintenant())
    return _telechargement(contenu, "application/pdf", formation_id, "pdf")


@routeur.get("/formateur/formations/{formation_id}/evaluation.csv")
def exporter_evaluation_csv(
    request: Request,
    formation_id: int = IdFormation,
    contexte: Contexte = Depends(formateur_requis),
    base: sqlite3.Connection = Depends(db.obtenir_connexion),
):
    formation = _formation_ou_404(base, formation_id)
    refus = _refus_export(request, contexte, base, formation)
    if refus is not None:
        return refus
    with _un_export_a_la_fois():
        contenu = csv_evaluation.construire(evaluations.lister_reponses(base, formation_id))
    return _telechargement(contenu, "text/csv; charset=utf-8", formation_id, "csv")
