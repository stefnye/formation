"""Limitation des tentatives de connexion (menace M1, docs/conception.md 4.4)."""

import dataclasses
import hashlib
import ipaddress
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.requests import Request
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from app import db
from app.main import create_app
from app.securite import limitation, mots_de_passe
from tests.conftest import JETON_APPAREIL_FAUX_TEST, MDP_NOUVEAU_TEST

T0 = datetime(2026, 12, 6, 9, 0, tzinfo=timezone.utc)


def requete(entetes=None, client=("203.0.113.9", 4000)):
    brut = [(k.lower().encode(), v.encode()) for k, v in (entetes or {}).items()]
    return Request({"type": "http", "headers": brut, "client": client, "method": "GET", "path": "/"})


PROXY = "172.30.0.2"  # adresse du proxy de confiance dans les tests
RESEAU_PROXY = "172.30.0.0/24"
# Adresses de test qui ne doivent apparaître dans aucun journal (absentes de la liste commune, voir blocages M3).
ADRESSES_DE_TEST = ("172.30.0.", "203.0.113.", "192.0.2.", "2001:db8")


def derriere_proxy(configuration, *reseaux):
    reseaux = reseaux or (RESEAU_PROXY,)
    return dataclasses.replace(configuration, adresses_proxy=tuple(ipaddress.ip_network(r) for r in reseaux))


def client_proxy(configuration, env, adresse=PROXY):
    return TestClient(create_app(configuration, env=env), base_url="https://testserver", client=(adresse, 40000))


def aucune_adresse_journalisee(caplog):
    texte = "\n".join(f"{r.getMessage()} {r.exc_text or ''}" for r in caplog.get_records("call")
                      if r.name.split(".")[0] not in ("httpx", "httpcore"))
    for adresse in ADRESSES_DE_TEST:
        assert adresse not in texte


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


def _ip(configuration, xff=None, client=PROXY):
    entetes = {} if xff is None else {"X-Forwarded-For": xff}
    return limitation.ip_client(requete(entetes, client=(client, 4000)), configuration)


def test_ip_sans_proxy_declare_ignore_x_forwarded_for(configuration):
    assert configuration.adresses_proxy == ()
    for connexion in ("203.0.113.9", "127.0.0.1", PROXY):
        assert _ip(configuration, "192.0.2.1", client=connexion) == connexion


def test_ip_x_forwarded_for_ignore_depuis_une_adresse_hors_liste(configuration):
    confiance = derriere_proxy(configuration)
    for connexion in ("203.0.113.9", "127.0.0.1", "172.30.1.2", "::1", "testclient"):
        assert _ip(confiance, "192.0.2.1", client=connexion) == connexion


def test_ip_prise_depuis_une_adresse_listee_ou_un_reseau(configuration):
    assert _ip(derriere_proxy(configuration, PROXY), "192.0.2.1") == "192.0.2.1"
    assert _ip(derriere_proxy(configuration, PROXY), "192.0.2.1", client="172.30.0.3") == "172.30.0.3"
    assert _ip(derriere_proxy(configuration), "192.0.2.1", client="172.30.0.200") == "192.0.2.1"
    assert _ip(derriere_proxy(configuration, "2001:db8:ffff::/48"), "192.0.2.1", "2001:db8:ffff::7") == "192.0.2.1"
    plusieurs = derriere_proxy(configuration, "10.0.0.1", RESEAU_PROXY)
    assert _ip(plusieurs, "192.0.2.1") == "192.0.2.1"
    assert _ip(derriere_proxy(configuration), "192.0.2.1", client="::ffff:172.30.0.2") == "192.0.2.1"


def test_ip_premiere_en_partant_de_la_droite_hors_des_proxys(configuration):
    """Mutations « première entrée » et « dernière entrée sans contrôle de confiance »."""
    confiance = derriere_proxy(configuration)
    assert _ip(confiance, "6.6.6.6, 203.0.113.9") == "203.0.113.9"
    assert _ip(confiance, "6.6.6.6, 203.0.113.9, 172.30.0.9") == "203.0.113.9"
    assert _ip(confiance, "6.6.6.6,203.0.113.9 ,172.30.0.9,  172.30.0.2") == "203.0.113.9"
    assert _ip(confiance, "6.6.6.6, illisible") == "illisible"  # jamais l'entrée de gauche, falsifiable
    assert limitation.agreger_ip(_ip(confiance, "6.6.6.6, illisible")) == "inconnue"


