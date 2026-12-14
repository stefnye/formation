"""Connexion, déconnexion, changement du mot de passe (docs/conception.md 4.2 à 4.5, menaces M1, M12, M14, M23)."""

import re
import threading

import pytest
from argon2 import PasswordHasher
from fastapi.testclient import TestClient

from app import db
from app.main import create_app
from app.modeles import formateur as modele_formateur
from app.securite import mots_de_passe, sessions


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
    """`verifier` est bloquant : jamais appelé depuis une fonction `async def`."""
    import inspect

    routes = outils.routes(application)
    assert routes
    for route in routes:
        assert not inspect.iscoroutinefunction(route.endpoint), route.path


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
    with TestClient(application, base_url="https://testserver") as base_client:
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
