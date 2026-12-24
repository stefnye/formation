"""Connexion, déconnexion, changement du mot de passe (docs/conception.md 4.2 à 4.5, menaces M1, M12, M14, M23)."""

import re
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

import pytest
from argon2 import PasswordHasher
from fastapi.testclient import TestClient

from app import db
from app.main import create_app
from app.modeles import formateur as modele_formateur
from app.securite import attente, limitation, mots_de_passe, sessions
from tests.conftest import JETON_APPAREIL_FAUX_TEST
from tests.test_main import routes_asynchrones_interdites

HASH_CONCURRENT = "$argon2id$v=19$m=19456,t=2,p=1$concurrent$concurrent"


def sans_jeton(html):
    return re.sub(r'(name="csrf" value=")[^"]*', r"\1", html)


def cookies_de_session(reponse):
    return [c for c in reponse.headers.get_list("set-cookie") if c.startswith(sessions.NOM_COOKIE + "=")]


def compte(connexion):
    return modele_formateur.lire(connexion)


def donnees_changement(jeton, mp, actuel=None, nouveau=None, confirmation=None):
    nouveau = mp.nouveau if nouveau is None else nouveau
    return {
        "csrf": jeton,
        "mot_de_passe_actuel": mp.initial if actuel is None else actuel,
        "nouveau_mot_de_passe": nouveau,
        "confirmation": nouveau if confirmation is None else confirmation,
    }


# --- pages ---
def test_formulaire_de_connexion(navigateur):
    reponse = navigateur.get("/connexion")
    assert reponse.status_code == 200
    html = reponse.text
    assert 'name="csrf"' in html and 'name="identifiant"' in html and 'type="password"' in html
    assert "<script" not in html and "style=" not in html  # CSP : ni script ni style en ligne
    assert "Connexion" in html


def test_gabarits_echappent_les_donnees(application):
    env = application.state.templates.env
    assert env.autoescape  # échappement actif
    piege = "<script>alert(1)</script>"
    for nom, contexte in (
        ("connexion.html", {"erreur": piege, "csrf": piege}),
        ("formateur/mot_de_passe.html", {"erreur": piege, "succes": piege, "csrf": piege, "obligatoire": True}),
    ):
        rendu = env.get_template(nom).render(**contexte)
        assert "<script>alert(1)" not in rendu, nom
        assert "&lt;script&gt;" in rendu, nom


def test_accueil_redirige(navigateur):
    reponse = navigateur.get("/", follow_redirects=False)
    assert reponse.status_code == 303 and reponse.headers["location"] == "/formateur"


def test_get_connexion_sans_session_ou_en_session_normale_reste_une_page_200(navigateur, outils):
    """C7 point 2 : seul le kiosque est redirigé ; le comportement existant est inchangé."""
    assert navigateur.get("/connexion", follow_redirects=False).status_code == 200
    assert outils.se_connecter(navigateur).status_code == 303
    assert navigateur.get("/connexion", follow_redirects=False).status_code == 200


# --- sécurité n°3 ---
def test_mauvais_mot_de_passe_echec_generique_sans_cookie(navigateur, outils):
    reponse = outils.se_connecter(navigateur, mot_de_passe="un-mauvais-mot-de-passe")
    assert reponse.status_code == 401
    assert "Identifiant ou mot de passe incorrect." in reponse.text
    assert cookies_de_session(reponse) == []
    assert sessions.NOM_COOKIE not in navigateur.cookies


# --- sécurité n°4 ---
def test_identifiant_inconnu_identique_au_mauvais_mot_de_passe(navigateur, outils):
    faux_mdp = outils.se_connecter(navigateur, mot_de_passe="un-mauvais-mot-de-passe")
    inconnu = outils.se_connecter(navigateur, identifiant="personne-ne-porte-ce-nom", mot_de_passe="un-mauvais-mot-de-passe")
    assert (inconnu.status_code, sans_jeton(inconnu.text)) == (faux_mdp.status_code, sans_jeton(faux_mdp.text))
    assert cookies_de_session(inconnu) == []


def test_identifiant_inconnu_declenche_quand_meme_un_calcul_argon(navigateur, outils, monkeypatch):
    """Temps de réponse comparable : un seul calcul argon2, y compris pour un identifiant inconnu."""
    appels = []
    reel = mots_de_passe.verifier
    monkeypatch.setattr(mots_de_passe, "verifier", lambda e, m: appels.append(1) or reel(e, m))
    outils.se_connecter(navigateur, identifiant="personne-ne-porte-ce-nom", mot_de_passe="un-mauvais-mot-de-passe")
    assert len(appels) == 1
    outils.se_connecter(navigateur, mot_de_passe="un-mauvais-mot-de-passe")
    assert len(appels) == 2


def test_identifiant_sensible_a_la_casse_et_aucun_reflet(navigateur, outils):
    reponse = outils.se_connecter(navigateur, identifiant="FORMATEUR-TEST")
    assert reponse.status_code == 401
    assert "FORMATEUR-TEST" not in reponse.text  # la saisie n'est jamais renvoyée dans la page


def test_routes_d_authentification_ne_sont_pas_asynchrones(application, outils):
    """`verifier` est bloquant : jamais appelé depuis une fonction `async def` (seule exemption : `GET /sante`)."""
    routes = outils.routes(application)
    assert routes
    assert routes_asynchrones_interdites(routes) == []


# --- connexion réussie ---
def test_connexion_reussie_redirige_selon_l_etat(navigateur_a_changer, navigateur_normal):
    assert sessions.NOM_COOKIE in navigateur_a_changer.cookies
    assert sessions.NOM_COOKIE in navigateur_normal.cookies


def test_cookie_csrf_de_connexion_supprime_apres_succes(navigateur, outils):
    navigateur.get("/connexion")
    assert "__Host-csrf" in navigateur.cookies
    reponse = outils.se_connecter(navigateur)
    assert any(c.startswith("__Host-csrf=") and ("Max-Age=0" in c or "expires" in c.lower()) for c in reponse.headers.get_list("set-cookie"))


def test_rehachage_apres_connexion_reussie(navigateur, outils, connexion):
    faible = PasswordHasher(time_cost=1, memory_cost=1024, parallelism=1).hash("mot-de-passe-initial-test")
    connexion.execute("UPDATE formateur SET mot_de_passe_hash = ?", (faible,))
    assert outils.se_connecter(navigateur).status_code == 303
    nouveau = compte(connexion).mot_de_passe_hash
    assert nouveau != faible and not mots_de_passe.a_rehacher(nouveau)
    assert mots_de_passe.verifier(nouveau, "mot-de-passe-initial-test")


