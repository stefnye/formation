from app.modeles import candidats
from app.modeles.candidats import Resultat
from tests.conftest import NOM_CANDIDAT_TEST, PRENOM_CANDIDAT_TEST


def test_creation_lecture_liste(donnees, connexion):
    c = candidats.lire(connexion, donnees.premier.id)
    assert (c.nom, c.prenom, c.formation_id) == (NOM_CANDIDAT_TEST, PRENOM_CANDIDAT_TEST, donnees.formation.id)
    assert [x.id for x in candidats.lister_par_formation(connexion, donnees.formation.id)] == [
        donnees.premier.id, donnees.second.id]
    assert candidats.lister_par_formation(connexion, 99999) == []
    assert candidats.lire(connexion, 99999) is None


def test_modification_nom_prenom_seulement(donnees, connexion):
    assert candidats.modifier(connexion, donnees.premier.id, "Dupont", "Léa") is Resultat.OK
    c = candidats.lire(connexion, donnees.premier.id)
    assert (c.nom, c.prenom, c.formation_id) == ("Dupont", "Léa", donnees.formation.id)
    assert candidats.modifier(connexion, 99999, "X", "Y") is Resultat.ABSENT


def test_formation_inexistante_refusee(connexion):
    assert candidats.creer(connexion, 99999, "Dupont", "Léa") is None
    assert connexion.execute("SELECT COUNT(*) FROM candidats").fetchone()[0] == 0
    assert not connexion.in_transaction


def test_injection_sql_stockee_telle_quelle(donnees, connexion):
    c = candidats.creer(connexion, donnees.formation.id, "Robert'); DROP TABLE candidats;--", "Bobby")
    assert candidats.lire(connexion, c.id).nom == "Robert'); DROP TABLE candidats;--"
    assert candidats.modifier(connexion, c.id, "x'; DELETE FROM candidats;--", "y") is Resultat.OK
    assert connexion.execute("SELECT COUNT(*) FROM candidats").fetchone()[0] == 3


def test_suppression_sans_emargement(donnees, connexion):
    assert candidats.supprimer(connexion, donnees.second.id) is Resultat.OK
    assert candidats.lire(connexion, donnees.second.id) is None
    assert candidats.supprimer(connexion, donnees.second.id) is Resultat.ABSENT


def test_suppression_verrouillee(donnees, connexion):
    donnees.emarger(donnees.premier.id, donnees.matin.id)
    assert candidats.supprimer(connexion, donnees.premier.id) is Resultat.VERROUILLEE
    assert candidats.lire(connexion, donnees.premier.id) == donnees.premier
    assert connexion.execute("SELECT COUNT(*) FROM emargements").fetchone()[0] == 1
    # le nom reste corrigeable
    assert candidats.modifier(connexion, donnees.premier.id, "Corrigé", "Corrigé") is Resultat.OK


def test_atomicite_suppression(donnees, connexion, monkeypatch):
    """Aucune lecture préalable décisive : une fonction de lecture faussée ne contourne pas le verrou."""
    donnees.emarger(donnees.premier.id, donnees.matin.id)
    monkeypatch.setattr(candidats, "lire", lambda *a, **k: None)  # le diagnostic dirait « absent »
    candidats.supprimer(connexion, donnees.premier.id)
    assert connexion.execute("SELECT COUNT(*) FROM candidats WHERE id = ?", (donnees.premier.id,)).fetchone()[0] == 1
    assert connexion.execute("SELECT COUNT(*) FROM emargements").fetchone()[0] == 1


def test_repr_sans_nom_ni_prenom(donnees):
    texte = repr(donnees.premier)
    assert NOM_CANDIDAT_TEST not in texte and PRENOM_CANDIDAT_TEST not in texte
