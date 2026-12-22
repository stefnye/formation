import re
from urllib.parse import urlsplit
import pytest
from fastapi import Request
from fastapi.testclient import TestClient

from app.config import Configuration
from app.main import create_app
from app.securite.entetes import CSP, TAILLE_MAX_REQUETE

URL = "http://192.168.1.20:8000"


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
    from fastapi import FastAPI

    from app.securite.entetes import EntetesSecuriteMiddleware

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


# --- M2 / M36 : en-tête Host contrôlé, aucune redirection construite depuis la requête (I4) ---

HOTES_ETRANGERS = [
    "evil.example",
    "evil.example:8000",
    "192.168.1.20.evil.example",  # suffixe : un contrôle « se termine par » ou « commence par » passerait
    "x192.168.1.20",
    "192.168.1.21:8000",
    "testserver.evil.example",
]
CHEMINS_HOTE = ["/connexion", "/e/abcdef", "/formateur", "/formateur/", "/formateur/essai", "/ailleurs", "/static/css/style.css"]
TEXTE_HOTE_REFUSE = "Invalid host header"


@pytest.fixture
def c_hote(configuration, hygiene_sortie):
    """Client (hygiène de sortie active) dont l'hôte envoyé se choisit par requête."""
    return TestClient(_app_avec_routes(configuration), base_url=URL, follow_redirects=False)


@pytest.mark.parametrize("hote", HOTES_ETRANGERS)
@pytest.mark.parametrize("chemin", CHEMINS_HOTE)
def test_hote_etranger_refuse_sans_redirection_ni_donnee_de_la_requete(c_hote, hote, chemin):
    r = c_hote.get(f"{chemin}?secret=valeur-secrete", headers={"host": hote})
    assert r.status_code == 400
    assert "location" not in r.headers
    assert r.text == TEXTE_HOTE_REFUSE  # texte constant : aucun écho de l'hôte, du chemin ni de la requête
    assert "valeur-secrete" not in r.text


def test_hote_etranger_refuse_aussi_sur_post(c_hote):
    r = c_hote.post("/formateur/ecrire", content=b"x", headers={"host": "evil.example"})
    assert r.status_code == 400 and r.text == TEXTE_HOTE_REFUSE


def test_hote_refuse_ne_laisse_aucune_trace_de_l_hote_dans_les_journaux(c_hote, caplog):
    c_hote.get("/connexion", headers={"host": "evil.example"})
    assert "evil.example" not in "".join(
        m for phase in ("setup", "call", "teardown") for m in (r.getMessage() for r in caplog.get_records(phase))
    )


def test_hote_etranger_sur_formateur_avec_barre_finale_jamais_de_307(c_hote):
    # Cas vérifié par R7 : 307 vers http://evil.example/formateur avant M2.
    r = c_hote.get("/formateur/", headers={"host": "evil.example"})
    assert not 300 <= r.status_code < 400
    assert "location" not in r.headers


@pytest.mark.parametrize("hote", ["192.168.1.20:8000", "192.168.1.20", "192.168.1.20:9999", "testserver", "TESTSERVER"])
def test_hote_attendu_accepte(c_hote, hote):
    # Le port n'est pas contrôlé par TrustedHostMiddleware : seul le nom d'hôte compte (casse ignorée).
    for chemin in ("/ailleurs", "/connexion", "/e/abcdef"):
        r = c_hote.get(chemin, headers={"host": hote})
        assert r.status_code != 400, (hote, chemin)
    assert c_hote.get("/ailleurs", headers={"host": hote}).status_code == 200


@pytest.mark.parametrize("chemin", ["/formateur/essai/", "/e/essai/", "/ailleurs/", "/connexion/", "/formateur/ecrire/"])
def test_barre_finale_donne_404_sans_location(c_hote, chemin):
    # Protection propre à `redirect_slashes=False` : l'hôte est ici autorisé, donc seule la redirection
    # automatique de Starlette (307 vers l'hôte de la requête) pourrait répondre autrement.
    r = c_hote.get(chemin)
    assert r.status_code == 404
    assert "location" not in r.headers
    r = c_hote.get(chemin, headers={"host": "testserver"})
    assert r.status_code == 404 and "location" not in r.headers


def test_hote_issu_de_l_origine_supplementaire_accepte(configuration, hygiene_sortie):
    config = Configuration(**{**configuration.__dict__, "origines_supplementaires": ("http://localhost:8000",)})
    c = TestClient(_app_avec_routes(config), base_url=URL, follow_redirects=False)
    assert c.get("/ailleurs", headers={"host": "localhost:8000"}).status_code == 200
    assert c.get("/ailleurs", headers={"host": "localhost"}).status_code == 200
    assert c.get("/ailleurs", headers={"host": "testserver"}).status_code == 400  # absent de cette configuration
    assert c.get("/ailleurs", headers={"host": "autre:8000"}).status_code == 400


def test_coherence_hotes_acceptes_et_origines_controlees_par_le_csrf(configuration, hygiene_sortie):
    """Chaque origine acceptée par le contrôle Origin a son hôte accepté, et réciproquement."""
    config = Configuration(
        **{**configuration.__dict__, "origines_supplementaires": ("http://localhost:8000", "https://exemple.fr")}
    )
    c = TestClient(_app_avec_routes(config), base_url=URL, follow_redirects=False)
    assert len(config.origines_autorisees) >= 3
    for origine in config.origines_autorisees:
        hote = urlsplit(origine).netloc
        assert c.get("/ailleurs", headers={"host": hote}).status_code == 200, origine
        ok = c.post("/formateur/ecrire", content=b"x", headers={"host": hote, "origin": origine})
        assert ok.status_code == 200, origine
    for origine in ("http://evil.example", "https://evil.example:8000", "http://localhost:9"):
        hote = urlsplit(origine).netloc
        refus_origine = c.post("/formateur/ecrire", content=b"x", headers={"origin": origine})
        assert refus_origine.status_code == 403, origine
        if urlsplit(origine).hostname != "localhost":  # `localhost` est un hôte autorisé (port non contrôlé)
            assert c.get("/ailleurs", headers={"host": hote}).status_code == 400, origine


def test_connexion_formateur_normale_apres_m2(navigateur, outils):
    # Non-blocage : client https://testserver (hôte ajouté à la configuration de test), vrai formulaire.
    reponse = outils.se_connecter(navigateur)
    assert reponse.status_code == 303
    assert navigateur.get("/formateur", follow_redirects=False).status_code in (200, 303)


def test_qr_et_kiosque_non_bloques_par_le_controle_d_hote(c_hote):
    assert c_hote.get("/e/jeton-inconnu").status_code == 404  # jeton inconnu : 404 de l'application, pas 400
    assert c_hote.get("/formateur/kiosque").status_code != 400
