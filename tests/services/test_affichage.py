import ast
import locale
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.services import affichage as a

SOURCE = Path(a.__file__)


def cand(id, nom, prenom):
    return SimpleNamespace(id=id, nom=nom, prenom=prenom)


def libs(*triplets):
    return a.libelles_publics([cand(*t) for t in triplets])


def test_exemples_de_5_3():
    r = libs((1, "Dupont", "Jean"), (2, "Dupont", "Jacques"))
    assert r == {1: "DUPONT Je.", 2: "DUPONT Ja."}
    r = libs((1, "Dupont", "Jean"), (2, "Dupont", "Jeanne"))
    assert r == {1: "DUPONT Jean", 2: "DUPONT Jeann."}
    r = libs((1, "Dupont", "Jean-Pierre"), (2, "Dupont", "Jean-Paul"))
    assert r == {1: "DUPONT Jean-Pi.", 2: "DUPONT Jean-Pa."}
    assert libs((1, "Martin", "Claire")) == {1: "MARTIN C."}
    assert libs((1, "Martin", "Jean-Pierre")) == {1: "MARTIN J."}


def test_comparaison_sans_accents_ni_casse():
    r = libs((1, "Dupont", "Émile"), (2, "DUPONT", "emma"))
    assert r == {1: "DUPONT Émi.", 2: "DUPONT emm."}
    # Élise / Elisa : seule la dernière lettre diffère
    r = libs((1, "Martin", "Élise"), (2, "Martin", "Elisa"))
    assert r == {1: "MARTIN Élise", 2: "MARTIN Elisa"}
    # Homonymes complets malgré casse et accent, casse saisie conservée
    r = libs((3, "Dupont", "Jéan"), (1, "Dupont", "Jean"), (2, "Dupont", "jean"))
    assert r == {1: "DUPONT Jean (1)", 2: "DUPONT jean (2)", 3: "DUPONT Jéan (3)"}
    assert a.numeros_homonymes([cand(3, "Dupont", "Jéan"), cand(1, "Dupont", "Jean")]) == {1: 1, 3: 2}


def test_nom_accentue_meme_cle():
    r = libs((1, "Éluard", "Paul"), (2, "ELUARD", "Pierre"))
    assert r == {1: "ÉLUARD Pa.", 2: "ELUARD Pi."}


def test_melange_homonymes_et_autre():
    r = libs((1, "Dupont", "Jean"), (2, "Dupont", "Jean"), (3, "Dupont", "Jacques"))
    assert r == {1: "DUPONT Jean (1)", 2: "DUPONT Jean (2)", 3: "DUPONT Ja."}


def test_separateurs_et_cas_limites():
    # k tomberait sur le tiret / l'espace / l'apostrophe : avance d'une position
    r = libs((1, "Dupont", "Jean Marc"), (2, "Dupont", "Jean-Luc"), (3, "Dupont", "Jean'Ann"), (4, "Dupont", "Jeanne"))
    assert r[1] == "DUPONT Jean M."
    assert r[2] == "DUPONT Jean-L."
    assert r[3] == "DUPONT Jean'A."
    assert r[4] == "DUPONT Jeann."
    # prénom d'une lettre : complet, sans point
    assert libs((1, "Dupont", "A"), (2, "Dupont", "Alain")) == {1: "DUPONT A", 2: "DUPONT Al."}
    # k >= longueur : prénom complet sans point
    assert libs((1, "Dupont", "Jean"), (2, "Dupont", "Jeanne"))[1] == "DUPONT Jean"
    # prénom plus court que k comparé en entier
    assert libs((1, "Dupont", "Jo"), (2, "Dupont", "Joseph")) == {1: "DUPONT Jo", 2: "DUPONT Jos."}
    assert libs((1, "Dupont", "Jean-"), (2, "Dupont", "Jean-Luc"))[1] == "DUPONT Jean-"


def test_depend_de_tous_les_candidats():
    seul = libs((1, "Dupont", "Jean"), (3, "Martin", "Jacques"))
    assert seul[1] == "DUPONT J."
    avec = libs((1, "Dupont", "Jean"), (2, "Dupont", "Jacques"), (3, "Martin", "Jacques"))
    assert avec[1] == "DUPONT Je."
    assert avec[3] == "MARTIN J."


def test_pas_d_echappement_et_upper():
    r = libs((1, "<script>", "Al&x"))
    assert r[1] == "<SCRIPT> A."
    assert "&amp;" not in r[1] and "&lt;" not in r[1]
    assert libs((1, "Strauß", "Max"))[1] == "STRAUSS M."  # str.upper() : ß -> SS


def test_tri():
    liste = [cand(3, "Émond", "Zoé"), cand(2, "Dupont", "jean"), cand(1, "Dupont", "Jean"), cand(4, "Eaux", "A")]
    assert [c.id for c in sorted(liste, key=a.cle_de_tri)] == [1, 2, 4, 3]


@pytest.mark.parametrize("iso,jour", [
    ("2027-01-11", "lundi"), ("2027-01-12", "mardi"), ("2027-01-13", "mercredi"),
    ("2027-01-14", "jeudi"), ("2027-01-15", "vendredi"), ("2027-01-16", "samedi"),
    ("2027-01-17", "dimanche"),
])
def test_jours(iso, jour):
    d = f"{iso[8:]}/01/2027"
    assert a.date_courte(iso) == d
    assert a.date_avec_jour(iso) == f"{jour} {d}"


def test_creneau_heure_et_date_heure():
    assert a.creneau("matin") == "Matin"
    assert a.creneau("apres_midi") == "Après-midi"
    with pytest.raises(KeyError):
        a.creneau("soir")
    hiver = int(datetime(2027, 1, 11, 8, 5, tzinfo=timezone.utc).timestamp())
    ete = int(datetime(2027, 7, 12, 7, 5, tzinfo=timezone.utc).timestamp())
    assert a.date_heure(hiver) == "11/01/2027 à 09:05"
    assert a.date_heure(ete) == "12/07/2027 à 09:05"
    assert a.heure(datetime(2027, 1, 11, 9, 0)) == "09:00"


def test_independant_de_locale():
    assert "locale" not in {
        n.names[0].name.split(".")[0] if isinstance(n, ast.Import) else (n.module or "").split(".")[0]
        for n in ast.walk(ast.parse(SOURCE.read_text())) if isinstance(n, (ast.Import, ast.ImportFrom))
    }
    ancien = locale.setlocale(locale.LC_TIME)
    try:
        for nom in ("en_US.UTF-8", "de_DE.UTF-8", "C"):
            try:
                locale.setlocale(locale.LC_TIME, nom)
                break
            except locale.Error:
                continue
        assert a.date_avec_jour("2027-01-11") == "lundi 11/01/2027"
    finally:
        locale.setlocale(locale.LC_TIME, ancien)


# --- Identité du responsable sous la mention (X7, F39) ---------------------------------------------------


@pytest.mark.parametrize(
    "nom, organisme, attendu",
    [
        ("Alice Martin", "Organisme Test", "Alice Martin, Organisme Test"),
        ("Alice Martin", "", "Alice Martin"),
        ("", "Organisme Test", "Organisme Test"),
        ("", "", None),
        ("   ", "  \t ", None),
        ("  Alice Martin ", "   ", "Alice Martin"),
        ("   ", " Organisme Test ", "Organisme Test"),
    ],
)
def test_responsable(nom, organisme, attendu):
    assert a.responsable(nom, organisme) == attendu


def test_responsable_ordre_nom_puis_organisme_sans_echappement():
    assert a.responsable("Zoé <b>", "Alpha & Co") == "Zoé <b>, Alpha & Co"
