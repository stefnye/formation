"""Fixtures communes : configuration temporaire, base temporaire, application, horloge."""

from __future__ import annotations

import base64
import logging
import re
from datetime import datetime, timezone
from io import BytesIO
from types import SimpleNamespace

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from PIL import Image

from app import db, horloge
from app.config import Configuration, charger_configuration
from app.main import create_app

# Clé de test uniquement (pas un secret réel) : 40 octets.
CLE_DE_TEST = "cle-de-test-uniquement-0123456789-abcdefgh"
URL_PUBLIQUE_TEST = "http://192.168.1.20:8000"


@pytest.fixture
def configuration(tmp_path) -> Configuration:
    fichier = tmp_path / "emargement.toml"
    fichier.write_text(
        f'[application]\nurl_publique = "{URL_PUBLIQUE_TEST}"\n'
        'origines_supplementaires = ["https://testserver"]\n'  # hôte du client de test (M36)
        f'[base]\nchemin = "{tmp_path / "test.sqlite3"}"\n',
        encoding="utf-8",
    )
    return charger_configuration(
        {"EMARGEMENT_CLE_SECRETE": CLE_DE_TEST, "EMARGEMENT_CONFIG": str(fichier)}
    )


@pytest.fixture
def connexion(configuration):
    db.preparer_base(configuration.chemin_base)
    c = db.connecter(configuration.chemin_base)
    yield c
    c.close()


@pytest.fixture
def app(configuration):
    return create_app(configuration)


@pytest.fixture
def client(app):
    return TestClient(app, base_url=URL_PUBLIQUE_TEST)


@pytest.fixture
def horloge_figee():
    """Fige l'horloge ; retourne une fonction `fixer(datetime_aware)`."""

    def fixer(instant: datetime) -> None:
        horloge.definir_source(lambda: instant)

    fixer(datetime(2026, 12, 6, 9, 0, tzinfo=timezone.utc))
    yield fixer
    horloge.definir_source(None)


