"""Construction des feuilles d'émargement en PDF (conception 6.2, 13.1 F1 à F11, F18, F21 ; menaces M26 à M29).

Module pur : aucun accès base, aucun accès réseau, aucune lecture de fichier hors la police du paquet.
La route assemble les données (modèles, `affichage`) et appelle `construire`, point d'entrée unique.

Règles de sécurité :
- tout texte variable (formation, nom, prénom, formateur, organisme) entre dans un `Paragraph` par
  `_paragraphe` seulement (échappement du mini-balisage) ; une garde AST le vérifie ;
- les images ne viennent que de la mémoire (`io.BytesIO`) ; aucun réglage global de `rl_config` ;
- seul journal : « Signature illisible à l'export », sans identifiant.
"""

from __future__ import annotations

import io
import logging
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from xml.sax.saxutils import escape

from PIL import Image as ImagePIL
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import (
    Flowable,
    Image,
    KeepTogether,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app import horloge
from app.services import affichage, signatures

journal = logging.getLogger("emargement.pdf")

MAX_LIGNES_EXPORT = 5000  # candidats x demi-journées ; contrôlé par la route avant toute lecture de signature (F14)
ORIENTATION = "portrait"  # provisoire (Q26) : « portrait » ou « paysage »
EMPREINTE_POLICE = "7da195a74c55bef988d0d48f9508bd5d849425c1770dba5d7bfc6ce9ed848954"  # DejaVuSans.ttf 2.37 (F2)
FICHIER_POLICE = Path(__file__).resolve().parent.parent / "polices" / "DejaVuSans.ttf"
POLICE = "DejaVuSans"

TITRE_DOCUMENT = "Feuille d'émargement"
MARGE = 12 * mm
# Colonnes (F3) : nom, prénom, date et heure de signature, mode, signature (somme : 186 mm = A4 portrait - 2 marges).
LARGEURS_MM = (45, 40, 30, 17, 54)
HAUTEUR_LIGNE = 20 * mm
MARGE_CELLULE = 3  # points, de chaque côté (la date « 11/01/2027 à 09:07 » tient sur une ligne à 7,5 pt)
LARGEUR_IMAGE = 52.5 * mm  # rapport 3:1 du canvas (600 x 200), dans une colonne de 54 mm sans marge intérieure
HAUTEUR_IMAGE = 17.5 * mm
CASE_FORMATEUR = (70 * mm, 25 * mm)

LEGENDE = (
    "QR : signature tracée par le candidat sur son appareil pendant l'ouverture du QR. "
    "Assisté : signature tracée par le candidat lui-même sur l'appareil du formateur ; "
    "la date et l'heure indiquées sont celles de la signature réelle."
)
SIGNATURE_ILLISIBLE = "Signature illisible"
MODES = {"qr": "QR", "assiste": "Assisté"}


@dataclass(frozen=True)
class Entete:
    """Paramètres de l'en-tête (table `parametres`) ; chaînes vides permises."""

    nom_formateur: str = field(repr=False)
    organisme: str
    case_signature_formateur: bool


@dataclass(frozen=True)
class LigneCandidat:
    """Un candidat sur une feuille. Absent : `signe_le`, `mode` et `signature_png` valent `None`."""

    id: int
    nom: str = field(repr=False)
    prenom: str = field(repr=False)
    signe_le: int | None = None  # horodatage Unix UTC de la signature réelle
    mode: str | None = None  # « qr » ou « assiste »
    signature_png: bytes | None = field(default=None, repr=False)


@dataclass(frozen=True)
class Feuille:
    """Une demi-journée ; dates au format ISO (`AAAA-MM-JJ`), `creneau` en code (`matin`, `apres_midi`)."""

    intitule: str = field(repr=False)
    date_debut_formation: str
    date_fin_formation: str
    date: str
    creneau: str
    heure_debut: str
    lignes: list[LigneCandidat] = field(repr=False)


_police_enregistree = False


def _enregistrer_police() -> None:
    global _police_enregistree
    if not _police_enregistree:
        pdfmetrics.registerFont(TTFont(POLICE, str(FICHIER_POLICE)))
        _police_enregistree = True


def _style(nom: str, taille: float, **options) -> ParagraphStyle:
    return ParagraphStyle(nom, fontName=POLICE, fontSize=taille, leading=taille * 1.25, **options)


def _assainir(texte: str) -> str:
    """Remplace les caractères de contrôle et les moitiés de paire de substitution (aucune levée sur un texte)."""
    return "".join(" " if unicodedata.category(c) in ("Cc", "Cs") else c for c in texte)


def _paragraphe(texte: str, style: ParagraphStyle) -> Paragraph:
    """Seul point d'entrée vers `Paragraph` dans `app/` (F9) : le texte est échappé, jamais interprété."""
    return Paragraph(escape(_assainir(texte)), style)


class _Marqueur(Flowable):
    """Flowable sans dimension : fixe le texte du pied de page des pages qui suivent (jusqu'au prochain marqueur)."""

    def __init__(self, pied: str) -> None:
        super().__init__()
        self.pied = pied

    def wrap(self, largeur, hauteur):
        return (0, 0)

    def draw(self):
        self.canv._pied_courant = self.pied


def _fabrique_canvas(edite_le: str):
    """Canvas à deux passes (F7) : « page N / T » compté sur tout le document, horodatage d'édition."""

    class _CanvasNumerote(Canvas):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._etats: list[dict] = []
            self._pied_courant = ""

        def showPage(self):
            self._etats.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            total = len(self._etats)
            for numero, etat in enumerate(self._etats, start=1):
                self.__dict__.update(etat)
                self.setFont(POLICE, 7.5)
                self.drawCentredString(
                    self._pagesize[0] / 2,
                    6 * mm,
                    f"{etat['_pied_courant']} — page {numero} / {total} — {edite_le}",
                )
                super().showPage()
            super().save()

    return _CanvasNumerote


def _png_pour_pdf(octets: bytes | None) -> bytes | None:
    """PNG stocké -> PNG neuf en niveaux de gris sans transparence (F10), ou `None` si illisible.

    Format, taille exacte et mode sont contrôlés sur l'en-tête, avant tout `load()`.
    """
    if not octets:
        return None
    try:
        image = ImagePIL.open(io.BytesIO(octets), formats=["PNG"])
        if image.format != "PNG" or image.size != (signatures.LARGEUR, signatures.HAUTEUR) or image.mode != "LA":
            return None
        image.load()
        gris, alpha = image.split()
        fond = ImagePIL.new("L", image.size, 255)
        fond.paste(gris, mask=alpha)
        sortie = io.BytesIO()
        fond.save(sortie, format="PNG", optimize=True)
        return sortie.getvalue()
    except Exception:  # noqa: BLE001 - tout PNG que Pillow ne lit pas sainement est « illisible »
        return None


def _cellule_signature(ligne: LigneCandidat, style: ParagraphStyle):
    if ligne.signe_le is None:
        return ""
    neuf = _png_pour_pdf(ligne.signature_png)
    if neuf is None:
        journal.warning("Signature illisible à l'export")
        return _paragraphe(SIGNATURE_ILLISIBLE, style)
    return Image(io.BytesIO(neuf), width=LARGEUR_IMAGE, height=HAUTEUR_IMAGE)


def _largeurs_colonnes(largeur_utile: float) -> list[float]:
    total = sum(LARGEURS_MM)
    return [largeur_utile * v / total for v in LARGEURS_MM]


def _tableau(feuille: Feuille, largeur_utile: float) -> Table:
    colonnes = _largeurs_colonnes(largeur_utile)
    st_nom = _style("nom", 9)
    st_petit = _style("petit", 7.5)
    st_titre = _style("titre_colonne", 8)
    entetes = ["Nom", "Prénom", "Date et heure de signature", "Mode", "Signature"]
    lignes = [[_paragraphe(t, st_titre) for t in entetes]]
    hauteurs: list[float | None] = [None]
    for c in sorted(feuille.lignes, key=affichage.cle_de_tri):  # F4 : présents et absents mêlés
        nom, prenom = _paragraphe(c.nom, st_nom), _paragraphe(c.prenom, st_nom)
        present = c.signe_le is not None
        if present and c.mode not in MODES:
            raise ValueError("Mode d'émargement inconnu.")
        date = _paragraphe(affichage.date_heure(c.signe_le), st_petit) if present else ""
        mode = _paragraphe(MODES[c.mode], st_petit) if present else ""
        lignes.append([nom, prenom, date, mode, _cellule_signature(c, st_petit)])
        # Hauteur : 20 mm au moins, davantage si un nom long se replie (aucun chevauchement).
        besoin = max(nom.wrap(colonnes[0] - 2 * MARGE_CELLULE, 10_000)[1], prenom.wrap(colonnes[1] - 2 * MARGE_CELLULE, 10_000)[1]) + 12
        hauteurs.append(max(HAUTEUR_LIGNE, besoin))
    tableau = Table(lignes, colWidths=colonnes, rowHeights=hauteurs, repeatRows=1)
    tableau.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.5, (0, 0, 0)),
                ("BACKGROUND", (0, 0), (-1, 0), (0.9, 0.9, 0.9)),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("FONTNAME", (0, 0), (-1, -1), POLICE),
                ("LEFTPADDING", (0, 0), (-1, -1), MARGE_CELLULE),
                ("RIGHTPADDING", (0, 0), (-1, -1), MARGE_CELLULE),
                ("LEFTPADDING", (4, 1), (4, -1), 0),  # colonne des signatures : l'image occupe la cellule
                ("RIGHTPADDING", (4, 1), (4, -1), 0),
                ("ALIGN", (4, 1), (4, -1), "CENTER"),
            ]
        )
    )
    return tableau


