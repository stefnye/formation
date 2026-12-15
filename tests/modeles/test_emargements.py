"""Modèle des émargements : insertion, existence, lecture de la signature, suppression."""

import sqlite3

import pytest

from app.modeles import emargements
from tests.conftest import PNG_CANVAS_TEST


def _inserer(donnees, connexion, candidat=None, demi_journee=None, mode="qr", png=PNG_CANVAS_TEST):
    candidat = candidat or donnees.premier
    demi_journee = demi_journee or donnees.matin
    return emargements.inserer(connexion, donnees.formation.id, demi_journee.id, candidat.id, png, 1_800_000_000, mode)


def test_inserer_et_existe(donnees, connexion):
    assert not emargements.existe(connexion, donnees.premier.id, donnees.matin.id)
    identifiant = _inserer(donnees, connexion)
    assert isinstance(identifiant, int)
    assert emargements.existe(connexion, donnees.premier.id, donnees.matin.id)
    assert not emargements.existe(connexion, donnees.second.id, donnees.matin.id)
    assert not emargements.existe(connexion, donnees.premier.id, donnees.apres_midi.id)
    ligne = connexion.execute("SELECT signe_le, mode FROM emargements WHERE id = ?", (identifiant,)).fetchone()
    assert (ligne["signe_le"], ligne["mode"]) == (1_800_000_000, "qr")


def test_inserer_n_ouvre_pas_de_transaction(donnees, connexion):
    """Appelé dans la transaction du service : aucune transaction propre (un BEGIN imbriqué échouerait)."""
    connexion.execute("BEGIN IMMEDIATE")
    _inserer(donnees, connexion, mode="assiste")
    assert connexion.in_transaction
    connexion.execute("ROLLBACK")
    assert not emargements.existe(connexion, donnees.premier.id, donnees.matin.id)


def test_double_insertion_leve_l_erreur_d_integrite(donnees, connexion):
    _inserer(donnees, connexion)
    with pytest.raises(sqlite3.IntegrityError):
        _inserer(donnees, connexion, mode="assiste")


def test_lire_signature(donnees, connexion):
    identifiant = _inserer(donnees, connexion)
    assert emargements.lire_signature(connexion, identifiant) == PNG_CANVAS_TEST
    assert isinstance(emargements.lire_signature(connexion, identifiant), bytes)
    assert emargements.lire_signature(connexion, identifiant + 1000) is None


def test_supprimer(donnees, connexion):
    identifiant = _inserer(donnees, connexion)
    autre = _inserer(donnees, connexion, candidat=donnees.second)
    assert emargements.supprimer(connexion, identifiant) is True
    assert emargements.supprimer(connexion, identifiant) is False
    assert not emargements.existe(connexion, donnees.premier.id, donnees.matin.id)
    assert emargements.existe(connexion, donnees.second.id, donnees.matin.id)  # l'autre émargement est intact
    assert emargements.lire_signature(connexion, autre) == PNG_CANVAS_TEST


def test_supprimer_inexistant_ne_touche_rien(donnees, connexion):
    _inserer(donnees, connexion)
    assert emargements.supprimer(connexion, 9999) is False
    assert emargements.existe(connexion, donnees.premier.id, donnees.matin.id)


def test_demi_journee_de(donnees, connexion):
    identifiant = _inserer(donnees, connexion, demi_journee=donnees.apres_midi)
    assert emargements.demi_journee_de(connexion, identifiant) == donnees.apres_midi.id
    assert emargements.demi_journee_de(connexion, identifiant + 1000) is None


def test_pour_feuille_ne_renvoie_que_la_demi_journee_demandee(donnees, connexion):
    autre = PNG_CANVAS_TEST + b"\x00autre"
    _inserer(donnees, connexion, candidat=donnees.premier, demi_journee=donnees.matin)
    _inserer(donnees, connexion, candidat=donnees.second, demi_journee=donnees.matin, mode="assiste")
    _inserer(donnees, connexion, candidat=donnees.premier, demi_journee=donnees.apres_midi, png=autre)
    matin = emargements.pour_feuille(connexion, donnees.matin.id)
    assert [(l.candidat_id, l.mode, l.signe_le, l.signature_png) for l in matin] == [
        (donnees.premier.id, "qr", 1_800_000_000, PNG_CANVAS_TEST),
        (donnees.second.id, "assiste", 1_800_000_000, PNG_CANVAS_TEST),
    ]
    apres_midi = emargements.pour_feuille(connexion, donnees.apres_midi.id)
    assert [(l.candidat_id, l.signature_png) for l in apres_midi] == [(donnees.premier.id, autre)]
    assert all(isinstance(l.signature_png, bytes) for l in matin + apres_midi)


def test_pour_feuille_vide_et_demi_journee_inconnue(donnees, connexion):
    assert emargements.pour_feuille(connexion, donnees.matin.id) == []
    assert emargements.pour_feuille(connexion, 999999) == []


def test_pour_feuille_n_ouvre_pas_de_transaction(donnees, connexion):
    """Lue dans la transaction de lecture de l'appelant : elle n'en ouvre ni n'en ferme aucune."""
    _inserer(donnees, connexion)
    connexion.execute("BEGIN")
    emargements.pour_feuille(connexion, donnees.matin.id)
    assert connexion.in_transaction
    connexion.execute("COMMIT")
    emargements.pour_feuille(connexion, donnees.matin.id)
    assert not connexion.in_transaction


def test_repr_de_la_ligne_sans_signature(donnees, connexion):
    _inserer(donnees, connexion, png=PNG_CANVAS_TEST + b"MARQUEUR-SIGNATURE")
    (ligne,) = emargements.pour_feuille(connexion, donnees.matin.id)
    assert "MARQUEUR" not in repr(ligne) and "signature_png" not in repr(ligne) and "PNG" not in repr(ligne)