# --- sécurité n°17 : journaux sur tout le parcours ---
def test_journaux_sans_donnee_sensible_sur_tout_le_parcours(navigateur, outils, mots_de_passe_test, caplog):
    outils.se_connecter(navigateur, mot_de_passe="un-mauvais-mot-de-passe")
    outils.se_connecter(navigateur, identifiant="inconnu-sans-importance")
    assert outils.se_connecter(navigateur).status_code == 303
    jeton_session = navigateur.cookies.get(sessions.NOM_COOKIE)
    jeton_csrf = outils.jeton_de_page(navigateur, "/formateur/mot-de-passe")
    mp = mots_de_passe_test
    navigateur.post("/formateur/mot-de-passe", data=donnees_changement(jeton_csrf, mp, actuel="faux-mot-de-passe-1"))
    reponse = navigateur.post("/formateur/mot-de-passe", data=donnees_changement(jeton_csrf, mp))
    assert "Mot de passe modifié." in reponse.text
    jeton_apres = navigateur.cookies.get(sessions.NOM_COOKIE)
    jeton_csrf_apres = outils.jeton_csrf(reponse.text)
    navigateur.post("/deconnexion", data={"csrf": jeton_csrf_apres})
    texte = caplog.text
    assert "Connexion réussie" in texte and "Échec de connexion" in texte and "Mot de passe modifié" in texte
    for interdit in (jeton_session, jeton_csrf, jeton_apres, jeton_csrf_apres, "inconnu-sans-importance", "testclient"):
        assert interdit and interdit not in texte
    # (identifiant, mots de passe, clé, IP et empreintes : contrôlés par la fixture `hygiene_sortie`)


# --- sécurité n°18 : mot de passe à changer ---
def test_premiere_connexion_limite_aux_routes_de_changement(navigateur_a_changer, outils):
    c = navigateur_a_changer
    reponse = c.get("/formateur", follow_redirects=False)
    assert reponse.status_code == 303 and reponse.headers["location"] == "/formateur/mot-de-passe"
    page = c.get("/formateur/mot-de-passe")
    assert page.status_code == 200 and "avant de continuer" in page.text
    # la déconnexion reste possible
    jeton = outils.jeton_csrf(page.text)
    assert c.post("/deconnexion", data={"csrf": jeton}, follow_redirects=False).status_code == 303
    # (tout autre POST /formateur/* -> 403 : parcours générique dans securite/test_dependances.py)


# --- sécurité n°19 : changement refusé ---
@pytest.mark.parametrize(
    "champs, fragment",
    [
        ({"nouveau": "court"}, "entre 12 et 256"),
        ({"nouveau": "formateur-test"}, "différent de l&#39;identifiant"),  # égal à l'identifiant
        ({"nouveau": "mot-de-passe-initial-test"}, "différent du mot de passe actuel"),  # égal à l'ancien
        ({"nouveau": "x" * 257}, "entre 12 et 256"),
        ({"nouveau": "nouveau-mot-de-passe-test", "confirmation": "une-autre-confirmation"}, "confirmation"),
    ],
)
def test_changement_refuse_sans_modification(navigateur_a_changer, outils, connexion, mots_de_passe_test, champs, fragment):
    avant = compte(connexion)
    jeton = outils.jeton_de_page(navigateur_a_changer, "/formateur/mot-de-passe")
    reponse = navigateur_a_changer.post(
        "/formateur/mot-de-passe", data=donnees_changement(jeton, mots_de_passe_test, **champs), follow_redirects=False
    )
    assert reponse.status_code == 400
    assert fragment in reponse.text
    assert compte(connexion) == avant
    assert connexion.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 1  # session conservée
    assert connexion.execute("SELECT COUNT(*) FROM tentatives_connexion").fetchone()[0] == 0  # pas un échec de mot de passe


def test_ancien_mot_de_passe_faux_refuse_et_compte_comme_echec(navigateur_a_changer, outils, connexion, mots_de_passe_test):
    c = navigateur_a_changer
    poser_appareil(c, None)  # appareil non reconnu : compteur du compte (cas reconnu : section M9)
    avant = compte(connexion)
    jeton = outils.jeton_de_page(c, "/formateur/mot-de-passe")
    for _ in range(5):
        reponse = c.post(
            "/formateur/mot-de-passe", data=donnees_changement(jeton, mots_de_passe_test, actuel="mauvais-mot-de-passe-1")
        )
        assert reponse.status_code == 400 and "Mot de passe actuel incorrect." in reponse.text
    assert compte(connexion) == avant
    # 6e tentative : 429 même avec le bon mot de passe actuel, sans calcul argon2
    reponse = c.post("/formateur/mot-de-passe", data=donnees_changement(jeton, mots_de_passe_test))
    assert reponse.status_code == 429
    assert compte(connexion) == avant
    # un seul compteur pour les deux portes : la connexion est aussi bloquée
    autre = TestClient(c.app, base_url=c.base_url)
    assert outils.se_connecter(autre).status_code == 429


def test_blocage_refuse_avant_tout_calcul_argon_sur_la_page_de_changement(
    navigateur_a_changer, outils, mots_de_passe_test, monkeypatch
):
    c = navigateur_a_changer
    jeton = outils.jeton_de_page(c, "/formateur/mot-de-passe")
    for _ in range(5):
        c.post("/formateur/mot-de-passe", data=donnees_changement(jeton, mots_de_passe_test, actuel="mauvais-mot-de-passe-1"))
    appels = []
    monkeypatch.setattr(mots_de_passe, "verifier", lambda *a: appels.append(1) or True)
    monkeypatch.setattr(mots_de_passe, "hacher", lambda *a: appels.append(1) or "x")
    assert c.post("/formateur/mot-de-passe", data=donnees_changement(jeton, mots_de_passe_test)).status_code == 429
    assert appels == []


def test_changement_sans_csrf_refuse(navigateur_a_changer, connexion, mots_de_passe_test):
    avant = compte(connexion)
    donnees = donnees_changement("", mots_de_passe_test)
    del donnees["csrf"]
    assert navigateur_a_changer.post("/formateur/mot-de-passe", data=donnees).status_code == 403
    donnees["csrf"] = "jeton-faux"
    assert navigateur_a_changer.post("/formateur/mot-de-passe", data=donnees).status_code == 403
    assert compte(connexion) == avant
    assert connexion.execute("SELECT COUNT(*) FROM tentatives_connexion").fetchone()[0] == 0  # refusé avant tout calcul


