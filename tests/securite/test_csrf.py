"""CSRF : jeton synchroniseur de session, jeton signé de la connexion, contrôle Origin (menace M4)."""

import pytest
from fastapi.testclient import TestClient

from app.securite import csrf, sessions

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


# --- jeton signé public de l'émargement (E8) ---
from datetime import datetime, timedelta, timezone  # noqa: E402 - import propre à la section E8, gardé avec ses tests

JETON_QR = "Q" * 43
MAINTENANT = datetime(2027, 1, 11, 8, 30, tzinfo=timezone.utc)
EXPIRATION = int((MAINTENANT + timedelta(minutes=30)).timestamp())


def _champ(jeton=JETON_QR, candidat=7, expiration=EXPIRATION, cle=CLE):
    return csrf.champ_emargement(cle, jeton, candidat, expiration)


def _verif(champ, jeton=JETON_QR, candidat=7, cle=CLE, maintenant=MAINTENANT):
    return csrf.verifier_emargement(cle, jeton, candidat, champ, maintenant)


def test_emargement_champ_valide():
    champ = _champ()
    assert champ.startswith(f"{EXPIRATION}.") and len(champ) == len(str(EXPIRATION)) + 1 + 64
    assert _verif(champ) is csrf.Verification.VALIDE


def test_emargement_lie_au_jeton_au_candidat_et_a_la_cle():
    champ = _champ()
    assert _verif(champ, candidat=8) is csrf.Verification.INVALIDE
    assert _verif(champ, jeton="R" * 43) is csrf.Verification.INVALIDE
    assert _verif(champ, cle=b"autre-cle-" * 4) is csrf.Verification.INVALIDE


def test_emargement_separateur_du_message_signe():
    """Sans `|`, (jeton, candidat) = ('Q..Q1', 23) et ('Q..Q', 123) donneraient le même message."""
    assert _verif(_champ(jeton="Q" * 42 + "1", candidat=23), jeton="Q" * 42, candidat=123) is csrf.Verification.INVALIDE
    assert _verif(_champ(candidat=12), candidat=1) is csrf.Verification.INVALIDE


def test_emargement_expiration_modifiee_invalide():
    champ = _champ()
    signature = champ.split(".")[1]
    for modifiee in (EXPIRATION + 1, EXPIRATION - 1, EXPIRATION + 3600):
        assert _verif(f"{modifiee}.{signature}") is csrf.Verification.INVALIDE


def test_emargement_expire():
    assert _verif(_champ(expiration=int(MAINTENANT.timestamp()))) is csrf.Verification.EXPIRE  # expiration <= maintenant
    assert _verif(_champ(expiration=int(MAINTENANT.timestamp()) - 3600)) is csrf.Verification.EXPIRE
    assert _verif(_champ(expiration=int(MAINTENANT.timestamp()) + 1)) is csrf.Verification.VALIDE


def test_emargement_expiration_au_dela_de_90_minutes_refusee():
    limite = int((MAINTENANT + timedelta(minutes=90)).timestamp())
    assert _verif(_champ(expiration=limite)) is csrf.Verification.VALIDE
    assert _verif(_champ(expiration=limite + 1)) is csrf.Verification.INVALIDE  # bien signé, mais trop lointain


def test_emargement_l_expiration_n_est_jugee_que_sur_un_champ_authentique():
    forge = f"{int(MAINTENANT.timestamp()) - 10}." + "0" * 64
    assert _verif(forge) is csrf.Verification.INVALIDE  # jamais EXPIRE : rien n'est révélé sans signature valide


@pytest.mark.parametrize(
    "transformation",
    [
        lambda c: c + " ",
        lambda c: " " + c,
        lambda c: c + "\n",
        lambda c: c.upper(),  # hexadécimal en majuscules
        lambda c: c.split(".")[0] + ".",  # partie signature vide
        lambda c: "." + c.split(".")[1],  # partie expiration vide
        lambda c: c.replace(".", ""),
        lambda c: c[:-1],
        lambda c: c + "0",
        lambda c: "123456789." + c.split(".")[1],  # expiration de 9 chiffres
        lambda c: "123456789012." + c.split(".")[1],  # 12 chiffres
        lambda c: "",
    ],
)
def test_emargement_format_altere(transformation):
    assert _verif(transformation(_champ())) is csrf.Verification.INVALIDE


def test_emargement_champ_absent_ou_non_texte():
    assert _verif(None) is csrf.Verification.INVALIDE
    assert _verif(12345) is csrf.Verification.INVALIDE


def test_champ_de_connexion_refuse_comme_champ_d_emargement():
    assert _verif(csrf.champ_connexion(CLE, COOKIE)) is csrf.Verification.INVALIDE
    assert _verif(csrf.champ_connexion(CLE, JETON_QR)) is csrf.Verification.INVALIDE


def test_contexte_emargement_distinct_de_connexion():
    """Un champ d'émargement ne vaut pas non plus comme champ de connexion."""
    assert csrf.verifier_connexion(CLE, JETON_QR, _champ()) is False
    assert csrf.verifier_connexion(CLE, JETON_QR, _champ().split(".")[1]) is False


def test_emargement_contexte_hmac_est_emargement():
    """Un champ signé avec le contexte « connexion| » (même forme) n'est pas accepté."""
    signature = csrf.empreinte_hmac(CLE, f"connexion|{JETON_QR}|7|{EXPIRATION}")
    assert _verif(f"{EXPIRATION}.{signature}") is csrf.Verification.INVALIDE
    bonne = csrf.empreinte_hmac(CLE, f"emargement|{JETON_QR}|7|{EXPIRATION}")
    assert _verif(f"{EXPIRATION}.{bonne}") is csrf.Verification.VALIDE