def test_ip_chaine_entierement_de_confiance_entree_la_plus_a_gauche(configuration):
    assert _ip(derriere_proxy(configuration), "172.30.0.7, 172.30.0.9") == "172.30.0.7"


def test_ip_plusieurs_en_tetes_reunis_dans_l_ordre(configuration):
    """Mutation « premier en-tête seulement » : le client choisirait son adresse."""
    brut = [(b"x-forwarded-for", b"6.6.6.6"), (b"x-forwarded-for", b"203.0.113.9")]
    r = Request({"type": "http", "headers": brut, "client": (PROXY, 4000), "method": "GET", "path": "/"})
    assert limitation.ip_client(r, derriere_proxy(configuration)) == "203.0.113.9"


def test_ip_en_tete_absent_vide_ou_demesure_adresse_de_la_connexion(configuration):
    confiance = derriere_proxy(configuration)
    assert limitation.TAILLE_MAX_X_FORWARDED_FOR == 1000
    assert _ip(confiance) == PROXY
    assert _ip(confiance, "") == PROXY
    juste = "a" * (1000 - len(", 192.0.2.1")) + ", 192.0.2.1"
    assert len(juste) == 1000
    assert _ip(confiance, juste) == "192.0.2.1"
    assert _ip(confiance, "a" + juste) == PROXY


def test_ip_sans_connexion_connue(configuration):
    for conf in (configuration, derriere_proxy(configuration)):
        r = requete({"X-Forwarded-For": "192.0.2.1"}, client=None)
        assert limitation.ip_client(r, conf) == "inconnue"


@pytest.mark.parametrize("connexion", [PROXY, "203.0.113.50"])
@pytest.mark.parametrize(
    "xff", ["6.6.6.6, 203.0.113.9", "6.6.6.6, 203.0.113.9, 172.30.0.9", "172.30.0.7, 172.30.0.9", "2001:db8::5"]
)
def test_ip_identique_qu_uvicorn_ait_deja_reecrit_ou_non(configuration, connexion, xff):
    """Uvicorn avec la même liste de proxys : le résultat ne change pas."""
    confiance = derriere_proxy(configuration)
    attendu = _ip(confiance, xff, client=connexion)
    vu = {}

    async def application(scope, receive, send):
        vu["ip"] = limitation.ip_client(Request(scope), confiance)

    portee = {"type": "http", "headers": [(b"x-forwarded-for", xff.encode())], "client": (connexion, 4000),
              "method": "GET", "path": "/", "scheme": "http"}
    coroutine = ProxyHeadersMiddleware(application, trusted_hosts=RESEAU_PROXY)(portee, None, None)
    with pytest.raises(StopIteration):  # aucune attente réelle : pas de boucle d'événements
        coroutine.send(None)
    assert vu["ip"] == attendu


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


def test_x_forwarded_for_pris_en_compte_derriere_un_proxy_de_confiance(
    configuration, env_formateur, outils, horloge_figee, caplog
):
    horloge_figee(T0)
    with client_proxy(derriere_proxy(configuration), env_formateur) as client:
        for i in range(20):
            reponse = outils.se_connecter(
                client, identifiant=f"inconnu-{i}", mot_de_passe="x" * 14, **{"X-Forwarded-For": f"10.0.0.{i}"}
            )
            assert reponse.status_code == 401
        # chaque échec venait d'une adresse différente : aucune n'est bloquée
        assert outils.se_connecter(client, **{"X-Forwarded-For": "10.9.9.9"}).status_code == 303
    aucune_adresse_journalisee(caplog)


