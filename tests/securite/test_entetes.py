import re
from pathlib import Path

import pytest
from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse
from fastapi.testclient import TestClient

from app.config import Configuration, ErreurConfiguration, charger_configuration
from app.main import create_app
from app.securite.entetes import CSP, TAILLE_MAX_REQUETE, EntetesSecuriteMiddleware

pytest_plugins = ["pytester"]

URL = "http://192.168.1.20:8000"
URL_EN_LIGNE = "https://emargement.exemple.fr"
CONFTEST = Path(__file__).resolve().parents[1] / "conftest.py"


def _app_avec_routes(configuration):
    app = create_app(configuration)

    @app.get("/formateur/essai")
    def essai_formateur():
        return {"ok": True}

    @app.get("/e/essai")
    def essai_public():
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


@pytest.mark.parametrize("chemin", ["/formateur/essai", "/e/essai", "/connexion"])
def test_no_store_sur_zones_sensibles(c, chemin):
    assert c.get(chemin).headers["cache-control"] == "no-store"


def test_no_store_sur_404_du_prefixe_formateur(c):
    assert c.get("/formateur/inconnu").headers["cache-control"] == "no-store"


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

from app.securite.entetes import CHEMINS_ENVOI_IMAGE, MESSAGE_IMAGE_TROP_LOURDE  # noqa: E402
from app.services import images_entete  # noqa: E402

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


ADRESSES_TEMOINS = ["203.0.113.9", "172.30.0.2", "192.0.2.1", "2001:db8::1"]

CAS_ADRESSE = '''
import logging
import pytest

pytestmark = pytest.mark.usefixtures("hygiene_sortie")

def test_fuite():
    logging.getLogger("emargement.x").info("client %s", "{adresse}")

def test_temoin():
    logging.getLogger("emargement.x").info("client %s", "198.51.100.7")
'''


@pytest.mark.parametrize("adresse", ADRESSES_TEMOINS)
def test_hygiene_sortie_refuse_les_adresses_de_test(pytester, capsys, caplog, adresse):
    pytester.makeconftest(CONFTEST.read_text(encoding="utf-8"))
    pytester.makepyfile(test_cas_adresse=CAS_ADRESSE.format(adresse=adresse))
    resultat = pytester.runpytest_inprocess("-p", "no:cacheprovider", "-rA")
    # La fuite est voulue : sortie et journaux du sous-essai sont retirés avant l'`hygiene_sortie` de ce dossier.
    capsys.readouterr()
    caplog.clear()
    rapports = resultat.reprec.getreports("pytest_runtest_logreport")
    echoues = {r.nodeid.split("::")[-1] for r in rapports if r.failed}
    reussis = {r.nodeid.split("::")[-1] for r in rapports if r.when == "call" and r.passed} - echoues
    assert echoues == {"test_fuite"}
    assert "test_temoin" in reussis