def test_changement_avec_csrf_d_une_autre_session_refuse(navigateur_a_changer, outils, connexion, mots_de_passe_test):
    autre = TestClient(navigateur_a_changer.app, base_url=navigateur_a_changer.base_url)
    outils.se_connecter(autre)
    jeton_autre = outils.jeton_de_page(autre, "/formateur/mot-de-passe")
    avant = compte(connexion)
    reponse = navigateur_a_changer.post("/formateur/mot-de-passe", data=donnees_changement(jeton_autre, mots_de_passe_test))
    assert reponse.status_code == 403
    assert compte(connexion) == avant


def test_changement_sans_session_refuse(navigateur, mots_de_passe_test):
    assert navigateur.post("/formateur/mot-de-passe", data=donnees_changement("x", mots_de_passe_test)).status_code == 403
    assert navigateur.get("/formateur/mot-de-passe", follow_redirects=False).status_code == 303


# --- sécurité n°20 : changement réussi ---
def test_changement_reussi(navigateur_a_changer, outils, connexion, mots_de_passe_test):
    c = navigateur_a_changer
    mp = mots_de_passe_test
    ancien_cookie = c.cookies.get(sessions.NOM_COOKIE)
    avant = compte(connexion)
    parallele = TestClient(c.app, base_url=c.base_url)  # seconde session ouverte en parallèle
    assert outils.se_connecter(parallele).status_code == 303

    jeton = outils.jeton_de_page(c, "/formateur/mot-de-passe")
    reponse = c.post("/formateur/mot-de-passe", data=donnees_changement(jeton, mp), follow_redirects=False)
    assert reponse.status_code == 200 and "Mot de passe modifié." in reponse.text

    apres = compte(connexion)
    assert apres.doit_changer_mdp is False
    assert apres.mdp_env_hash == avant.mdp_env_hash  # empreinte du mot de passe d'environnement inchangée
    assert mots_de_passe.verifier(apres.mot_de_passe_hash, mp.nouveau)
    assert not mots_de_passe.verifier(apres.mot_de_passe_hash, mp.initial)

    # nouveau cookie émis, avec les mêmes attributs
    nouvelle = cookies_de_session(reponse)
    assert len(nouvelle) == 1 and "HttpOnly" in nouvelle[0] and "Secure" in nouvelle[0]
    nouveau_cookie = c.cookies.get(sessions.NOM_COOKIE)
    assert nouveau_cookie != ancien_cookie
    assert connexion.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 1  # toutes les autres coupées

    # l'ancien cookie est refusé, la session parallèle aussi ; le nouveau fonctionne en mode normal
    rejoue = TestClient(c.app, base_url=c.base_url)
    rejoue.cookies.set(sessions.NOM_COOKIE, ancien_cookie, domain="testserver.local")
    assert rejoue.get("/formateur/mot-de-passe", follow_redirects=False).headers["location"] == "/connexion"
    assert parallele.get("/formateur", follow_redirects=False).headers["location"] == "/connexion"
    assert c.get("/formateur", follow_redirects=False).status_code == 200

    # le nouveau jeton CSRF de la page est celui de la nouvelle session
    assert c.post("/deconnexion", data={"csrf": outils.jeton_csrf(reponse.text)}, follow_redirects=False).status_code == 303

    # connexion possible avec le nouveau mot de passe, impossible avec l'ancien
    neuf = TestClient(c.app, base_url=c.base_url)
    assert outils.se_connecter(neuf, mot_de_passe=mp.initial).status_code == 401
    assert outils.se_connecter(neuf, mot_de_passe=mp.nouveau).headers["location"] == "/formateur"


# --- sécurité n°21 : réinitialisation par l'environnement ---
def test_connexion_apres_reinitialisation_donne_l_etat_mot_de_passe_a_changer(
    configuration, env_formateur, outils, mots_de_passe_test, connexion
):
    mp = mots_de_passe_test
    with TestClient(create_app(configuration, env=env_formateur), base_url="https://testserver") as premier:
        connexion.execute("UPDATE formateur SET doit_changer_mdp = 0")  # le formateur avait déjà changé son mot de passe
        assert outils.se_connecter(premier).headers["location"] == "/formateur"
        assert premier.get("/formateur", follow_redirects=False).status_code == 200
        reinit = {**env_formateur, "FORMATEUR_MOT_DE_PASSE_INITIAL": mp.autre, "FORMATEUR_REINITIALISER": "1"}
        with TestClient(create_app(configuration, env=reinit), base_url="https://testserver") as redemarre:
            # la session ouverte avant la réinitialisation est coupée
            assert premier.get("/formateur", follow_redirects=False).status_code == 303
            assert outils.se_connecter(redemarre, mot_de_passe=mp.initial).status_code == 401  # ancien refusé
            reponse = outils.se_connecter(redemarre, mot_de_passe=mp.autre)
            assert reponse.status_code == 303 and reponse.headers["location"] == "/formateur/mot-de-passe"
            suite = redemarre.get("/formateur", follow_redirects=False)
            assert suite.status_code == 303 and suite.headers["location"] == "/formateur/mot-de-passe"


# --- course sur la limitation, par route (C1) et changement simultané (C7) ---
def _barriere_dans_verifier(monkeypatch, parties):
    """Remplace la vérification argon2 par une attente sur barrière de `parties` fils (= toutes les requêtes) :
    sans correction, toutes les requêtes arrivent au calcul en même temps et passent ; avec la
    réservation, seules 5 y arrivent et la barrière expire (délai court) sans bloquer le test."""
    barriere = threading.Barrier(parties, timeout=2)

    def attendre(*_):
        try:
            barriere.wait()
        except threading.BrokenBarrierError:
            pass
        return False

    monkeypatch.setattr(mots_de_passe, "verifier", attendre)
    monkeypatch.setattr(mots_de_passe, "verifier_factice", lambda *_: None)


def _en_parallele(n, fonction):
    resultats = []
    fils = [threading.Thread(target=lambda: resultats.append(fonction())) for _ in range(n)]
    for f in fils:
        f.start()
    for f in fils:
        f.join()
    assert len(resultats) == n
    return resultats


