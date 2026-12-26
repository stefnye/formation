import asyncio
import logging
import re
import socket
import threading
import time
from datetime import datetime, timezone
from urllib.parse import urlencode

import anyio
import pytest
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse
from fastapi.testclient import TestClient

from app import horloge
from app.config import Configuration, ErreurConfiguration, charger_configuration
from app.main import create_app
from app.modeles import evaluations
from app.securite import attente, csrf, entetes, sessions
from app.securite.entetes import CSP, TAILLE_MAX_REQUETE, EntetesSecuriteMiddleware
from app.securite.journal_acces import masquer_chemin
from app.services import fenetre
from tests.conftest import (
    CHAMP_SIGNATURE_TEST,
    FORMATION_JOURNAL_TEST,
    NOM_FORMATEUR_ENTETE_TEST,
    PNG_TEST,
    URL_HTTPS_TEST,
    URL_PUBLIQUE_TEST,
    enregistrements_du_test,
)

URL = "http://192.168.1.20:8000"
URL_EN_LIGNE = "https://emargement.exemple.fr"


def _app_avec_routes(configuration):
    app = create_app(configuration)

    @app.get("/formateur/essai")
    def essai_formateur():
        return {"ok": True}

    @app.get("/e/essai")
    def essai_public():
        return {"ok": True}

    @app.get("/ev/essai")
    def essai_evaluation():
        return {"ok": True}

    @app.get("/connexion")
    def essai_connexion():
        return {"ok": True}

    @app.get("/ailleurs")
    def essai_ailleurs():
        return {"ok": True}

    @app.post("/formateur/ecrire")
    async def essai_post(request: Request):
        corps = await request.body()
        return {"taille": len(corps)}

    return app


@pytest.fixture
def c(configuration):
    return TestClient(_app_avec_routes(configuration), base_url=URL)


def test_en_tetes_de_securite(c):
    r = c.get("/ailleurs")
    assert r.headers["content-security-policy"] == CSP
    assert "script-src 'self'" in CSP and "frame-ancestors 'none'" in CSP and "unsafe-inline" not in CSP
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "DENY"
    assert r.headers["permissions-policy"] == "camera=(), microphone=(), geolocation=()"
    assert r.headers["cross-origin-opener-policy"] == "same-origin"
    assert "strict-transport-security" not in r.headers
    assert "cache-control" not in r.headers


# Politiques pour lesquelles un POST de formulaire de même origine porte `Origin: null`
# (spécification Fetch, « serializing a request origin »), refusé par la liste blanche.
POLITIQUES_ORIGIN_NULL = {"no-referrer"}


def _reponse_pour(c, cas):
    if cas == "publique":
        return c.get("/ailleurs")
    if cas == "jeton_qr":
        return c.get("/e/essai")
    if cas == "403":
        return c.post("/formateur/ecrire", content=b"x", headers={"origin": "http://pirate.example"})
    return c.get("/n-existe-pas")


@pytest.mark.parametrize("cas", ["publique", "jeton_qr", "403", "404"])
def test_referrer_policy_same_origin_strict(c, cas):
    r = _reponse_pour(c, cas)
    if cas == "403":
        assert r.status_code == 403
    if cas == "404":
        assert r.status_code == 404
    # Égalité stricte : no-referrer casse les formulaires, strict-origin* envoie l'origine aux tiers (M18).
    assert r.headers["referrer-policy"] == "same-origin"


def test_referrer_policy_coherente_avec_controle_origin(c, configuration):
    politique = c.get("/ailleurs").headers["referrer-policy"]
    assert politique not in POLITIQUES_ORIGIN_NULL
    r = c.post("/formateur/ecrire", content=b"x", headers={"origin": configuration.url_publique})
    assert r.status_code == 200


def test_en_tetes_sur_reponse_404(c):
    r = c.get("/n-existe-pas")
    assert r.status_code == 404
    assert r.headers["x-frame-options"] == "DENY"
    assert r.headers["content-security-policy"] == CSP


@pytest.mark.parametrize("chemin", ["/formateur/essai", "/e/essai", "/ev/essai", "/connexion"])
def test_no_store_sur_zones_sensibles(c, chemin):
    assert c.get(chemin).headers["cache-control"] == "no-store"


def test_no_store_sur_404_du_prefixe_formateur(c):
    assert c.get("/formateur/inconnu").headers["cache-control"] == "no-store"


def test_no_store_sur_404_et_403_de_l_evaluation(c):
    absente = c.get("/ev/inconnu/autre")
    refus = c.post("/ev/essai", content=b"x", headers={"origin": "http://pirate.example"})
    assert (absente.status_code, refus.status_code) == (404, 403)
    assert absente.headers["cache-control"] == refus.headers["cache-control"] == "no-store"


def test_hsts_active_par_configuration(configuration):
    config = Configuration(**{**configuration.__dict__, "url_publique": "https://exemple.fr", "hsts": True})
    c = TestClient(_app_avec_routes(config), base_url="https://exemple.fr")
    assert c.get("/ailleurs").headers["strict-transport-security"] == "max-age=31536000"


