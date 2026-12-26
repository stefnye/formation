"""Construction du PDF des résultats d'évaluation (M26, M27, M29, M40, M42, M47).

Le contenu est lu par `pypdf`. `hygiene_sortie` est active (`tests/services/conftest.py`).
"""

import builtins
import io
import re
import socket
import urllib.request
from datetime import datetime, timezone

import pytest
from PIL import Image
from pypdf import PdfReader

from app.modeles.evaluations import ReponseEnregistree
from app.services import evaluation, pdf, pdf_evaluation
from app.services.evaluation import QUESTIONNAIRE_V1, synthese
from tests.conftest import (
    FORMATION_JOURNAL_TEST,
    NOM_FORMATEUR_ENTETE_TEST,
    ORGANISME_ENTETE_TEST,
    PRECISION_TEST,
    REMARQUE_TEST,
)

MAINTENANT = datetime(2027, 1, 20, 9, 0, tzinfo=timezone.utc)  # 10:00 à Paris
NOTES = [f"note_{lettre}" for lettre in "abcdefghij"]
QUESTIONS = {q.code: q for q in evaluation.QUESTIONS}


def reponse(numero=1, **valeurs) -> ReponseEnregistree:
    base = dict(suite=None, suite_precision="", satisfaction=None, remarques="", **dict.fromkeys(NOTES))
    base.update(valeurs)
    return ReponseEnregistree(id=bytes([numero % 256, *range(0xA0, 0xAF)]), **base)


def entete(intitule=FORMATION_JOURNAL_TEST, nom=NOM_FORMATEUR_ENTETE_TEST, organisme=ORGANISME_ENTETE_TEST):
    return pdf_evaluation.Entete(intitule, "2027-01-11", "2027-01-15", nom, organisme)


def construire(reponses, ent=None, maintenant=MAINTENANT) -> bytes:
    return pdf_evaluation.construire(ent or entete(), synthese(reponses), reponses, maintenant)


def lecteur(octets: bytes) -> PdfReader:
    return PdfReader(io.BytesIO(octets))


def pages(octets: bytes) -> list[str]:
    return [" ".join(page.extract_text().split()) for page in lecteur(octets).pages]


def texte(octets: bytes) -> str:
    return " ".join(pages(octets))


def serre(chaine: str) -> str:
    """Sans aucun blanc : un texte replié en plusieurs lignes reste comparable."""
    return "".join(chaine.split())


def libelle(code, valeur):
    return {c.valeur: c.libelle for c in QUESTIONS[code].choix}[valeur]


def fiches(octets: bytes, nombre: int) -> list[str]:
    """Le texte de chaque fiche (les fiches courtes tiennent sur une page chacune, les dernières)."""
    liste = pages(octets)[-nombre:]
    for rang, page in enumerate(liste, start=1):
        assert f"Fiche {rang} sur {nombre}" in page
    return liste


# --- contenu ------------------------------------------------------------------------------------


def trois_reponses():
    return [
        reponse(1, suite="oui", suite_precision="Zeta précision", satisfaction=5, note_a=5, note_h=0, note_i=4,
                remarques="Beta remarque"),
        reponse(2, suite="non", suite_precision="alpha précision", satisfaction=3, note_a=4, note_h=2),
        reponse(3, satisfaction=4, note_a=3, remarques="Alpha remarque"),
    ]


def test_en_tete():
    premiere = pages(construire(trois_reponses()))[0]
    for attendu in (pdf_evaluation.TITRE_DOCUMENT, FORMATION_JOURNAL_TEST, "du 11/01/2027 au 15/01/2027",
                    "Animé par : " + NOM_FORMATEUR_ENTETE_TEST, ORGANISME_ENTETE_TEST):
        assert attendu in premiere


def test_en_tete_sans_nom_ni_organisme():
    t = texte(construire(trois_reponses(), entete(nom="", organisme="")))
    assert pdf_evaluation.LIBELLE_ANIME_PAR.strip() not in t


def synthese_seule(octets: bytes, nombre_fiches: int) -> str:
    return " ".join(pages(octets)[:-nombre_fiches])


def test_synthese_dans_l_ordre_du_questionnaire():
    t = serre(synthese_seule(construire(trois_reponses()), 3))
    position = 0
    for bloc in QUESTIONNAIRE_V1:
        position = t.index(serre(bloc.titre), position)
        for q in bloc.questions:
            if q.libelle != bloc.titre:
                position = t.index(serre(q.libelle), position)