def test_connexions_simultanees_au_plus_cinq_echecs(application, outils, monkeypatch, mots_de_passe_test):
    from app.securite import limitation

    n = 12
    _barriere_dans_verifier(monkeypatch, n)
    monkeypatch.setattr(attente, "PLACES", n)  # salle d'attente (M1b) écartée : la limitation est seule visée
    with TestClient(application, base_url="https://testserver"):
        clients = [TestClient(application, base_url="https://testserver") for _ in range(n)]
        jetons = []
        for c in clients:
            jetons.append(outils.jeton_csrf(c.get("/connexion").text))
        iterateur = iter(zip(clients, jetons))
        verrou = threading.Lock()

        def tentative():
            with verrou:
                c, jeton = next(iterateur)
            return c.post(
                "/connexion",
                data={"identifiant": mots_de_passe_test.identifiant, "mot_de_passe": "mauvais", "csrf": jeton},
                follow_redirects=False,
            ).status_code

        codes = _en_parallele(n, tentative)
    assert sorted(codes) == [401] * limitation.SEUIL_COMPTE + [429] * (n - limitation.SEUIL_COMPTE)


def test_changements_simultanes_au_plus_cinq_echecs(navigateur_a_changer, outils, monkeypatch, mots_de_passe_test):
    from app.securite import limitation

    c = navigateur_a_changer
    jeton = outils.jeton_de_page(c, "/formateur/mot-de-passe")
    n = 12
    _barriere_dans_verifier(monkeypatch, n)
    monkeypatch.setattr(attente, "PLACES", n)  # salle d'attente (M1b) écartée : la limitation est seule visée
    clients = []
    for _ in range(n):
        cl = TestClient(c.app, base_url=c.base_url)
        cl.cookies.set(sessions.NOM_COOKIE, c.cookies.get(sessions.NOM_COOKIE), domain="testserver.local")
        clients.append(cl)
    iterateur = iter(clients)
    verrou = threading.Lock()

    def tentative():
        with verrou:
            cl = next(iterateur)
        return cl.post(
            "/formateur/mot-de-passe", data=donnees_changement(jeton, mots_de_passe_test, actuel="mauvais")
        ).status_code

    codes = _en_parallele(n, tentative)
    assert sorted(codes) == [400] * limitation.SEUIL_COMPTE + [429] * (n - limitation.SEUIL_COMPTE)


def test_changement_abandonne_si_le_mot_de_passe_a_change_entre_temps(
    navigateur_a_changer, outils, connexion, mots_de_passe_test, monkeypatch
):
    """C7 : le hash est modifié par ailleurs après la vérification ; rien n'est écrit, sessions conservées."""
    c = navigateur_a_changer
    jeton = outils.jeton_de_page(c, "/formateur/mot-de-passe")
    vraie_verification = mots_de_passe.verifier

    def verifier_puis_concurrent(empreinte, mdp):
        ok = vraie_verification(empreinte, mdp)
        connexion.execute("UPDATE formateur SET mot_de_passe_hash = ?", (HASH_CONCURRENT,))
        return ok

    monkeypatch.setattr(mots_de_passe, "verifier", verifier_puis_concurrent)
    reponse = c.post("/formateur/mot-de-passe", data=donnees_changement(jeton, mots_de_passe_test))
    assert reponse.status_code == 409 and "Mot de passe modifié." not in reponse.text
    apres = compte(connexion)
    assert apres.mot_de_passe_hash == HASH_CONCURRENT and apres.doit_changer_mdp is True
    assert connexion.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 1  # session non supprimée


# --- C1 : course connexion / changement de mot de passe ---
def _course_connexion(monkeypatch, connexion, mots_de_passe_test):
    """`verifier` remplace, par une autre connexion SQLite, le hash en base puis répond « bon »."""
    hash_autre = mots_de_passe.hacher(mots_de_passe_test.autre)

    def verifier_puis_changer(empreinte, mdp):
        connexion.execute("UPDATE formateur SET mot_de_passe_hash = ?", (hash_autre,))
        return True

    monkeypatch.setattr(mots_de_passe, "verifier", verifier_puis_changer)
    return hash_autre


def _affirmer_connexion_abandonnee(reponse, navigateur, connexion, hash_autre):
    assert reponse.status_code == 401
    assert "Identifiant ou mot de passe incorrect." in reponse.text
    assert cookies_de_session(reponse) == []
    assert sessions.NOM_COOKIE not in navigateur.cookies
    assert connexion.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 0
    assert compte(connexion).mot_de_passe_hash == hash_autre
    assert connexion.execute("SELECT COUNT(*) FROM tentatives_connexion WHERE cle LIKE 'compte:%'").fetchone()[0] == 1


def test_connexion_abandonnee_si_le_mot_de_passe_change_pendant_la_verification(
    navigateur, outils, connexion, mots_de_passe_test, monkeypatch, caplog
):
    hash_autre = _course_connexion(monkeypatch, connexion, mots_de_passe_test)
    reponse = outils.se_connecter(navigateur)
    _affirmer_connexion_abandonnee(reponse, navigateur, connexion, hash_autre)
    assert "Connexion abandonnée : mot de passe modifié entre-temps" in caplog.text


def test_course_avec_rehachage_ne_restaure_pas_l_ancien_mot_de_passe(
    navigateur, outils, connexion, mots_de_passe_test, monkeypatch
):
    hash_autre = _course_connexion(monkeypatch, connexion, mots_de_passe_test)
    monkeypatch.setattr(mots_de_passe, "a_rehacher", lambda *_: True)
    reponse = outils.se_connecter(navigateur)
    _affirmer_connexion_abandonnee(reponse, navigateur, connexion, hash_autre)


def test_rehachage_force_sans_course(navigateur, outils, connexion, mots_de_passe_test, monkeypatch):
    ancien = compte(connexion).mot_de_passe_hash
    monkeypatch.setattr(mots_de_passe, "a_rehacher", lambda *_: True)
    reponse = outils.se_connecter(navigateur)
    assert reponse.status_code == 303
    assert sessions.NOM_COOKIE in navigateur.cookies
    nouveau = compte(connexion).mot_de_passe_hash
    assert nouveau != ancien
    assert mots_de_passe.verifier(nouveau, mots_de_passe_test.initial)
    assert compte(connexion).doit_changer_mdp is True  # le rehachage ne touche pas à l'état du compte


