"""Paramètres de l'en-tête (2.5, F12, F24) : valeurs par défaut, écriture, `repr`, SQL paramétré."""

import pytest

from app.modeles import parametres
from tests.conftest import NOM_FORMATEUR_ENTETE_TEST, ORGANISME_ENTETE_TEST


def test_valeurs_par_defaut(connexion):
    assert parametres.lire(connexion) == parametres.Parametres("", "", True)


def test_ecriture_puis_lecture(connexion):
    parametres.modifier(connexion, NOM_FORMATEUR_ENTETE_TEST, ORGANISME_ENTETE_TEST, False)
    lu = parametres.lire(connexion)
    assert (lu.nom_formateur, lu.organisme, lu.case_signature_formateur) == (
        NOM_FORMATEUR_ENTETE_TEST, ORGANISME_ENTETE_TEST, False
    )
    parametres.modifier(connexion, "", "", True)
    assert parametres.lire(connexion) == parametres.Parametres("", "", True)
    assert connexion.execute("SELECT COUNT(*) FROM parametres").fetchone()[0] == 1


def test_repr_sans_le_nom_du_formateur(connexion):
    parametres.modifier(connexion, NOM_FORMATEUR_ENTETE_TEST, ORGANISME_ENTETE_TEST, True)
    assert NOM_FORMATEUR_ENTETE_TEST not in repr(parametres.lire(connexion))


def test_valeur_piegee_stockee_telle_quelle(connexion):
    piege = "Robert'); DROP TABLE parametres;--"
    parametres.modifier(connexion, piege, piege, True)
    assert parametres.lire(connexion).nom_formateur == piege
    assert connexion.execute("SELECT COUNT(*) FROM parametres").fetchone()[0] == 1


def test_ligne_absente_leve_et_annule(connexion):
    connexion.execute("DELETE FROM parametres")
    with pytest.raises(RuntimeError):
        parametres.modifier(connexion, "x", "y", True)
    assert not connexion.in_transaction
    assert connexion.execute("SELECT COUNT(*) FROM parametres").fetchone()[0] == 0
