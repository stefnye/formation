"""Paramètres de l'en-tête (2.5, F12, F24) : valeurs par défaut, écriture, `repr`, SQL paramétré."""

import dataclasses
import sqlite3

import pytest

from app.modeles import parametres
from tests.conftest import (
    CONTACT_DONNEES_TEST,
    NOM_FORMATEUR_ENTETE_TEST,
    NUMERO_DECLARATION_GROUPE_TEST,
    ORGANISME_ENTETE_TEST,
)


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


# --- Q29, Q31, Q32 : numéro, case du cachet, contact (F28, F29, F42) ; identité (F40, F44) --------------------


def ecrire_tout(connexion, **remplacements):
    valeurs = {
        "nom_formateur": NOM_FORMATEUR_ENTETE_TEST,
        "organisme": ORGANISME_ENTETE_TEST,
        "numero_declaration": NUMERO_DECLARATION_GROUPE_TEST,
        "cachet_sur_feuilles": True,
        "contact_donnees": CONTACT_DONNEES_TEST,
        **remplacements,
    }
    parametres.modifier(
        connexion, valeurs["nom_formateur"], valeurs["organisme"], True,
        numero_declaration=valeurs["numero_declaration"],
        cachet_sur_feuilles=valeurs["cachet_sur_feuilles"],
        contact_donnees=valeurs["contact_donnees"],
    )


def test_nouveaux_champs_par_defaut_cachet_decoche(connexion):
    lu = parametres.lire(connexion)
    assert (lu.numero_declaration, lu.cachet_sur_feuilles, lu.contact_donnees) == ("", False, "")


def test_ecriture_puis_lecture_des_nouveaux_champs(connexion):
    ecrire_tout(connexion)
    lu = parametres.lire(connexion)
    assert (lu.numero_declaration, lu.cachet_sur_feuilles, lu.contact_donnees) == (
        NUMERO_DECLARATION_GROUPE_TEST, True, CONTACT_DONNEES_TEST
    )
    ecrire_tout(connexion, numero_declaration="", cachet_sur_feuilles=False, contact_donnees="")
    lu = parametres.lire(connexion)
    assert (lu.numero_declaration, lu.cachet_sur_feuilles, lu.contact_donnees) == ("", False, "")
    assert connexion.execute("SELECT COUNT(*) FROM parametres").fetchone()[0] == 1


def test_cachet_a_zero_ou_un_en_base(connexion):
    ecrire_tout(connexion, cachet_sur_feuilles=True)
    assert connexion.execute("SELECT cachet_sur_feuilles FROM parametres").fetchone()[0] == 1
    ecrire_tout(connexion, cachet_sur_feuilles=False)
    assert connexion.execute("SELECT cachet_sur_feuilles FROM parametres").fetchone()[0] == 0


def test_repr_de_parametres_sans_nom_ni_contact(connexion):
    ecrire_tout(connexion)
    texte = repr(parametres.lire(connexion))
    for secret in (NOM_FORMATEUR_ENTETE_TEST, CONTACT_DONNEES_TEST):
        assert secret not in texte


def test_repr_de_l_identite_sans_nom_organisme_ni_contact(connexion):
    ecrire_tout(connexion)
    identite = parametres.lire_identite(connexion)
    texte = repr(identite)
    for secret in (NOM_FORMATEUR_ENTETE_TEST, ORGANISME_ENTETE_TEST, CONTACT_DONNEES_TEST):
        assert secret not in texte
    assert (identite.nom_formateur, identite.organisme, identite.contact_donnees) == (
        NOM_FORMATEUR_ENTETE_TEST, ORGANISME_ENTETE_TEST, CONTACT_DONNEES_TEST
    )


def test_identite_par_defaut_et_figee(connexion):
    identite = parametres.lire_identite(connexion)
    assert (identite.nom_formateur, identite.organisme, identite.contact_donnees) == ("", "", "")
    with pytest.raises(dataclasses.FrozenInstanceError):
        identite.organisme = "x"  # dataclass figée


def test_lire_identite_ne_lit_que_trois_colonnes_et_aucune_image(connexion):
    requetes = []
    connexion.set_trace_callback(requetes.append)
    parametres.lire_identite(connexion)
    connexion.set_trace_callback(None)
    assert len(requetes) == 1
    sql = requetes[0].lower()
    assert "png" not in sql and "images_entete" not in sql and "numero_declaration" not in sql
    assert "contact_donnees" in sql


def test_lire_ne_depend_pas_de_l_ordre_des_colonnes(connexion):
    ecrire_tout(connexion, numero_declaration="NDA 75/2027", contact_donnees="1 rue X")
    lu = parametres.lire(connexion)
    assert (lu.nom_formateur, lu.organisme, lu.numero_declaration, lu.contact_donnees) == (
        NOM_FORMATEUR_ENTETE_TEST, ORGANISME_ENTETE_TEST, "NDA 75/2027", "1 rue X"
    )


def test_les_check_de_la_base_refusent_numero_de_21_et_contact_de_201(connexion):
    with pytest.raises(sqlite3.IntegrityError):
        ecrire_tout(connexion, numero_declaration="a" * 21)
    with pytest.raises(sqlite3.IntegrityError):
        ecrire_tout(connexion, contact_donnees="b" * 201)
    ecrire_tout(connexion, numero_declaration="a" * 20, contact_donnees="b" * 200)  # bornes acceptées
    assert not connexion.in_transaction


def test_valeurs_piegees_stockees_telles_quelles_nouveaux_champs(connexion):
    piege = "x'); DROP TABLE parametres;--"
    ecrire_tout(connexion, numero_declaration=piege[:20], contact_donnees=piege)
    lu = parametres.lire(connexion)
    assert (lu.numero_declaration, lu.contact_donnees) == (piege[:20], piege)
    assert connexion.execute("SELECT COUNT(*) FROM parametres").fetchone()[0] == 1
