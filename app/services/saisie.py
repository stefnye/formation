"""Validation des entrées de formulaire (décisions D2 à D4, D9 de la conception 11.1).

Toute valeur venant du client passe ici avant d'atteindre un modèle. Les messages d'erreur sont
des textes français fixes : ils ne reprennent jamais la valeur saisie.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date

from app.services.affichage import date_courte
from app.services.conservation import seuil_de_purge

DATE_MINIMALE = date(2000, 1, 1)
DATE_MAXIMALE = date(2099, 12, 31)
LONGUEUR_NOM_FORMATION = 200
LONGUEUR_NOM = 100

# ASCII strict : `[0-9]` et `fullmatch`, jamais `\d` ni `$` (chiffres non ASCII, retour à la ligne final).
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_HEURE = re.compile(r"([01][0-9]|2[0-3]):[0-5][0-9]")
_ESPACES = re.compile(r"\s+")
CRENEAUX = ("matin", "apres_midi")
# Q21 : le matin commence avant 13:00, l'après-midi à 12:00 ou plus tard (12:00 à 12:59 : les deux).
HEURE_FIN_MATIN = "13:00"
HEURE_DEBUT_APRES_MIDI = "12:00"
MESSAGE_MATIN_TROP_TARD = "Le matin doit commencer avant 13:00."
MESSAGE_APRES_MIDI_TROP_TOT = "L'après-midi doit commencer à 12:00 ou plus tard."
MESSAGE_OBLIGATOIRE = "Ce champ est obligatoire."
MESSAGE_HORS_BORNES = (
    "La date doit être comprise entre le {debut} et le {fin} (dates de la formation)."
)


def message_hors_bornes(date_debut: str, date_fin: str) -> str:
    """Message unique (routes 13 et 16) pour une date de demi-journée hors des bornes de sa formation."""
    return MESSAGE_HORS_BORNES.format(debut=date_courte(date_debut), fin=date_courte(date_fin))


class ErreurSaisie(Exception):
    """Entrée refusée : `champ` (identifiant technique) et `message` (français fixe, sans la valeur)."""

    def __init__(self, champ: str, message: str):
        super().__init__(message)
        self.champ = champ
        self.message = message


@dataclass(frozen=True)
class FormationValidee:
    nom: str = field(repr=False)
    date_debut: date
    date_fin: date


def texte(valeur: object, champ: str, maximum: int) -> str:
    """NFC, `strip`, suites d'espaces réduites à une espace, refus de tout caractère `C*`, longueur 1..maximum."""
    if not isinstance(valeur, str):
        raise ErreurSaisie(champ, "Ce champ est obligatoire.")
    propre = _ESPACES.sub(" ", unicodedata.normalize("NFC", valeur).strip())
    if not propre:
        raise ErreurSaisie(champ, "Ce champ est obligatoire.")
    if any(unicodedata.category(c).startswith("C") for c in propre):
        raise ErreurSaisie(champ, "Ce champ contient un caractère non autorisé.")
    if len(propre) > maximum:
        raise ErreurSaisie(champ, f"Ce champ ne doit pas dépasser {maximum} caractères.")
    return propre


def texte_facultatif(valeur: object, champ: str, maximum: int) -> str:
    """Comme `texte` (NFC, `strip`, espaces réduites, refus de tout caractère `C*`), mais la chaîne vide est permise."""
    if not isinstance(valeur, str):
        raise ErreurSaisie(champ, "Ce champ n'est pas valide.")
    propre = _ESPACES.sub(" ", unicodedata.normalize("NFC", valeur).strip())
    if any(unicodedata.category(c).startswith("C") for c in propre):
        raise ErreurSaisie(champ, "Ce champ contient un caractère non autorisé.")
    if len(propre) > maximum:
        raise ErreurSaisie(champ, f"Ce champ ne doit pas dépasser {maximum} caractères.")
    return propre


def date_iso(valeur: object, champ: str) -> date:
    """`AAAA-MM-JJ` strict, entre 2000-01-01 et 2099-12-31."""
    if not isinstance(valeur, str) or not valeur.strip():
        raise ErreurSaisie(champ, MESSAGE_OBLIGATOIRE)
    if not _DATE.fullmatch(valeur):
        raise ErreurSaisie(champ, "La date n'est pas valide.")
    try:
        jour = date.fromisoformat(valeur)
    except ValueError:
        raise ErreurSaisie(champ, "La date n'est pas valide.") from None
    if not DATE_MINIMALE <= jour <= DATE_MAXIMALE:
        raise ErreurSaisie(champ, "La date doit être comprise entre 2000 et 2099.")
    return jour


def heure(valeur: object) -> str:
    """`HH:MM` strict, 00:00 à 23:59."""
    if not isinstance(valeur, str) or not valeur.strip():
        raise ErreurSaisie("heure", MESSAGE_OBLIGATOIRE)
    if not _HEURE.fullmatch(valeur):
        raise ErreurSaisie("heure", "L'heure n'est pas valide.")
    return valeur


def creneau(valeur: object) -> str:
    if not isinstance(valeur, str) or valeur not in CRENEAUX:
        raise ErreurSaisie("creneau", "Le créneau n'est pas valide.")
    return valeur


def creneau_et_heure(creneau: str, heure: str) -> None:
    """Q21 : cohérence entre créneau et heure, valeurs déjà validées (`HH:MM` : comparaison de chaînes)."""
    if creneau == "matin" and not heure < HEURE_FIN_MATIN:
        raise ErreurSaisie("heure", MESSAGE_MATIN_TROP_TARD)
    if creneau == "apres_midi" and not heure >= HEURE_DEBUT_APRES_MIDI:
        raise ErreurSaisie("heure", MESSAGE_APRES_MIDI_TROP_TOT)


def formation(nom: object, date_debut: object, date_fin: object, aujourd_hui: date) -> FormationValidee:
    """Nom, dates, `date_fin >= date_debut` et `date_fin >= seuil de purge` (D4)."""
    nom_valide = texte(nom, "nom", LONGUEUR_NOM_FORMATION)
    debut = date_iso(date_debut, "date_debut")
    fin = date_iso(date_fin, "date_fin")
    if fin < debut:
        raise ErreurSaisie("date_fin", "La date de fin ne peut pas précéder la date de début.")
    if fin < seuil_de_purge(aujourd_hui):
        raise ErreurSaisie(
            "date_fin", "Cette formation serait supprimée immédiatement (conservation de 5 ans dépassée)."
        )
    return FormationValidee(nom=nom_valide, date_debut=debut, date_fin=fin)


def confirmation(valeur: object) -> bool:
    """Case de confirmation de suppression : exactement `oui`."""
    if valeur != "oui":
        raise ErreurSaisie("confirmation", "Cochez la case pour confirmer la suppression.")
    return True
