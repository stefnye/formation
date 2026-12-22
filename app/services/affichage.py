"""Libellés publics des candidats, ordre de tri et formats d'affichage (conception 5.3, D1, D7).

Fonctions pures : aucun accès base, aucun journal, et surtout aucun échappement
HTML (Jinja2 s'en charge ; un double échappement afficherait `&amp;lt;`).
Les candidats sont fournis comme objets exposant `id`, `nom` et `prenom`.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Iterable
from datetime import date, datetime
from typing import Protocol

from app import horloge

# Noms en dur : jamais `locale`, qui dépend du système.
_JOURS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")
_CRENEAUX = {"matin": "Matin", "apres_midi": "Après-midi"}
_SEPARATEURS = {" ", "-", "'", "’"}


class _Candidat(Protocol):
    id: int
    nom: str
    prenom: str


def _sans_accents(texte: str) -> str:
    decompose = unicodedata.normalize("NFD", texte)
    return "".join(c for c in decompose if not unicodedata.combining(c))


def _n(texte: str) -> str:
    """Normalisation de comparaison : sans accents, sans casse."""
    return _sans_accents(texte).casefold()


def _cle_nom(candidat: _Candidat) -> str:
    return _n(candidat.nom.strip())


def _prenom_affiche(candidat: _Candidat) -> str:
    return unicodedata.normalize("NFC", candidat.prenom.strip())


def _prenom_normalise(candidat: _Candidat) -> tuple[str, ...]:
    """Prénom caractère par caractère (positions alignées sur le prénom affiché)."""
    return tuple(_n(ch) for ch in _prenom_affiche(candidat))


def cle_de_tri(candidat: _Candidat) -> tuple[str, tuple[str, ...], int]:
    """Clé de tri unique (D7) : nom, prénom normalisés, puis identifiant."""
    return (_cle_nom(candidat), _prenom_normalise(candidat), candidat.id)


def numeros_homonymes(candidats: Iterable[_Candidat]) -> dict[int, int]:
    """Numéro d'ordre (1, 2, ...) par `id` croissant dans chaque groupe d'homonymes complets.

    Les candidats sans homonyme complet sont absents du résultat.
    """
    groupes: dict[tuple[str, tuple[str, ...]], list[int]] = {}
    for c in candidats:
        groupes.setdefault((_cle_nom(c), _prenom_normalise(c)), []).append(c.id)
    numeros: dict[int, int] = {}
    for ids in groupes.values():
        if len(ids) > 1:
            for rang, identifiant in enumerate(sorted(ids), start=1):
                numeros[identifiant] = rang
    return numeros


def libelles_publics(candidats: Iterable[_Candidat]) -> dict[int, str]:
    """Libellé public de chaque candidat, calculé sur la liste complète reçue."""
    liste = list(candidats)
    numeros = numeros_homonymes(liste)
    par_nom: dict[str, list[_Candidat]] = {}
    for c in liste:
        par_nom.setdefault(_cle_nom(c), []).append(c)

    libelles: dict[int, str] = {}
    for c in liste:
        nom = unicodedata.normalize("NFC", c.nom.strip()).upper()
        prenom = _prenom_affiche(c)
        if c.id in numeros:
            libelles[c.id] = f"{nom} {prenom} ({numeros[c.id]})"
            continue
        norm = _prenom_normalise(c)
        autres = [
            _prenom_normalise(o)
            for o in par_nom[_cle_nom(c)]
            if o.id != c.id and _prenom_normalise(o) != norm
        ]
        k = 1
        while any(o[:k] == norm[:k] for o in autres):
            k += 1
        if k <= len(prenom) and prenom[k - 1] in _SEPARATEURS:
            k += 1
        if k >= len(prenom):
            libelles[c.id] = f"{nom} {prenom}"
        else:
            libelles[c.id] = f"{nom} {prenom[:k]}."
    return libelles


def _date(date_iso: str) -> date:
    return date.fromisoformat(date_iso)


def date_courte(date_iso: str) -> str:
    """`2027-01-11` -> `11/01/2027`."""
    return _date(date_iso).strftime("%d/%m/%Y")


def date_avec_jour(date_iso: str) -> str:
    """`2027-01-11` -> `lundi 11/01/2027`."""
    d = _date(date_iso)
    return f"{_JOURS[d.weekday()]} {d.strftime('%d/%m/%Y')}"


def creneau(code: str) -> str:
    """`matin` -> `Matin`, `apres_midi` -> `Après-midi`."""
    return _CRENEAUX[code]


def heure(datetime_paris: datetime) -> str:
    """Heure `HH:MM` sur 24 h."""
    return datetime_paris.strftime("%H:%M")


def date_heure(horodatage_utc: int) -> str:
    """Horodatage Unix UTC -> `11/01/2027 à 09:00` (Europe/Paris)."""
    paris = horloge.vers_paris(horodatage_utc)
    return f"{paris.strftime('%d/%m/%Y')} à {heure(paris)}"


def responsable(nom_formateur: str, organisme: str) -> str | None:
    """Identité du responsable sous la mention (F39) : « nom, organisme », l'un des deux seul, ou `None`.

    Espaces de bord retirés ; une valeur faite d'espaces seuls compte pour vide. Aucun échappement (Jinja2).
    """
    parties = [v for v in (nom_formateur.strip(), organisme.strip()) if v]
    return ", ".join(parties) or None