def _en_tete(entete: Entete, feuille: Feuille) -> list:
    elements = []
    if entete.organisme:
        elements.append(_paragraphe(entete.organisme, _style("organisme", 11)))
    if entete.nom_formateur:
        elements.append(_paragraphe(entete.nom_formateur, _style("formateur", 10)))
    elements += [
        Spacer(1, 3 * mm),
        _paragraphe(TITRE_DOCUMENT, _style("titre", 16, spaceAfter=2 * mm)),
        _paragraphe(feuille.intitule, _style("intitule", 12)),
        _paragraphe(
            f"du {affichage.date_courte(feuille.date_debut_formation)} au {affichage.date_courte(feuille.date_fin_formation)}",
            _style("dates", 10),
        ),
        _paragraphe(
            f"{affichage.date_avec_jour(feuille.date)} — {affichage.creneau(feuille.creneau)} — début {feuille.heure_debut}",
            _style("demi_journee", 10, spaceBefore=2 * mm, spaceAfter=4 * mm),
        ),
    ]
    return elements


def _case_formateur(entete: Entete) -> list:
    case = Table([[""]], colWidths=[CASE_FORMATEUR[0]], rowHeights=[CASE_FORMATEUR[1]], hAlign="LEFT")
    case.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.5, (0, 0, 0))]))
    elements = [_paragraphe("Signature du formateur :", _style("case", 9, spaceAfter=1 * mm)), case]
    if entete.nom_formateur:
        elements.append(_paragraphe(entete.nom_formateur, _style("case_nom", 8, spaceBefore=1 * mm)))
    return elements