def test_rehachage_passe_par_l_ecriture_conditionnelle(navigateur, outils, connexion, mots_de_passe_test, monkeypatch):
    """Le rehachage appelle `remplacer_mot_de_passe_si_inchange(base, hash vérifié, nouveau)` et jamais
    l'écriture inconditionnelle `mettre_a_jour_mot_de_passe` (qui restaurerait l'ancien mot de passe en cas de course)."""
    ancien = compte(connexion).mot_de_passe_hash
    monkeypatch.setattr(mots_de_passe, "a_rehacher", lambda *_: True)
    conditionnels, inconditionnels = [], []
    vrai_conditionnel = modele_formateur.remplacer_mot_de_passe_si_inchange

    def espion_conditionnel(base, ancien_hash, nouveau_hash):
        conditionnels.append((ancien_hash, nouveau_hash))
        return vrai_conditionnel(base, ancien_hash, nouveau_hash)

    monkeypatch.setattr(modele_formateur, "remplacer_mot_de_passe_si_inchange", espion_conditionnel)
    monkeypatch.setattr(modele_formateur, "mettre_a_jour_mot_de_passe", lambda *a, **k: inconditionnels.append(a))
    assert outils.se_connecter(navigateur).status_code == 303
    assert len(conditionnels) == 1 and inconditionnels == []
    hash_verifie, nouveau = conditionnels[0]
    assert hash_verifie == ancien and nouveau != ancien
    assert mots_de_passe.verifier(nouveau, mots_de_passe_test.initial)
    assert compte(connexion).mot_de_passe_hash == nouveau


def test_pas_de_rehachage_sans_necessite(navigateur, outils, monkeypatch):
    """Condition de rehachage : un hash à jour n'est pas réécrit."""
    appels = []
    monkeypatch.setattr(modele_formateur, "remplacer_mot_de_passe_si_inchange", lambda *a, **k: appels.append(a))
    assert outils.se_connecter(navigateur).status_code == 303
    assert appels == []


# --- M1 : service occupé (constat B2) : 503 sans calcul, tentative non comptée ---
def lignes_tentatives(connexion, prefixe: str = "") -> int:
    return connexion.execute("SELECT COUNT(*) FROM tentatives_connexion WHERE cle LIKE ?", (prefixe + "%",)).fetchone()[0]


@contextmanager
def places_prises(monkeypatch):
    """Tient les deux places de calcul argon2, sans attente (délai ramené à 0)."""
    monkeypatch.setattr(mots_de_passe, "DELAI_ATTENTE_S", 0.0)
    pris = 0
    try:
        for _ in range(2):
            assert mots_de_passe._SEMAPHORE.acquire(blocking=False)
            pris += 1
        yield
    finally:
        for _ in range(pris):
            mots_de_passe._SEMAPHORE.release()


@pytest.fixture
def espion_calcul(monkeypatch):
    appels = []
    classe = type(mots_de_passe._HASHER)
    verify, hash_ = classe.verify, classe.hash
    monkeypatch.setattr(classe, "verify", lambda self, *a, **k: appels.append("verify") or verify(self, *a, **k))
    monkeypatch.setattr(classe, "hash", lambda self, *a, **k: appels.append("hash") or hash_(self, *a, **k))
    return appels


def vite(fonction):
    """Réponse d'un appel exécuté dans un fil ; échoue (sans bloquer le test) si l'appel attend une place."""
    sortie, fil = sans_attendre(fonction)
    assert sortie, "l'appel a attendu une place de calcul au lieu de répondre"
    return sortie[0]


def sans_attendre(fonction):
    """Exécute `fonction` dans un fil ; renvoie (réponse, fil). Un fil encore actif = appel bloqué."""
    sortie = []
    fil = threading.Thread(target=lambda: sortie.append(fonction()), daemon=True)
    fil.start()
    fil.join(5)
    return sortie, fil


@pytest.mark.parametrize("identifiant", ["formateur-test", "personne-ne-porte-ce-nom"])
def test_connexion_service_occupe_503_sans_calcul_ni_tentative(
    navigateur, outils, connexion, monkeypatch, espion_calcul, identifiant
):
    """Mutations : acquisition bloquante (fil bloqué) ; calcul malgré le refus ; réservation non annulée."""
    page = navigateur.get("/connexion")
    donnees = {"identifiant": identifiant, "mot_de_passe": "mot-de-passe-initial-test", "csrf": outils.jeton_csrf(page.text)}
    espion_calcul.clear()
    with places_prises(monkeypatch):
        sortie, fil = sans_attendre(lambda: navigateur.post("/connexion", data=donnees, follow_redirects=False))
    fil.join(5)  # places rendues : un appel bloqué se termine ici, mais le test échoue ensuite
    assert sortie and not fil.is_alive(), "la connexion a attendu une place au lieu de répondre 503"
    reponse = sortie[0]
    assert reponse.status_code == 503
    assert "Service momentanément occupé" in reponse.text and 'name="identifiant"' in reponse.text  # chemin de retour
    assert reponse.headers["retry-after"] == "5"
    assert espion_calcul == []  # aucun calcul argon2
    assert lignes_tentatives(connexion) == 0  # réservation annulée
    assert cookies_de_session(reponse) == [] and sessions.NOM_COOKIE not in navigateur.cookies


def test_connexion_503_ne_compte_pas_et_le_formateur_se_reconnecte_ensuite(navigateur, outils, connexion, monkeypatch):
    """Six 503 (> seuil du compte, 5) ne bloquent pas ; mutation « réservation non annulée » -> 429."""
    with places_prises(monkeypatch):
        for _ in range(6):
            assert vite(lambda: outils.se_connecter(navigateur)).status_code == 503
        assert lignes_tentatives(connexion) == 0
    reponse = outils.se_connecter(navigateur)  # charge passée
    assert reponse.status_code == 303 and sessions.NOM_COOKIE in navigateur.cookies


def test_connexion_503_n_epargne_pas_les_echecs_deja_comptes(navigateur, outils, connexion, monkeypatch):
    """Seule la réservation du 503 est retirée : les deux échecs réels précédents restent comptés."""
    for _ in range(2):
        assert outils.se_connecter(navigateur, mot_de_passe="un-mauvais-mot-de-passe").status_code == 401
    with places_prises(monkeypatch):
        assert vite(lambda: outils.se_connecter(navigateur)).status_code == 503
    assert lignes_tentatives(connexion, "compte:") == 2 and lignes_tentatives(connexion, "ip:") == 2


