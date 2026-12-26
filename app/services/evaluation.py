"""Questionnaire d'évaluation (version 1, figé), validation des réponses et synthèse (docs/evaluation.md 1.4, M40).

`QUESTIONNAIRE_V1` est la seule source des codes, libellés et ordres : page, synthèse, PDF et CSV la lisent.
Module pur : ni base, ni journal. Les messages d'erreur sont des textes français fixes, qui ne reprennent jamais
la saisie ni le nom d'un champ reçu. La saisie et les textes libres sont masqués dans `repr`.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field

from app.modeles.evaluations import ReponseEnregistree, ReponseEvaluation

LONGUEUR_PRECISION = 500
LONGUEUR_REMARQUES = 2000
SANS_OBJET = "0"
NIVEAUX_SATISFAITS = ("4", "5")
# Bandeau de la page formateur et du PDF quand `nombre_reponses < SEUIL_PETIT_EFFECTIF` (M46).
SEUIL_PETIT_EFFECTIF = 3
MESSAGE_PETIT_EFFECTIF = "Peu de réponses : leurs auteurs peuvent être reconnus. Utilisez ces résultats avec discrétion."

# Clé des erreurs qui ne visent aucun champ en particulier.
ERREUR_GENERALE = "formulaire"

MESSAGE_FORMULAIRE_INVALIDE = "Le formulaire envoyé n'est pas valide : vérifiez vos réponses puis renvoyez-le."
MESSAGE_AUCUNE_REPONSE = "Répondez à au moins une question avant d'envoyer."
MESSAGE_CHOIX_INVALIDE = "Choisissez l'une des réponses proposées."
MESSAGE_PRECISION_SANS_SUITE = "Choisissez Oui ou Non avant de préciser."
MESSAGE_TEXTE_INVALIDE = "Saisissez ce texte à nouveau dans la zone prévue."
MESSAGE_TEXTE_TROP_LONG = "Raccourcissez ce texte : {maximum} caractères au plus."
MESSAGE_CARACTERE_INTERDIT = (
    "Ce texte contient un caractère non autorisé (tabulation, caractère de contrôle ou de sens d'écriture) : "
    "retirez-le, ou saisissez le texte à nouveau sans copier-coller."
)

# Caractères de direction : U+202A à U+202E (imbrications, forçages) et U+2066 à U+2069 (isolats).
_DIRECTION = frozenset(map(chr, [*range(0x202A, 0x202F), *range(0x2066, 0x206A)]))


@dataclass(frozen=True)
class Choix:
    valeur: str  # valeur du formulaire ; en base : le texte, ou l'entier correspondant
    libelle: str


@dataclass(frozen=True)
class Question:
    """`code` : nom du champ du formulaire et de la colonne. Sans `choix`, c'est un texte libre."""

    code: str
    libelle: str
    choix: tuple[Choix, ...] = ()
    longueur_max: int | None = None
    lettre: str = ""  # A à J pour les critères


@dataclass(frozen=True)
class Bloc:
    titre: str
    questions: tuple[Question, ...]


def _echelle(adjectif: str) -> tuple[Choix, ...]:
    libelles = (
        f"Pas du tout {adjectif}",
        f"Pas {adjectif}",
        f"Moyennement {adjectif}",
        adjectif.capitalize(),
        f"Très {adjectif}",
    )
    return tuple(Choix(str(niveau), libelle) for niveau, libelle in enumerate(libelles, start=1))


_OUI_NON = (Choix("oui", "Oui"), Choix("non", "Non"))
_SATISFACTION = _echelle("satisfait")
_CRITERE = _echelle("satisfaisant")
_CRITERE_SANS_OBJET = (*_CRITERE, Choix(SANS_OBJET, "Sans objet"))


def _critere(lettre: str, libelle: str, choix: tuple[Choix, ...] = _CRITERE) -> Question:
    return Question(f"note_{lettre.lower()}", libelle, choix, lettre=lettre)


QUESTIONNAIRE_V1: tuple[Bloc, ...] = (
    Bloc(
        "Nous aimerions savoir",
        (
            Question("suite", "Souhaitez-vous une suite à cette formation ?", _OUI_NON),
            Question("suite_precision", "Si oui, laquelle ? Si non, pourquoi ?", longueur_max=LONGUEUR_PRECISION),
        ),
    ),
    Bloc(
        "Satisfaction générale",
        (Question("satisfaction", "Êtes-vous satisfait de la formation ?", _SATISFACTION),),
    ),
    Bloc(
        "Module de formation — Pédagogie et transférabilité",
        (
            _critere("A", "Animation (prestation du formateur)"),
            _critere("B", "Documentation remise"),
            _critere("C", "Intérêt du contenu du programme"),
            _critere("D", "Conformité aux objectifs annoncés"),
            _critere("E", "Réponses aux attentes personnelles"),
            _critere("F", "Utilité professionnelle proche ou future"),
            _critere("G", "Qualité des matériels et outils"),
        ),
    ),
    Bloc(
        "Module de formation — Accueil et structure",
        (
            _critere("H", "Structure d'accueil", _CRITERE_SANS_OBJET),
            _critere("I", "Équipement et confort des locaux", _CRITERE_SANS_OBJET),
            _critere("J", "Information dans le centre de formation", _CRITERE_SANS_OBJET),
        ),
    ),
    Bloc(
        "Remarques et suggestions",
        (Question("remarques", "Remarques et suggestions", longueur_max=LONGUEUR_REMARQUES),),
    ),
)

QUESTIONS: tuple[Question, ...] = tuple(question for bloc in QUESTIONNAIRE_V1 for question in bloc.questions)


