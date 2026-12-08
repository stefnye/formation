import sqlite3
from datetime import date

from app.modeles import demi_journees, jetons_qr
from app.modeles.demi_journees import Resultat


def _compte(connexion, table):
    return connexion.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]  # nom de table fixe du test


def test_creation_avec_jeton(donnees, connexion):
    r = demi_journees.creer(connexion, donnees.formation.id, date(2027, 1, 12), "matin", "09:30")
    assert r.resultat is Resultat.OK
    lue = demi_journees.lire(connexion, r.demi_journee_id)
    assert (lue.date, lue.creneau, lue.heure_debut, lue.formation_id) == ("2027-01-12", "matin", "09:30", donnees.formation.id)
    assert jetons_qr.lire_par_demi_journee(connexion, r.demi_journee_id) is not None


def test_hors_bornes_aucune_ligne_aucun_jeton(donnees, connexion):
    avant = (_compte(connexion, "demi_journees"), _compte(connexion, "jetons_qr"))
    for jour in (date(2027, 1, 10), date(2027, 1, 13)):
        r = demi_journees.creer(connexion, donnees.formation.id, jour, "matin", "09:00")
        assert r.resultat is Resultat.HORS_BORNES and r.demi_journee_id is None
    assert (_compte(connexion, "demi_journees"), _compte(connexion, "jetons_qr")) == avant
    assert not connexion.in_transaction


def test_bornes_exactes_acceptees(donnees, connexion):
    assert demi_journees.creer(connexion, donnees.formation.id, date(2027, 1, 11), "matin", "08:00").resultat is Resultat.DOUBLON
    assert demi_journees.creer(connexion, donnees.formation.id, date(2027, 1, 12), "apres_midi", "14:00").resultat is Resultat.OK
    # première date (bornes incluses) : un autre créneau libre
    connexion.execute("DELETE FROM demi_journees WHERE id = ?", (donnees.apres_midi.id,))
    assert demi_journees.creer(connexion, donnees.formation.id, date(2027, 1, 11), "apres_midi", "14:00").resultat is Resultat.OK


def test_formation_absente(donnees, connexion):
    assert demi_journees.creer(connexion, 99999, date(2027, 1, 11), "matin", "09:00").resultat is Resultat.ABSENTE


def test_doublon(donnees, connexion):
    avant = (_compte(connexion, "demi_journees"), _compte(connexion, "jetons_qr"))
    r = demi_journees.creer(connexion, donnees.formation.id, date(2027, 1, 11), "matin", "10:00")
    assert r.resultat is Resultat.DOUBLON
    assert (_compte(connexion, "demi_journees"), _compte(connexion, "jetons_qr")) == avant
    assert demi_journees.lire(connexion, donnees.matin.id) == donnees.matin
    assert not connexion.in_transaction


def test_echec_du_jeton_annule_la_demi_journee(donnees, connexion):
    def en_panne():
        raise RuntimeError("panne simulée")

    avant = _compte(connexion, "demi_journees")
    try:
        demi_journees.creer(connexion, donnees.formation.id, date(2027, 1, 12), "matin", "09:00", en_panne)
    except RuntimeError:
        pass
    else:
        raise AssertionError("l'exception aurait dû se propager")
    assert _compte(connexion, "demi_journees") == avant
    assert not connexion.in_transaction


def test_ordre_d7(donnees, connexion):
    demi_journees.creer(connexion, donnees.formation.id, date(2027, 1, 12), "apres_midi", "14:00")
    demi_journees.creer(connexion, donnees.formation.id, date(2027, 1, 12), "matin", "09:00")
    ordre = [(d.date, d.creneau) for d in demi_journees.lister_par_formation(connexion, donnees.formation.id)]
    assert ordre == [("2027-01-11", "matin"), ("2027-01-11", "apres_midi"), ("2027-01-12", "matin"), ("2027-01-12", "apres_midi")]


def test_suppression_sans_emargement(donnees, connexion):
    assert demi_journees.supprimer(connexion, donnees.apres_midi.id) is Resultat.OK
    assert demi_journees.lire(connexion, donnees.apres_midi.id) is None
    assert demi_journees.supprimer(connexion, donnees.apres_midi.id) is Resultat.ABSENTE


def test_suppression_verrouillee(donnees, connexion):
    donnees.emarger(donnees.premier.id, donnees.matin.id)
    assert demi_journees.supprimer(connexion, donnees.matin.id) is Resultat.VERROUILLEE
    assert demi_journees.lire(connexion, donnees.matin.id) == donnees.matin
    assert jetons_qr.lire_par_demi_journee(connexion, donnees.matin.id) is not None
    assert _compte(connexion, "emargements") == 1


def test_modification_sans_emargement(donnees, connexion):
    assert demi_journees.modifier(connexion, donnees.matin.id, date(2027, 1, 12), "apres_midi", "15:00") is Resultat.OK
    lue = demi_journees.lire(connexion, donnees.matin.id)
    assert (lue.date, lue.creneau, lue.heure_debut) == ("2027-01-12", "apres_midi", "15:00")