def test_x_forwarded_for_d_une_connexion_hors_liste_ne_contourne_pas_le_seuil(
    configuration, env_formateur, outils, horloge_figee, caplog
):
    """I5 : accès direct au port avec un en-tête forgé."""
    horloge_figee(T0)
    with client_proxy(derriere_proxy(configuration), env_formateur, adresse="203.0.113.66") as client:
        _echecs_depuis(client, outils, [f"192.0.2.{i + 1}" for i in range(20)])
        assert outils.se_connecter(client, **{"X-Forwarded-For": "192.0.2.200"}).status_code == 429
    aucune_adresse_journalisee(caplog)


@pytest.mark.parametrize("xff", ["", "n'importe quoi", "6.6.6.6, " + "x" * 2000, ",,,", "999.999.999.999"])
def test_le_formateur_se_connecte_quel_que_soit_l_en_tete(configuration, env_formateur, outils, xff, caplog):
    """Non-blocage : en-tête illisible ou démesuré, aucune erreur."""
    with client_proxy(derriere_proxy(configuration), env_formateur) as client:
        assert outils.se_connecter(client, **{"X-Forwarded-For": xff}).status_code == 303
    aucune_adresse_journalisee(caplog)


# --- sécurité n°7 ---
def test_succes_reinitialise_le_compteur_compte_pas_celui_de_l_ip(navigateur, outils, connexion, horloge_figee):
    horloge_figee(T0)
    echouer(navigateur, outils, 4)
    assert outils.se_connecter(navigateur).status_code == 303
    assert nb(connexion, "compte:%") == 0
    assert nb(connexion, "ip:%") == 4
    # le compteur « compte » repart de zéro : 4 nouveaux échecs ne bloquent pas, le 5e oui
    # (cookie d'appareil retiré après chaque succès : c'est le compteur du compte qui est visé)
    navigateur.cookies.delete(limitation.NOM_COOKIE_APPAREIL)
    echouer(navigateur, outils, 4)
    assert nb(connexion, "compte:%") == 4
    assert outils.se_connecter(navigateur).status_code == 303
    navigateur.cookies.delete(limitation.NOM_COOKIE_APPAREIL)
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


# --- M1 : clé « IP » agrégée (constats B2 et I1) ---
def _cle_ip(configuration, ip):
    return limitation.construire_cles(configuration, "Marie", ip).ip


def test_ipv6_du_meme_64_partagent_la_cle(configuration):
    """Mutation « adresse complète » : les deux clés différeraient."""
    assert _cle_ip(configuration, "2001:db8::1") == _cle_ip(configuration, "2001:db8::ffff")
    assert _cle_ip(configuration, "2001:db8:0:1::1") == _cle_ip(configuration, "2001:db8:0:1:ffff:ffff:ffff:ffff")
    assert _cle_ip(configuration, "2001:0DB8:0000:0001::A") == _cle_ip(configuration, "2001:db8:0:1::a")  # écritures


def test_ipv6_de_64_differents_ont_des_cles_differentes(configuration):
    """Mutation « /32 ou /48 » (regroupement trop large : un abonné bloquerait les autres)."""
    assert _cle_ip(configuration, "2001:db8:0:1::1") != _cle_ip(configuration, "2001:db8::1")
    assert _cle_ip(configuration, "2001:db8:0:1::1") != _cle_ip(configuration, "2001:db8:0:2::1")
    assert _cle_ip(configuration, "2001:db8:0:0:8000::1") == _cle_ip(configuration, "2001:db8::1")  # bit 65 : même /64
    assert _cle_ip(configuration, "2001:db8:0:8000::1") != _cle_ip(configuration, "2001:db8::1")  # dernier bit du /64


def test_ipv4_reste_entiere(configuration):
    """Mutation « /24 » ou « /64 appliqué à l'IPv4 »."""
    assert _cle_ip(configuration, "192.0.2.1") != _cle_ip(configuration, "192.0.2.2")
    assert _cle_ip(configuration, "192.0.2.1") == _cle_ip(configuration, "192.0.2.1")
    assert _cle_ip(configuration, "192.0.2.1") != _cle_ip(configuration, "192.0.3.1")


