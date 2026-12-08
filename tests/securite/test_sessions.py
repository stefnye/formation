"""Sessions : cookie, stockage haché, expiration, fixation, déconnexion (menaces M2, M3)."""

import dataclasses
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app import horloge
from app.main import create_app
from app.modeles import formateur as modele_formateur
from app.securite import sessions

H = "$argon2id$v=19$m=65536,t=3,p=4$aaaa$bbbb"
T0 = datetime(2026, 12, 6, 9, 0, tzinfo=timezone.utc)


def cookie_session(reponse):
    """Valeur du cookie `__Host-session` posé par la réponse (ligne Set-Cookie complète)."""
    lignes = [c for c in reponse.headers.get_list("set-cookie") if c.startswith(sessions.NOM_COOKIE + "=")]
    assert len(lignes) == 1
    return lignes[0]


# --- sécurité n°11 : attributs du cookie ---
def test_attributs_du_cookie_de_session(navigateur, outils):
    ligne = cookie_session(outils.se_connecter(navigateur))
    attributs = [a.strip().lower() for a in ligne.split(";")]
    assert ligne.startswith("__Host-session=")
    assert "httponly" in attributs
    assert "secure" in attributs
    assert "samesite=strict" in attributs
    assert "path=/" in attributs
    assert not any(a.startswith("domain") for a in attributs)
    assert any(a.startswith("max-age=") for a in attributs)


# --- sécurité n°12 : le jeton n'est pas en base ---
def test_jeton_absent_de_la_base(navigateur, outils, connexion):
    outils.se_connecter(navigateur)
    jeton = navigateur.cookies.get(sessions.NOM_COOKIE)
    assert jeton
    lignes = connexion.execute("SELECT * FROM sessions").fetchall()
    assert len(lignes) == 1
    for valeur in tuple(lignes[0]):
        assert jeton not in str(valeur)
    assert lignes[0]["jeton_hash"] == sessions.hacher_jeton(jeton)
    assert lignes[0]["jeton_hash"] != jeton


# --- sécurité n°13 : fixation ---
def test_cookie_present_avant_connexion_non_reutilise(navigateur, outils, connexion):
    navigateur.cookies.set(sessions.NOM_COOKIE, "valeur-imposee-par-un-tiers", domain="testserver.local")
    reponse = outils.se_connecter(navigateur)
    nouveau = navigateur.cookies.get(sessions.NOM_COOKIE)
    assert nouveau != "valeur-imposee-par-un-tiers"
    assert connexion.execute("SELECT COUNT(*) FROM sessions WHERE jeton_hash = ?",
                             (sessions.hacher_jeton("valeur-imposee-par-un-tiers"),)).fetchone()[0] == 0
    # un tiers qui présente la valeur imposée n'est pas authentifié
    autre = TestClient(navigateur.app, base_url=navigateur.base_url)
    autre.cookies.set(sessions.NOM_COOKIE, "valeur-imposee-par-un-tiers")
    assert autre.get("/formateur", follow_redirects=False).status_code == 303
    assert reponse.status_code == 303


def test_nouvelle_connexion_remplace_et_supprime_la_session_precedente(navigateur, outils, connexion):
    outils.se_connecter(navigateur)
    ancien = navigateur.cookies.get(sessions.NOM_COOKIE)
    outils.se_connecter(navigateur)  # le cookie `ancien` est présent pendant la connexion
    nouveau = navigateur.cookies.get(sessions.NOM_COOKIE)
    assert nouveau != ancien
    assert connexion.execute("SELECT COUNT(*) FROM sessions WHERE jeton_hash = ?",
                             (sessions.hacher_jeton(ancien),)).fetchone()[0] == 0
    autre = TestClient(navigateur.app, base_url=navigateur.base_url)
    autre.cookies.set(sessions.NOM_COOKIE, ancien)
    assert autre.get("/formateur/mot-de-passe", follow_redirects=False).status_code == 303


# --- sécurité n°14 : expiration, valeurs lues dans la configuration ---
@pytest.fixture
def client_court(configuration, env_formateur, connexion):
    """Application dont les durées de session sont réduites : 10 min d'inactivité, 2 h au maximum."""
    config = dataclasses.replace(configuration, inactivite_minutes=10, duree_max_heures=2, kiosque_inactivite_minutes=5)
    connexion.execute("UPDATE formateur SET doit_changer_mdp = 0 WHERE id = 1")  # sans effet si pas encore créé
    with TestClient(create_app(config, env=env_formateur), base_url="https://testserver") as c:
        connexion.execute("UPDATE formateur SET doit_changer_mdp = 0 WHERE id = 1")
        yield c


def maintenant(instant):
    horloge.definir_source(lambda: instant)


@pytest.fixture(autouse=True)
def _horloge_reelle():
    yield
    horloge.definir_source(None)


