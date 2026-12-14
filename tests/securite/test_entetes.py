import re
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
