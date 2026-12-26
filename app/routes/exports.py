"""Export PDF des feuilles d'émargement : une demi-journée (route 34) ou toute la formation (route 35).

Conception 13.1 F13 à F17, F22 ; menaces M10, M21, M28, M29, M30.
Routes F : `formateur_requis` seulement (aucune écriture, donc ni CSRF ni accès kiosque ni mot de passe à changer).
Ordre des contrôles (F14) : accès, objet existant, formation sans demi-journée, taille, sémaphore, lecture, construction.
Les lectures forment UNE transaction de lecture, fermée avant la construction du PDF (aucun verrou pendant le rendu).
Le journal ne contient que le nombre de feuilles. En-têtes `no-store` et `nosniff` : middleware (préfixe /formateur).
"""

from __future__ import annotations

import logging
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response

from app import db, horloge
from app.modeles import candidats, demi_journees, emargements, formations, images_entete, parametres
from app.routes.demi_journees import IdDemiJournee, demi_journee_ou_404, formation_de, page_detail
from app.routes.formations import IdFormation, formation_ou_404, page_formation
from app.securite.dependances import Contexte, formateur_requis
from app.services import pdf

journal = logging.getLogger("emargement.exports")

routeur = APIRouter()

ATTENTE_EXPORT_S = 30  # attente maximale du sémaphore (F14)
SEMAPHORE_EXPORT = threading.BoundedSemaphore(1)  # un seul export à la fois (M28)
_SEMAPHORE = SEMAPHORE_EXPORT  # ancien nom, encore employé par tests/routes/test_exports.py (docs/blocages.md, EV6)

MESSAGE_AUCUNE_DEMI_JOURNEE = "Aucune demi-journée : rien à exporter."
MESSAGE_TROP_VOLUMINEUX = "Export trop volumineux : exportez les demi-journées une par une."
CRENEAUX_FICHIER = {"matin": "matin", "apres_midi": "apres-midi"}


def nom_fichier_demi_journee(seance: demi_journees.DemiJournee) -> str:
    """F15 : date validée, code de créneau et identifiant seulement (jamais d'intitulé ni de nom)."""
    return f"emargement-{seance.date}-{CRENEAUX_FICHIER[seance.creneau]}-dj{seance.id}.pdf"


def nom_fichier_formation(formation_id: int) -> str:
    return f"emargement-formation-{formation_id}.pdf"


@contextmanager
def _transaction_de_lecture(base: sqlite3.Connection) -> Iterator[None]:
    """Instantané cohérent (F13) : toutes les lectures de l'export voient le même état de la base."""
    base.execute("BEGIN")
    try:
        yield
    except BaseException:
        base.execute("ROLLBACK")
        raise
    base.execute("COMMIT")


@contextmanager
def _un_export_a_la_fois() -> Iterator[None]:
    if not SEMAPHORE_EXPORT.acquire(timeout=ATTENTE_EXPORT_S):
        raise HTTPException(status_code=503)
    try:
        yield
    finally:
        SEMAPHORE_EXPORT.release()


def _feuille(
    formation: formations.Formation,
    seance: demi_journees.DemiJournee,
    liste: list[candidats.Candidat],
    lignes_emargees: list[emargements.LigneFeuille],
) -> pdf.Feuille:
    """Tous les candidats de la formation (F21) ; l'émargement d'un autre candidat ou jour n'y entre jamais."""
    par_candidat = {e.candidat_id: e for e in lignes_emargees}
    lignes = []
    for c in liste:
        e = par_candidat.get(c.id)
        if e is None:
            lignes.append(pdf.LigneCandidat(c.id, c.nom, c.prenom))
        else:
            lignes.append(pdf.LigneCandidat(c.id, c.nom, c.prenom, e.signe_le, e.mode, e.signature_png))
    return pdf.Feuille(
        intitule=formation.nom,
        date_debut_formation=formation.date_debut,
        date_fin_formation=formation.date_fin,
        date=seance.date,
        creneau=seance.creneau,
        heure_debut=seance.heure_debut,
        lignes=lignes,
    )