# --- Authentification (S3) ---------------------------------------------------------------------
# Valeurs de test uniquement (aucun secret réel). Les tests de sécurité vérifient qu'elles
# n'apparaissent jamais dans les journaux ni sur la sortie standard.
URL_HTTPS_TEST = "https://testserver"  # le cookie `Secure` n'est renvoyé par le client de test qu'en https
IDENTIFIANT_TEST = "formateur-test"
MDP_INITIAL_TEST = "mot-de-passe-initial-test"
MDP_NOUVEAU_TEST = "nouveau-mot-de-passe-test"
MDP_AUTRE_TEST = "autre-mot-de-passe-test"
# Données d'étape 3 (formations, candidats) : distinctives pour être retrouvées dans les journaux.
FORMATION_JOURNAL_TEST = "Formation-Journal-Test"
NOM_CANDIDAT_TEST = "Testnom-Candidat"
PRENOM_CANDIDAT_TEST = "Prenomtest"
AUTRE_NOM_CANDIDAT_TEST = "Autrenom-Candidat"
AUTRE_PRENOM_CANDIDAT_TEST = "Autreprenomtest"
# Données du mode kiosque (E4) : mot de passe faux saisi à la sortie, nom d'un candidat d'une autre formation.
MDP_FAUX_KIOSQUE_TEST = "mauvais-mot-de-passe-kiosque-test"
NOM_AUTRE_FORMATION_TEST = "Etranger-Candidat"
PRENOM_AUTRE_FORMATION_TEST = "Etrangerprenom"
# Paramètres de l'en-tête des feuilles PDF (X1, F20) : nom du formateur (donnée personnelle) et organisme.
NOM_FORMATEUR_ENTETE_TEST = "Formateur-Entete-Test"
ORGANISME_ENTETE_TEST = "Organisme-Entete-Test"
# Images d'en-tête (X5, F37) : numéro de déclaration (nu et groupé), nom d'origine du fichier, modèle d'appareil
# et coordonnées GPS du JPEG de test (métadonnées qui ne doivent ressortir d'aucun journal ni d'aucune réponse).
NUMERO_DECLARATION_TEST = "11759999975"
NUMERO_DECLARATION_GROUPE_TEST = "11 75 99999 75"
NOM_FICHIER_IMAGE_TEST = "photo-cachet-secret-gps.jpg"
APPAREIL_IMAGE_TEST = "Appareil-Secret-Test"
GPS_LATITUDE_IMAGE_TEST = "48.858370"
GPS_LONGITUDE_IMAGE_TEST = "2.294481"
CONTACT_DONNEES_TEST = "contact-donnees-test@exemple.invalid"  # contact pour les données personnelles (F44)
# Purge (étape 6, G21) : intitulé et candidat d'une formation purgée, marqueur d'octets cherché dans les fichiers bruts.
FORMATION_PURGEE_TEST = "Formation-Purgee-Test"
NOM_PURGE_TEST = "PURGE-NOM-TEST"
PRENOM_PURGE_TEST = "Prenom-Purge-Test"
FORMATION_RAPPEL_TEST = "Formation-Rappel-Test"  # noms des formations du bandeau de rappel (P3b)
MARQUEUR_PURGE_OCTETS = "MARQUEUR-PURGE-OCTETS"
JETON_APPAREIL_FAUX_TEST = "jeton-appareil-inconnu-test"
# Évaluation (version 2) : textes libres distinctifs, avec accents, jamais journalisés.
REMARQUE_TEST = "Remarque-distinctive-évaluation : très bien, à refaire"
PRECISION_TEST = "Précision-distinctive-évaluation : un module avancé"
TEXTE_PIEGE_EVALUATION_TEST = "Saisie-piégée <script>alert(1)</script>"  # saisie hostile (M40), jamais journalisée
# Texte qui ne doit jamais figurer dans un journal : valeurs de test, IP du client de test, empreintes.
INTERDITS_DANS_LES_JOURNAUX = (
    IDENTIFIANT_TEST,
    MDP_INITIAL_TEST,
    MDP_NOUVEAU_TEST,
    MDP_AUTRE_TEST,
    CLE_DE_TEST,
    "testclient",
    "127.0.0.1",
    "$argon2",
    FORMATION_JOURNAL_TEST,
    NOM_CANDIDAT_TEST,
    PRENOM_CANDIDAT_TEST,
    AUTRE_NOM_CANDIDAT_TEST,
    AUTRE_PRENOM_CANDIDAT_TEST,
    MDP_FAUX_KIOSQUE_TEST,
    NOM_AUTRE_FORMATION_TEST,
    PRENOM_AUTRE_FORMATION_TEST,
    NOM_FORMATEUR_ENTETE_TEST,
    ORGANISME_ENTETE_TEST,
    NUMERO_DECLARATION_TEST,
    NUMERO_DECLARATION_GROUPE_TEST,
    NOM_FICHIER_IMAGE_TEST,
    APPAREIL_IMAGE_TEST,
    GPS_LATITUDE_IMAGE_TEST,
    GPS_LONGITUDE_IMAGE_TEST,
    CONTACT_DONNEES_TEST,
    FORMATION_PURGEE_TEST,
    NOM_PURGE_TEST,
    PRENOM_PURGE_TEST,
    FORMATION_RAPPEL_TEST,
    MARQUEUR_PURGE_OCTETS,
    # Hôtes étrangers et marqueurs de requête de tests/securite/test_hotes.py et de T11 : jamais journalisés.
    "evil.example",
    "autre.example",
    "troisieme.example",
    "quatrieme.example",
    "marqueur-entete-hote-test",
    "tiers.test",
    # Adresses de test de la limitation derrière un proxy (M3, tests/securite/test_limitation.py) : jamais journalisées.
    "203.0.113.",
    "172.30.0.",
    "192.0.2.",
    "2001:db8",
    # Jetons d'appareil reconnu fabriqués par les tests (M9) : jamais journalisés (les vrais, aléatoires de 43
    # caractères, sont détectés par MOTIF_JETON_43).
    JETON_APPAREIL_FAUX_TEST,
    "appareil:",  # préfixe des compteurs d'appareil (empreintes)
    REMARQUE_TEST,
    PRECISION_TEST,
    TEXTE_PIEGE_EVALUATION_TEST,
)
# Format des jetons QR, de session et CSRF (secrets.token_urlsafe(32)) : aléatoires, donc détectés par motif (D20).
MOTIF_JETON_43 = re.compile(r"(?<![A-Za-z0-9_-])[A-Za-z0-9_-]{43}(?![A-Za-z0-9_-])")
JOURNAUX_EXCLUS = ("httpx", "httpcore")  # journaux des clients de test (URL des requêtes) : absents en production


