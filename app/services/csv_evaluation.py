"""Export CSV des réponses d'évaluation (docs/evaluation.md 1.3 ; menaces M40, M47).

Module pur : ni base, ni journal. Une ligne par réponse dans l'ordre reçu, une colonne par question de
`QUESTIONNAIRE_V1` ; aucune colonne de date, de nom ni d'identifiant. `;`, UTF-8 avec BOM (Excel), tout entre
guillemets. Une cellule qu'un tableur lirait comme une formule est préfixée d'une apostrophe. Au-delà de
`pdf_evaluation.MAX_REPONSES_EXPORT` réponses (borne commune aux deux exports, M42), `ValueError`.
"""

from __future__ import annotations

import csv
import io

from app.modeles.evaluations import ReponseEnregistree
from app.services import evaluation, pdf_evaluation

PREFIXES_FORMULE = ("=", "+", "-", "@", "\t", "\r")


def _neutraliser(cellule: str) -> str:
    return "'" + cellule if cellule.startswith(PREFIXES_FORMULE) else cellule


def _entete(question: evaluation.Question) -> str:
    return f"{question.lettre} {question.libelle}" if question.lettre else question.libelle


def _cellule(question: evaluation.Question, valeur: str | int | None) -> str:
    """Notes en chiffres ; Oui, Non et « Sans objet » en toutes lettres ; sans réponse : vide."""
    if valeur is None:
        return ""
    texte = str(valeur)
    if question.choix and (not texte.isdigit() or texte == evaluation.SANS_OBJET):
        return {choix.valeur: choix.libelle for choix in question.choix}[texte]
    return texte


def construire(reponses: list[ReponseEnregistree]) -> bytes:
    if len(reponses) > pdf_evaluation.MAX_REPONSES_EXPORT:
        raise ValueError("Trop de réponses pour un export.")
    sortie = io.StringIO(newline="")
    ecrivain = csv.writer(sortie, delimiter=";", quoting=csv.QUOTE_ALL, lineterminator="\r\n")
    ecrivain.writerow([_neutraliser(_entete(q)) for q in evaluation.QUESTIONS])
    for reponse in reponses:
        ecrivain.writerow([_neutraliser(_cellule(q, getattr(reponse, q.code))) for q in evaluation.QUESTIONS])
    return sortie.getvalue().encode("utf-8-sig")
