"""Cookie d'appareil reconnu `__Host-appareil` en navigateur réel (T12, `docs/conception.md` 15.20, M9 ; règle L11).

Un cookie `__Host-` dont un attribut déplaît au navigateur est ignoré en silence : la reconnaissance serait
inopérante et la suite hors navigateur resterait verte. Ces parcours vérifient que le navigateur réel conserve
le cookie, le renvoie au serveur et ne l'expose pas au script. Vrai serveur uvicorn, secrets aléatoires, sous
`hygiene_e2e` (fixture `site`). WebKit et Firefox sont sautés (« NON VÉRIFIÉ ») s'ils ne se lancent pas.

Aucun scénario ne dépend de l'effet d'un succès ou d'un échec de l'appareil sur le compteur « compte » : seul
l'exemption de l'appareil reconnu, quand un tiers a épuisé les essais du compte, est vérifiée.
"""

from __future__ import annotations

import secrets
import time

import pytest

pytest.importorskip("playwright.sync_api", reason="Playwright n'est pas installé (extra « navigateur »)")

from playwright.sync_api import expect

from tests.e2e.conftest import connecter_en_mode_normal

pytestmark = pytest.mark.navigateur

MOTEURS = ["chromium", "webkit", "firefox"]
NOM_COOKIE = "__Host-appareil"
DUREE_SECONDES = 90 * 24 * 3600
TOLERANCE_SECONDES = 60
MESSAGE_ECHEC = "Identifiant ou mot de passe incorrect."


@pytest.fixture(params=MOTEURS)
def navigateur(request, _playwright):
    """Moteur paramétré ; saut déclaré « NON VÉRIFIÉ » s'il ne se lance pas (jamais compté vert)."""
    nom = request.param
    try:
        moteur = getattr(_playwright, nom).launch()
    except Exception as erreur:  # noqa: BLE001 - navigateur absent ou non lançable : test sauté, jamais compté vert
        pytest.skip(f"NON VÉRIFIÉ : {nom} indisponible ({type(erreur).__name__})")
    yield moteur
    moteur.close()


@pytest.fixture
def contexte(navigateur):
    c = navigateur.new_context(locale="fr-FR")
    yield c
    c.close()


def _cookie_appareil(contexte) -> dict | None:
    trouves = [c for c in contexte.cookies() if c["name"] == NOM_COOKIE]
    assert len(trouves) <= 1
    return trouves[0] if trouves else None


def _connecter(page, site, mot_de_passe: str):
    """Envoie le formulaire de connexion depuis la page de connexion ; renvoie la requête et la réponse du POST."""
    page.goto(f"{site.origine}/connexion")
    page.get_by_label("Identifiant").fill(site.identifiant)
    page.get_by_label("Mot de passe").fill(mot_de_passe)
    with page.expect_response(lambda r: r.request.method == "POST" and r.url == f"{site.origine}/connexion") as info:
        page.get_by_role("button", name="Se connecter").click()
    reponse = info.value
    return reponse.request, reponse


def _verifier_attributs(cookie: dict, avant: float, apres: float) -> None:
    assert cookie["httpOnly"] is True
    assert cookie["secure"] is True
    assert cookie["sameSite"] == "Strict"
    assert cookie["path"] == "/"
    assert cookie["domain"] == "localhost"  # sans attribut Domain : pas de point initial
    assert (
        avant + DUREE_SECONDES - TOLERANCE_SECONDES <= cookie["expires"] <= apres + DUREE_SECONDES + TOLERANCE_SECONDES
    )
    assert len(cookie["value"]) == 43


def test_cookie_appareil_conserve_avec_ses_attributs_renvoye_et_invisible_au_script(contexte, site, hygiene_e2e):
    page = contexte.new_page()
    assert _cookie_appareil(contexte) is None

    avant = time.time()
    _, reponse = _connecter(page, site, site.mot_de_passe_initial)
    page.wait_for_url(f"{site.origine}/formateur/mot-de-passe")
    apres = time.time()
    assert reponse.status == 303

    cookie = _cookie_appareil(contexte)
    assert cookie is not None, "le navigateur n'a pas conservé le cookie d'appareil"
    hygiene_e2e.append(cookie["value"])
    _verifier_attributs(cookie, avant, apres)

    # Invisible au script de la page. Le témoin posé par le script prouve que la lecture n'est pas à vide.
    page.evaluate("() => { document.cookie = 'temoin=1; path=/'; }")
    visibles = page.evaluate("() => document.cookie")
    assert "temoin=1" in visibles
    assert NOM_COOKIE not in visibles and cookie["value"] not in visibles

    # Renvoyé au serveur par le navigateur (en-tête calculé par lui, non fabriqué).
    requete, _ = _connecter(page, site, site.mot_de_passe_initial)
    assert f"{NOM_COOKIE}={cookie['value']}" in requete.all_headers().get("cookie", "")


def test_cookie_appareil_remplace_a_la_connexion_et_conserve_apres_deconnexion(contexte, site, hygiene_e2e):
    page = contexte.new_page()
    nouveau = connecter_en_mode_normal(page, site)
    hygiene_e2e.append(nouveau)
    premier = _cookie_appareil(contexte)
    assert premier is not None, "le navigateur n'a pas conservé le cookie d'appareil"
    hygiene_e2e.append(premier["value"])

    page.get_by_role("button", name="Se déconnecter").click()
    page.wait_for_url(f"{site.origine}/connexion")
    apres_deconnexion = _cookie_appareil(contexte)
    assert apres_deconnexion is not None and apres_deconnexion["value"] == premier["value"]

    avant = time.time()
    _, reponse = _connecter(page, site, nouveau)
    page.wait_for_url(f"{site.origine}/formateur")
    apres = time.time()
    assert reponse.status == 303
    second = _cookie_appareil(contexte)
    assert second is not None and second["value"] != premier["value"]
    hygiene_e2e.append(second["value"])
    _verifier_attributs(second, avant, apres)


def test_tiers_bloque_apres_cinq_echecs_et_appareil_reconnu_se_reconnecte(navigateur, contexte, site, hygiene_e2e):
    page = contexte.new_page()
    nouveau = connecter_en_mode_normal(page, site)
    hygiene_e2e.append(nouveau)
    page.get_by_role("button", name="Se déconnecter").click()
    page.wait_for_url(f"{site.origine}/connexion")
    reconnu = _cookie_appareil(contexte)
    assert reconnu is not None, "le navigateur n'a pas conservé le cookie d'appareil"
    hygiene_e2e.append(reconnu["value"])

    tiers = navigateur.new_context(locale="fr-FR")
    try:
        page_tiers = tiers.new_page()
        assert _cookie_appareil(tiers) is None
        for _ in range(5):
            mauvais = "mauvais-" + secrets.token_urlsafe(12)
            hygiene_e2e.append(mauvais)
            _, reponse = _connecter(page_tiers, site, mauvais)
            assert reponse.status == 401
            expect(page_tiers.get_by_role("alert")).to_have_text(MESSAGE_ECHEC)
        _, reponse = _connecter(page_tiers, site, nouveau)  # bon mot de passe : toujours refusé
        assert reponse.status == 429
        expect(page_tiers.get_by_text("Trop de tentatives")).to_be_visible()
        assert _cookie_appareil(tiers) is None
    finally:
        tiers.close()

    _, reponse = _connecter(page, site, nouveau)
    assert reponse.status == 303
    page.wait_for_url(f"{site.origine}/formateur")
    expect(page.get_by_role("button", name="Se déconnecter")).to_be_visible()
