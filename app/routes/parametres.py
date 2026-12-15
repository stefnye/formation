"""Paramètres de l'en-tête des feuilles PDF (routes 41 à 45 ; conception F12, F22, F28 à F35, F42).

Routes F : `formateur_requis`, puis `verifier_csrf` pour les POST (le champ `csrf` d'un envoi `multipart`
est lu dans le corps par la même dépendance). Fonctions `def` (SQLite synchrone).
Le journal ne contient aucune valeur saisie, aucun nom de fichier : la nature de l'image et le code de refus seuls.
`lire_png` n'est appelée qu'ici (route 45) et par l'export (garde AST).
"""

from __future__ import annotations

import logging
import sqlite3

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import RedirectResponse, Response

from app import db
from app.modeles import images_entete, parametres
from app.routes import rendre
from app.securite.dependances import Contexte, formateur_requis, verifier_csrf
from app.services import saisie
from app.services.images_entete import NATURES, TAILLE_MAX_IMAGE, ErreurImage, valider

routeur = APIRouter()
journal = logging.getLogger("emargement.parametres")

LIBELLES = {
    "nom_formateur": "Nom du formateur",
    "organisme": "Organisme",
    "numero_declaration": "Numéro de déclaration d'activité",
    "contact_donnees": "Contact pour les données personnelles",
}
LONGUEUR_NOM_FORMATEUR = 120
LONGUEUR_ORGANISME = 200
LONGUEUR_NUMERO = 20
LONGUEUR_CONTACT = 200
MESSAGE_CASE = "La case de signature n'est pas valide."
MESSAGE_CASE_CACHET = "La case du cachet n'est pas valide."
MESSAGE_ENREGISTRE = "Paramètres enregistrés."
MESSAGE_FICHIER_ABSENT = "Choisissez un fichier."
AFFICHAGE_MAX = 120  # côté maximal (px) de l'aperçu affiché ; l'image stockée reste inchangée


def page(
    request: Request,
    contexte: Contexte,
    valeurs: dict[str, object],
    images: dict[str, tuple[int, int]],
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
            "images": {nature: _affichage(dimensions) for nature, dimensions in images.items()},
            "erreur": erreur,
            "message": MESSAGE_ENREGISTRE if enregistre else None,
        },
        status_code=status_code,
    )


def _affichage(dimensions: tuple[int, int]) -> tuple[int, int]:
    """Dimensions de l'aperçu : proportions conservées, jamais au-delà de `AFFICHAGE_MAX`."""
    largeur, hauteur = dimensions
    facteur = min(1.0, AFFICHAGE_MAX / max(largeur, hauteur))
    return max(1, round(largeur * facteur)), max(1, round(hauteur * facteur))


def _valeurs(courants: parametres.Parametres) -> dict[str, object]:
    return {
        "nom_formateur": courants.nom_formateur,
        "organisme": courants.organisme,
        "numero_declaration": courants.numero_declaration,
        "contact_donnees": courants.contact_donnees,
        "case_signature_formateur": courants.case_signature_formateur,
        "cachet_sur_feuilles": courants.cachet_sur_feuilles,
    }


def _nature_connue(nature: str) -> str:
    """404 pour toute nature hors {logo, cachet}, avant toute lecture du fichier (F30)."""
    if nature not in NATURES:
        raise HTTPException(status_code=404)
    return nature


# --- 41 : page des paramètres -------------------------------------------------------------------


@routeur.get("/formateur/parametres")
def page_parametres(
    request: Request,
    enregistre: str | None = None,
    contexte: Contexte = Depends(formateur_requis),
    base: sqlite3.Connection = Depends(db.obtenir_connexion),
):
    # Le paramètre d'URL ne sert que de drapeau : seule la valeur exacte « 1 » affiche le message fixe.
    return page(
        request,
        contexte,
        _valeurs(parametres.lire(base)),
        images_entete.presentes(base),
        enregistre=(enregistre == "1"),
    )


# --- 42 : enregistrement ------------------------------------------------------------------------