def test_inactivite_configuree(client_court, outils):
    maintenant(T0)
    assert outils.se_connecter(client_court).headers["location"] == "/formateur"
    maintenant(T0 + timedelta(minutes=10))  # exactement la limite : encore valide
    assert client_court.get("/formateur", follow_redirects=False).status_code == 200
    maintenant(T0 + timedelta(minutes=20, seconds=1))  # 10 min 1 s après la dernière activité
    reponse = client_court.get("/formateur", follow_redirects=False)
    assert reponse.status_code == 303 and reponse.headers["location"] == "/connexion"


def test_duree_maximale_configuree_malgre_l_activite(client_court, outils, connexion):
    maintenant(T0)
    outils.se_connecter(client_court)
    for minutes in range(5, 121, 5):  # activité toutes les 5 min pendant 2 h
        maintenant(T0 + timedelta(minutes=minutes))
        assert client_court.get("/formateur", follow_redirects=False).status_code == 200
    maintenant(T0 + timedelta(hours=2, minutes=3))
    assert client_court.get("/formateur", follow_redirects=False).status_code == 303
    assert connexion.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 0  # supprimée


def test_defauts_30_minutes_et_8_heures(horloge_figee, navigateur_normal, connexion):
    jeton = navigateur_normal.cookies.get(sessions.NOM_COOKIE)
    ligne = connexion.execute("SELECT cree_le, expire_le FROM sessions").fetchone()
    assert ligne["expire_le"] - ligne["cree_le"] == 8 * 3600
    horloge_figee(T0 + timedelta(minutes=30))
    assert sessions.lire(connexion, navigateur_normal.app.state.configuration, jeton) is not None
    horloge_figee(T0 + timedelta(minutes=60, seconds=1))
    assert sessions.lire(connexion, navigateur_normal.app.state.configuration, jeton) is None


# --- unités ---
@pytest.fixture
def base(connexion):
    modele_formateur.inserer(connexion, "marie", H, H)
    return connexion


def test_lire_jetons_invalides(base, configuration):
    assert sessions.lire(base, configuration, None) is None
    assert sessions.lire(base, configuration, "") is None
    assert sessions.lire(base, configuration, "x" * 500) is None
    assert sessions.lire(base, configuration, "inconnu") is None


def test_activite_mise_a_jour_au_plus_une_fois_par_minute(base, configuration, horloge_figee):
    jeton, creee = sessions.creer(base, configuration, 1)
    horloge_figee(T0 + timedelta(seconds=59))
    sessions.lire(base, configuration, jeton)
    assert base.execute("SELECT derniere_activite FROM sessions").fetchone()[0] == creee.derniere_activite
    horloge_figee(T0 + timedelta(seconds=61))
    sessions.lire(base, configuration, jeton)
    assert base.execute("SELECT derniere_activite FROM sessions").fetchone()[0] > creee.derniere_activite


def test_session_kiosque_utilise_l_inactivite_du_kiosque(base, configuration, horloge_figee):
    horloge_figee(T0)
    base.execute("PRAGMA foreign_keys = OFF")  # la demi-journée n'existe pas encore (étape 3)
    jeton, _ = sessions.creer(base, configuration, 1, kiosque_demi_journee_id=1)
    horloge_figee(T0 + timedelta(minutes=configuration.kiosque_inactivite_minutes, seconds=1))
    assert sessions.lire(base, configuration, jeton) is None  # bien avant les 30 min du mode normal
    assert base.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 0  # supprimée, jamais rétrogradée


def test_creer_supprime_les_sessions_expirees(base, configuration, horloge_figee):
    horloge_figee(T0)
    sessions.creer(base, configuration, 1)
    horloge_figee(T0 + timedelta(hours=configuration.duree_max_heures, seconds=1))
    sessions.creer(base, configuration, 1)
    assert base.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 1


# --- sécurité n°15 : déconnexion ---
def test_ancien_cookie_refuse_apres_deconnexion(navigateur_normal, outils, connexion):
    jeton = navigateur_normal.cookies.get(sessions.NOM_COOKIE)
    csrf = outils.jeton_de_page(navigateur_normal, "/formateur")
    reponse = navigateur_normal.post("/deconnexion", data={"csrf": csrf}, follow_redirects=False)
    assert reponse.status_code == 303 and reponse.headers["location"] == "/connexion"
    assert connexion.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 0
    rejoue = TestClient(navigateur_normal.app, base_url=navigateur_normal.base_url)
    rejoue.cookies.set(sessions.NOM_COOKIE, jeton)
    assert rejoue.get("/formateur", follow_redirects=False).status_code == 303


# --- sécurité n°16 : no-store ---
@pytest.mark.parametrize("chemin", ["/connexion", "/formateur", "/formateur/mot-de-passe"])
def test_pages_sensibles_no_store(navigateur_normal, chemin):
    assert navigateur_normal.get(chemin, follow_redirects=False).headers["cache-control"] == "no-store"