def test_modification_hors_bornes_doublon_absente(donnees, connexion):
    assert demi_journees.modifier(connexion, donnees.matin.id, date(2027, 1, 13), "matin", "09:00") is Resultat.HORS_BORNES
    assert demi_journees.modifier(connexion, donnees.matin.id, date(2027, 1, 11), "apres_midi", "09:00") is Resultat.DOUBLON
    assert demi_journees.modifier(connexion, 99999, date(2027, 1, 11), "matin", "09:00") is Resultat.ABSENTE
    assert demi_journees.lire(connexion, donnees.matin.id) == donnees.matin
    assert not connexion.in_transaction


def test_modification_verrouillee(donnees, connexion):
    donnees.emarger(donnees.premier.id, donnees.matin.id)
    for valeurs in ((date(2027, 1, 12), "matin", "09:00"), (date(2027, 1, 11), "apres_midi", "09:00"),
                    (date(2027, 1, 11), "matin", "09:01")):
        assert demi_journees.modifier(connexion, donnees.matin.id, *valeurs) is Resultat.VERROUILLEE
        assert demi_journees.lire(connexion, donnees.matin.id) == donnees.matin


def test_valeurs_identiques_sur_demi_journee_verrouillee_sans_ecriture(donnees, connexion):
    donnees.emarger(donnees.premier.id, donnees.matin.id)
    avant = connexion.total_changes
    assert demi_journees.modifier(connexion, donnees.matin.id, date(2027, 1, 11), "matin", "09:00") is Resultat.OK
    assert connexion.total_changes == avant  # aucune ligne écrite


def test_valeurs_identiques_sur_demi_journee_libre_sans_ecriture(donnees, connexion):
    avant = connexion.total_changes
    assert demi_journees.modifier(connexion, donnees.matin.id, date(2027, 1, 11), "matin", "09:00") is Resultat.OK
    assert connexion.total_changes == avant  # `OK` sans réécrire les mêmes valeurs
    assert demi_journees.lire(connexion, donnees.matin.id) == donnees.matin


def test_atomicite_suppression_et_modification(donnees, connexion, monkeypatch):
    """Si l'écriture était précédée d'une lecture `a_des_emargements`, ce faux « toujours faux » la tromperait."""
    donnees.emarger(donnees.premier.id, donnees.matin.id)
    monkeypatch.setattr(demi_journees, "a_des_emargements", lambda *a, **k: False)
    assert demi_journees.supprimer(connexion, donnees.matin.id) is Resultat.VERROUILLEE
    assert demi_journees.modifier(connexion, donnees.matin.id, date(2027, 1, 12), "matin", "09:00") is Resultat.VERROUILLEE
    assert demi_journees.lire(connexion, donnees.matin.id) == donnees.matin
    assert _compte(connexion, "emargements") == 1


def test_atomicite_emargement_valide_avant_la_suppression(donnees, connexion, configuration):
    """Un émargement validé par une autre connexion entre deux requêtes est vu par l'écriture conditionnelle."""
    from app import db

    autre = db.connecter(configuration.chemin_base)
    try:
        donnees.emarger(donnees.premier.id, donnees.matin.id)  # validé (autocommit) avant la suppression
        assert demi_journees.supprimer(autre, donnees.matin.id) is Resultat.VERROUILLEE
    finally:
        autre.close()


def test_emargements_ne_lit_jamais_la_signature(donnees, connexion):
    donnees.emarger(donnees.premier.id, donnees.matin.id)
    requetes = []
    connexion.set_trace_callback(requetes.append)
    try:
        demi_journees.emargements(connexion, donnees.matin.id)
    finally:
        connexion.set_trace_callback(None)
    assert requetes and all("emargements" in r.lower() for r in requetes)
    assert not [r for r in requetes if "signature" in r.lower()]


def test_emargements_sans_signature(donnees, connexion):
    donnees.emarger(donnees.premier.id, donnees.matin.id, "qr", 1_800_000_100)
    donnees.emarger(donnees.second.id, donnees.matin.id, "assiste", 1_800_000_050)
    presents = demi_journees.emargements(connexion, donnees.matin.id)
    assert [p.id for p in presents] == [
        connexion.execute("SELECT id FROM emargements WHERE candidat_id = ?", (c,)).fetchone()[0]
        for c in (donnees.second.id, donnees.premier.id)
    ]
    assert [(p.candidat_id, p.signe_le, p.mode) for p in presents] == [
        (donnees.second.id, 1_800_000_050, "assiste"), (donnees.premier.id, 1_800_000_100, "qr")]
    assert all("signature" not in nom for p in presents for nom in vars(p))
    assert "signature" not in repr(presents)
    assert demi_journees.a_des_emargements(connexion, donnees.matin.id)
    assert not demi_journees.a_des_emargements(connexion, donnees.apres_midi.id)
    assert demi_journees.emargements(connexion, donnees.apres_midi.id) == []


def test_l_emargement_direct_respecte_la_contrainte_unique(donnees, connexion):
    donnees.emarger(donnees.premier.id, donnees.matin.id)
    try:
        donnees.emarger(donnees.premier.id, donnees.matin.id, "assiste")
    except sqlite3.IntegrityError:
        pass
    else:
        raise AssertionError("double émargement accepté")
