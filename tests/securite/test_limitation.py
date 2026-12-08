"""Limitation des tentatives de connexion (menace M1, docs/conception.md 4.4)."""

import dataclasses
import threading
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from starlette.requests import Request

from app import db
from app.main import create_app
from app.securite import limitation, mots_de_passe

T0 = datetime(2026, 12, 6, 9, 0, tzinfo=timezone.utc)


def requete(entetes=None, client=("203.0.113.9", 4000)):
    brut = [(k.lower().encode(), v.encode()) for k, v in (entetes or {}).items()]
    return Request({"type": "http", "headers": brut, "client": client, "method": "GET", "path": "/"})


def nb(connexion, motif):
    return connexion.execute("SELECT COUNT(*) FROM tentatives_connexion WHERE cle LIKE ?", (motif,)).fetchone()[0]


# --- unités ---
@pytest.fixture
def cles(configuration):
    return limitation.construire_cles(configuration, "Marie", "203.0.113.9")


def test_cles_sont_des_empreintes(cles):
    assert cles.compte.startswith("compte:") and cles.ip.startswith("ip:")
    assert "marie" not in cles.compte.lower() and "203.0.113.9" not in cles.ip


def test_repr_de_cles_ne_montre_aucune_empreinte(cles):
    texte = repr(cles)
    assert cles.compte not in texte and cles.ip not in texte
    assert cles.compte.split(":", 1)[1] not in texte and cles.ip.split(":", 1)[1] not in texte


def test_cle_compte_normalisee(configuration):
    a = limitation.construire_cles(configuration, "Marie", "1.1.1.1")
    b = limitation.construire_cles(configuration, "  marie ", "1.1.1.1")
    c = limitation.construire_cles(configuration, "paul", "1.1.1.1")
    assert a.compte == b.compte != c.compte
    assert a.ip == c.ip


def test_cles_dependent_de_la_cle_secrete(configuration):
    autre = dataclasses.replace(configuration, cle_secrete=b"une-autre-cle-secrete-de-test-0123456789")
    assert limitation.construire_cles(autre, "marie", "1.1.1.1") != limitation.construire_cles(
        configuration, "marie", "1.1.1.1"
    )


def test_seuil_compte_et_levee_automatique(connexion, cles, horloge_figee):
    horloge_figee(T0)
    for _ in range(4):
        limitation.enregistrer_echec(connexion, cles)
    assert not limitation.est_bloque(connexion, cles)
    limitation.enregistrer_echec(connexion, cles)  # 5e échec
    assert limitation.est_bloque(connexion, cles)
    horloge_figee(T0 + timedelta(minutes=15) - timedelta(seconds=1))
    assert limitation.est_bloque(connexion, cles)
    horloge_figee(T0 + timedelta(minutes=15))
    assert not limitation.est_bloque(connexion, cles)  # sans aucune action


def test_seuil_ip(connexion, configuration, horloge_figee):
    horloge_figee(T0)
    for i in range(19):
        limitation.enregistrer_echec(connexion, limitation.construire_cles(configuration, f"id{i}", "9.9.9.9"))
    assert not limitation.est_bloque(connexion, limitation.construire_cles(configuration, "nouveau", "9.9.9.9"))
    limitation.enregistrer_echec(connexion, limitation.construire_cles(configuration, "id19", "9.9.9.9"))
    assert limitation.est_bloque(connexion, limitation.construire_cles(configuration, "nouveau", "9.9.9.9"))
    assert not limitation.est_bloque(connexion, limitation.construire_cles(configuration, "nouveau", "8.8.8.8"))


def test_succes_efface_le_compte_pas_l_ip(connexion, cles):
    for _ in range(3):
        limitation.enregistrer_echec(connexion, cles)
    limitation.enregistrer_succes(connexion, cles)
    assert nb(connexion, "compte:%") == 0
    assert nb(connexion, "ip:%") == 3


def test_echecs_de_plus_de_24_heures_supprimes(connexion, cles, horloge_figee):
    horloge_figee(T0)
    limitation.enregistrer_echec(connexion, cles)
    horloge_figee(T0 + timedelta(hours=24, seconds=1))
    limitation.enregistrer_echec(connexion, cles)
    assert nb(connexion, "%") == 2  # seuls les deux échecs récents