def _exporter(base: sqlite3.Connection, formation_id: int, demi_journee_id: int | None) -> tuple[bytes, int]:
    """Lit sous sémaphore, dans une transaction de lecture, puis construit le PDF après sa fermeture."""
    with _un_export_a_la_fois():
        with _transaction_de_lecture(base):
            formation = formations.lire(base, formation_id)
            if formation is None:
                raise HTTPException(status_code=404)
            seances = demi_journees.lister_par_formation(base, formation_id)  # ordre D7 (jamais réordonné)
            if demi_journee_id is not None:
                seances = [s for s in seances if s.id == demi_journee_id]
            if not seances:
                raise HTTPException(status_code=404)
            liste = candidats.lister_par_formation(base, formation_id)
            entete_lue = parametres.lire(base)
            # F13, F36 : images relues dans la même transaction, après le contrôle de taille de la route ;
            # le cachet n'est lu que si le formateur a coché la case (M32).
            logo = images_entete.lire_png(base, "logo")
            cachet = images_entete.lire_png(base, "cachet") if entete_lue.cachet_sur_feuilles else None
            feuilles = [_feuille(formation, s, liste, emargements.pour_feuille(base, s.id)) for s in seances]
        entete = pdf.Entete(
            entete_lue.nom_formateur,
            entete_lue.organisme,
            entete_lue.case_signature_formateur,
            numero_declaration=entete_lue.numero_declaration,  # tel que stocké (F28) ; jamais le contact (F43)
            logo_png=logo,
            cachet_png=cachet,
            imprimer_cachet=entete_lue.cachet_sur_feuilles,
        )
        contenu = pdf.construire(entete, feuilles, horloge.maintenant())
    journal.info("Export PDF (%d feuilles)", len(feuilles))  # ni nom, ni intitulé, ni identifiant
    return contenu, len(feuilles)


def _reponse(contenu: bytes, nom: str) -> Response:
    return Response(
        content=contenu,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{nom}"'},
    )


# --- 34 : une demi-journée ----------------------------------------------------------------------


@routeur.get("/formateur/demi-journees/{demi_journee_id}/feuille.pdf")
def exporter_demi_journee(
    request: Request,
    demi_journee_id: int = IdDemiJournee,
    contexte: Contexte = Depends(formateur_requis),
    base: sqlite3.Connection = Depends(db.obtenir_connexion),
):
    seance = demi_journee_ou_404(base, demi_journee_id)
    formation = formation_de(base, seance)
    if len(candidats.lister_par_formation(base, formation.id)) > pdf.MAX_LIGNES_EXPORT:
        return page_detail(request, contexte, base, seance, MESSAGE_TROP_VOLUMINEUX, status_code=409)
    contenu, _ = _exporter(base, formation.id, seance.id)
    return _reponse(contenu, nom_fichier_demi_journee(seance))


# --- 35 : toute la formation --------------------------------------------------------------------


@routeur.get("/formateur/formations/{formation_id}/feuilles.pdf")
def exporter_formation(
    request: Request,
    formation_id: int = IdFormation,
    contexte: Contexte = Depends(formateur_requis),
    base: sqlite3.Connection = Depends(db.obtenir_connexion),
):
    formation = formation_ou_404(base, formation_id)
    nombre_seances = len(demi_journees.lister_par_formation(base, formation.id))
    if nombre_seances == 0:
        return page_formation(request, contexte, base, formation, MESSAGE_AUCUNE_DEMI_JOURNEE, status_code=409)
    if len(candidats.lister_par_formation(base, formation.id)) * nombre_seances > pdf.MAX_LIGNES_EXPORT:
        return page_formation(request, contexte, base, formation, MESSAGE_TROP_VOLUMINEUX, status_code=409)
    contenu, _ = _exporter(base, formation.id, None)
    return _reponse(contenu, nom_fichier_formation(formation.id))