def enregistrements_du_test(caplog) -> list[logging.LogRecord]:
    """Enregistrements des trois phases (setup, call, teardown).

    `caplog.text` et `caplog.records` ne portent, au démontage, que la phase « teardown » : toute lecture
    des journaux d'un test passe par cette aide (sans quoi un contrôle passerait à vide).
    """
    return [r for phase in ("setup", "call", "teardown") for r in caplog.get_records(phase)]


@pytest.fixture
def hygiene_sortie(capsys, caplog):
    """Aucune sortie standard ni d'erreur, journaux sans identifiant, mot de passe, clé, IP ni jeton.

    Activée automatiquement (autouse) par `tests/securite/conftest.py` et `tests/routes/conftest.py` ;
    à activer à la main (`pytestmark`) ailleurs. Testée par `tests/test_hygiene_sortie.py`.
    """
    caplog.set_level(logging.DEBUG)
    yield
    sortie = capsys.readouterr()
    assert sortie.out == ""
    assert sortie.err == ""
    enregistrements = enregistrements_du_test(caplog)
    texte = "\n".join(f"{r.name} {r.getMessage()} {r.exc_text or ''}" for r in enregistrements)
    for interdit in INTERDITS_DANS_LES_JOURNAUX:
        assert interdit not in texte
    for enregistrement in enregistrements:
        if enregistrement.name.split(".")[0] not in JOURNAUX_EXCLUS:
            corps = f"{enregistrement.getMessage()} {enregistrement.exc_text or ''}"
            assert not MOTIF_JETON_43.search(corps), "jeton probable dans un journal"


@pytest.fixture
def mots_de_passe_test():
    return SimpleNamespace(
        identifiant=IDENTIFIANT_TEST, initial=MDP_INITIAL_TEST, nouveau=MDP_NOUVEAU_TEST, autre=MDP_AUTRE_TEST
    )


@pytest.fixture
def env_formateur():
    return {"FORMATEUR_IDENTIFIANT": IDENTIFIANT_TEST, "FORMATEUR_MOT_DE_PASSE_INITIAL": MDP_INITIAL_TEST}


@pytest.fixture
def application(configuration, env_formateur):
    return create_app(configuration, env=env_formateur)