def test_connexion_non_bloquee_hors_saturation_pages_et_entrees_hors_bornes(navigateur, outils, connexion, monkeypatch):
    """Non-blocage : la page de connexion reste servie ; une entrée hors bornes reste un 401 (aucun calcul requis)."""
    with places_prises(monkeypatch):
        assert vite(lambda: navigateur.get("/connexion")).status_code == 200
        assert vite(lambda: outils.se_connecter(navigateur, mot_de_passe="")).status_code == 401
    assert lignes_tentatives(connexion, "compte:") == 1  # compté comme un échec, comme avant M1


def test_rehachage_reporte_si_le_service_est_occupe(navigateur, outils, connexion, monkeypatch):
    """La connexion réussit ; sans place de calcul, le rehachage attend la connexion suivante."""
    faible = PasswordHasher(time_cost=1, memory_cost=1024, parallelism=1).hash("mot-de-passe-initial-test")
    connexion.execute("UPDATE formateur SET mot_de_passe_hash = ?", (faible,))

    def occupe(_):
        raise mots_de_passe.Occupe

    monkeypatch.setattr(mots_de_passe, "hacher", occupe)
    assert outils.se_connecter(navigateur).status_code == 303
    assert compte(connexion).mot_de_passe_hash == faible
    monkeypatch.undo()
    navigateur.post("/deconnexion", data={"csrf": outils.jeton_csrf(navigateur.get("/formateur/mot-de-passe").text)})
    assert outils.se_connecter(navigateur).status_code == 303
    assert compte(connexion).mot_de_passe_hash != faible


def test_changement_mdp_service_occupe_503_rien_modifie(
    navigateur_a_changer, outils, connexion, mots_de_passe_test, monkeypatch, espion_calcul
):
    c = navigateur_a_changer
    jeton = outils.jeton_de_page(c, "/formateur/mot-de-passe")
    avant = compte(connexion)
    cookie = c.cookies.get(sessions.NOM_COOKIE)
    espion_calcul.clear()
    with places_prises(monkeypatch):
        sortie, fil = sans_attendre(
            lambda: c.post("/formateur/mot-de-passe", data=donnees_changement(jeton, mots_de_passe_test))
        )
    fil.join(5)
    assert sortie and not fil.is_alive()
    reponse = sortie[0]
    assert reponse.status_code == 503 and "Service momentanément occupé" in reponse.text
    assert 'name="nouveau_mot_de_passe"' in reponse.text and reponse.headers["retry-after"] == "5"
    assert espion_calcul == [] and lignes_tentatives(connexion) == 0
    assert compte(connexion).mot_de_passe_hash == avant.mot_de_passe_hash and compte(connexion).doit_changer_mdp
    assert c.cookies.get(sessions.NOM_COOKIE) == cookie and connexion.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 1
    # la charge est passée : le même formulaire aboutit
    assert "Mot de passe modifié." in c.post("/formateur/mot-de-passe", data=donnees_changement(jeton, mots_de_passe_test)).text


def test_changement_mdp_six_503_ne_bloquent_pas(navigateur_a_changer, outils, connexion, mots_de_passe_test, monkeypatch):
    c = navigateur_a_changer
    jeton = outils.jeton_de_page(c, "/formateur/mot-de-passe")
    with places_prises(monkeypatch):
        for _ in range(6):
            reponse = vite(lambda: c.post("/formateur/mot-de-passe", data=donnees_changement(jeton, mots_de_passe_test)))
            assert reponse.status_code == 503
    assert lignes_tentatives(connexion) == 0
    assert "Mot de passe modifié." in c.post("/formateur/mot-de-passe", data=donnees_changement(jeton, mots_de_passe_test)).text


def test_changement_mdp_occupe_au_hachage_503_ancien_mot_de_passe_conserve(
    navigateur_a_changer, outils, connexion, mots_de_passe_test, monkeypatch
):
    """L'ancien mot de passe était correct (réservation annulée) ; le nouveau ne peut pas être haché : rien n'est écrit."""
    c = navigateur_a_changer
    jeton = outils.jeton_de_page(c, "/formateur/mot-de-passe")
    avant = compte(connexion)

    def occupe(_):
        raise mots_de_passe.Occupe

    monkeypatch.setattr(mots_de_passe, "hacher", occupe)
    reponse = c.post("/formateur/mot-de-passe", data=donnees_changement(jeton, mots_de_passe_test))
    assert reponse.status_code == 503 and "Service momentanément occupé" in reponse.text
    assert compte(connexion).mot_de_passe_hash == avant.mot_de_passe_hash
    assert lignes_tentatives(connexion) == 0 and connexion.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 1


def test_non_blocage_sans_session_session_expiree_cookie_invalide_pas_de_503(
    navigateur_normal, navigateur, outils, connexion, monkeypatch, horloge_figee
):
    """Sous charge, les accès sans session valide gardent leur refus habituel (jamais 503) et ne touchent pas la limitation."""
    chemin = "/formateur/mot-de-passe"
    donnees = {"csrf": "x", "mot_de_passe_actuel": "a" * 14, "nouveau_mot_de_passe": "b" * 14, "confirmation": "b" * 14}
    cookie_valide = navigateur_normal.cookies.get(sessions.NOM_COOKIE)
    with places_prises(monkeypatch):
        # cookie absent
        absent = TestClient(navigateur.app, base_url="https://testserver")
        # cookie invalide et démesuré
        invalide = TestClient(navigateur.app, base_url="https://testserver")
        invalide.cookies.set(sessions.NOM_COOKIE, "z" * 5000)
        for client in (absent, invalide):
            reponse = vite(lambda client=client: client.post(chemin, data=donnees, follow_redirects=False))
            assert reponse.status_code != 503 and reponse.status_code in (303, 401, 403)
            statut_sans_session = reponse.status_code
    assert lignes_tentatives(connexion) == 0
    # session expirée : le temps passe au-delà de la durée de vie du cookie valide
    horloge_figee(datetime.now(timezone.utc) + timedelta(days=2))
    with places_prises(monkeypatch):
        navigateur_normal.cookies.set(sessions.NOM_COOKIE, cookie_valide)
        reponse = vite(lambda: navigateur_normal.post(chemin, data=donnees, follow_redirects=False))
        assert reponse.status_code == statut_sans_session  # même refus qu'un client sans cookie
    assert lignes_tentatives(connexion) == 0


