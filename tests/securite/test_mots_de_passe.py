import base64
import threading
import time

import pytest

from argon2 import Type

from app.securite import mots_de_passe as mdp

MOT = "un-mot-de-passe-long"


@pytest.fixture(autouse=True)
def _aucune_sortie(capsys):
    """Aucune sortie standard ni d'erreur pendant le test (ni secret, ni autre texte)."""
    yield
    sortie = capsys.readouterr()
    assert sortie.out == ""
    assert sortie.err == ""


def test_hachage_argon2id_et_verification():  # sécurité n°1
    h = mdp.hacher(MOT)
    assert h.startswith("$argon2id$v=19$m=65536,t=3,p=4$")
    assert mdp.verifier(h, MOT) is True
    assert mdp.verifier(h, MOT + "x") is False
    assert mdp.hacher(MOT) != h  # sel aléatoire
    assert mdp._HASHER.type is Type.ID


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


def test_non_encodable_refuse_sans_valeur():
    mauvais = "mot-de-passe-\udcff-long"
    with pytest.raises(mdp.ErreurMotDePasse) as e:
        mdp.valider_nouveau_mot_de_passe(mauvais, "marie")
    assert "non pris en charge" in str(e.value)
    assert "\udcff" not in str(e.value) and "mot-de-passe" not in str(e.value)


def test_verifier_non_encodable_donne_faux():
    h = mdp.hacher(MOT)
    assert mdp.verifier(h, "mot-de-passe-\udcff-long") is False


def _decoder(segment):
    return base64.b64decode(segment + "=" * (-len(segment) % 4))


def test_type_id_sel_16_et_empreinte_32_octets():
    h = mdp.hacher(MOT)
    segments = h.split("$")
    assert segments[1] == "argon2id"
    assert len(_decoder(segments[-2])) == 16
    assert len(_decoder(segments[-1])) == 32


def test_verification_reelle_sur_hash_factice(monkeypatch):
    appels = []
    reel = mdp._HASHER.verify

    class Espion:
        def verify(self, empreinte, valeur):
            appels.append(empreinte)
            return reel(empreinte, valeur)

    monkeypatch.setattr(mdp, "_HASHER", Espion())
    assert mdp.verifier_factice(MOT) is False
    assert appels == [mdp._HASH_FACTICE]


def test_hash_factice_aux_parametres_courants():
    assert mdp.a_rehacher(mdp._HASH_FACTICE) is False


def test_semaphore_limite_a_deux_verifications_concurrentes(monkeypatch):
    etat = {"actuel": 0, "max": 0}
    verrou = threading.Lock()

    class Faux:
        def verify(self, empreinte, valeur):
            with verrou:
                etat["actuel"] += 1
                etat["max"] = max(etat["max"], etat["actuel"])
            time.sleep(0.1)
            with verrou:
                etat["actuel"] -= 1
            return True

    monkeypatch.setattr(mdp, "_HASHER", Faux())
    fils = [threading.Thread(target=mdp.verifier, args=("h", MOT)) for _ in range(4)]
    for f in fils:
        f.start()
    for f in fils:
        f.join()
    assert etat["max"] == 2