def test_libelle_egal_au_titre_du_bloc_imprime_une_seule_fois():
    """« Remarques et suggestions » : titre du bloc et libellé identiques, une fois par partie."""
    octets = construire(trois_reponses())
    titre = QUESTIONNAIRE_V1[-1].titre
    assert synthese_seule(octets, 3).count(titre) == 1
    for fiche in fiches(octets, 3):
        assert fiche.count(titre) == 1


def test_synthese_repartition_taux_et_moyenne():
    t = synthese_seule(construire(trois_reponses()), 3)
    s = synthese(trois_reponses())
    assert "Nombre de réponses : 3" in t
    # satisfaction : un 3, un 4, un 5 -> taux 2/3, moyenne 4,0
    assert s.questions["satisfaction"].exprimees == 3
    assert "Taux de satisfaction : 67% des réponses exprimées (3) ; moyenne indicative : 4,0 sur 5" in t.replace(" %", "%")
    bloc = t[t.index(QUESTIONS["satisfaction"].libelle) : t.index(QUESTIONNAIRE_V1[2].titre)]
    for choix, effectif in zip(QUESTIONS["satisfaction"].choix, (0, 0, 1, 1, 1), strict=True):
        assert f"{choix.libelle} {effectif}" in bloc
    assert f"{pdf_evaluation.SANS_REPONSE} 0" in bloc
    # H : « Sans objet » compté à part, hors taux et moyenne
    bloc_h = t[t.index(QUESTIONS["note_h"].libelle) : t.index(QUESTIONS["note_i"].libelle)]
    assert f"{libelle('note_h', '0')} 1" in bloc_h and f"{pdf_evaluation.SANS_REPONSE} 1" in bloc_h
    assert "exprimées (1) ; moyenne indicative : 2,0 sur 5" in bloc_h
    # aucune réponse exprimée : ni taux ni moyenne
    bloc_j = t[t.index(QUESTIONS["note_j"].libelle) : t.index(QUESTIONNAIRE_V1[-1].titre)]
    assert "Taux" not in bloc_j


def test_synthese_textes_dans_l_ordre_rendu_par_synthese():
    t = synthese_seule(construire(trois_reponses()), 3)
    assert t.index("Alpha remarque") < t.index("Beta remarque")
    assert t.index("alpha précision") < t.index("Zeta précision")


def test_synthese_sans_texte():
    t = synthese_seule(construire([reponse(1, satisfaction=2)]), 1)
    assert t.count(pdf_evaluation.AUCUN_TEXTE) == 2


def test_fiches_une_par_reponse_dans_l_ordre_recu():
    f = fiches(construire(trois_reponses()), 3)
    assert "Zeta précision" in f[0] and "Beta remarque" in f[0]
    assert "alpha précision" in f[1] and "remarque" not in f[1]
    assert "Alpha remarque" in f[2] and "précision" not in f[2]


def test_fiches_portent_les_libelles_des_choix():
    f = fiches(construire(trois_reponses()), 3)
    premiere = serre(f[0])
    for attendu in (QUESTIONS["suite"].libelle + libelle("suite", "oui"),
                    QUESTIONS["satisfaction"].libelle + libelle("satisfaction", "5"),
                    QUESTIONS["note_h"].libelle + libelle("note_h", "0"),
                    QUESTIONS["note_b"].libelle + pdf_evaluation.SANS_REPONSE):
        assert serre(attendu) in premiere
    assert serre(QUESTIONS["note_a"].libelle + libelle("note_a", "4")) in serre(f[1])


def test_aucune_reponse():
    octets = construire([])
    assert len(lecteur(octets).pages) >= 1
    assert "Nombre de réponses : 0" in texte(octets) and "Fiche" not in texte(octets)


@pytest.mark.parametrize("nombre, attendu", [(0, True), (1, True), (2, True), (3, False), (4, False)])
def test_bandeau_petit_effectif(nombre, attendu):
    t = texte(construire([reponse(i, satisfaction=4) for i in range(nombre)]))
    assert (serre(evaluation.MESSAGE_PETIT_EFFECTIF) in serre(t)) is attendu


