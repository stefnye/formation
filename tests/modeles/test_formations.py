from datetime import date

from app.modeles import demi_journees, formations
from app.modeles.formations import Statut
from tests.conftest import FORMATION_JOURNAL_TEST


def test_creation_et_lecture(connexion):
    f = formations.creer(connexion, "Sécurité", date(2027, 1, 11), date(2027, 1, 12))
    assert formations.lire(connexion, f.id) == f
    assert (f.nom, f.date_debut, f.date_fin) == ("Sécurité", "2027-01-11", "2027-01-12")
    assert formations.lire(connexion, 99999) is None


def test_ordre_d7(connexion):
    a = formations.creer(connexion, "A", date(2027, 1, 1), date(2027, 1, 2))
    b = formations.creer(connexion, "B", date(2027, 3, 1), date(2027, 3, 2))
    c = formations.creer(connexion, "C", date(2027, 1, 1), date(2027, 1, 5))
    assert [f.id for f in formations.lister(connexion)] == [b.id, c.id, a.id]


def test_nom_avec_apostrophe_stocke_tel_quel(connexion):
    f = formations.creer(connexion, "Robert'); DROP TABLE formations;--", date(2027, 1, 1), date(2027, 1, 2))
    assert formations.lire(connexion, f.id).nom == "Robert'); DROP TABLE formations;--"


def test_modifier_bornes_excluant_une_demi_journee(donnees, connexion):
    demi_journees.creer(connexion, donnees.formation.id, date(2027, 1, 12), "matin", "09:00")
    r = formations.modifier(connexion, donnees.formation.id, "Nouveau", date(2027, 1, 11), date(2027, 1, 11))
    assert r.statut is Statut.HORS_BORNES and r.hors_bornes == 1
    assert formations.lire(connexion, donnees.formation.id) == donnees.formation
    r = formations.modifier(connexion, donnees.formation.id, "Nouveau", date(2027, 1, 12), date(2027, 1, 20))
    assert r.statut is Statut.HORS_BORNES and r.hors_bornes == 2  # les deux demi-journées du 11 sont avant
    assert formations.lire(connexion, donnees.formation.id) == donnees.formation


def test_modifier_bornes_incluant_tout(donnees, connexion):
    r = formations.modifier(connexion, donnees.formation.id, "Nouveau nom", date(2027, 1, 11), date(2027, 2, 1))
    assert r.statut is Statut.MODIFIEE and r.hors_bornes == 0
    lue = formations.lire(connexion, donnees.formation.id)
    assert (lue.nom, lue.date_debut, lue.date_fin) == ("Nouveau nom", "2027-01-11", "2027-02-01")


def test_modifier_permis_avec_emargements(donnees, connexion):
    donnees.emarger(donnees.premier.id, donnees.matin.id)
    r = formations.modifier(connexion, donnees.formation.id, "Autre", date(2027, 1, 1), date(2027, 6, 1))
    assert r.statut is Statut.MODIFIEE


def test_modifier_absente(connexion):
    assert formations.modifier(connexion, 99999, "X", date(2027, 1, 1), date(2027, 1, 2)).statut is Statut.ABSENTE


def test_atomicite_le_diagnostic_ne_decide_pas(donnees, connexion, monkeypatch):
    """Un diagnostic faussé (0 hors bornes) ne doit pas faire passer la modification."""
    monkeypatch.setattr(formations, "_compter_hors_bornes", lambda *a, **k: 0)
    formations.modifier(connexion, donnees.formation.id, "Piège", date(2027, 1, 12), date(2027, 1, 20))
    assert formations.lire(connexion, donnees.formation.id) == donnees.formation
    assert not connexion.in_transaction


def test_atomicite_ajout_par_une_autre_connexion(donnees, connexion, configuration):
    """Une demi-journée ajoutée par une autre connexion est vue par l'UPDATE conditionnel."""
    from app import db

    autre = db.connecter(configuration.chemin_base)
    try:
        demi_journees.creer(autre, donnees.formation.id, date(2027, 1, 12), "matin", "09:00")
    finally:
        autre.close()
    r = formations.modifier(connexion, donnees.formation.id, "X", date(2027, 1, 11), date(2027, 1, 11))
    assert r.statut is Statut.HORS_BORNES and r.hors_bornes == 1


def test_repr_sans_le_nom(donnees):
    assert FORMATION_JOURNAL_TEST not in repr(donnees.formation)