# --- M1b : salle d'attente pleine (places fictivement occupées) : la connexion reste possible ensuite ---
def test_salle_d_attente_pleine_503_puis_connexion_sans_penalite(navigateur, outils, connexion, monkeypatch):
    jeton = outils.jeton_csrf(navigateur.get("/connexion").text)
    donnees = {"identifiant": "formateur-test", "mot_de_passe": "mot-de-passe-initial-test", "csrf": jeton}
    monkeypatch.setattr(attente, "PLACES", 0)
    for _ in range(6):  # plus que le seuil de blocage du compte
        reponse = navigateur.post("/connexion", data=donnees, follow_redirects=False)
        assert reponse.status_code == 503 and reponse.headers["retry-after"] == "5"
        assert 'href="/connexion"' in reponse.text and "set-cookie" not in reponse.headers
    assert lignes_tentatives(connexion) == 0
    monkeypatch.undo()
    assert navigateur.post("/connexion", data=donnees, follow_redirects=False).status_code == 303


# --- M9 : appareil reconnu (conception 15.3 I2) ----------------------------------------------------------------


def cookies_d_appareil(reponse):
    return [c for c in reponse.headers.get_list("set-cookie") if c.startswith(limitation.NOM_COOKIE_APPAREIL + "=")]


def jeton_appareil(client):
    return client.cookies.get(limitation.NOM_COOKIE_APPAREIL)


def inconnu(client):
    """Autre navigateur, sans aucun cookie."""
    return TestClient(client.app, base_url=client.base_url)


def bloquer_le_compte_depuis_ailleurs(client, outils):
    autre = inconnu(client)
    for _ in range(5):
        assert outils.se_connecter(autre, mot_de_passe="un-mauvais-mot-de-passe").status_code == 401
    assert outils.se_connecter(inconnu(client)).status_code == 429


def poser_appareil(client, jeton):
    client.cookies.delete(limitation.NOM_COOKIE_APPAREIL)
    if jeton is not None:
        client.cookies.set(limitation.NOM_COOKIE_APPAREIL, jeton, domain="testserver.local")


def appareils(connexion):
    return connexion.execute("SELECT COUNT(*) FROM appareils_reconnus").fetchone()[0]


def test_cookie_appareil_pose_apres_une_connexion_reussie(navigateur, outils, connexion):
    reponse = outils.se_connecter(navigateur)
    assert reponse.status_code == 303
    (ligne,) = cookies_d_appareil(reponse)
    attributs = [a.strip().lower() for a in ligne.split(";")]
    assert {"httponly", "secure", "samesite=strict", "path=/", f"max-age={90 * 24 * 3600}"} <= set(attributs)
    assert not any(a.startswith("domain") for a in attributs)
    assert len(jeton_appareil(navigateur)) == 43 and appareils(connexion) == 1


def test_cookie_appareil_jamais_pose_sans_connexion_reussie(navigateur, outils, connexion, monkeypatch):
    echec = outils.se_connecter(navigateur, mot_de_passe="un-mauvais-mot-de-passe")
    assert echec.status_code == 401 and cookies_d_appareil(echec) == []
    with places_prises(monkeypatch):
        occupe = vite(lambda: outils.se_connecter(navigateur))
    assert occupe.status_code == 503 and cookies_d_appareil(occupe) == []
    connexion.execute("DELETE FROM tentatives_connexion")
    bloquer_le_compte_depuis_ailleurs(navigateur, outils)
    bloque = outils.se_connecter(inconnu(navigateur))
    assert bloque.status_code == 429 and cookies_d_appareil(bloque) == []
    assert appareils(connexion) == 0


def test_appareil_reconnu_se_connecte_malgre_le_blocage_du_compte(navigateur, outils, connexion):
    assert outils.se_connecter(navigateur).status_code == 303
    bloquer_le_compte_depuis_ailleurs(navigateur, outils)
    ancien = jeton_appareil(navigateur)
    reponse = outils.se_connecter(navigateur)
    assert reponse.status_code == 303
    assert jeton_appareil(navigateur) != ancien and appareils(connexion) == 1  # renouvelé, ancien retiré
    rejoue = inconnu(navigateur)
    poser_appareil(rejoue, ancien)
    assert outils.se_connecter(rejoue).status_code == 429  # le compte reste bloqué : ancien jeton sans effet


def test_cinq_echecs_avec_le_cookie_429_pour_cet_appareil(navigateur, outils, espion_calcul):
    assert outils.se_connecter(navigateur).status_code == 303
    for _ in range(5):
        assert outils.se_connecter(navigateur, mot_de_passe="un-mauvais-mot-de-passe").status_code == 401
    espion_calcul.clear()
    reponse = outils.se_connecter(navigateur)  # bon mot de passe
    assert reponse.status_code == 429 and cookies_de_session(reponse) == []
    assert espion_calcul == []
    # M9b : ces échecs ne comptent pas pour le compte, un autre appareil se connecte
    assert outils.se_connecter(inconnu(navigateur)).status_code == 303


def test_succes_par_l_appareil_reconnu_ne_debloque_pas_le_tiers(navigateur, outils, connexion):
    """M9b : le compteur du compte n'est pas remis à zéro par la connexion d'un appareil reconnu."""
    assert outils.se_connecter(navigateur).status_code == 303
    bloquer_le_compte_depuis_ailleurs(navigateur, outils)
    assert outils.se_connecter(navigateur).status_code == 303
    assert lignes_tentatives(connexion, "compte:") == 5
    tiers = inconnu(navigateur)
    assert outils.se_connecter(tiers, mot_de_passe="un-mauvais-mot-de-passe").status_code == 429
    assert outils.se_connecter(tiers).status_code == 429


def bloquer_l_adresse(client, outils):
    """Vingt échecs d'identifiants inconnus, sans cookie, depuis l'adresse commune des clients de test."""
    voisin = inconnu(client)
    for i in range(limitation.SEUIL_IP):
        assert outils.se_connecter(voisin, identifiant=f"inconnu-{i}", mot_de_passe="x" * 14).status_code == 401
    assert outils.se_connecter(inconnu(client)).status_code == 429


def test_appareil_reconnu_exempte_du_seuil_ip(navigateur, outils):
    """M9b : adresse partagée bloquée par d'autres ; l'appareil reconnu se connecte, pas les autres."""
    assert outils.se_connecter(navigateur).status_code == 303
    bloquer_l_adresse(navigateur, outils)
    assert outils.se_connecter(navigateur).status_code == 303
    assert outils.se_connecter(inconnu(navigateur)).status_code == 429  # l'adresse reste bloquée