def test_ni_date_ni_heure_ni_identifiant_sur_les_fiches():
    reponses = trois_reponses()
    octets = construire(reponses)
    t = texte(octets)
    assert set(re.findall(r"\d{2}/\d{2}/\d{4}", t)) == {"11/01/2027", "15/01/2027", "20/01/2027"}
    for page in fiches(octets, 3):
        assert re.findall(r"\d{2}/\d{2}/\d{4}", page) == ["20/01/2027"]  # la date d'édition, en pied de page
        assert re.findall(r"\d{2}:\d{2}", page) == ["10:00"]
    for r in reponses:
        for forme in (r.id.hex(), r.id.hex().upper(), r.id.hex()[:8], repr(r.id), r.id.decode("latin-1")):
            assert forme not in t
            assert forme.encode("utf-8") not in octets
        assert r.id not in octets


def test_pied_de_page_numerote_et_date_d_edition():
    liste = pages(construire(trois_reponses()))
    for rang, page in enumerate(liste, start=1):
        assert f"page {rang} / {len(liste)} — édité le 20/01/2027 à 10:00 (heure de Paris)" in page


def test_format_a4_portrait():
    for page in lecteur(construire(trois_reponses())).pages:
        assert (round(float(page.mediabox.width)), round(float(page.mediabox.height))) == (595, 842)


def test_lignes_d_un_texte_libre_conservees():
    octets = construire([reponse(1, remarques="premiere ligne\n\n\n\nseconde ligne")])
    (fiche,) = fiches(octets, 1)
    assert "premiere ligne seconde ligne" in fiche
    hauteurs = {}
    lecteur(octets).pages[-1].extract_text(
        visitor_text=lambda t, cm, tm, police, taille: hauteurs.__setitem__(t.strip(), cm[5] + tm[5]))
    assert hauteurs["premiere ligne"] - hauteurs["seconde ligne"] > 10  # deux lignes distinctes


def test_texte_long_reparti_sur_plusieurs_pages():
    long = (REMARQUE_TEST + " ") * 36
    octets = construire([reponse(1, remarques=long[:2000], suite="oui", suite_precision=long[:500])])
    assert serre(long[:2000]) in serre(re.sub(r"Évaluation de la formation — page \d+ / \d+ — .*?\(heure de Paris\)",
                                              "", texte(octets)))


# --- M26, M27, M40 ------------------------------------------------------------------------------


def charges(chemin) -> list[str]:
    return [f'<img src="{chemin}"/>', '<a href="https://evil.example/">x</a>', "<b>X", "</para>", "&amp; \" '"]


@pytest.fixture
def png_existant(tmp_path):
    chemin = tmp_path / "a.png"
    Image.new("RGB", (10, 10), (255, 0, 0)).save(chemin)
    return chemin


@pytest.mark.parametrize("rang", range(5))
@pytest.mark.parametrize("champ", ["remarques", "suite_precision", "intitule", "nom", "organisme"])
def test_balisage_imprime_litteralement(monkeypatch, png_existant, champ, rang):
    charge = charges(png_existant)[rang]
    ouverts: list[str] = []
    origine = builtins.open

    def espion(fichier, *args, **kwargs):
        ouverts.append(str(fichier))
        return origine(fichier, *args, **kwargs)

    valeurs = {"intitule": FORMATION_JOURNAL_TEST, "nom": NOM_FORMATEUR_ENTETE_TEST, "organisme": ORGANISME_ENTETE_TEST}
    champs = {"suite": "oui"}
    if champ in valeurs:
        valeurs[champ] = charge
    else:
        champs[champ] = f"{REMARQUE_TEST} {charge}"
    monkeypatch.setattr(builtins, "open", espion)
    octets = construire([reponse(1, **champs)], entete(**valeurs))
    monkeypatch.undo()
    assert str(png_existant) not in ouverts
    assert serre(charge) in serre(texte(octets))
    assert b"/Subtype /Image" not in octets
    for interdit in (rb"/URI", rb"/Annots", rb"/OpenAction", rb"/Launch", rb"/EmbeddedFile"):
        assert interdit not in octets


