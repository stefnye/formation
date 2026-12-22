import base64
import threading
import time
from contextlib import contextmanager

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


# --- M1 : acquisition non bloquante (constat B2) ---
@contextmanager
def places_prises(monkeypatch, delai=0.0):
    """Tient les deux places de calcul argon2 ; délai d'attente ramené à `delai`."""
    monkeypatch.setattr(mdp, "DELAI_ATTENTE_S", delai)
    pris = 0
    try:
        for _ in range(2):
            assert mdp._SEMAPHORE.acquire(blocking=False)
            pris += 1
        yield
    finally:
        for _ in range(pris):
            mdp._SEMAPHORE.release()


@pytest.fixture
def espion_calcul(monkeypatch):
    """Compte les appels réels à argon2 (hachage et vérification)."""
    appels = []
    hasher = type(mdp._HASHER)
    verify, hash_ = hasher.verify, hasher.hash

    def espion_verify(self, *a, **k):
        appels.append("verify")
        return verify(self, *a, **k)

    def espion_hash(self, *a, **k):
        appels.append("hash")
        return hash_(self, *a, **k)

    monkeypatch.setattr(hasher, "verify", espion_verify)
    monkeypatch.setattr(hasher, "hash", espion_hash)
    return appels


def _dans_un_fil(fonction, *args):
    """Exécute `fonction` dans un fil ; renvoie (résultat, exception, fil_encore_actif après 5 s)."""
    sortie = {}

    def cible():
        try:
            sortie["valeur"] = fonction(*args)
        except BaseException as erreur:  # noqa: BLE001 - relayée au test
            sortie["erreur"] = erreur

    fil = threading.Thread(target=cible, daemon=True)
    fil.start()
    fil.join(5)
    return sortie, fil


def test_occupe_sans_calcul_ni_attente(monkeypatch, espion_calcul):
    """Mutation « acquisition bloquante » : le fil reste bloqué ; « calcul malgré le refus » : espion non vide."""
    h = mdp.hacher(MOT)
    espion_calcul.clear()
    with places_prises(monkeypatch):
        sortie_v, fil_v = _dans_un_fil(mdp.verifier, h, MOT)
        sortie_h, fil_h = _dans_un_fil(mdp.hacher, MOT)
        sortie_f, fil_f = _dans_un_fil(mdp.verifier_factice, MOT)
    for fil in (fil_v, fil_h, fil_f):  # les places sont rendues : un fil bloqué se termine ici
        fil.join(5)
    for sortie in (sortie_v, sortie_h, sortie_f):
        assert isinstance(sortie.get("erreur"), mdp.Occupe), sortie
    assert espion_calcul == []


def test_occupe_rendu_sans_attendre_la_liberation(monkeypatch):
    """Le refus intervient pendant que les places sont encore tenues (pas après leur libération)."""
    with places_prises(monkeypatch):
        sortie, fil = _dans_un_fil(mdp.verifier, "x", MOT)
        assert not fil.is_alive()
        assert isinstance(sortie.get("erreur"), mdp.Occupe)


def test_une_place_liberee_pendant_le_delai_est_utilisee(monkeypatch):
    """Mutation « refus immédiat sans attendre » : une charge brève ne doit pas produire de 503."""
    h = mdp.hacher(MOT)
    with places_prises(monkeypatch, delai=5.0):
        minuteur = threading.Timer(0.3, mdp._SEMAPHORE.release)
        minuteur.start()
        try:
            assert mdp.verifier(h, MOT) is True
        finally:
            minuteur.join()
            assert mdp._SEMAPHORE.acquire(blocking=False)  # rééquilibre pour la sortie du contexte


def test_le_delai_est_borne(monkeypatch):
    with places_prises(monkeypatch, delai=0.3):
        debut = time.monotonic()
        sortie, fil = _dans_un_fil(mdp.verifier, "x", MOT)
        duree = time.monotonic() - debut
    fil.join(5)
    assert isinstance(sortie.get("erreur"), mdp.Occupe)
    assert 0.25 <= duree < 3


def test_les_places_sont_rendues_apres_refus_et_apres_erreur(monkeypatch):
    """Non-blocage : ni un refus, ni une empreinte invalide ne gardent une place ; tout repart ensuite."""
    with places_prises(monkeypatch):
        sortie, fil = _dans_un_fil(mdp.verifier, "x", MOT)
    fil.join(5)
    assert isinstance(sortie.get("erreur"), mdp.Occupe)
    for _ in range(5):
        assert mdp.verifier("en-clair", MOT) is False  # empreinte invalide : exception interne, place rendue
    assert mdp._SEMAPHORE.acquire(blocking=False) and mdp._SEMAPHORE.acquire(blocking=False)
    mdp._SEMAPHORE.release()
    mdp._SEMAPHORE.release()
    h = mdp.hacher(MOT)
    assert mdp.verifier(h, MOT) is True


# --- M1b : valeurs réelles (aucun remplacement du délai) ---
def test_valeurs_du_delai_et_des_en_tetes():
    assert mdp.DELAI_ATTENTE_S == 2.0
    assert mdp.ENTETES_OCCUPE == {"Retry-After": "5"}


def test_delai_reel_sans_remplacement():
    """Deux places tenues : `verifier` renonce après environ 2 s (tue un délai de 30 s, et un délai nul)."""
    h = mdp.hacher(MOT)
    pris = 0
    try:
        for _ in range(2):
            assert mdp._SEMAPHORE.acquire(blocking=False)
            pris += 1
        debut = time.monotonic()
        sortie, fil = _dans_un_fil(mdp.verifier, h, MOT)
        duree = time.monotonic() - debut
        assert not fil.is_alive(), "toujours en attente après 5 s"
    finally:
        for _ in range(pris):
            mdp._SEMAPHORE.release()
    assert isinstance(sortie.get("erreur"), mdp.Occupe)
    assert 1.9 <= duree < 3