def test_documentation_automatique_desactivee(c):
    for chemin in ("/docs", "/redoc", "/openapi.json"):
        assert c.get(chemin).status_code == 404


def test_page_404_generique_echappee(c):
    r = c.get("/<script>alert(1)</script>")
    assert r.status_code == 404
    assert "Page introuvable" in r.text
    assert "<script>alert" not in r.text


def test_methode_non_autorisee_page_generique(c):
    r = c.post("/ailleurs")
    assert r.status_code == 405
    assert "Erreur 405" in r.text


def test_corps_sous_la_limite_accepte(c):
    r = c.post("/formateur/ecrire", content=b"x" * 1000)
    assert r.status_code == 200 and r.json() == {"taille": 1000}


def test_corps_a_la_limite_exacte_accepte(c):
    assert c.post("/formateur/ecrire", content=b"x" * TAILLE_MAX_REQUETE).status_code == 200


def test_corps_de_1_mio_refuse_413(c):
    r = c.post("/formateur/ecrire", content=b"x" * (1024 * 1024))
    assert r.status_code == 413
    assert r.headers["x-frame-options"] == "DENY"


def test_content_length_menteur_refuse_413(c):
    # Déclare 10 octets mais envoie 1 Mio : le flux réel est contrôlé.
    r = c.post("/formateur/ecrire", content=b"x" * (1024 * 1024), headers={"content-length": "10"})
    assert r.status_code == 413


def test_flux_sans_content_length_refuse_413(c):
    def morceaux():
        for _ in range(20):
            yield b"x" * 65536

    r = c.post("/formateur/ecrire", content=morceaux())
    assert r.status_code == 413


def test_content_length_invalide_refuse(c):
    assert c.post("/formateur/ecrire", content=b"x", headers={"content-length": "abc"}).status_code in (400, 413)


def test_origin_etranger_refuse_403(c):
    r = c.post("/formateur/ecrire", content=b"x", headers={"origin": "http://pirate.example"})
    assert r.status_code == 403
    assert r.headers["x-content-type-options"] == "nosniff"


def test_origin_null_refuse(c):
    assert c.post("/formateur/ecrire", content=b"x", headers={"origin": "null"}).status_code == 403


def test_origin_public_accepte(c):
    assert c.post("/formateur/ecrire", content=b"x", headers={"origin": URL}).status_code == 200


def test_origin_absent_accepte(c):
    assert c.post("/formateur/ecrire", content=b"x").status_code == 200


def test_origine_supplementaire_acceptee(configuration):
    config = Configuration(**{**configuration.__dict__, "origines_supplementaires": ("http://localhost:8000",)})
    c = TestClient(_app_avec_routes(config), base_url=URL)
    assert c.post("/formateur/ecrire", content=b"x", headers={"origin": "http://localhost:8000"}).status_code == 200
    assert c.post("/formateur/ecrire", content=b"x", headers={"origin": "http://autre:8000"}).status_code == 403


def test_origin_etranger_sur_get_ignore(c):
    # Le contrôle vise les requêtes qui modifient ; un GET ne modifie rien.
    assert c.get("/ailleurs", headers={"origin": "http://pirate.example"}).status_code == 200


# --- C8 : page d'erreur du middleware lisible sur téléphone, statique ---

VIEWPORT = '<meta name="viewport" content="width=device-width, initial-scale=1">'


def _page_403(c):
    return c.post("/formateur/ecrire?x=secret_chemin", content=b"x", headers={"origin": "https://evil.example"})


def _page_413(c):
    return c.post("/formateur/ecrire?x=secret_chemin", content=b"x" * (TAILLE_MAX_REQUETE + 1))


@pytest.mark.parametrize("fabrique", [_page_403, _page_413], ids=["403", "413"])
def test_page_erreur_viewport_feuille_et_aucune_donnee_de_la_requete(c, fabrique):
    r = fabrique(c)
    assert r.status_code in (403, 413)
    assert VIEWPORT in r.text
    assert '<link rel="stylesheet" href="/static/css/style.css">' in r.text
    assert f"Erreur {r.status_code}" in r.text
    for interdit in ("evil.example", "https://evil", "/formateur/ecrire", "secret_chemin", "<script"):
        assert interdit not in r.text


def test_page_403_consigne_au_candidat(c):
    assert "Accès refusé. Si le problème persiste, prévenez le formateur." in _page_403(c).text


def test_page_413_texte_inchange(c):
    assert "Requête trop volumineuse." in _page_413(c).text


def test_page_403_feuille_autorisee_par_sa_propre_csp(c):
    """Cohérence en-tête servi / page : la CSP du 403 autorise la feuille citée, qui est servie en CSS."""
    r = _page_403(c)
    assert "style-src 'self'" in r.headers["content-security-policy"]
    href = re.search(r'<link rel="stylesheet" href="([^"]+)"', r.text).group(1)
    assert href.startswith("/static/") and not href.startswith("//")
    css = c.get(href)
    assert css.status_code == 200
    assert css.headers["content-type"].startswith("text/css")


