import itertools
import sqlite3
from datetime import date

import pytest

from app.modeles import demi_journees, jetons_qr
from app.services import qr


def _jetons_en_base(connexion):
    return [r[0] for r in connexion.execute("SELECT jeton FROM jetons_qr ORDER BY id")]


def test_deux_demi_journees_deux_jetons_distincts(donnees, connexion):
    a = jetons_qr.lire_par_demi_journee(connexion, donnees.matin.id)
    b = jetons_qr.lire_par_demi_journee(connexion, donnees.apres_midi.id)
    assert a.jeton != b.jeton
    assert len(a.jeton) == len(b.jeton) == 43


def test_jeton_deja_utilise_refuse_par_la_base(donnees, connexion):
    existant = jetons_qr.lire_par_demi_journee(connexion, donnees.matin.id).jeton
    autre = demi_journees.creer(connexion, donnees.formation.id, date(2027, 1, 12), "matin", "09:00")
    connexion.execute("DELETE FROM jetons_qr WHERE demi_journee_id = ?", (autre.demi_journee_id,))
    with pytest.raises(sqlite3.IntegrityError):
        connexion.execute(
            "INSERT INTO jetons_qr (demi_journee_id, jeton, cree_le) VALUES (?, ?, 1)",
            (autre.demi_journee_id, existant),
        )


def test_second_jeton_pour_la_meme_demi_journee_refuse(donnees, connexion):
    with pytest.raises(sqlite3.IntegrityError):
        connexion.execute(
            "INSERT INTO jetons_qr (demi_journee_id, jeton, cree_le) VALUES (?, ?, 1)",
            (donnees.matin.id, qr.nouveau_jeton()),
        )
    with pytest.raises(sqlite3.IntegrityError):
        jetons_qr.creer(connexion, donnees.matin.id)  # la violation de demi_journee_id n'est pas une « collision »


def test_collision_simulee_nouveau_tirage(donnees, connexion):
    existant = jetons_qr.lire_par_demi_journee(connexion, donnees.matin.id).jeton
    nouveau = qr.nouveau_jeton()
    sequence = iter([existant, nouveau])
    resultat = demi_journees.creer(
        connexion, donnees.formation.id, date(2027, 1, 12), "matin", "09:00", lambda: next(sequence)
    )
    assert resultat.resultat is demi_journees.Resultat.OK
    assert jetons_qr.lire_par_demi_journee(connexion, resultat.demi_journee_id).jeton == nouveau


def test_collision_permanente_ni_demi_journee_ni_jeton(donnees, connexion):
    existant = jetons_qr.lire_par_demi_journee(connexion, donnees.matin.id).jeton
    avant = (len(demi_journees.lister_par_formation(connexion, donnees.formation.id)), len(_jetons_en_base(connexion)))
    appels = itertools.count()
    with pytest.raises(jetons_qr.CollisionDeJeton):
        demi_journees.creer(
            connexion, donnees.formation.id, date(2027, 1, 12), "matin", "09:00",
            lambda: (next(appels), existant)[1],
        )
    assert next(appels) == jetons_qr.ESSAIS_MAXIMUM == 3  # trois essais, pas plus
    assert (len(demi_journees.lister_par_formation(connexion, donnees.formation.id)), len(_jetons_en_base(connexion))) == avant
    assert not connexion.in_transaction


def test_regenerer_remplace_le_jeton(donnees, connexion):
    ancien = jetons_qr.lire_par_demi_journee(connexion, donnees.matin.id)
    nouveau = jetons_qr.regenerer(connexion, donnees.matin.id)
    assert nouveau and nouveau != ancien.jeton
    assert connexion.execute("SELECT COUNT(*) FROM jetons_qr WHERE demi_journee_id = ?", (donnees.matin.id,)).fetchone()[0] == 1
    relu = jetons_qr.lire_par_demi_journee(connexion, donnees.matin.id)
    assert relu.id == ancien.id and relu.jeton == nouveau
    assert jetons_qr.trouver(connexion, ancien.jeton) is None
    assert jetons_qr.trouver(connexion, nouveau) == donnees.matin


def test_regenerer_met_a_jour_la_date_de_creation(donnees, connexion, horloge_figee):
    from datetime import datetime, timezone

    horloge_figee(datetime(2030, 1, 1, tzinfo=timezone.utc))
    jetons_qr.regenerer(connexion, donnees.matin.id)
    assert jetons_qr.lire_par_demi_journee(connexion, donnees.matin.id).cree_le == int(
        datetime(2030, 1, 1, tzinfo=timezone.utc).timestamp())


def test_regenerer_demi_journee_absente(donnees, connexion):
    assert jetons_qr.regenerer(connexion, 99999) is None
    assert not connexion.in_transaction


def test_regenerer_collision_permanente_ne_change_rien(donnees, connexion):
    ancien = jetons_qr.lire_par_demi_journee(connexion, donnees.matin.id).jeton
    autre = jetons_qr.lire_par_demi_journee(connexion, donnees.apres_midi.id).jeton
    with pytest.raises(jetons_qr.CollisionDeJeton):
        jetons_qr.regenerer(connexion, donnees.matin.id, lambda: autre)
    assert jetons_qr.lire_par_demi_journee(connexion, donnees.matin.id).jeton == ancien


def test_trouver_inconnu_et_injection(donnees, connexion):
    assert jetons_qr.trouver(connexion, "x" * 43) is None
    assert jetons_qr.trouver(connexion, "' OR '1'='1") is None
    assert jetons_qr.trouver(connexion, "") is None


def test_suppression_de_la_demi_journee_supprime_le_jeton(donnees, connexion):
    jeton = jetons_qr.lire_par_demi_journee(connexion, donnees.matin.id).jeton
    assert demi_journees.supprimer(connexion, donnees.matin.id) is demi_journees.Resultat.OK
    assert jetons_qr.lire_par_demi_journee(connexion, donnees.matin.id) is None
    assert jetons_qr.trouver(connexion, jeton) is None


def test_repr_sans_le_jeton(donnees, connexion):
    jeton = jetons_qr.lire_par_demi_journee(connexion, donnees.matin.id)
    assert jeton.jeton not in repr(jeton)