def test_ipv4_mappee_en_ipv6_vaut_l_ipv4(configuration):
    """Mutation « mappée traitée comme IPv6 » : les /64 d'une IPv4 mappée seraient tous la même clé."""
    assert _cle_ip(configuration, "::ffff:192.0.2.1") == _cle_ip(configuration, "192.0.2.1")
    assert _cle_ip(configuration, "::ffff:c000:201") == _cle_ip(configuration, "192.0.2.1")
    assert _cle_ip(configuration, "::ffff:192.0.2.1") != _cle_ip(configuration, "::ffff:192.0.2.2")


def test_adresse_illisible_ou_absente_une_cle_unique(configuration):
    inconnue = _cle_ip(configuration, "inconnue")
    for illisible in ("", "pas-une-adresse", "999.1.1.1", "2001:db8::zz", "1.2.3"):
        assert _cle_ip(configuration, illisible) == inconnue, illisible
    assert inconnue != _cle_ip(configuration, "192.0.2.1")
    assert limitation.ip_client(requete(client=None), configuration) == "inconnue"


def test_agreger_ip_ne_leve_jamais(configuration):
    for valeur in ("fe80::1%eth0", " 192.0.2.1 ", "::", "::1", "0.0.0.0", "x" * 500, "\x00"):
        assert isinstance(limitation.agreger_ip(valeur), str)


def _echecs_depuis(client, outils, adresses):
    for i, adresse in enumerate(adresses):
        reponse = outils.se_connecter(
            client, identifiant=f"inconnu-{i}", mot_de_passe="x" * 14, **{"X-Forwarded-For": adresse}
        )
        assert reponse.status_code == 401


def test_vingt_echecs_depuis_un_meme_64_bloquent_les_adresses_du_64(configuration, env_formateur, outils, horloge_figee):
    """Constat B2 : une adresse IPv6 par requête ne contourne plus le seuil de 20."""
    horloge_figee(T0)
    with client_proxy(derriere_proxy(configuration), env_formateur) as client:
        _echecs_depuis(client, outils, [f"2001:db8:0:1::{i + 1:x}" for i in range(20)])
        reponse = outils.se_connecter(client, **{"X-Forwarded-For": "2001:db8:0:1:ffff::9"})  # bons identifiants
        assert reponse.status_code == 429
        # un autre /64 n'est pas touché
        assert outils.se_connecter(client, **{"X-Forwarded-For": "2001:db8:0:2::1"}).status_code == 303


def test_vingt_echecs_depuis_vingt_64_differents_ne_bloquent_personne(configuration, env_formateur, outils, horloge_figee):
    """Témoin : le regroupement ne dépasse pas le /64 (mutation « /48 » ou « /32 »)."""
    horloge_figee(T0)
    with client_proxy(derriere_proxy(configuration), env_formateur) as client:
        _echecs_depuis(client, outils, [f"2001:db8:0:{i + 1:x}::1" for i in range(20)])
        assert outils.se_connecter(client, **{"X-Forwarded-For": "2001:db8:0:ff::1"}).status_code == 303


def test_ipv4_mappee_et_ipv4_partagent_le_compteur_en_route(configuration, env_formateur, outils, horloge_figee):
    horloge_figee(T0)
    with client_proxy(derriere_proxy(configuration), env_formateur) as client:
        _echecs_depuis(client, outils, ["192.0.2.7", "::ffff:192.0.2.7"] * 10)
        assert outils.se_connecter(client, **{"X-Forwarded-For": "192.0.2.7"}).status_code == 429
        assert outils.se_connecter(client, **{"X-Forwarded-For": "192.0.2.8"}).status_code == 303


def test_abandonner_reservation_supprime_les_deux_lignes_en_transaction(connexion, cles, horloge_figee):
    horloge_figee(T0)
    autre = limitation.reserver_tentative(connexion, cles)
    reservation = limitation.reserver_tentative(connexion, cles)
    assert nb(connexion, "%") == 4
    limitation.abandonner_reservation(connexion, reservation)
    assert nb(connexion, "%") == 2  # seule la réservation abandonnée est retirée
    assert not connexion.in_transaction
    assert autre is not None


# --- M9 : appareil reconnu (conception 15.3 I2) ----------------------------------------------------------------