def test_emargement_instant_naif_refuse():
    """`timestamp()` d'un instant naïf prendrait l'heure locale : le fuseau est exigé, même pour un champ invalide."""
    naif = MAINTENANT.replace(tzinfo=None)
    with pytest.raises(ValueError):
        _verif(_champ(), maintenant=naif)
    with pytest.raises(ValueError):
        _verif("nimporte quoi", maintenant=naif)
    # témoin : le même instant avec fuseau est accepté, y compris hors UTC
    paris = MAINTENANT.astimezone(timezone(timedelta(hours=1)))
    assert _verif(_champ(), maintenant=paris) is csrf.Verification.VALIDE


# --- jeton signé public de l'évaluation (D9) ---

JETON_EVALUATION = "V" * 43
EXPIRATION_EVALUATION = int((MAINTENANT + timedelta(hours=1)).timestamp())


def _champ_evaluation(jeton=JETON_EVALUATION, expiration=EXPIRATION_EVALUATION, cle=CLE):
    return csrf.champ_evaluation(cle, jeton, expiration)


def _verif_evaluation(champ, jeton=JETON_EVALUATION, cle=CLE, maintenant=MAINTENANT):
    return csrf.verifier_evaluation(cle, jeton, champ, maintenant)


def test_evaluation_champ_valide_lie_au_jeton_et_a_la_cle():
    champ = _champ_evaluation()
    assert champ.startswith(f"{EXPIRATION_EVALUATION}.") and len(champ) == len(str(EXPIRATION_EVALUATION)) + 65
    assert _verif_evaluation(champ) is csrf.Verification.VALIDE
    assert _verif_evaluation(champ, jeton="W" * 43) is csrf.Verification.INVALIDE
    assert _verif_evaluation(champ, cle=b"autre-cle-" * 4) is csrf.Verification.INVALIDE


def test_evaluation_message_signe_exact():
    bonne = csrf.empreinte_hmac(CLE, f"evaluation|{JETON_EVALUATION}|{EXPIRATION_EVALUATION}")
    assert _champ_evaluation() == f"{EXPIRATION_EVALUATION}.{bonne}"
    for contexte in ("emargement", "connexion"):
        fausse = csrf.empreinte_hmac(CLE, f"{contexte}|{JETON_EVALUATION}|{EXPIRATION_EVALUATION}")
        assert _verif_evaluation(f"{EXPIRATION_EVALUATION}.{fausse}") is csrf.Verification.INVALIDE


def test_evaluation_et_emargement_non_interchangeables():
    emargement = _champ(jeton=JETON_EVALUATION, expiration=EXPIRATION_EVALUATION)
    assert _verif(emargement, jeton=JETON_EVALUATION) is csrf.Verification.VALIDE  # témoin
    assert _verif_evaluation(emargement) is csrf.Verification.INVALIDE
    assert _verif(_champ_evaluation(), jeton=JETON_EVALUATION) is csrf.Verification.INVALIDE
    assert _verif_evaluation(csrf.champ_connexion(CLE, JETON_EVALUATION)) is csrf.Verification.INVALIDE
    assert csrf.verifier_connexion(CLE, JETON_EVALUATION, _champ_evaluation()) is False


def test_evaluation_expiration_modifiee_ou_expiree():
    signature = _champ_evaluation().split(".")[1]
    assert _verif_evaluation(f"{EXPIRATION_EVALUATION + 1}.{signature}") is csrf.Verification.INVALIDE
    instant = int(MAINTENANT.timestamp())
    assert _verif_evaluation(_champ_evaluation(expiration=instant)) is csrf.Verification.EXPIRE
    assert _verif_evaluation(_champ_evaluation(expiration=instant + 1)) is csrf.Verification.VALIDE
    assert _verif_evaluation(f"{instant - 10}." + "0" * 64) is csrf.Verification.INVALIDE  # jamais EXPIRE sans HMAC


def test_evaluation_valeur_de_la_duree():
    assert csrf.DUREE_CHAMP_EVALUATION == timedelta(hours=2)


def test_evaluation_duree_reelle_sans_remplacement():
    limite = int((MAINTENANT + timedelta(hours=2)).timestamp())
    assert _verif_evaluation(_champ_evaluation(expiration=limite)) is csrf.Verification.VALIDE
    assert _verif_evaluation(_champ_evaluation(expiration=limite + 1)) is csrf.Verification.INVALIDE


@pytest.mark.parametrize(
    "transformation",
    [
        lambda c: c + " ",
        lambda c: " " + c,
        lambda c: c + "\n",
        lambda c: c.upper(),
        lambda c: c.replace(".", ""),
        lambda c: c[:-1],
        lambda c: "123456789." + c.split(".")[1],
        lambda c: "",
    ],
)
def test_evaluation_format_altere(transformation):
    assert _verif_evaluation(transformation(_champ_evaluation())) is csrf.Verification.INVALIDE


def test_evaluation_champ_absent_et_instant_naif():
    assert _verif_evaluation(None) is csrf.Verification.INVALIDE
    assert _verif_evaluation(12345) is csrf.Verification.INVALIDE
    with pytest.raises(ValueError):
        _verif_evaluation("faux", maintenant=MAINTENANT.replace(tzinfo=None))