# --- C9 : page 413 des envois d'image (logo, cachet) : message et lien de retour ---

from app.securite.entetes import CHEMINS_ENVOI_IMAGE, MESSAGE_IMAGE_TROP_LOURDE  # noqa: E402 - import propre à la section C9, gardé avec ses tests
from app.services import images_entete  # noqa: E402 - import propre à la section C9, gardé avec ses tests

DEBUT_PAGE = (
    '<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8">'
    '<meta name="viewport" content="width=device-width, initial-scale=1">'
    '<link rel="stylesheet" href="/static/css/style.css">'
)
PAGE_413_REFERENCE = (
    DEBUT_PAGE + "<title>Erreur 413</title></head><body><h1>Erreur 413</h1>"
    "<p>Requête trop volumineuse.</p></body></html>"
)
PAGE_403_REFERENCE = (
    DEBUT_PAGE + "<title>Erreur 403</title></head><body><h1>Erreur 403</h1>"
    "<p>Accès refusé. Si le problème persiste, prévenez le formateur.</p></body></html>"
)
PAGE_413_IMAGE_REFERENCE = (
    DEBUT_PAGE + "<title>Erreur 413</title></head><body><h1>Erreur 413</h1>"
    "<p>Requête trop volumineuse.</p><p>L'image dépasse 400 Kio.</p>"
    '<p><a href="/formateur/parametres">Retour aux paramètres</a></p></body></html>'
)
LIEN_RETOUR = 'href="/formateur/parametres"'


@pytest.fixture
def nu(configuration):
    """Le seul middleware devant une application qui lit le corps sur n'importe quel chemin :
    le refus « flux » ne se produit que si la route lit le corps (les vraies routes refusent avant)."""
    app = FastAPI()
    app.add_middleware(EntetesSecuriteMiddleware, configuration=configuration)

    @app.post("/{chemin:path}")
    async def lire(request: Request):
        return {"taille": len(await request.body())}

    return TestClient(app, base_url=URL)


def _gros_par_content_length(c, chemin, **entetes):
    return c.post(f"{chemin}?x=secret_chemin", content=b"x" * (TAILLE_MAX_REQUETE + 1), headers=entetes)


def _gros_par_flux(c, chemin, **entetes):
    def morceaux():
        for _ in range(20):
            yield b"x" * 65536

    return c.post(f"{chemin}?x=secret_chemin", content=morceaux(), headers=entetes)


@pytest.mark.parametrize("fabrique", [_gros_par_content_length, _gros_par_flux], ids=["content_length", "flux"])
@pytest.mark.parametrize("chemin", sorted(CHEMINS_ENVOI_IMAGE))
def test_413_des_envois_d_image_porte_message_et_lien_de_retour(nu, chemin, fabrique):
    r = fabrique(nu, chemin, origin=URL)
    assert r.status_code == 413
    assert r.text == PAGE_413_IMAGE_REFERENCE
    assert MESSAGE_IMAGE_TROP_LOURDE in r.text and LIEN_RETOUR in r.text and "Retour aux paramètres" in r.text
    for interdit in ("secret_chemin", chemin, "?x=", URL):
        assert interdit not in r.text
    assert r.headers["x-frame-options"] == "DENY" and r.headers["content-security-policy"] == CSP


def test_les_deux_chemins_d_envoi_d_image_sont_exactement_ceux_de_la_fiche():
    assert CHEMINS_ENVOI_IMAGE == frozenset(
        {"/formateur/parametres/images/logo", "/formateur/parametres/images/cachet"}
    )


def test_message_aligne_sur_celui_du_service_d_images():
    assert MESSAGE_IMAGE_TROP_LOURDE == images_entete.MESSAGES["taille"] == "L'image dépasse 400 Kio."


CHEMINS_SANS_LIEN = [
    "/formateur/parametres",
    "/formateur/parametres/images/logo/supprimer",
    "/formateur/parametres/images/logox",
    "/formateur/parametres/images/photo",
    "/formateur/parametres/images/logo/",
    "/formateur/parametres/images/cachet/x",
    "/e/x/candidats/1",
    "/formateur/kiosque/candidats/1",
    "/formateur/ecrire",
]


@pytest.mark.parametrize("fabrique", [_gros_par_content_length, _gros_par_flux], ids=["content_length", "flux"])
@pytest.mark.parametrize("chemin", CHEMINS_SANS_LIEN)
def test_413_ailleurs_page_identique_octet_pour_octet(nu, chemin, fabrique):
    r = fabrique(nu, chemin)
    assert r.status_code == 413
    assert r.content == PAGE_413_REFERENCE.encode("utf-8")


@pytest.mark.parametrize("chemin", sorted(CHEMINS_ENVOI_IMAGE) + CHEMINS_SANS_LIEN)
def test_403_page_inchangee_et_sans_lien_meme_sur_les_chemins_d_image(c, chemin):
    r = c.post(f"{chemin}?x=secret_chemin", content=b"x", headers={"origin": "http://pirate.example"})
    assert r.status_code == 403
    assert r.content == PAGE_403_REFERENCE.encode("utf-8")