def _creer_compte(connexion):
    connexion.execute(
        "INSERT INTO formateur (id, identifiant, mot_de_passe_hash, doit_changer_mdp, mdp_env_hash) "
        "VALUES (1, 'formateur-x', '$argon2id$v=19$aaa', 0, '$argon2id$v=19$bbb')"
    )


@pytest.fixture
def appareil(connexion, horloge_figee):
    """Compte et jeton d'appareil reconnu, horloge figée à T0."""
    horloge_figee(T0)
    _creer_compte(connexion)
    return limitation.renouveler_appareil(connexion, 1, None)


def nb_appareils(connexion):
    return connexion.execute("SELECT COUNT(*) FROM appareils_reconnus").fetchone()[0]


def _bloquer_le_compte(connexion, cles):
    """Cinq échecs d'un client sans cookie d'appareil."""
    for _ in range(limitation.SEUIL_COMPTE):
        assert limitation.reserver_tentative(connexion, cles) is not None


def test_valeurs_de_l_appareil_reconnu():
    assert limitation.DUREE_APPAREIL_SECONDES == 90 * 24 * 3600
    assert limitation.NOM_COOKIE_APPAREIL == "__Host-appareil"
    assert limitation.TAILLE_MAX_JETON_APPAREIL == 128
    assert limitation.SEUIL_COMPTE == 5


def test_le_jeton_est_aleatoire_et_seule_son_empreinte_est_en_base(connexion, appareil, horloge_figee):
    autre = limitation.renouveler_appareil(connexion, 1, None)
    assert appareil != autre and len(appareil) == len(autre) == 43  # token_urlsafe(32) : 256 bits
    lignes = connexion.execute("SELECT * FROM appareils_reconnus").fetchall()
    assert len(lignes) == 2
    assert hashlib.sha256(appareil.encode()).hexdigest() in {ligne["jeton_hash"] for ligne in lignes}
    assert all(appareil not in str(tuple(ligne)) and autre not in str(tuple(ligne)) for ligne in lignes)
    assert {ligne["expire_le"] for ligne in lignes} == {int(T0.timestamp()) + 90 * 24 * 3600}


def test_appareil_reconnu_exempte_du_blocage_du_compte(connexion, cles, appareil):
    _bloquer_le_compte(connexion, cles)
    assert limitation.reserver_tentative(connexion, cles) is None
    assert limitation.reserver_tentative(connexion, cles, appareil) is not None


def test_appareil_reconnu_garde_son_compteur_de_cinq_echecs(connexion, cles, appareil):
    for _ in range(limitation.SEUIL_COMPTE):
        assert limitation.reserver_tentative(connexion, cles, appareil) is not None
    assert limitation.reserver_tentative(connexion, cles, appareil) is None
    assert nb(connexion, "appareil:%") == limitation.SEUIL_COMPTE
    assert nb(connexion, "compte:%") == 0  # M9b : jamais comptés pour le compte
    assert nb(connexion, "ip:%") == limitation.SEUIL_COMPTE  # comptés pour l'IP


def test_echecs_de_l_appareil_ne_bloquent_pas_les_autres(connexion, cles, appareil):
    for _ in range(limitation.SEUIL_COMPTE):
        limitation.reserver_tentative(connexion, cles, appareil)
    assert limitation.reserver_tentative(connexion, cles) is not None


def test_succes_par_l_appareil_ne_debloque_pas_un_tiers(connexion, cles, appareil):
    _bloquer_le_compte(connexion, cles)
    reservation = limitation.reserver_tentative(connexion, cles, appareil)
    limitation.confirmer_succes(connexion, cles, reservation)
    assert nb(connexion, "compte:%") == limitation.SEUIL_COMPTE
    assert limitation.reserver_tentative(connexion, cles) is None


def test_blocage_de_l_appareil_independant_du_compte(connexion, cles, appareil):
    """Compteur du compte vide : l'appareil bloqué le reste (pas de repli sur le compteur du compte)."""
    for _ in range(limitation.SEUIL_COMPTE):
        limitation.reserver_tentative(connexion, cles, appareil)
    limitation.enregistrer_succes(connexion, cles)  # efface le seul compteur « compte »
    assert limitation.reserver_tentative(connexion, cles, appareil) is None
    assert limitation.reserver_tentative(connexion, cles) is not None


