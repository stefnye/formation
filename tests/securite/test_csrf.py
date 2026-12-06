"""CSRF : jeton synchroniseur de session, jeton signé de la connexion, contrôle Origin (menace M4)."""

import pytest
from fastapi.testclient import TestClient

from app.securite import csrf, sessions

pytestmark = pytest.mark.usefixtures("hygiene_sortie")

CLE = b"cle-de-test-uniquement-0123456789-abcdefgh"
COOKIE = "A" * 43


# --- unités ---
def test_verifier_session():
    assert csrf.verifier_session("jeton-de-session", "jeton-de-session") is True
    assert csrf.verifier_session("jeton-de-session", "autre") is False
    assert csrf.verifier_session("jeton-de-session", "") is False
    assert csrf.verifier_session("jeton-de-session", None) is False
    assert csrf.verifier_session("", "") is False  # deux valeurs vides ne sont jamais égales


def test_jeton_connexion_signe():
    champ = csrf.champ_connexion(CLE, COOKIE)
    assert csrf.verifier_connexion(CLE, COOKIE, champ) is True
    assert csrf.verifier_connexion(CLE, COOKIE, champ[:-1] + ("0" if champ[-1] != "0" else "1")) is False
    assert csrf.verifier_connexion(CLE, "B" * 43, champ) is False  # champ lié à la valeur du cookie
    assert csrf.verifier_connexion(b"autre-cle-" * 4, COOKIE, champ) is False
    assert csrf.verifier_connexion(CLE, None, champ) is False
    assert csrf.verifier_connexion(CLE, COOKIE, None) is False
    assert csrf.verifier_connexion(CLE, COOKIE, "") is False
    assert csrf.verifier_connexion(CLE, "court", csrf.champ_connexion(CLE, "court")) is False  # format imposé


def test_cookies_connexion_aleatoires():
    assert csrf.nouveau_cookie_connexion() != csrf.nouveau_cookie_connexion()
    assert csrf.cookie_connexion_valide(csrf.nouveau_cookie_connexion())


# --- sécurité n°8 : POST /connexion ---
def identifiants(mots_de_passe_test):
    return {"identifiant": mots_de_passe_test.identifiant, "mot_de_passe": mots_de_passe_test.initial}


def test_connexion_sans_jeton_csrf_refusee(navigateur, outils, mots_de_passe_test):
    navigateur.get("/connexion")
    reponse = navigateur.post("/connexion", data=identifiants(mots_de_passe_test), follow_redirects=False)
    assert reponse.status_code == 403
    assert sessions.NOM_COOKIE not in navigateur.cookies


def test_connexion_avec_jeton_faux_refusee(navigateur, mots_de_passe_test):
    navigateur.get("/connexion")
    donnees = {**identifiants(mots_de_passe_test), "csrf": "0" * 64}
    assert navigateur.post("/connexion", data=donnees, follow_redirects=False).status_code == 403
    assert sessions.NOM_COOKIE not in navigateur.cookies


def test_connexion_sans_cookie_csrf_refusee(navigateur, outils, mots_de_passe_test):
    page = navigateur.get("/connexion")
    jeton = outils.jeton_csrf(page.text)
    navigateur.cookies.clear()  # le champ est correct mais le cookie `__Host-csrf` manque
    donnees = {**identifiants(mots_de_passe_test), "csrf": jeton}
    assert navigateur.post("/connexion", data=donnees, follow_redirects=False).status_code == 403


def test_connexion_avec_champ_d_un_autre_cookie_refusee(navigateur, outils, mots_de_passe_test):
    jeton_autre = outils.jeton_csrf(TestClient(navigateur.app, base_url=navigateur.base_url).get("/connexion").text)
    navigateur.get("/connexion")  # un autre cookie `__Host-csrf` pour ce client
    donnees = {**identifiants(mots_de_passe_test), "csrf": jeton_autre}
    assert navigateur.post("/connexion", data=donnees, follow_redirects=False).status_code == 403


def test_connexion_avec_jeton_forge_par_un_tiers_refuse(navigateur, mots_de_passe_test):
    """Un tiers qui ne connaît pas la clé du serveur ne peut pas calculer le champ."""
    navigateur.get("/connexion")
    cookie = navigateur.cookies.get(csrf.NOM_COOKIE_CONNEXION)
    forge = csrf.champ_connexion(b"x" * 40, cookie)
    donnees = {**identifiants(mots_de_passe_test), "csrf": forge}
    assert navigateur.post("/connexion", data=donnees, follow_redirects=False).status_code == 403


def test_connexion_avec_jeton_valide_acceptee(navigateur, outils):
    assert outils.se_connecter(navigateur).status_code == 303