def test_echecs_des_appareils_reconnus_comptes_pour_l_adresse(navigateur, outils, connexion):
    """Quatre appareils reconnus, cinq échecs chacun : vingt échecs pour l'adresse, aucun pour le compte."""
    clients = [navigateur] + [inconnu(navigateur) for _ in range(3)]
    for client in clients:
        assert outils.se_connecter(client).status_code == 303
    for client in clients:
        for _ in range(5):
            assert outils.se_connecter(client, mot_de_passe="un-mauvais-mot-de-passe").status_code == 401
    assert lignes_tentatives(connexion, "compte:") == 0 and lignes_tentatives(connexion, "ip:") == 20
    assert outils.se_connecter(inconnu(navigateur)).status_code == 429


@pytest.mark.parametrize("cas", ["absent", "inconnu", "demesure", "expire"])
def test_cookie_appareil_non_reconnu_traite_comme_absent(navigateur, outils, connexion, horloge_figee, cas):
    """Hors blocage : connexion normale ; compte ou adresse bloqués : 429, comme sans cookie."""
    debut = datetime(2026, 12, 6, 9, 0, tzinfo=timezone.utc)
    horloge_figee(debut)
    assert outils.se_connecter(navigateur).status_code == 303
    jeton = {
        "absent": None,
        "inconnu": JETON_APPAREIL_FAUX_TEST,
        "demesure": "z" * 3000,
        "expire": jeton_appareil(navigateur),
    }[cas]
    if cas == "expire":
        horloge_figee(debut + timedelta(days=90))
    client = inconnu(navigateur)
    poser_appareil(client, jeton)
    assert outils.se_connecter(client).status_code == 303
    bloquer_le_compte_depuis_ailleurs(navigateur, outils)
    poser_appareil(client, jeton)
    assert outils.se_connecter(client).status_code == 429
    connexion.execute("DELETE FROM tentatives_connexion")
    bloquer_l_adresse(navigateur, outils)
    poser_appareil(client, jeton)
    assert outils.se_connecter(client).status_code == 429


def test_le_cookie_appareil_ne_donne_aucun_acces(navigateur_normal, outils):
    client = inconnu(navigateur_normal)
    poser_appareil(client, jeton_appareil(navigateur_normal))
    reponse = client.get("/formateur", follow_redirects=False)
    assert (reponse.status_code, reponse.headers["location"]) == (303, "/connexion")


def test_la_deconnexion_garde_la_reconnaissance(navigateur_normal, outils):
    jeton = jeton_appareil(navigateur_normal)
    csrf_session = outils.jeton_de_page(navigateur_normal, "/formateur")
    reponse = navigateur_normal.post("/deconnexion", data={"csrf": csrf_session}, follow_redirects=False)
    assert reponse.status_code == 303 and cookies_d_appareil(reponse) == []
    assert jeton_appareil(navigateur_normal) == jeton
    bloquer_le_compte_depuis_ailleurs(navigateur_normal, outils)
    assert outils.se_connecter(navigateur_normal).status_code == 303


def test_changement_de_mot_de_passe_depuis_un_appareil_reconnu_malgre_le_blocage(
    navigateur_a_changer, outils, connexion, mots_de_passe_test
):
    c = navigateur_a_changer
    jeton_page = outils.jeton_de_page(c, "/formateur/mot-de-passe")
    bloquer_le_compte_depuis_ailleurs(c, outils)
    reponse = c.post("/formateur/mot-de-passe", data=donnees_changement(jeton_page, mots_de_passe_test))
    assert reponse.status_code == 200 and "Mot de passe modifié." in reponse.text
    assert outils.se_connecter(inconnu(c), mot_de_passe=mots_de_passe_test.nouveau).status_code == 429  # tiers bloqué


def test_changement_de_mot_de_passe_cinq_echecs_de_l_appareil_429(
    navigateur_a_changer, outils, connexion, mots_de_passe_test
):
    c = navigateur_a_changer
    jeton_page = outils.jeton_de_page(c, "/formateur/mot-de-passe")
    donnees = donnees_changement(jeton_page, mots_de_passe_test, actuel="mauvais-mot-de-passe-1")
    for _ in range(5):
        assert c.post("/formateur/mot-de-passe", data=donnees).status_code == 400
    assert c.post("/formateur/mot-de-passe", data=donnees_changement(jeton_page, mots_de_passe_test)).status_code == 429
    # un seul compteur pour les portes d'un même appareil ; les autres appareils ne sont pas touchés
    assert outils.se_connecter(c).status_code == 429
    assert lignes_tentatives(connexion, "compte:") == 0
    assert outils.se_connecter(inconnu(c)).status_code == 303


def test_changement_de_mot_de_passe_oublie_les_autres_appareils_et_renouvelle_le_courant(
    navigateur_a_changer, outils, connexion, mots_de_passe_test
):
    c = navigateur_a_changer
    voisin = inconnu(c)
    assert outils.se_connecter(voisin).status_code == 303
    assert appareils(connexion) == 2
    jeton_voisin, ancien = jeton_appareil(voisin), jeton_appareil(c)
    jeton_page = outils.jeton_de_page(c, "/formateur/mot-de-passe")
    reponse = c.post("/formateur/mot-de-passe", data=donnees_changement(jeton_page, mots_de_passe_test))
    assert len(cookies_d_appareil(reponse)) == 1
    assert jeton_appareil(c) not in (ancien, jeton_voisin) and appareils(connexion) == 1
    base = db.connecter(c.app.state.configuration.chemin_base)
    try:
        assert limitation.appareil_reconnu(base, jeton_appareil(c))
        assert not limitation.appareil_reconnu(base, jeton_voisin)
    finally:
        base.close()


def test_changement_de_mot_de_passe_sans_appareil_reconnu_n_en_cree_pas(
    navigateur_a_changer, outils, connexion, mots_de_passe_test
):
    c = navigateur_a_changer
    poser_appareil(c, None)
    jeton_page = outils.jeton_de_page(c, "/formateur/mot-de-passe")
    reponse = c.post("/formateur/mot-de-passe", data=donnees_changement(jeton_page, mots_de_passe_test))
    assert "Mot de passe modifié." in reponse.text and cookies_d_appareil(reponse) == []
    assert appareils(connexion) == 0