def test_les_compteurs_de_deux_appareils_sont_distincts(connexion, cles, appareil):
    autre = limitation.renouveler_appareil(connexion, 1, None)
    for _ in range(limitation.SEUIL_COMPTE):
        limitation.reserver_tentative(connexion, cles, appareil)
    assert limitation.reserver_tentative(connexion, cles, appareil) is None
    assert limitation.reserver_tentative(connexion, cles, autre) is not None


def _bloquer_l_adresse(connexion, configuration):
    """Vingt échecs d'autres identifiants depuis l'adresse de la fixture `cles`."""
    for i in range(limitation.SEUIL_IP):
        limitation.enregistrer_echec(connexion, limitation.construire_cles(configuration, f"id{i}", "203.0.113.9"))


def test_appareil_reconnu_exempte_du_seuil_ip(connexion, configuration, cles, appareil):
    _bloquer_l_adresse(connexion, configuration)
    assert limitation.reserver_tentative(connexion, cles) is None
    assert limitation.reserver_tentative(connexion, cles, appareil) is not None
    assert not limitation.est_bloque(connexion, cles, "appareil:jamais-utilise")


def test_les_echecs_des_appareils_comptent_pour_l_ip(connexion, configuration, cles, appareil):
    jetons = [appareil] + [limitation.renouveler_appareil(connexion, 1, None) for _ in range(3)]
    for jeton in jetons:
        for _ in range(limitation.SEUIL_COMPTE):
            assert limitation.reserver_tentative(connexion, cles, jeton) is not None
    assert nb(connexion, "ip:%") == limitation.SEUIL_IP and nb(connexion, "compte:%") == 0
    assert limitation.reserver_tentative(connexion, cles) is None
    ailleurs = limitation.construire_cles(configuration, "formateur-x", "192.0.2.77")
    assert limitation.reserver_tentative(connexion, ailleurs) is not None


def _jeton_expire(connexion, horloge_figee):
    jeton = limitation.renouveler_appareil(connexion, 1, None)
    horloge_figee(T0 + timedelta(days=90))
    return jeton


def _jeton_demesure_en_base(connexion, horloge_figee):
    """Présent en base mais trop long : seule la borne de taille peut l'écarter."""
    jeton = "a" * (limitation.TAILLE_MAX_JETON_APPAREIL + 1)
    connexion.execute(
        "INSERT INTO appareils_reconnus (jeton_hash, formateur_id, expire_le) VALUES (?, 1, ?)",
        (hashlib.sha256(jeton.encode()).hexdigest(), int(T0.timestamp()) + 1000),
    )
    return jeton


@pytest.mark.parametrize(
    "fabrique",
    [
        lambda c, h: None,
        lambda c, h: "",
        lambda c, h: JETON_APPAREIL_FAUX_TEST,
        lambda c, h: "z" * 5000,
        _jeton_demesure_en_base,
        _jeton_expire,
    ],
    ids=["absent", "vide", "inconnu", "demesure", "demesure-en-base", "expire"],
)
def test_jeton_non_reconnu_traite_comme_absent(connexion, configuration, cles, appareil, horloge_figee, fabrique):
    jeton = fabrique(connexion, horloge_figee)
    reservation = limitation.reserver_tentative(connexion, cles, jeton)  # non-blocage : accepté hors blocage
    assert reservation is not None and reservation.appareil_id is None
    assert reservation.compte_id is not None
    assert nb(connexion, "appareil:%") == 0
    for _ in range(limitation.SEUIL_COMPTE - 1):
        limitation.reserver_tentative(connexion, cles)
    assert limitation.reserver_tentative(connexion, cles, jeton) is None  # aucune exemption du compte
    connexion.execute("DELETE FROM tentatives_connexion")
    _bloquer_l_adresse(connexion, configuration)
    assert limitation.reserver_tentative(connexion, cles, jeton) is None  # ni de l'IP