def _elements_feuille(entete: Entete, feuille: Feuille, largeur_utile: float) -> list:
    presents = sum(1 for c in feuille.lignes if c.signe_le is not None)
    pied = f"{affichage.date_avec_jour(feuille.date)} {affichage.creneau(feuille.creneau)}"
    elements: list = [_Marqueur(pied), *_en_tete(entete, feuille), _tableau(feuille, largeur_utile)]
    if not feuille.lignes:
        elements.append(_paragraphe("Aucun candidat", _style("vide", 10, spaceBefore=3 * mm)))
    elements.append(_paragraphe(f"Présents : {presents} sur {len(feuille.lignes)}", _style("synthese", 9, spaceBefore=3 * mm)))
    fin = [Spacer(1, 3 * mm), _paragraphe(LEGENDE, _style("legende", 8))]
    if entete.case_signature_formateur:
        fin += [Spacer(1, 4 * mm), *_case_formateur(entete)]
    elements.append(KeepTogether(fin))
    return elements


def construire(entete: Entete, feuilles: list[Feuille], maintenant: datetime) -> bytes:
    """Octets du PDF : une feuille par demi-journée, chacune sur une nouvelle page, dans l'ordre reçu."""
    if ORIENTATION not in ("portrait", "paysage"):
        raise ValueError("Orientation inconnue.")
    _enregistrer_police()
    taille = A4 if ORIENTATION == "portrait" else landscape(A4)
    paris = maintenant.astimezone(horloge.FUSEAU)
    edite_le = f"édité le {paris.strftime('%d/%m/%Y')} à {affichage.heure(paris)} (heure de Paris)"
    sortie = io.BytesIO()
    document = SimpleDocTemplate(
        sortie,
        pagesize=taille,
        leftMargin=MARGE,
        rightMargin=MARGE,
        topMargin=MARGE,
        bottomMargin=MARGE,
        title=TITRE_DOCUMENT,
        author="",
        subject="",
        creator="",
        producer="",
        keywords="",
        invariant=1,  # dates et /ID fixes (F11)
    )
    elements: list = []
    for rang, feuille in enumerate(feuilles):
        if rang:
            elements.append(PageBreak())
        elements += _elements_feuille(entete, feuille, taille[0] - 2 * MARGE)
    document.build(elements, canvasmaker=_fabrique_canvas(edite_le))
    return sortie.getvalue()