def test_ip_sans_proxy_ignore_x_forwarded_for(configuration):
    r = requete({"X-Forwarded-For": "1.2.3.4"})
    assert limitation.ip_client(r, configuration) == "203.0.113.9"


def test_ip_avec_proxy_de_confiance_derniere_entree(configuration):
    confiance = dataclasses.replace(configuration, proxy_de_confiance=True)
    r = requete({"X-Forwarded-For": "6.6.6.6, 1.2.3.4"})
    assert limitation.ip_client(r, confiance) == "1.2.3.4"  # l'entrée du client (6.6.6.6) est falsifiable
    assert limitation.ip_client(requete(), confiance) == "203.0.113.9"
    assert limitation.ip_client(requete(client=None), configuration) == "inconnue"


# --- HTTP ---
@pytest.fixture
def espion_argon(monkeypatch):
    appels = []
    reel = mots_de_passe.verifier

    def espion(empreinte, mot_de_passe):
        appels.append(1)
        return reel(empreinte, mot_de_passe)

    monkeypatch.setattr(mots_de_passe, "verifier", espion)
    return appels


def echouer(client, outils, n, mot_de_passe="mauvais-mot-de-passe-1"):
    for _ in range(n):
        assert outils.se_connecter(client, mot_de_passe=mot_de_passe).status_code == 401


# --- sécurité n°5 ---
def test_cinq_echecs_puis_blocage_meme_avec_le_bon_mot_de_passe(navigateur, outils, horloge_figee, espion_argon):
    horloge_figee(T0)
    echouer(navigateur, outils, 5)
    assert len(espion_argon) == 5
    reponse = outils.se_connecter(navigateur)  # bon mot de passe
    assert reponse.status_code == 429
    assert "session" not in " ".join(reponse.headers.get_list("set-cookie"))
    assert len(espion_argon) == 5  # refusée AVANT tout calcul argon2
    horloge_figee(T0 + timedelta(minutes=14, seconds=59))
    assert outils.se_connecter(navigateur).status_code == 429
    assert len(espion_argon) == 5
    horloge_figee(T0 + timedelta(minutes=15))  # levée sans aucune action
    reponse = outils.se_connecter(navigateur)
    assert reponse.status_code == 303 and reponse.headers["location"] == "/formateur/mot-de-passe"


def test_requetes_refusees_ne_prolongent_pas_le_blocage(navigateur, outils, horloge_figee):
    horloge_figee(T0)
    echouer(navigateur, outils, 5)
    horloge_figee(T0 + timedelta(minutes=10))
    assert outils.se_connecter(navigateur).status_code == 429
    horloge_figee(T0 + timedelta(minutes=15))
    assert outils.se_connecter(navigateur).status_code == 303


def test_blocage_du_compte_independant_de_la_casse_de_l_identifiant(navigateur, outils, horloge_figee):
    horloge_figee(T0)
    for _ in range(5):
        outils.se_connecter(navigateur, identifiant="FORMATEUR-TEST", mot_de_passe="x" * 14)
    assert outils.se_connecter(navigateur).status_code == 429


def test_blocage_d_un_identifiant_inconnu_identique(navigateur, outils, horloge_figee, espion_argon):
    horloge_figee(T0)
    for _ in range(5):
        assert outils.se_connecter(navigateur, identifiant="inconnu-du-systeme", mot_de_passe="x" * 14).status_code == 401
    assert outils.se_connecter(navigateur, identifiant="inconnu-du-systeme", mot_de_passe="x" * 14).status_code == 429


# --- sécurité n°6 ---
def test_vingt_echecs_meme_ip_bloquent_l_ip(navigateur, outils, horloge_figee):
    horloge_figee(T0)
    for i in range(20):  # identifiants variés, X-Forwarded-For varié : sans proxy de confiance, ignoré
        reponse = outils.se_connecter(
            navigateur, identifiant=f"inconnu-{i}", mot_de_passe="x" * 14, **{"X-Forwarded-For": f"10.0.0.{i}"}
        )
        assert reponse.status_code == 401
    reponse = outils.se_connecter(navigateur, **{"X-Forwarded-For": "10.9.9.9"})  # bon identifiant, bon mot de passe
    assert reponse.status_code == 429
    horloge_figee(T0 + timedelta(minutes=15))
    assert outils.se_connecter(navigateur).status_code == 303