def test_403_prime_sur_413_meme_avec_corps_trop_gros_sur_un_chemin_d_image(c):
    r = _gros_par_content_length(c, "/formateur/parametres/images/cachet", origin="http://pirate.example")
    assert r.status_code == 403 and r.content == PAGE_403_REFERENCE.encode("utf-8")


# --- M3c : HSTS selon le mode, et adresses de test interdites dans les journaux ---

# mode -> (url_publique, lignes de la section [application], valeur HSTS attendue)
MODES_HSTS = {
    "en_ligne": (
        URL_EN_LIGNE,
        'en_ligne = true\nhsts = true\nadresses_proxy = ["172.30.0.0/24"]\n',
        "max-age=63072000",
    ),
    "hsts_seul": (URL_EN_LIGNE, "hsts = true\n", "max-age=31536000"),
    "aucun_https": (URL_EN_LIGNE, "", None),
    "aucun_http": (URL, "", None),
}


def _charger_mode(tmp_path, url, lignes) -> Configuration:
    """Configuration lue par le vrai chargeur : la cohérence URL / HSTS est celle de la production."""
    fichier = tmp_path / "hsts.toml"
    fichier.write_text(
        f'[application]\nurl_publique = "{url}"\n{lignes}[base]\nchemin = "{tmp_path / "hsts.sqlite3"}"\n',
        encoding="utf-8",
    )
    return charger_configuration(
        {"EMARGEMENT_CLE_SECRETE": "cle-de-test-uniquement-0123456789-abcdefgh", "EMARGEMENT_CONFIG": str(fichier)}
    )


def _client_du_middleware(configuration) -> TestClient:
    """Le seul middleware devant une page et une redirection (indépendant des réglages de `create_app`)."""
    app = FastAPI()
    app.add_middleware(EntetesSecuriteMiddleware, configuration=configuration)

    @app.get("/page")
    def page():
        return {"ok": True}

    @app.get("/redirection")
    def redirection():
        return RedirectResponse("/page", status_code=303)

    return TestClient(app, base_url=configuration.url_publique)


@pytest.mark.parametrize("mode", MODES_HSTS)
def test_hsts_valeur_exacte_par_mode_sur_page_redirection_et_refus(tmp_path, mode):
    url, lignes, attendu = MODES_HSTS[mode]
    c = _client_du_middleware(_charger_mode(tmp_path, url, lignes))
    page = c.get("/page")
    redirection = c.get("/redirection", follow_redirects=False)
    refus = c.post("/page", content=b"x", headers={"origin": "https://pirate.example"})
    assert (page.status_code, redirection.status_code, refus.status_code) == (200, 303, 403)
    for reponse in (page, redirection, refus):
        # get_list : valeur exacte et unique, sans includeSubDomains ni preload.
        assert reponse.headers.get_list("strict-transport-security") == ([] if attendu is None else [attendu])


@pytest.mark.parametrize("mode", MODES_HSTS)
def test_hsts_servi_seulement_si_url_publique_en_https(tmp_path, mode):
    """Cohérence hors navigateur : l'en-tête servi n'accompagne qu'une URL publique en https."""
    url, lignes, _ = MODES_HSTS[mode]
    configuration = _charger_mode(tmp_path, url, lignes)
    r = _client_du_middleware(configuration).get("/page")
    if "strict-transport-security" in r.headers:
        assert configuration.url_publique.startswith("https://")


@pytest.mark.parametrize("lignes", ["hsts = true\n", MODES_HSTS["en_ligne"][1]], ids=["hsts", "en_ligne"])
def test_hsts_impossible_avec_url_publique_en_http(tmp_path, lignes):
    with pytest.raises(ErreurConfiguration):
        _charger_mode(tmp_path, URL, lignes)


# --- M15b : corps « chunked » démesuré sur une vraie route à formulaire ---

TAILLE_MORCEAU = 64 * 1024
FRONTIERE = "frontiere-m15b"
# chemin -> page 413 attendue ; `formulaire` dit comment le corps est encodé (celui que la route attend).
ROUTES_A_FORMULAIRE = {
    "/formateur/parametres": ("urlencode", PAGE_413_REFERENCE),
    "/formateur/formations": ("urlencode", PAGE_413_REFERENCE),
    "/formateur/parametres/images/logo": ("multipart", PAGE_413_IMAGE_REFERENCE),
    "/formateur/parametres/images/cachet": ("multipart", PAGE_413_IMAGE_REFERENCE),
    "/e/x/candidats/1": ("urlencode", PAGE_413_REFERENCE),
    "/ev/x": ("urlencode", PAGE_413_REFERENCE),
}


def _formulaire(genre: str, champs: dict[str, str], remplissage: int) -> tuple[str, bytes]:
    """Formulaire valide portant en plus `remplissage` octets ; (type de contenu, corps)."""
    if genre == "urlencode":
        corps = urlencode({**champs, "remplissage": "x" * remplissage}).encode()
        return "application/x-www-form-urlencoded", corps
    parties = [
        f'--{FRONTIERE}\r\nContent-Disposition: form-data; name="{nom}"\r\n\r\n{valeur}\r\n'
        for nom, valeur in champs.items()
    ]
    parties.append(f'--{FRONTIERE}\r\nContent-Disposition: form-data; name="fichier"; filename="a.png"\r\n\r\n')
    corps = "".join(parties).encode() + b"x" * remplissage + f"\r\n--{FRONTIERE}--\r\n".encode()
    return f"multipart/form-data; boundary={FRONTIERE}", corps