@dataclass(frozen=True)
class Validation:
    reponse: ReponseEvaluation | None  # `None` s'il y a au moins une erreur
    erreurs: dict[str, str]  # par code de question, ou `ERREUR_GENERALE`
    valeurs: dict[str, str] = field(repr=False)  # saisie telle que reçue, pour réafficher le formulaire


def _affichable(valeur: str) -> str:
    """La saisie telle quelle ; seul un substitut isolé, impossible à encoder dans une page, est remplacé."""
    return "".join("\ufffd" if unicodedata.category(c) == "Cs" else c for c in valeur)


def _texte(valeur: str, maximum: int) -> tuple[str, str | None]:
    """(texte à enregistrer, message d'erreur). NFC et fins de ligne avant de compter ; blanc seul = vide."""
    propre = unicodedata.normalize("NFC", valeur).replace("\r\n", "\n")
    if len(propre) > maximum:
        return "", MESSAGE_TEXTE_TROP_LONG.format(maximum=maximum)
    # Cc : C0, DEL et C1 ; Cs : substituts isolés, que la base ne peut pas enregistrer.
    if any(c != "\n" and (unicodedata.category(c) in ("Cc", "Cs") or c in _DIRECTION) for c in propre):
        return "", MESSAGE_CARACTERE_INTERDIT
    return (propre if propre.strip() else ""), None


def valider(champs: list[tuple[str, object]]) -> Validation:
    """Valide les paires (nom, valeur) du questionnaire, sans le champ du candidat ni le jeton de formulaire."""
    codes = {question.code for question in QUESTIONS}
    erreurs: dict[str, str] = {}
    recus: dict[str, object] = {}
    for nom, valeur in champs:
        if nom not in codes or nom in recus:
            erreurs[ERREUR_GENERALE] = MESSAGE_FORMULAIRE_INVALIDE
        else:
            recus[nom] = valeur

    lues: dict[str, str] = {}
    for question in QUESTIONS:
        valeur = recus.get(question.code, "")
        if not isinstance(valeur, str):  # fichier envoyé à la place d'un champ
            erreurs[question.code] = MESSAGE_CHOIX_INVALIDE if question.choix else MESSAGE_TEXTE_INVALIDE
        elif question.choix:
            if valeur and valeur not in {choix.valeur for choix in question.choix}:
                erreurs[question.code] = MESSAGE_CHOIX_INVALIDE
            else:
                lues[question.code] = valeur
        else:
            texte, message = _texte(valeur, question.longueur_max)
            if message:
                erreurs[question.code] = message
            else:
                lues[question.code] = texte

    # `lues.get("suite") == ""` : absente ; `None` : refusée (elle a déjà son message).
    if lues.get("suite") == "" and lues.get("suite_precision"):
        erreurs["suite_precision"] = MESSAGE_PRECISION_SANS_SUITE
    if not erreurs and not any(lues.values()):
        erreurs[ERREUR_GENERALE] = MESSAGE_AUCUNE_REPONSE

    valeurs = {code: _affichable(valeur) for code, valeur in recus.items() if isinstance(valeur, str)}
    if erreurs:
        return Validation(None, erreurs, valeurs)
    notes = {
        question.code: int(lues[question.code]) if lues[question.code] else None
        for question in QUESTIONS
        if question.choix and question.code != "suite"
    }
    reponse = ReponseEvaluation(
        suite=lues["suite"] or None,
        suite_precision=lues["suite_precision"],
        remarques=lues["remarques"],
        **notes,
    )
    return Validation(reponse, erreurs, valeurs)


@dataclass(frozen=True)
class SyntheseQuestion:
    question: Question
    repartition: dict[str, int]  # effectif par valeur de `question.choix`, dans leur ordre, zéros compris
    sans_reponse: int
    exprimees: int  # réponses hors « sans réponse » et « Sans objet »
    taux_satisfaction: float | None  # part (0 à 1) des 4 et 5 ; `None` sans échelle ou sans réponse exprimée
    moyenne: float | None  # sur 5, en indication ; mêmes exclusions


@dataclass(frozen=True)
class Synthese:
    nombre_reponses: int
    questions: dict[str, SyntheseQuestion]  # questions à choix, par code, dans l'ordre du questionnaire
    textes: dict[str, tuple[str, ...]] = field(repr=False)  # textes libres non vides, par code, triés


def _synthese_question(question: Question, reponses: list[ReponseEnregistree]) -> SyntheseQuestion:
    repartition = {choix.valeur: 0 for choix in question.choix}
    sans_reponse = 0
    for reponse in reponses:
        valeur = getattr(reponse, question.code)
        if valeur is None:
            sans_reponse += 1
        else:
            repartition[str(valeur)] += 1
    exprimees = sum(effectif for valeur, effectif in repartition.items() if valeur != SANS_OBJET)
    taux = moyenne = None
    if question.code != "suite" and exprimees:
        taux = sum(repartition[niveau] for niveau in NIVEAUX_SATISFAITS) / exprimees
        moyenne = sum(int(valeur) * effectif for valeur, effectif in repartition.items()) / exprimees
    return SyntheseQuestion(question, repartition, sans_reponse, exprimees, taux, moyenne)


def synthese(reponses: list[ReponseEnregistree]) -> Synthese:
    """Résultats indépendants de l'ordre des réponses reçues (M39) : textes triés par `(casefold(), texte)`."""
    return Synthese(
        nombre_reponses=len(reponses),
        questions={q.code: _synthese_question(q, reponses) for q in QUESTIONS if q.choix},
        textes={
            q.code: tuple(
                sorted(
                    (getattr(r, q.code) for r in reponses if getattr(r, q.code)),
                    key=lambda texte: (texte.casefold(), texte),
                )
            )
            for q in QUESTIONS
            if not q.choix
        },
    )