def test_appareil_reconnu_jusqu_a_quatre_vingt_dix_jours(connexion, appareil, horloge_figee):
    horloge_figee(T0 + timedelta(days=90, seconds=-1))
    assert limitation.appareil_reconnu(connexion, appareil)
    horloge_figee(T0 + timedelta(days=90))
    assert not limitation.appareil_reconnu(connexion, appareil)


def test_renouvellement_remplace_le_jeton_et_purge_les_expires(connexion, appareil, horloge_figee):
    voisin = limitation.renouveler_appareil(connexion, 1, None)
    horloge_figee(T0 + timedelta(days=1))
    nouveau = limitation.renouveler_appareil(connexion, 1, appareil)
    assert not limitation.appareil_reconnu(connexion, appareil)  # ancien jeton retiré
    assert limitation.appareil_reconnu(connexion, nouveau) and limitation.appareil_reconnu(connexion, voisin)
    assert nb_appareils(connexion) == 2
    horloge_figee(T0 + timedelta(days=90))  # le voisin expire, pas le nouveau (T0 + 1 j)
    limitation.renouveler_appareil(connexion, 1, JETON_APPAREIL_FAUX_TEST)
    assert nb_appareils(connexion) == 2 and limitation.appareil_reconnu(connexion, nouveau)


def test_oublier_appareils(connexion, appareil):
    limitation.oublier_appareils(connexion, 1)
    assert nb_appareils(connexion) == 0 and not limitation.appareil_reconnu(connexion, appareil)


def test_succes_efface_le_compteur_de_l_appareil_et_la_seule_ligne_ip(connexion, cles, appareil):
    limitation.reserver_tentative(connexion, cles)  # échec d'un tiers : ligne « compte » et ligne « ip »
    limitation.reserver_tentative(connexion, cles, appareil)
    reservation = limitation.reserver_tentative(connexion, cles, appareil)
    limitation.confirmer_succes(connexion, cles, reservation)
    assert nb(connexion, "appareil:%") == 0 and nb(connexion, "compte:%") == 1 and nb(connexion, "ip:%") == 2


@pytest.mark.parametrize("fonction", [limitation.annuler_reservation, limitation.abandonner_reservation])
def test_annulation_retire_aussi_la_ligne_de_l_appareil(connexion, cles, appareil, fonction):
    limitation.reserver_tentative(connexion, cles)  # tiers : « compte » et « ip »
    limitation.reserver_tentative(connexion, cles, appareil)
    reservation = limitation.reserver_tentative(connexion, cles, appareil)
    assert reservation.compte_id is None and reservation.appareil_id is not None
    fonction(connexion, reservation)
    # restent la tentative du tiers et la première de l'appareil
    assert (nb(connexion, "compte:%"), nb(connexion, "appareil:%"), nb(connexion, "ip:%")) == (1, 1, 2)


def test_repr_de_reservation_ne_montre_pas_l_empreinte_de_l_appareil(connexion, cles, appareil):
    reservation = limitation.reserver_tentative(connexion, cles, appareil)
    assert reservation.cle_appareil.startswith("appareil:")
    assert reservation.cle_appareil not in repr(reservation)
    assert hashlib.sha256(appareil.encode()).hexdigest() not in repr(reservation)


def test_reservation_simultanee_d_un_appareil_exactement_cinq(configuration, connexion, cles, appareil):
    n = 16
    barriere = threading.Barrier(n, timeout=10)
    resultats = []

    def tentative():
        base = db.connecter(configuration.chemin_base)
        try:
            barriere.wait()
            resultats.append(limitation.reserver_tentative(base, cles, appareil))
        finally:
            base.close()

    fils = [threading.Thread(target=tentative) for _ in range(n)]
    for f in fils:
        f.start()
    for f in fils:
        f.join()
    assert len(resultats) == n
    assert sum(r is not None for r in resultats) == limitation.SEUIL_COMPTE
    assert nb(connexion, "appareil:%") == limitation.SEUIL_COMPTE
    assert nb(connexion, "compte:%") == 0 and nb(connexion, "ip:%") == limitation.SEUIL_COMPTE