def _poster_chunked(client, chemin: str, type_contenu: str, corps: bytes):
    def morceaux():
        for debut in range(0, len(corps), TAILLE_MORCEAU):
            yield corps[debut : debut + TAILLE_MORCEAU]

    r = client.post(
        f"{chemin}?x=secret_chemin",
        content=morceaux(),
        headers={"content-type": type_contenu},
        follow_redirects=False,
    )
    # Le cas visé est bien celui sans longueur annoncée : sinon le refus viendrait de `Content-Length`.
    assert r.request.headers.get("transfer-encoding") == "chunked"
    assert "content-length" not in r.request.headers
    return r


def _ecrit(connexion) -> list:
    tables = (
        "parametres", "images_entete", "formations", "emargements",
        "participations_evaluation", "reponses_evaluation",
    )
    return [[tuple(ligne) for ligne in connexion.execute(f"SELECT * FROM {table}")] for table in tables]


def _champs(formateur, chemin: str) -> dict[str, str]:
    champs = {"csrf": formateur.csrf}
    if chemin == "/formateur/parametres":
        champs["nom_formateur"] = NOM_FORMATEUR_ENTETE_TEST
    if chemin == "/formateur/formations":
        champs |= {"nom": FORMATION_JOURNAL_TEST, "date_debut": "2027-01-11", "date_fin": "2027-01-12"}
    return champs


@pytest.mark.parametrize("chemin", ROUTES_A_FORMULAIRE)
def test_chunked_demesure_sur_route_a_formulaire_413_sans_traitement(formateur, connexion, caplog, chemin):
    genre, page = ROUTES_A_FORMULAIRE[chemin]
    type_contenu, corps = _formulaire(genre, _champs(formateur, chemin), TAILLE_MAX_REQUETE + 1)
    avant = _ecrit(connexion)
    r = _poster_chunked(formateur.client, chemin, type_contenu, corps)
    assert r.status_code == 413
    assert r.content == page.encode("utf-8")
    assert r.headers["content-security-policy"] == CSP and r.headers["x-frame-options"] == "DENY"
    assert r.headers["cache-control"] == "no-store"
    assert _ecrit(connexion) == avant
    # Journal d'accès : le statut servi, ni 400, ni 499, ni 500.
    lignes = [e.getMessage() for e in enregistrements_du_test(caplog) if e.name == "emargement.acces"]
    derniere = lignes[-1]
    assert derniere.startswith(f"POST {masquer_chemin(chemin)} 413 ")


@pytest.mark.parametrize("chemin", ["/formateur/parametres", "/formateur/formations"])
def test_temoin_chunked_sous_la_limite_traite(formateur, connexion, chemin):
    """Sans ce témoin, « rien n'est écrit » ci-dessus pourrait être vrai à vide."""
    type_contenu, corps = _formulaire("urlencode", _champs(formateur, chemin), 3 * TAILLE_MORCEAU)
    avant = _ecrit(connexion)
    r = _poster_chunked(formateur.client, chemin, type_contenu, corps)
    assert r.status_code == 303
    assert _ecrit(connexion) != avant


@pytest.mark.parametrize("chemin", ["/formateur/parametres", "/formateur/parametres/images/logo"])
def test_chunked_demesure_sans_connexion_413(application, chemin):
    """FastAPI analyse le formulaire avant les dépendances : un anonyme recevait le même 400."""
    genre, page = ROUTES_A_FORMULAIRE[chemin]
    type_contenu, corps = _formulaire(genre, {}, TAILLE_MAX_REQUETE + 1)
    with TestClient(application, base_url=URL_HTTPS_TEST) as anonyme:
        r = _poster_chunked(anonyme, chemin, type_contenu, corps)
    assert r.status_code == 413 and r.content == page.encode("utf-8")


def test_chunked_demesure_en_un_seul_morceau_sur_connexion_413(application):
    """La salle d'attente (M1c) lit elle-même ce corps : l'erreur de taille traverse son délai sans devenir 400 ou 408."""
    type_contenu, corps = _formulaire("urlencode", {}, TAILLE_MAX_REQUETE + 1)
    with TestClient(application, base_url=URL_HTTPS_TEST) as anonyme:
        r = anonyme.post("/connexion", content=iter([corps]), headers={"content-type": type_contenu})
    assert r.status_code == 413 and r.content == PAGE_413_REFERENCE.encode("utf-8")