def test_aucun_acces_reseau_ni_ressource_active(monkeypatch):
    def interdit(*args, **kwargs):
        raise AssertionError("accès réseau")

    monkeypatch.setattr(socket.socket, "connect", interdit)
    monkeypatch.setattr(urllib.request, "urlopen", interdit)
    octets = construire([reponse(1, remarques=f"{REMARQUE_TEST} http://evil.example/x.png")])
    for motif in (rb"/URI", rb"/JavaScript", rb"/JS(?![A-Za-z])", rb"/OpenAction", rb"/AA(?![A-Za-z0-9+])", rb"/Launch",
                  rb"/EmbeddedFile", rb"/Annots", rb"/XFA", rb"/Subtype /Image"):
        assert re.search(motif, octets) is None, motif
    assert octets.count(b"/FontFile2") == 1 and re.search(rb"/BaseFont /[A-Z]{6}\+DejaVuSans", octets)
    for page in lecteur(octets).pages:
        polices: set[str] = set()
        page.extract_text(visitor_text=lambda t, cm, tm, police, taille, p=polices: p.add(str(police["/BaseFont"]))
                          if t.strip() and police else None)
        assert polices and all("DejaVuSans" in p for p in polices)


def test_texte_passe_par_paragraphe_de_pdf(monkeypatch):
    """Tout texte libre et tout en-tête entrent par `pdf._paragraphe` (seul point d'échappement)."""
    vus: list[str] = []
    origine = pdf._paragraphe

    def espion(t, style):
        vus.append(t)
        return origine(t, style)

    monkeypatch.setattr(pdf, "_paragraphe", espion)
    construire([reponse(1, remarques=REMARQUE_TEST, suite="oui", suite_precision=PRECISION_TEST)])
    for attendu in (REMARQUE_TEST, PRECISION_TEST, FORMATION_JOURNAL_TEST, ORGANISME_ENTETE_TEST):
        assert any(attendu in v for v in vus), attendu


# --- M29, M47 -----------------------------------------------------------------------------------


def test_metadonnees_exactes():
    metadonnees = lecteur(construire(trois_reponses())).metadata
    assert dict(metadonnees) == {
        "/Title": "Évaluation de la formation",
        "/Author": "",
        "/Subject": "",
        "/Creator": "",
        "/Producer": "",
        "/Keywords": "",
        "/CreationDate": "D:20000101000000+00'00'",
        "/ModDate": "D:20000101000000+00'00'",
        "/Trapped": "/False",
    }


def test_octets_identiques_a_horloge_figee():
    premier = construire(trois_reponses())
    assert construire(trois_reponses()) == premier
    plus_tard = construire(trois_reponses(), maintenant=datetime(2027, 1, 21, 9, 0, tzinfo=timezone.utc))
    assert plus_tard != premier  # seule l'horloge reçue entre dans le document


def test_repr_de_l_en_tete_masque_les_donnees():
    r = repr(entete())
    assert FORMATION_JOURNAL_TEST not in r and NOM_FORMATEUR_ENTETE_TEST not in r


# --- M42 : bornes -------------------------------------------------------------------------------


def test_valeurs_des_bornes():
    assert pdf_evaluation.MAX_REPONSES_EXPORT == 200
    assert pdf_evaluation.MAX_LIGNES_TEXTE == 30


def test_borne_des_reponses_sans_remplacement():
    reponses = [reponse(i, satisfaction=4) for i in range(201)]
    with pytest.raises(ValueError, match="Trop de réponses"):
        construire(reponses)
    octets = construire(reponses[:200])
    assert "Fiche 200 sur 200" in texte(octets)


def test_nombre_de_paragraphes_borne_par_texte_sans_remplacement(monkeypatch):
    """2 000 caractères en 1 000 lignes : 30 paragraphes au plus par impression, aucun texte perdu."""
    mots = [f"m{i}" for i in range(400)]
    long = "\n".join(mots)
    assert len(long) <= evaluation.LONGUEUR_REMARQUES
    lignes = pdf_evaluation._lignes_de_texte(long)
    assert len(lignes) == 30 and " ".join(lignes).split() == mots
    appels: list[str] = []
    origine = pdf._paragraphe
    monkeypatch.setattr(pdf, "_paragraphe", lambda t, style: appels.append(t) or origine(t, style))
    octets = construire([reponse(1, remarques=long)])
    assert sum(1 for a in appels if re.match(r"(• )?m\d", a)) == 2 * 30  # synthèse puis fiche
    assert serre(mots[-1]) in serre(texte(octets))


@pytest.mark.parametrize("source, lignes", [
    ("a", ["a"]),
    ("a\n\n\n\nb", ["a", "", "b"]),
    ("\n\na\n \n\t\nb", ["a", "", "b"]),
    ("\n".join("x" * 30), ["x"] * 30),
])
def test_lignes_de_texte(source, lignes):
    assert pdf_evaluation._lignes_de_texte(source) == lignes