@pytest.fixture
def outils():
    """Aides pour les formulaires : extraction du jeton CSRF et connexion par le vrai formulaire."""

    def jeton_csrf(html: str) -> str:
        trouve = re.search(r'name="csrf" value="([^"]*)"', html)
        assert trouve, "champ csrf introuvable dans la page"
        return trouve.group(1)

    def se_connecter(client, identifiant=IDENTIFIANT_TEST, mot_de_passe=MDP_INITIAL_TEST, **entetes):
        page = client.get("/connexion")
        return client.post(
            "/connexion",
            data={"identifiant": identifiant, "mot_de_passe": mot_de_passe, "csrf": jeton_csrf(page.text)},
            follow_redirects=False,
            headers=entetes or None,
        )

    def jeton_de_page(client, chemin: str) -> str:
        reponse = client.get(chemin)
        assert reponse.status_code == 200
        return jeton_csrf(reponse.text)

    def routes(app):
        """Toutes les routes d'API, y compris celles des routeurs inclus (FastAPI les inclut paresseusement)."""

        def parcourir(liste):
            for route in liste:
                if isinstance(route, APIRoute):
                    yield route
                elif hasattr(route, "original_router"):
                    yield from parcourir(route.original_router.routes)

        return list(parcourir(app.routes))

    def appels(dependant):
        """Tous les appelables de dépendance d'une route, sous-dépendances comprises."""
        trouves = []
        for sous in dependant.dependencies:
            trouves.append(sous.call)
            trouves.extend(appels(sous))
        return trouves

    def chemin_concret(route, ids: dict[str, int]) -> str:
        """Remplace chaque `{..._id}` du chemin de la route (ou d'une chaîne) par l'identifiant voulu."""
        chemin = route if isinstance(route, str) else route.path
        for nom in re.findall(r"\{([a-z_]+)\}", chemin):
            chemin = chemin.replace("{" + nom + "}", str(ids[nom]))
        return chemin

    def signature_vide() -> str:
        """Champ `signature` d'un canvas sur lequel rien n'a été tracé."""
        return champ_signature(_png_canvas(trait=False))

    return SimpleNamespace(
        signature_vide=signature_vide,
        jeton_csrf=jeton_csrf,
        se_connecter=se_connecter,
        jeton_de_page=jeton_de_page,
        routes=routes,
        appels=appels,
        chemin_concret=chemin_concret,
    )


@pytest.fixture
def navigateur(application):
    """Client https non connecté ; le démarrage (lifespan) a créé le compte (mot de passe à changer)."""
    with TestClient(application, base_url=URL_HTTPS_TEST) as c:
        yield c


@pytest.fixture
def navigateur_a_changer(navigateur, outils):
    """Client connecté dont le mot de passe doit être changé (première connexion)."""
    reponse = outils.se_connecter(navigateur)
    assert reponse.status_code == 303 and reponse.headers["location"] == "/formateur/mot-de-passe"
    return navigateur


@pytest.fixture
def navigateur_normal(navigateur, outils, configuration):
    """Client connecté en mode normal (mot de passe déjà changé)."""
    base = db.connecter(configuration.chemin_base)
    try:
        base.execute("UPDATE formateur SET doit_changer_mdp = 0 WHERE id = 1")
    finally:
        base.close()
    reponse = outils.se_connecter(navigateur)
    assert reponse.status_code == 303 and reponse.headers["location"] == "/formateur"
    return navigateur


@pytest.fixture
def client_dans_l_etat(connexion, configuration, outils):
    """Fabrique `ouvrir(app, etat)` : client https dans l'état voulu ('mdp', 'normal', 'kiosque').

    Renvoie (client, jeton_csrf_de_session). Les clients ouverts sont fermés en fin de test.
    """
    from app.securite import sessions

    ouverts = []

    def ouvrir(application_testee, etat: str):
        client = TestClient(application_testee, base_url=URL_HTTPS_TEST)
        client.__enter__()  # démarrage (lifespan) : crée le compte
        ouverts.append(client)
        if etat == "mdp":
            assert outils.se_connecter(client).headers["location"] == "/formateur/mot-de-passe"
            return client, outils.jeton_de_page(client, "/formateur/mot-de-passe")
        connexion.execute("UPDATE formateur SET doit_changer_mdp = 0")
        if etat == "normal":
            assert outils.se_connecter(client).headers["location"] == "/formateur"
            return client, outils.jeton_de_page(client, "/formateur")
        assert etat == "kiosque"
        from datetime import date

        from app.modeles import demi_journees, formations

        formation = formations.creer(connexion, "Formation du kiosque", date(2027, 1, 11), date(2027, 1, 12))
        seance = demi_journees.creer(connexion, formation.id, date(2027, 1, 11), "matin", "09:00")
        jeton, session = sessions.creer(
            connexion, configuration, 1, kiosque_demi_journee_id=seance.demi_journee_id
        )
        client.cookies.set(sessions.NOM_COOKIE, jeton, domain="testserver.local")
        return client, session.csrf

    yield ouvrir
    for c in ouverts:
        c.__exit__(None, None, None)