def test_depassement_apres_le_debut_de_la_reponse_reste_une_exception_sans_seconde_reponse(configuration):
    envoyes = []

    async def application_qui_repond_puis_lit(scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await receive()

    async def jouer():
        async def receive():
            return {"type": "http.request", "body": b"x" * (TAILLE_MAX_REQUETE + 1), "more_body": False}

        async def send(message):
            envoyes.append(message)

        scope = {"type": "http", "method": "POST", "path": "/formateur/ecrire", "headers": []}
        await EntetesSecuriteMiddleware(application_qui_repond_puis_lit, configuration)(scope, receive, send)

    # `raises(Exception)` : le journal d'accès n'attrape que les `Exception`, sans quoi la requête n'aurait aucune ligne.
    with TestClient(FastAPI()) as client, pytest.raises(Exception, match="après le début de la réponse"):
        client.portal.call(jouer)
    assert [m["type"] for m in envoyes] == ["http.response.start"]
    assert envoyes[0]["status"] == 200


# --- M17 : délai total de lecture du corps ----------------------------------------------------------------------

PAGE_408_REFERENCE = (
    DEBUT_PAGE + "<title>Délai dépassé</title></head><body><h1>Délai dépassé</h1>"
    "<p>La demande n'est pas arrivée en entier à temps : rien n'a été enregistré. "
    "Revenez à la page précédente et réessayez, de préférence avec une meilleure connexion.</p></body></html>"
)
PAGE_408_IMAGE_REFERENCE = PAGE_408_REFERENCE.replace(
    "</body>", '<p><a href="/formateur/parametres">Retour aux paramètres</a></p></body>'
)
HOTE_SERVI = URL_PUBLIQUE_TEST.split("//")[1]
CIBLES_M17 = ["signature", "evaluation", "formations", "deconnexion", "logo"]


@pytest.fixture
def serveur_reel(application, horloge_figee):
    """Vrai uvicorn dans un fil (port libre de la boucle locale) ; rend le port."""
    horloge_figee(datetime(2027, 1, 11, 8, 5, tzinfo=timezone.utc))  # QR du matin ouvert (09:05 à Paris)
    acces = logging.getLogger("uvicorn.access")
    etat = (acces.disabled, list(acces.handlers), acces.propagate)
    prise = socket.socket()
    prise.bind(("127.0.0.1", 0))
    port = prise.getsockname()[1]
    serveur = uvicorn.Server(
        uvicorn.Config(application, log_config=None, access_log=False, lifespan="on", timeout_graceful_shutdown=2)
    )
    acces.disabled = True
    fil = threading.Thread(target=serveur.run, kwargs={"sockets": [prise]}, daemon=True)
    fil.start()
    try:
        limite = time.monotonic() + 10
        while not serveur.started:
            assert time.monotonic() < limite, "serveur de test non démarré"
            time.sleep(0.02)
        yield port
    finally:
        serveur.should_exit = True
        fil.join(10)
        prise.close()
        acces.disabled, acces.handlers, acces.propagate = etat


def _requete_valide(cible, configuration, connexion, donnees) -> tuple[str, list[str], bytes]:
    """(chemin, en-têtes, corps complet) d'une requête qui écrit en base si son corps arrive."""
    if cible == "signature":
        jeton = connexion.execute(
            "SELECT jeton FROM jetons_qr WHERE demi_journee_id = ?", (donnees.matin.id,)
        ).fetchone()[0]
        expiration = int(horloge.maintenant().timestamp()) + 600
        champ = csrf.champ_emargement(configuration.cle_secrete, jeton, donnees.premier.id, expiration)
        corps = urlencode({"csrf": champ, "signature": CHAMP_SIGNATURE_TEST}).encode()
        type_contenu = "application/x-www-form-urlencoded"
        return f"/e/{jeton}/candidats/{donnees.premier.id}", [f"Content-Type: {type_contenu}"], corps
    if cible == "evaluation":
        evaluations.ouvrir(connexion, donnees.formation.id, datetime(2027, 1, 11, 12, 0, tzinfo=timezone.utc))
        jeton = evaluations.lire_par_formation(connexion, donnees.formation.id).jeton
        champ = csrf.champ_evaluation(configuration.cle_secrete, jeton, int(horloge.maintenant().timestamp()) + 600)
        corps = urlencode({"csrf": champ, "candidat": donnees.premier.id, "satisfaction": "4"}).encode()
        return f"/ev/{jeton}", ["Content-Type: application/x-www-form-urlencoded"], corps
    connexion.execute("UPDATE formateur SET doit_changer_mdp = 0")
    jeton_session, session = sessions.creer(connexion, configuration, 1)
    champs = {"csrf": session.csrf}
    if cible == "formations":
        chemin = "/formateur/formations"
        champs |= {"nom": FORMATION_JOURNAL_TEST, "date_debut": "2027-01-11", "date_fin": "2027-01-12"}
    if cible == "deconnexion":
        chemin = "/deconnexion"
    if cible == "logo":
        chemin = "/formateur/parametres/images/logo"
        debut = "".join(
            f'--{FRONTIERE}\r\nContent-Disposition: form-data; name="{nom}"\r\n\r\n{valeur}\r\n'
            for nom, valeur in champs.items()
        )
        debut += f'--{FRONTIERE}\r\nContent-Disposition: form-data; name="fichier"; filename="a.png"\r\n\r\n'
        corps = debut.encode() + PNG_TEST + f"\r\n--{FRONTIERE}--\r\n".encode()
        type_contenu = f"multipart/form-data; boundary={FRONTIERE}"
    else:
        corps = urlencode(champs).encode()
        type_contenu = "application/x-www-form-urlencoded"
    cookie = f"Cookie: {sessions.NOM_COOKIE}={jeton_session}"
    return chemin, [f"Content-Type: {type_contenu}", cookie], corps


def _echanger(port, chemin, entetes, corps, *, morceau=None, pas=0.25, delai_max=20.0):
    """Envoie les en-têtes, puis le corps par `morceau` octets toutes les `pas` secondes (None : jamais).

    Lit jusqu'à la fin de la réponse (fermeture par le serveur ou `Content-Length` atteint).
    Rend (statut, en-têtes, corps, secondes avant le premier octet reçu, fermée par le serveur).
    """
    lignes = [f"POST {chemin} HTTP/1.1", f"Host: {HOTE_SERVI}", f"Content-Length: {len(corps)}", *entetes]
    recu, envoye, premier, fermee = b"", 0, None, False
    with socket.create_connection(("127.0.0.1", port), timeout=5) as prise:
        debut = time.monotonic()
        prise.sendall(("\r\n".join(lignes) + "\r\n\r\n").encode())
        # Octets à mi-intervalle de l'échéance attendue : un envoi au moment exact de la fermeture provoquerait
        # un RST, qui jette la réponse déjà reçue par le client.
        prochain = debut + pas / 2
        while True:
            maintenant = time.monotonic()
            assert maintenant - debut < delai_max, "aucune réponse complète : la connexion n'est pas coupée"
            if morceau and premier is None and envoye < len(corps) and maintenant >= prochain:
                prise.sendall(corps[envoye : envoye + morceau])
                envoye += morceau
                prochain += pas
            prise.settimeout(0.05)
            try:
                lu = prise.recv(65536)
            except TimeoutError:
                lu = None
            if lu == b"":
                fermee = True
                break
            if lu:
                premier = premier if premier is not None else time.monotonic() - debut
                recu += lu
            if b"\r\n\r\n" in recu:
                tete, _, reste = recu.partition(b"\r\n\r\n")
                longueur = re.search(rb"(?i)content-length: (\d+)", tete)
                complet = longueur is None or len(reste) >= int(longueur.group(1))
                if complet and b"connection: close" not in tete.lower():
                    break
    tete, _, reste = recu.partition(b"\r\n\r\n")
    premiere, *autres = tete.decode("latin-1").split("\r\n")
    entetes_recus = {nom.lower(): valeur.strip() for nom, _, valeur in (ligne.partition(":") for ligne in autres)}
    return int(premiere.split()[1]), entetes_recus, reste, premier, fermee


def _toute_la_base(connexion) -> dict[str, list]:
    tables = [t[0] for t in connexion.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
    assert {"emargements", "formations", "images_entete", "sessions"} <= set(tables)
    return {t: [tuple(ligne) for ligne in connexion.execute(f"SELECT * FROM {t}")] for t in tables}


def _lignes_d_acces(caplog) -> list[str]:
    return [e.getMessage() for e in enregistrements_du_test(caplog) if e.name == "emargement.acces"]


@pytest.mark.parametrize("morceau", [None, 1], ids=["jamais_envoye", "goutte_a_goutte"])
@pytest.mark.parametrize("cible", CIBLES_M17)
def test_corps_trop_lent_408_rien_d_ecrit_puis_la_meme_demande_aboutit(
    serveur_reel, configuration, connexion, donnees, caplog, monkeypatch, cible, morceau
):
    monkeypatch.setattr(entetes, "DELAI_LECTURE_CORPS_S", 1.0)
    monkeypatch.setattr(fenetre, "evaluation_ouverte", lambda *a: True)  # seul point d'entrée de l'ouverture
    chemin, en_tetes, corps = _requete_valide(cible, configuration, connexion, donnees)
    avant = _toute_la_base(connexion)

    # Un octet toutes les 0,25 s, plus court que le délai : un délai « par morceau » ne couperait jamais.
    statut, recus, page, duree, fermee = _echanger(serveur_reel, chemin, en_tetes, corps, morceau=morceau, delai_max=5)

    assert statut == 408
    assert page == (PAGE_408_IMAGE_REFERENCE if cible == "logo" else PAGE_408_REFERENCE).encode()
    assert 0.9 <= duree < 3
    assert recus["connection"] == "close" and fermee
    assert recus["content-security-policy"] == CSP and recus["x-frame-options"] == "DENY"
    assert recus["x-content-type-options"] == "nosniff" and recus["referrer-policy"] == "same-origin"
    assert recus.get("cache-control") == (None if cible == "deconnexion" else "no-store")
    assert _toute_la_base(connexion) == avant
    assert _lignes_d_acces(caplog)[-1].startswith(f"POST {masquer_chemin(chemin)} 408 ")

    # Non-blocage, et témoin de « rien d'écrit » : la même demande, envoyée en plusieurs morceaux à temps, aboutit.
    statut, _, _, _, _ = _echanger(
        serveur_reel, chemin, en_tetes, corps, morceau=len(corps) // 3 + 1, pas=0.1, delai_max=8
    )
    assert statut == 303
    assert _toute_la_base(connexion) != avant


def test_delai_reel_sans_remplacement_signature_goutte_a_goutte(serveur_reel, configuration, connexion, donnees):
    chemin, en_tetes, corps = _requete_valide("signature", configuration, connexion, donnees)
    avant = _toute_la_base(connexion)
    statut, _, page, duree, fermee = _echanger(serveur_reel, chemin, en_tetes, corps, morceau=1, pas=1.0)
    assert statut == 408 and page == PAGE_408_REFERENCE.encode() and fermee
    assert 11.5 <= duree < 14
    assert _toute_la_base(connexion) == avant


def test_connexion_goutte_a_goutte_page_de_la_salle_aux_valeurs_reelles(serveur_reel):
    """Sans remplacement : la salle d'attente (10 s) répond avant le délai général, avec sa page et son lien."""
    statut, recus, page, duree, _ = _echanger(
        serveur_reel,
        "/connexion",
        ["Content-Type: application/x-www-form-urlencoded"],
        b"a" * 100,
        morceau=1,
        pas=1.0,
    )
    assert statut == 408 and page == attente.PAGES_DELAI["/connexion"]
    assert b"Retour \xc3\xa0 la connexion" in page
    assert 9.5 <= duree < 11.5 and recus["connection"] == "close"


def test_valeur_reelle_du_delai_et_ordre_avec_la_salle_d_attente():
    assert entetes.DELAI_LECTURE_CORPS_S == 12.0
    assert attente.DELAI_CORPS_S < entetes.DELAI_LECTURE_CORPS_S


def _jouer_le_middleware(configuration, application_essai, messages, chemin="/formateur/ecrire") -> list:
    """Le seul middleware ; `receive` rend `messages` sans attendre, puis ne rend plus jamais rien."""
    restants = list(messages)
    envoyes = []

    async def receive():
        if restants:
            return restants.pop(0)
        await asyncio.Event().wait()

    async def send(message):
        envoyes.append(message)

    async def jouer():
        scope = {"type": "http", "method": "POST", "path": chemin, "headers": []}
        with anyio.fail_after(5):
            await EntetesSecuriteMiddleware(application_essai, configuration)(scope, receive, send)

    with TestClient(FastAPI()) as client:
        client.portal.call(jouer)
    return envoyes


def _morceau(corps: bytes, suite: bool) -> dict:
    return {"type": "http.request", "body": corps, "more_body": suite}


@pytest.mark.parametrize("reponse_commencee", [False, True], ids=["avant_la_reponse", "pendant_le_flux"])
def test_corps_complet_la_suite_de_receive_n_est_plus_bornee(configuration, monkeypatch, reponse_commencee):
    """Attente de `http.disconnect` par une réponse en flux (export PDF) plus longue que le délai."""
    monkeypatch.setattr(entetes, "DELAI_LECTURE_CORPS_S", 0.1)
    attentes = []

    async def application_essai(scope, receive, send):
        assert (await receive())["more_body"] and not (await receive())["more_body"]
        if reponse_commencee:
            await send({"type": "http.response.start", "status": 200, "headers": []})
        with anyio.move_on_after(0.4) as attente_longue:
            await receive()
        attentes.append(attente_longue.cancelled_caught)
        if not reponse_commencee:
            await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"fin"})

    envoyes = _jouer_le_middleware(configuration, application_essai, [_morceau(b"a", True), _morceau(b"b", False)])
    assert attentes == [True]  # `receive` attendait toujours au bout de 0,4 s
    assert [m.get("status") for m in envoyes] == [200, None] and envoyes[1]["body"] == b"fin"


def test_corps_deja_arrive_mais_lu_apres_l_echeance_accepte(configuration, monkeypatch):
    """Une application lente à lire un corps déjà là n'est pas un client lent."""
    monkeypatch.setattr(entetes, "DELAI_LECTURE_CORPS_S", 0.05)

    async def application_essai(scope, receive, send):
        await anyio.sleep(0.2)
        await receive()
        await send({"type": "http.response.start", "status": 200, "headers": []})

    envoyes = _jouer_le_middleware(configuration, application_essai, [_morceau(b"a", False)])
    assert [m["status"] for m in envoyes] == [200]


def test_delai_apres_le_debut_de_la_reponse_reste_une_exception_sans_seconde_reponse(configuration, monkeypatch):
    monkeypatch.setattr(entetes, "DELAI_LECTURE_CORPS_S", 0.05)
    statuts = []

    async def application_essai(scope, receive, send):
        statuts.append(200)
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await receive()

    # `raises(Exception)` : le journal d'accès n'attrape que les `Exception` (ligne 500).
    with pytest.raises(Exception, match="corps trop lent après le début de la réponse"):
        _jouer_le_middleware(configuration, application_essai, [])
    assert statuts == [200]
