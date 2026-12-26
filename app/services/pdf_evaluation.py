"""Construction du PDF des résultats d'évaluation (docs/evaluation.md 1.3, 1.4 ; menaces M26, M27, M29, M40, M47).

Module pur : ni base, ni réseau, ni journal. La route assemble les données (modèle, `synthese`) et appelle
`construire`. Tout texte entre par `pdf._paragraphe` (échappement) ; police, canvas numéroté et styles sont ceux de
`pdf.py`, inchangé. Ni image, ni logo, ni cachet. Ni date, ni heure, ni identifiant de réponse sur les fiches : la
seule date imprimée en pied de page est celle de l'édition.
"""

from __future__ import annotations

import io
from dataclasses import dataclass, field
from datetime import datetime

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.platypus import KeepTogether, PageBreak, SimpleDocTemplate, Spacer, Table, TableStyle

from app import horloge
from app.modeles.evaluations import ReponseEnregistree
from app.services import affichage, evaluation, pdf

MAX_REPONSES_EXPORT = 200  # contrôlé par la route avant toute lecture des réponses (M42), et ici
MAX_LIGNES_TEXTE = 30  # un paragraphe par ligne ; au-delà, la fin du texte tient en un seul paragraphe (M42)

TITRE_DOCUMENT = "Évaluation de la formation"
SANS_REPONSE = "Sans réponse"
AUCUN_TEXTE = "Aucun texte"
LIBELLE_ANIME_PAR = "Animé par : "
TITRE_SYNTHESE = "Synthèse"


@dataclass(frozen=True)
class Entete:
    """En-tête du document (§1.4) ; dates au format ISO ; chaînes vides permises."""

    intitule: str = field(repr=False)
    date_debut: str
    date_fin: str
    nom_formateur: str = field(repr=False)
    organisme: str


def _styles() -> dict:
    return {
        "titre": pdf._style("ev_titre", 16, spaceAfter=2 * mm),
        "intitule": pdf._style("ev_intitule", 12),
        "normal": pdf._style("ev_normal", 10),
        "petit": pdf._style("ev_petit", 9),
        "section": pdf._style("ev_section", 13, spaceBefore=4 * mm, spaceAfter=2 * mm, keepWithNext=1),
        "bloc": pdf._style("ev_bloc", 11, spaceBefore=3 * mm, spaceAfter=1 * mm, keepWithNext=1),
        "question": pdf._style("ev_question", 10, spaceBefore=2 * mm, spaceAfter=1 * mm, keepWithNext=1),
        "texte": pdf._style("ev_texte", 9, leftIndent=4 * mm),
        "bandeau": pdf._style("ev_bandeau", 10, borderWidth=1, borderColor=(0, 0, 0), borderPadding=2 * mm,
                              spaceBefore=4 * mm, spaceAfter=3 * mm),
    }


def _lignes_de_texte(texte: str) -> list[str]:
    """Lignes à imprimer (`""` : ligne vide, une seule de suite), en nombre borné."""
    lignes: list[str] = []
    for ligne in texte.split("\n"):
        ligne = ligne if ligne.strip() else ""
        if ligne or (lignes and lignes[-1]):
            lignes.append(ligne)
    if len(lignes) > MAX_LIGNES_TEXTE:
        reste = " ".join(x for x in lignes[MAX_LIGNES_TEXTE - 1 :] if x)
        lignes = [*lignes[: MAX_LIGNES_TEXTE - 1], reste]
    return lignes


def _texte_libre(texte: str, style, puce: str = "") -> list:
    elements: list = []
    for rang, ligne in enumerate(_lignes_de_texte(texte)):
        elements.append(pdf._paragraphe((puce if rang == 0 else "") + ligne, style) if ligne else Spacer(1, 2 * mm))
    elements.append(Spacer(1, 1.5 * mm))
    return elements


def _tableau(lignes: list[tuple[str, str]], largeurs: list[float], st) -> Table:
    tableau = Table([[pdf._paragraphe(a, st), pdf._paragraphe(b, st)] for a, b in lignes], colWidths=largeurs,
                    hAlign="LEFT")
    tableau.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.5, (0, 0, 0)), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    return tableau


def _en_tete(entete: Entete, st: dict) -> list:
    elements = [pdf._paragraphe(TITRE_DOCUMENT, st["titre"]), pdf._paragraphe(entete.intitule, st["intitule"])]
    elements.append(pdf._paragraphe(
        f"du {affichage.date_courte(entete.date_debut)} au {affichage.date_courte(entete.date_fin)}", st["normal"]))
    if entete.nom_formateur:
        elements.append(pdf._paragraphe(LIBELLE_ANIME_PAR + entete.nom_formateur, st["normal"]))
    if entete.organisme:
        elements.append(pdf._paragraphe(entete.organisme, st["normal"]))
    return elements