def test_cookie_csrf_de_connexion_attributs(navigateur):
    lignes = [c for c in navigateur.get("/connexion").headers.get_list("set-cookie") if c.startswith("__Host-csrf=")]
    assert len(lignes) == 1
    attributs = [a.strip().lower() for a in lignes[0].split(";")]
    assert {"httponly", "secure", "samesite=strict", "path=/"} <= set(attributs)
    assert not any(a.startswith("domain") for a in attributs)


def test_champ_connexion_stable_tant_que_le_cookie_est_conserve(navigateur, outils):
    premier = outils.jeton_csrf(navigateur.get("/connexion").text)
    assert outils.jeton_csrf(navigateur.get("/connexion").text) == premier  # plusieurs onglets possibles


# --- sécurité n°9 : POST /deconnexion ---
def session_toujours_valide(client):
    assert client.get("/formateur", follow_redirects=False).status_code == 200


def test_deconnexion_sans_jeton_refusee(navigateur_normal):
    assert navigateur_normal.post("/deconnexion", follow_redirects=False).status_code == 403
    session_toujours_valide(navigateur_normal)


def test_deconnexion_avec_jeton_faux_refusee(navigateur_normal):
    reponse = navigateur_normal.post("/deconnexion", data={"csrf": "faux"}, follow_redirects=False)
    assert reponse.status_code == 403
    session_toujours_valide(navigateur_normal)


def test_deconnexion_avec_jeton_d_une_autre_session_refusee(navigateur_normal, outils):
    autre = TestClient(navigateur_normal.app, base_url=navigateur_normal.base_url)
    assert outils.se_connecter(autre).status_code == 303
    jeton_autre = outils.jeton_de_page(autre, "/formateur")
    reponse = navigateur_normal.post("/deconnexion", data={"csrf": jeton_autre}, follow_redirects=False)
    assert reponse.status_code == 403
    session_toujours_valide(navigateur_normal)
    session_toujours_valide(autre)


def test_jeton_csrf_en_parametre_d_url_refuse(navigateur_normal, outils):
    jeton = outils.jeton_de_page(navigateur_normal, "/formateur")
    reponse = navigateur_normal.post(f"/deconnexion?csrf={jeton}", follow_redirects=False)
    assert reponse.status_code == 403  # seul le champ du formulaire compte
    session_toujours_valide(navigateur_normal)


def test_jeton_csrf_de_session_non_valable_pour_la_connexion(navigateur_normal, outils, mots_de_passe_test):
    jeton = outils.jeton_de_page(navigateur_normal, "/formateur")
    donnees = {**identifiants(mots_de_passe_test), "csrf": jeton}
    assert navigateur_normal.post("/connexion", data=donnees, follow_redirects=False).status_code == 403


def test_deconnexion_avec_bon_jeton_acceptee(navigateur_normal, outils):
    jeton = outils.jeton_de_page(navigateur_normal, "/formateur")
    reponse = navigateur_normal.post("/deconnexion", data={"csrf": jeton}, follow_redirects=False)
    assert reponse.status_code == 303 and reponse.headers["location"] == "/connexion"


# --- sécurité n°10 : en-tête Origin ---
def test_origine_etrangere_refusee_sur_deconnexion(navigateur_normal, outils):
    jeton = outils.jeton_de_page(navigateur_normal, "/formateur")
    reponse = navigateur_normal.post(
        "/deconnexion", data={"csrf": jeton}, headers={"Origin": "https://evil.example"}, follow_redirects=False
    )
    assert reponse.status_code == 403
    session_toujours_valide(navigateur_normal)


def test_origine_etrangere_refusee_sur_connexion(navigateur, outils, mots_de_passe_test):
    reponse = outils.se_connecter(navigateur, Origin="https://evil.example")
    assert reponse.status_code == 403
    assert sessions.NOM_COOKIE not in navigateur.cookies


def test_origine_etrangere_refusee_sur_changement_de_mot_de_passe(navigateur_normal, outils, mots_de_passe_test, connexion):
    avant = connexion.execute("SELECT mot_de_passe_hash FROM formateur").fetchone()[0]
    jeton = outils.jeton_de_page(navigateur_normal, "/formateur/mot-de-passe")
    reponse = navigateur_normal.post(
        "/formateur/mot-de-passe",
        data={
            "csrf": jeton,
            "mot_de_passe_actuel": mots_de_passe_test.initial,
            "nouveau_mot_de_passe": mots_de_passe_test.nouveau,
            "confirmation": mots_de_passe_test.nouveau,
        },
        headers={"Origin": "https://evil.example"},
        follow_redirects=False,
    )
    assert reponse.status_code == 403
    assert connexion.execute("SELECT mot_de_passe_hash FROM formateur").fetchone()[0] == avant


def test_origine_publique_acceptee(navigateur_normal, outils, configuration):
    jeton = outils.jeton_de_page(navigateur_normal, "/formateur")
    reponse = navigateur_normal.post(
        "/deconnexion", data={"csrf": jeton}, headers={"Origin": configuration.url_publique}, follow_redirects=False
    )
    assert reponse.status_code == 303