def test_appareil_reconnu_lu_dans_la_transaction_de_la_reservation(connexion, cles, appareil, monkeypatch):
    """Structurel : la reconnaissance, le contrôle et l'écriture sont dans la même transaction."""
    vraie = limitation.appareil_reconnu
    vues = []

    def espion(base, jeton):
        vues.append(base.in_transaction)
        return vraie(base, jeton)

    monkeypatch.setattr(limitation, "appareil_reconnu", espion)
    assert limitation.reserver_tentative(connexion, cles, appareil) is not None
    assert vues == [True]


# --- M9 : schéma, migration n° 3, réinitialisation ---


def _base_v2(chemin):
    """Base de version 2 : schéma d'origine (version 1) puis la migration n° 2, avec un compte."""
    base = db.connecter(chemin)
    base.executescript((Path(__file__).parents[1] / "donnees" / "schema_v1.sql").read_text(encoding="utf-8"))
    for instruction in db._instructions(db.MIGRATIONS[2]):
        base.execute(instruction)
    base.execute("PRAGMA user_version = 2")
    _creer_compte(base)
    base.execute("UPDATE parametres SET nom_formateur = 'Nom-V2'")
    return base


def _forme(base):
    colonnes = [tuple(r) for r in base.execute("PRAGMA table_xinfo(appareils_reconnus)")]
    cles_etrangeres = [tuple(r)[1:] for r in base.execute("PRAGMA foreign_key_list(appareils_reconnus)")]
    declencheurs = [
        " ".join(r[0].replace("IF NOT EXISTS ", "").split())
        for r in base.execute("SELECT sql FROM sqlite_master WHERE type = 'trigger' ORDER BY name")
    ]
    assert colonnes and cles_etrangeres and declencheurs
    return colonnes, cles_etrangeres, declencheurs


def test_migration_3_d_une_base_existante(tmp_path):
    assert db.VERSION_SCHEMA == 3
    base = _base_v2(tmp_path / "v2.sqlite3")
    db.initialiser_schema(base)
    assert base.execute("PRAGMA user_version").fetchone()[0] == 3
    assert base.execute("SELECT nom_formateur FROM parametres").fetchone()[0] == "Nom-V2"
    assert base.execute("SELECT identifiant FROM formateur").fetchone()[0] == "formateur-x"
    assert limitation.appareil_reconnu(base, limitation.renouveler_appareil(base, 1, None))
    db.initialiser_schema(base)  # idempotent
    assert nb_appareils(base) == 1
    neuve = db.connecter(tmp_path / "neuve.sqlite3")
    db.initialiser_schema(neuve)
    assert _forme(neuve) == _forme(base)


def test_migration_3_en_echec_annule_tout(tmp_path):
    base = _base_v2(tmp_path / "v2.sqlite3")
    base.execute("CREATE TABLE appareils_reconnus (intrus TEXT)")
    with pytest.raises(sqlite3.OperationalError):
        db.initialiser_schema(base)
    assert base.execute("PRAGMA user_version").fetchone()[0] == 2
    assert base.execute("SELECT COUNT(*) FROM sqlite_master WHERE type = 'trigger'").fetchone()[0] == 0


def test_changement_de_l_empreinte_d_environnement_oublie_les_appareils_pas_le_rehachage(connexion, appareil):
    connexion.execute("UPDATE formateur SET mot_de_passe_hash = '$argon2id$v=19$ccc'")  # rehachage, changement
    assert limitation.appareil_reconnu(connexion, appareil)
    connexion.execute("UPDATE formateur SET mdp_env_hash = '$argon2id$v=19$ddd'")
    assert nb_appareils(connexion) == 0


def test_reinitialisation_par_l_environnement_oublie_les_appareils(configuration, env_formateur, outils):
    with client_proxy(configuration, env_formateur) as client:
        assert outils.se_connecter(client).status_code == 303
    env = dict(env_formateur, FORMATEUR_REINITIALISER="1", FORMATEUR_MOT_DE_PASSE_INITIAL=MDP_NOUVEAU_TEST)
    base = db.connecter(configuration.chemin_base)
    try:
        assert nb_appareils(base) == 1
        with client_proxy(configuration, env):
            pass
        assert nb_appareils(base) == 0
    finally:
        base.close()