# --- Données de l'étape 3 (formations, demi-journées, candidats, émargements) -------------------
def _png_de_test() -> bytes:
    sortie = BytesIO()
    Image.new("RGB", (100, 50), "white").save(sortie, format="PNG")
    return sortie.getvalue()


PNG_TEST = _png_de_test()  # PNG valide de 100 x 50 pixels


def _png_canvas(trait: bool = True) -> bytes:
    """Ce que `canvas.toDataURL` produit : 600 x 200 RGBA, fond transparent, éventuellement un trait noir."""
    from PIL import ImageDraw

    image = Image.new("RGBA", (600, 200), (0, 0, 0, 0))
    if trait:
        ImageDraw.Draw(image).line([(50, 100), (300, 60), (550, 120)], fill=(0, 0, 0, 255), width=4)
    sortie = BytesIO()
    image.save(sortie, format="PNG")
    return sortie.getvalue()


def champ_signature(png: bytes) -> str:
    return "data:image/png;base64," + base64.b64encode(png).decode("ascii")


PNG_CANVAS_TEST = _png_canvas()  # trait de plusieurs centaines de pixels encrés
CHAMP_SIGNATURE_TEST = champ_signature(PNG_CANVAS_TEST)


@pytest.fixture
def donnees(connexion):
    """Une formation (2027-01-11 au 2027-01-12), deux demi-journées le 11, deux candidats.

    `donnees.emarger(candidat_id, demi_journee_id, mode, signe_le)` insère directement en base un
    émargement (seul moyen à l'étape 3, où aucune route de signature n'existe).
    """
    from datetime import date

    from app.modeles import candidats, demi_journees, formations

    formation = formations.creer(connexion, FORMATION_JOURNAL_TEST, date(2027, 1, 11), date(2027, 1, 12))
    matin = demi_journees.creer(connexion, formation.id, date(2027, 1, 11), "matin", "09:00")
    apres_midi = demi_journees.creer(connexion, formation.id, date(2027, 1, 11), "apres_midi", "14:00")
    premier = candidats.creer(connexion, formation.id, NOM_CANDIDAT_TEST, PRENOM_CANDIDAT_TEST)
    second = candidats.creer(connexion, formation.id, AUTRE_NOM_CANDIDAT_TEST, AUTRE_PRENOM_CANDIDAT_TEST)

    def emarger(candidat_id: int, demi_journee_id: int, mode: str = "qr", signe_le: int = 1_800_000_000) -> int:
        formation_id = connexion.execute(
            "SELECT formation_id FROM demi_journees WHERE id = ?", (demi_journee_id,)
        ).fetchone()[0]
        curseur = connexion.execute(
            "INSERT INTO emargements (formation_id, demi_journee_id, candidat_id, signature_png, signe_le, mode) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (formation_id, demi_journee_id, candidat_id, PNG_TEST, signe_le, mode),
        )
        return curseur.lastrowid  # identifiant de l'émargement (routes 25 et 26)

    return SimpleNamespace(
        formation=formation,
        matin=demi_journees.lire(connexion, matin.demi_journee_id),
        apres_midi=demi_journees.lire(connexion, apres_midi.demi_journee_id),
        premier=premier,
        second=second,
        emarger=emarger,
    )


@pytest.fixture
def formateur(application, client_dans_l_etat):
    """Formateur connecté en mode normal : `formateur.client` (https) et `formateur.csrf` (jeton de session)."""
    client, jeton = client_dans_l_etat(application, "normal")
    return SimpleNamespace(client=client, csrf=jeton)