def _titre_de_question(question) -> str:
    return f"{question.lettre}. {question.libelle}" if question.lettre else question.libelle


def _blocs(st: dict, contenu_question) -> list:
    """Blocs et questions dans l'ordre de `QUESTIONNAIRE_V1` ; un libellé égal au titre du bloc n'est pas répété."""
    elements: list = []
    for bloc in evaluation.QUESTIONNAIRE_V1:
        elements.append(pdf._paragraphe(bloc.titre, st["bloc"]))
        for question in bloc.questions:
            titre = [] if question.libelle == bloc.titre else [pdf._paragraphe(_titre_de_question(question),
                                                                               st["question"])]
            elements += contenu_question(question, titre)
    return elements


def _synthese(synthese: evaluation.Synthese, st: dict) -> list:
    elements: list = [pdf._paragraphe(TITRE_SYNTHESE, st["section"]),
                      pdf._paragraphe(f"Nombre de réponses : {synthese.nombre_reponses}", st["normal"])]
    if synthese.nombre_reponses < evaluation.SEUIL_PETIT_EFFECTIF:
        elements.append(pdf._paragraphe(evaluation.MESSAGE_PETIT_EFFECTIF, st["bandeau"]))

    def contenu(question, titre):
        if not question.choix:
            textes = synthese.textes[question.code]
            if not textes:
                return [*titre, pdf._paragraphe(AUCUN_TEXTE, st["texte"])]
            return [*titre, *(e for texte in textes for e in _texte_libre(texte, st["texte"], "• "))]
        resultat = synthese.questions[question.code]
        lignes = [(choix.libelle, str(resultat.repartition[choix.valeur])) for choix in question.choix]
        lignes.append((SANS_REPONSE, str(resultat.sans_reponse)))
        groupe = [*titre, _tableau(lignes, [70 * mm, 20 * mm], st["petit"])]
        if resultat.taux_satisfaction is not None:
            moyenne = f"{resultat.moyenne:.1f}".replace(".", ",")
            groupe.append(pdf._paragraphe(
                f"Taux de satisfaction : {resultat.taux_satisfaction:.0%} des réponses exprimées "
                f"({resultat.exprimees}) ; moyenne indicative : {moyenne} sur 5", st["petit"]))
        return [KeepTogether(groupe)]

    return elements + _blocs(st, contenu)


def _fiche(reponse: ReponseEnregistree, rang: int, total: int, st: dict) -> list:
    def contenu(question, titre):
        valeur = getattr(reponse, question.code)
        if not question.choix:
            corps = _texte_libre(valeur, st["texte"]) if valeur else [pdf._paragraphe(SANS_REPONSE, st["texte"])]
            return [*titre, *corps]
        libelles = {choix.valeur: choix.libelle for choix in question.choix}
        libelle = SANS_REPONSE if valeur is None else libelles[str(valeur)]
        return [KeepTogether([*titre, pdf._paragraphe(libelle, st["texte"])])]

    return [pdf._paragraphe(f"Fiche {rang} sur {total}", st["section"]), *_blocs(st, contenu)]


def construire(entete: Entete, synthese: evaluation.Synthese, reponses: list[ReponseEnregistree],
               maintenant: datetime) -> bytes:
    """A4 portrait : en-tête et synthèse, puis une fiche par réponse, chacune sur une nouvelle page, dans l'ordre reçu."""
    if len(reponses) > MAX_REPONSES_EXPORT:
        raise ValueError("Trop de réponses pour un export.")
    pdf._enregistrer_police()
    st = _styles()
    paris = maintenant.astimezone(horloge.FUSEAU)
    edite_le = f"édité le {paris.strftime('%d/%m/%Y')} à {affichage.heure(paris)} (heure de Paris)"
    sortie = io.BytesIO()
    document = SimpleDocTemplate(
        sortie,
        pagesize=A4,
        leftMargin=pdf.MARGE,
        rightMargin=pdf.MARGE,
        topMargin=pdf.MARGE,
        bottomMargin=pdf.MARGE,
        title=TITRE_DOCUMENT,
        author="",
        subject="",
        creator="",
        producer="",
        keywords="",
        invariant=1,  # dates et /ID fixes (F11)
    )
    elements: list = [pdf._Marqueur(TITRE_DOCUMENT), *_en_tete(entete, st), *_synthese(synthese, st)]
    for rang, reponse in enumerate(reponses, start=1):
        elements += [PageBreak(), *_fiche(reponse, rang, len(reponses), st)]
    document.build(elements, canvasmaker=pdf._fabrique_canvas(edite_le))
    return sortie.getvalue()