def test_x_forwarded_for_pris_en_compte_derriere_un_proxy_de_confiance(configuration, env_formateur, outils, horloge_figee):
    horloge_figee(T0)
    confiance = dataclasses.replace(configuration, proxy_de_confiance=True)
    with TestClient(create_app(confiance, env=env_formateur), base_url="https://testserver") as client:
        for i in range(20):
            reponse = outils.se_connecter(
                client, identifiant=f"inconnu-{i}", mot_de_passe="x" * 14, **{"X-Forwarded-For": f"10.0.0.{i}"}
            )
            assert reponse.status_code == 401
        # chaque échec venait d'une adresse différente : aucune n'est bloquée
        assert outils.se_connecter(client, **{"X-Forwarded-For": "10.9.9.9"}).status_code == 303


# --- sécurité n°7 ---
def test_succes_reinitialise_le_compteur_compte_pas_celui_de_l_ip(navigateur, outils, connexion, horloge_figee):
    horloge_figee(T0)
    echouer(navigateur, outils, 4)
    assert outils.se_connecter(navigateur).status_code == 303
    assert nb(connexion, "compte:%") == 0
    assert nb(connexion, "ip:%") == 4
    # le compteur « compte » repart de zéro : 4 nouveaux échecs ne bloquent pas, le 5e oui
    echouer(navigateur, outils, 4)
    assert outils.se_connecter(navigateur).status_code == 303
    echouer(navigateur, outils, 5)
    assert outils.se_connecter(navigateur).status_code == 429


def test_entrees_hors_bornes_sont_des_echecs_sans_calcul_argon(navigateur, outils, connexion, espion_argon):
    assert outils.se_connecter(navigateur, identifiant="i" * 65).status_code == 401
    assert outils.se_connecter(navigateur, mot_de_passe="m" * 257).status_code == 401
    assert outils.se_connecter(navigateur, mot_de_passe="").status_code == 401
    assert espion_argon == []
    assert nb(connexion, "compte:%") >= 1  # comptés comme des échecs


# --- course : réservation atomique (C1) ---
def test_reservation_simultanee_exactement_cinq(configuration, connexion, cles):
    """N fils synchronisés : exactement SEUIL_COMPTE réservations, les autres sont refusées."""
    n = 16
    barriere = threading.Barrier(n, timeout=10)
    resultats = []

    def tentative():
        base = db.connecter(configuration.chemin_base)
        try:
            barriere.wait()
            resultats.append(limitation.reserver_tentative(base, cles))
        finally:
            base.close()

    fils = [threading.Thread(target=tentative) for _ in range(n)]
    for f in fils:
        f.start()
    for f in fils:
        f.join()
    assert len(resultats) == n
    assert sum(r is not None for r in resultats) == limitation.SEUIL_COMPTE
    assert nb(connexion, "compte:%") == limitation.SEUIL_COMPTE and nb(connexion, "ip:%") == limitation.SEUIL_COMPTE


def test_reservation_bloquee_n_enregistre_rien(connexion, cles, horloge_figee):
    horloge_figee(T0)
    for _ in range(limitation.SEUIL_COMPTE):
        assert limitation.reserver_tentative(connexion, cles) is not None
    assert limitation.reserver_tentative(connexion, cles) is None
    assert nb(connexion, "%") == 2 * limitation.SEUIL_COMPTE


def test_confirmer_succes_supprime_comptes_et_la_seule_ligne_ip_reservee(connexion, cles, horloge_figee):
    horloge_figee(T0)
    limitation.reserver_tentative(connexion, cles)
    reservation = limitation.reserver_tentative(connexion, cles)
    limitation.confirmer_succes(connexion, cles, reservation)
    assert nb(connexion, "compte:%") == 0
    assert nb(connexion, "ip:%") == 1  # l'autre ligne « ip » reste


def test_annuler_reservation_supprime_les_deux_lignes(connexion, cles, horloge_figee):
    horloge_figee(T0)
    limitation.reserver_tentative(connexion, cles)
    reservation = limitation.reserver_tentative(connexion, cles)
    limitation.annuler_reservation(connexion, reservation)
    assert nb(connexion, "compte:%") == 1 and nb(connexion, "ip:%") == 1
