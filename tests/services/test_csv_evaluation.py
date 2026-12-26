"""Export CSV des réponses d'évaluation (M39, M40, M47). `hygiene_sortie` : `tests/services/conftest.py`."""

import csv
import io

import pytest

from app.modeles.evaluations import ReponseEnregistree
from app.services import csv_evaluation, evaluation, pdf_evaluation
from app.services.evaluation import QUESTIONNAIRE_V1
from tests.conftest import PRECISION_TEST, REMARQUE_TEST

NOTES = [f"note_{lettre}" for lettre in "abcdefghij"]
QUESTIONS = [q for bloc in QUESTIONNAIRE_V1 for q in bloc.questions]
CODES = [q.code for q in QUESTIONS]
IDENTIFIANT = bytes(range(0xB0, 0xC0))


def reponse(**valeurs) -> ReponseEnregistree:
    base = dict(suite=None, suite_precision="", satisfaction=None, remarques="", **dict.fromkeys(NOTES))
    base.update(valeurs)
    return ReponseEnregistree(id=IDENTIFIANT, **base)


def relire(octets: bytes) -> list[list[str]]:
    return list(csv.reader(io.StringIO(octets.decode("utf-8-sig"), newline=""), delimiter=";"))


def ligne(**valeurs) -> dict[str, str]:
    entete, valeur = relire(csv_evaluation.construire([reponse(**valeurs)]))
    return dict(zip(CODES, valeur, strict=True))


def libelle(code, valeur):
    return next(c.libelle for q in QUESTIONS if q.code == code for c in q.choix if c.valeur == valeur)


def test_bom_point_virgule_guillemets_et_fins_de_ligne():
    octets = csv_evaluation.construire([reponse(satisfaction=4, note_a=5)])
    assert octets.startswith(b"\xef\xbb\xbf") and not octets[3:].startswith(b"\xef\xbb\xbf")
    contenu = octets[3:].decode("utf-8")
    assert contenu.endswith('"\r\n') and contenu.count("\r\n") == 2
    for partie in contenu[:-2].split("\r\n"):
        champs = partie.split(";")
        assert len(champs) == len(CODES)
        assert all(c.startswith('"') and c.endswith('"') for c in champs)


def test_en_tete_exact():
    (entete,) = relire(csv_evaluation.construire([]))
    assert entete == [f"{q.lettre} {q.libelle}" if q.lettre else q.libelle for q in QUESTIONS]
    assert len(entete) == len(ReponseEnregistree.__dataclass_fields__) - 1  # toutes les colonnes sauf `id`


def test_valeurs_des_cellules():
    v = ligne(suite="oui", suite_precision=PRECISION_TEST, satisfaction=2, note_a=1, note_h=0, note_i=5,
              remarques=REMARQUE_TEST)
    assert v["suite"] == libelle("suite", "oui")
    assert v["suite_precision"] == PRECISION_TEST
    assert v["satisfaction"] == "2" and v["note_a"] == "1" and v["note_i"] == "5"
    assert v["note_h"] == libelle("note_h", "0")
    assert v["note_b"] == "" and v["note_j"] == ""
    assert v["remarques"] == REMARQUE_TEST
    assert ligne(suite="non")["suite"] == libelle("suite", "non")


def test_sans_reponse_vide():
    assert set(ligne(remarques="x").values()) == {"", "x"}


def test_une_ligne_par_reponse_dans_l_ordre_recu():
    lignes = relire(csv_evaluation.construire([reponse(remarques="zz"), reponse(remarques="aa")]))
    assert [x[-1] for x in lignes[1:]] == ["zz", "aa"]


@pytest.mark.parametrize("prefixe", ["=", "+", "-", "@", "\t", "\r"])
@pytest.mark.parametrize("code", ["suite_precision", "remarques"])
def test_formule_neutralisee(prefixe, code):
    texte = f"{prefixe}1+1 {REMARQUE_TEST}"
    assert ligne(suite="oui", **{code: texte})[code] == "'" + texte


@pytest.mark.parametrize("texte", ["Très bien", "1 = 1", "a-b", " =1", "l'@dresse", "\n=1", REMARQUE_TEST])
def test_texte_sans_prefixe_inchange(texte):
    assert ligne(remarques=texte)["remarques"] == texte


def test_formule_de_tableur_complete():
    charge = '=HYPERLINK("https://evil.example/";"cliquez")'
    assert ligne(remarques=charge)["remarques"] == "'" + charge


def test_guillemets_separateurs_et_sauts_de_ligne_relus_a_l_identique():
    texte = f'{REMARQUE_TEST} "entre guillemets" ; point-virgule\nnouvelle ligne\r\nautre, "fin"'
    lignes = relire(csv_evaluation.construire([reponse(remarques=texte)]))
    assert len(lignes) == 2 and lignes[1][-1] == texte


def test_aucun_identifiant_ni_date_ni_nom():
    octets = csv_evaluation.construire([reponse(satisfaction=4, remarques=REMARQUE_TEST)])
    assert IDENTIFIANT not in octets
    contenu = octets.decode("utf-8-sig")
    for forme in (IDENTIFIANT.hex(), IDENTIFIANT.hex().upper(), repr(IDENTIFIANT), IDENTIFIANT.decode("latin-1")):
        assert forme not in contenu
    entete = relire(octets)[0]
    assert len(entete) == len(CODES)
    assert [e for e in entete if e.lower() in ("date", "nom", "prénom", "id", "identifiant")] == []


def test_determinisme():
    reponses = [reponse(satisfaction=4)]
    assert csv_evaluation.construire(reponses) == csv_evaluation.construire(reponses)


def test_questionnaire_lu_a_la_source(monkeypatch):
    """Les libellés viennent de `QUESTIONNAIRE_V1` : un libellé changé change l'export."""
    questions = tuple(evaluation.Question(q.code, q.libelle + " X", q.choix, lettre=q.lettre) for q in evaluation.QUESTIONS)
    monkeypatch.setattr(evaluation, "QUESTIONS", questions)
    (entete,) = relire(csv_evaluation.construire([]))
    assert all(e.endswith(" X") for e in entete)


# --- M42 : borne commune aux deux exports ----------------------------------------------------------


def test_borne_sans_remplacement():
    assert pdf_evaluation.MAX_REPONSES_EXPORT == 200
    assert len(relire(csv_evaluation.construire([reponse(satisfaction=4)] * 200))) == 201
    with pytest.raises(ValueError):
        csv_evaluation.construire([reponse(satisfaction=4)] * 201)


def test_borne_lue_dans_pdf_evaluation(monkeypatch):
    """Une seule constante pour les deux exports."""
    monkeypatch.setattr(pdf_evaluation, "MAX_REPONSES_EXPORT", 1)
    assert csv_evaluation.construire([reponse(satisfaction=4)])
    with pytest.raises(ValueError):
        csv_evaluation.construire([reponse(satisfaction=4)] * 2)
