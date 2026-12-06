import sqlite3

import pytest

from app.modeles import formateur

H1 = "$argon2id$v=19$m=65536,t=3,p=4$aaaa$bbbb"
H2 = "$argon2id$v=19$m=65536,t=3,p=4$cccc$dddd"
H3 = "$argon2id$v=19$m=65536,t=3,p=4$eeee$ffff"


@pytest.fixture(autouse=True)
def _aucune_sortie(capsys):
    """Aucune sortie standard ni d'erreur pendant le test (ni secret, ni autre texte)."""
    yield
    sortie = capsys.readouterr()
    assert sortie.out == ""
    assert sortie.err == ""


def test_lire_sans_compte(connexion):
    assert formateur.lire(connexion) is None


def test_inserer_puis_lire(connexion):
    formateur.inserer(connexion, "marie", H1, H2)
    f = formateur.lire(connexion)
    assert f == formateur.Formateur("marie", H1, True, H2)


def test_inserer_sans_changement_obligatoire(connexion):
    formateur.inserer(connexion, "marie", H1, H2, doit_changer_mdp=False)
    assert formateur.lire(connexion).doit_changer_mdp is False


def test_second_compte_refuse(connexion):
    formateur.inserer(connexion, "marie", H1, H2)
    with pytest.raises(sqlite3.IntegrityError):
        formateur.inserer(connexion, "paul", H1, H2)


def test_mettre_a_jour_mot_de_passe(connexion):
    formateur.inserer(connexion, "marie", H1, H2)
    formateur.mettre_a_jour_mot_de_passe(connexion, H3, False)
    f = formateur.lire(connexion)
    assert (f.mot_de_passe_hash, f.doit_changer_mdp, f.mdp_env_hash) == (H3, False, H2)
    formateur.mettre_a_jour_mot_de_passe(connexion, H1, True)
    assert formateur.lire(connexion).doit_changer_mdp is True


def test_mettre_a_jour_mdp_env_hash(connexion):
    formateur.inserer(connexion, "marie", H1, H2)
    formateur.mettre_a_jour_mdp_env_hash(connexion, H3)
    f = formateur.lire(connexion)
    assert (f.mdp_env_hash, f.mot_de_passe_hash) == (H3, H1)


def test_hash_invalide_refuse_a_la_mise_a_jour(connexion):
    formateur.inserer(connexion, "marie", H1, H2)
    with pytest.raises(sqlite3.IntegrityError):
        formateur.mettre_a_jour_mot_de_passe(connexion, "en-clair", False)
    with pytest.raises(sqlite3.IntegrityError):
        formateur.mettre_a_jour_mdp_env_hash(connexion, "en-clair")


def test_injection_dans_identifiant_stockee_telle_quelle(connexion):
    identifiant = "x'; DROP TABLE formateur;--"
    formateur.inserer(connexion, identifiant, H1, H2)
    assert formateur.lire(connexion).identifiant == identifiant


def test_repr_sans_donnees_sensibles(connexion):
    formateur.inserer(connexion, "marie-secrete", H1, H2)
    texte = repr(formateur.lire(connexion))
    assert "marie-secrete" not in texte
    assert "$argon2id" not in texte


def test_remplacer_mot_de_passe_si_inchange_renvoie_un(connexion):
    formateur.inserer(connexion, "marie", H1, H2)
    assert formateur.remplacer_mot_de_passe_si_inchange(connexion, H1, H3) == 1
    f = formateur.lire(connexion)
    assert (f.mot_de_passe_hash, f.doit_changer_mdp, f.mdp_env_hash) == (H3, True, H2)


def test_remplacer_mot_de_passe_si_inchange_renvoie_zero_sans_ecrire(connexion):
    formateur.inserer(connexion, "marie", H1, H2)
    assert formateur.remplacer_mot_de_passe_si_inchange(connexion, H3, H2) == 0
    assert formateur.lire(connexion) == formateur.Formateur("marie", H1, True, H2)