@routeur.post("/formateur/parametres", dependencies=[Depends(formateur_requis), Depends(verifier_csrf)])
def enregistrer_parametres(
    request: Request,
    contexte: Contexte = Depends(formateur_requis),
    base: sqlite3.Connection = Depends(db.obtenir_connexion),
    nom_formateur: str = Form(""),
    organisme: str = Form(""),
    numero_declaration: str = Form(""),
    contact_donnees: str = Form(""),
    # listes : une valeur vide ou répétée reste visible (un `str` facultatif transformerait « » en absence)
    case_signature_formateur: list[str] = Form(default_factory=list),
    cachet_sur_feuilles: list[str] = Form(default_factory=list),
):
    valeurs = {
        "nom_formateur": nom_formateur,
        "organisme": organisme,
        "numero_declaration": numero_declaration,
        "contact_donnees": contact_donnees,
        "case_signature_formateur": case_signature_formateur == ["oui"],
        "cachet_sur_feuilles": cachet_sur_feuilles == ["oui"],
    }
    try:
        nom_valide = saisie.texte_facultatif(nom_formateur, "nom_formateur", LONGUEUR_NOM_FORMATEUR)
        organisme_valide = saisie.texte_facultatif(organisme, "organisme", LONGUEUR_ORGANISME)
        numero_valide = saisie.texte_facultatif(numero_declaration, "numero_declaration", LONGUEUR_NUMERO)
        contact_valide = saisie.texte_facultatif(contact_donnees, "contact_donnees", LONGUEUR_CONTACT)
        if case_signature_formateur not in ([], ["oui"]):
            raise saisie.ErreurSaisie("case_signature_formateur", MESSAGE_CASE)
        if cachet_sur_feuilles not in ([], ["oui"]):
            raise saisie.ErreurSaisie("cachet_sur_feuilles", MESSAGE_CASE_CACHET)
    except saisie.ErreurSaisie as erreur:
        libelle = LIBELLES.get(erreur.champ)
        message = f"{libelle} : {erreur.message}" if libelle else erreur.message
        return page(request, contexte, valeurs, images_entete.presentes(base), message, status_code=400)
    parametres.modifier(
        base,
        nom_valide,
        organisme_valide,
        case_signature_formateur == ["oui"],
        numero_declaration=numero_valide,
        cachet_sur_feuilles=cachet_sur_feuilles == ["oui"],
        contact_donnees=contact_valide,
    )
    journal.info("Paramètres des feuilles enregistrés")
    return RedirectResponse("/formateur/parametres?enregistre=1", status_code=303)


# --- 43 : envoi du logo ou du cachet --------------------------------------------------------------


@routeur.post(
    "/formateur/parametres/images/{nature}", dependencies=[Depends(formateur_requis), Depends(verifier_csrf)]
)
def envoyer_image(
    nature: str,
    request: Request,
    contexte: Contexte = Depends(formateur_requis),
    base: sqlite3.Connection = Depends(db.obtenir_connexion),
    fichier: UploadFile | None = File(None),
):
    _nature_connue(nature)
    # Jamais `fichier.filename`, `.content_type` ni `.headers` : le format est jugé sur les octets seuls (F26, F30).
    octets = b"" if fichier is None else fichier.file.read(TAILLE_MAX_IMAGE + 1)
    erreur: str | None = None
    if not octets:
        erreur = MESSAGE_FICHIER_ABSENT
    else:
        try:
            image = valider(octets)
        except ErreurImage as refus:
            erreur = str(refus)
            journal.info("Image d'en-tête refusée (%s, %s)", nature, refus.code)
    if erreur is not None:
        return page(
            request,
            contexte,
            _valeurs(parametres.lire(base)),
            images_entete.presentes(base),
            erreur,
            status_code=400,
        )
    images_entete.enregistrer(base, nature, image)
    journal.info("Image d'en-tête enregistrée (%s)", nature)
    return RedirectResponse("/formateur/parametres?enregistre=1", status_code=303)


# --- 44 : suppression -----------------------------------------------------------------------------


@routeur.post(
    "/formateur/parametres/images/{nature}/supprimer",
    dependencies=[Depends(formateur_requis), Depends(verifier_csrf)],
)
def supprimer_image(nature: str, base: sqlite3.Connection = Depends(db.obtenir_connexion)):
    _nature_connue(nature)
    if images_entete.supprimer(base, nature):
        journal.info("Image d'en-tête supprimée (%s)", nature)
    return RedirectResponse("/formateur/parametres?enregistre=1", status_code=303)


# --- 45 : aperçu ----------------------------------------------------------------------------------


@routeur.get("/formateur/parametres/images/{nature}.png", dependencies=[Depends(formateur_requis)])
def apercu_image(nature: str, base: sqlite3.Connection = Depends(db.obtenir_connexion)):
    _nature_connue(nature)
    png = images_entete.lire_png(base, nature)
    if png is None:
        raise HTTPException(status_code=404)
    # Type fixe (seul du PNG ré-encodé est stocké) ; nosniff et no-store : middleware (préfixe /formateur).
    return Response(
        png, media_type="image/png", headers={"Content-Disposition": f'inline; filename="{nature}.png"'}
    )