# --- mode kiosque : bascule et sortie (E13, E16) ---
def test_basculer_en_kiosque_conserve_l_expiration_et_supprime_l_ancienne(base, configuration, donnees, horloge_figee):
    horloge_figee(T0)
    jeton, session = sessions.creer(base, configuration, 1)
    horloge_figee(T0 + timedelta(minutes=7))
    nouveau, kiosque = sessions.basculer_en_kiosque(base, configuration, session, donnees.matin.id)
    assert nouveau != jeton and kiosque.jeton_hash != session.jeton_hash and kiosque.csrf != session.csrf
    assert kiosque.expire_le == session.expire_le  # jamais prolongée (mutation « expire_le recalculé »)
    assert kiosque.cree_le == int((T0 + timedelta(minutes=7)).timestamp())
    assert kiosque.kiosque_demi_journee_id == donnees.matin.id
    assert [r["jeton_hash"] for r in base.execute("SELECT jeton_hash FROM sessions")] == [kiosque.jeton_hash]
    assert sessions.lire(base, configuration, jeton) is None
    assert sessions.lire(base, configuration, nouveau) is not None


def test_basculer_en_kiosque_refuse_une_session_absente_ou_deja_kiosque(base, configuration, donnees):
    jeton, session = sessions.creer(base, configuration, 1)
    sessions.supprimer(base, jeton)
    with pytest.raises(sessions.SessionDejaSupprimee):
        sessions.basculer_en_kiosque(base, configuration, session, donnees.matin.id)
    assert base.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 0  # rien n'est créé
    _, kiosque = sessions.creer(base, configuration, 1, kiosque_demi_journee_id=donnees.matin.id)
    with pytest.raises(sessions.SessionDejaSupprimee):  # une session kiosque ne se « re-bascule » pas
        sessions.basculer_en_kiosque(base, configuration, kiosque, donnees.apres_midi.id)
    assert [r["kiosque_demi_journee_id"] for r in base.execute("SELECT kiosque_demi_journee_id FROM sessions")] == [
        donnees.matin.id
    ]


def test_quitter_kiosque_cree_une_session_normale_de_duree_pleine(base, configuration, donnees, horloge_figee):
    horloge_figee(T0)
    _, session = sessions.creer(base, configuration, 1)
    _, kiosque = sessions.basculer_en_kiosque(base, configuration, session, donnees.matin.id)
    horloge_figee(T0 + timedelta(minutes=3))
    nouveau, normale = sessions.quitter_kiosque(base, configuration, kiosque, H)
    assert normale.kiosque_demi_journee_id is None and normale.csrf != kiosque.csrf
    assert normale.expire_le == int((T0 + timedelta(minutes=3)).timestamp()) + configuration.duree_max_heures * 3600
    assert [r["jeton_hash"] for r in base.execute("SELECT jeton_hash FROM sessions")] == [normale.jeton_hash]
    assert sessions.lire(base, configuration, nouveau) is not None


def test_quitter_kiosque_refuse_si_le_hash_a_change(base, configuration, donnees):
    _, kiosque = sessions.creer(base, configuration, 1, kiosque_demi_journee_id=donnees.matin.id)
    base.execute("UPDATE formateur SET mot_de_passe_hash = ? WHERE id = 1", (H.replace("aaaa", "cccc"),))
    with pytest.raises(sessions.MotDePasseModifie):
        sessions.quitter_kiosque(base, configuration, kiosque, H)
    assert [r["jeton_hash"] for r in base.execute("SELECT jeton_hash FROM sessions")] == [kiosque.jeton_hash]


def test_quitter_kiosque_est_conditionnel_a_l_existence_de_la_session_kiosque(base, configuration, donnees):
    """Une session déjà supprimée, ou une session NORMALE, ne donne pas de nouvelle session (deux sorties simultanées)."""
    _, kiosque = sessions.creer(base, configuration, 1, kiosque_demi_journee_id=donnees.matin.id)
    sessions.supprimer_toutes(base, 1)
    with pytest.raises(sessions.SessionDejaSupprimee):
        sessions.quitter_kiosque(base, configuration, kiosque, H)
    assert base.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 0
    _, normale = sessions.creer(base, configuration, 1)
    with pytest.raises(sessions.SessionDejaSupprimee):  # une session normale n'est pas « sortie du kiosque »
        sessions.quitter_kiosque(base, configuration, normale, H)
    assert [r["jeton_hash"] for r in base.execute("SELECT jeton_hash FROM sessions")] == [normale.jeton_hash]


def test_repr_de_session_sans_jeton_ni_csrf(base, configuration):
    jeton, session = sessions.creer(base, configuration, 1)
    texte = repr(session)
    assert jeton not in texte and session.csrf not in texte and session.jeton_hash not in texte
