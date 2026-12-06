import pytest

from app.securite import mots_de_passe as mdp

MOT = "un-mot-de-passe-long"


def test_hachage_argon2id_et_verification():  # sécurité n°1
    h = mdp.hacher(MOT)
    assert h.startswith("$argon2id$v=19$m=65536,t=3,p=4$")
    assert mdp.verifier(h, MOT) is True
    assert mdp.verifier(h, MOT + "x") is False
    assert mdp.hacher(MOT) != h  # sel aléatoire


def test_empreinte_invalide_donne_faux_sans_exception():
    assert mdp.verifier("en-clair", MOT) is False
    assert mdp.verifier("", MOT) is False


def test_rehash():
    h = mdp.hacher(MOT)
    assert mdp.a_rehacher(h) is False
    ancien = "$argon2id$v=19$m=1024,t=1,p=1$c29tZXNhbHRzb21l$" + h.split("$")[-1]
    assert mdp.a_rehacher(ancien) is True


def test_hash_factice_verifiable():
    assert mdp.verifier_factice(MOT) is False
    assert mdp._HASH_FACTICE.startswith("$argon2id$")


@pytest.mark.parametrize("valeur", ["a" * 11, "a" * 257, ""])
def test_longueur_refusee(valeur):
    with pytest.raises(mdp.ErreurMotDePasse) as e:
        mdp.valider_nouveau_mot_de_passe(valeur, "marie")
    assert valeur == "" or valeur not in str(e.value)


def test_bornes_acceptees():
    mdp.valider_nouveau_mot_de_passe("a" * 12, "marie")
    mdp.valider_nouveau_mot_de_passe("a" * 256, "marie")


def test_egal_identifiant_refuse():
    ident = "identifiant-long"
    with pytest.raises(mdp.ErreurMotDePasse) as e:
        mdp.valider_nouveau_mot_de_passe(ident, ident)
    assert ident not in str(e.value)
