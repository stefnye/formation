"""Parcours de connexion en Chromium réel contre un vrai serveur uvicorn (docs/conception.md 4.5, 4.6, M18).

Ce que le client de test de FastAPI ne voit pas : l'en-tête `Origin` réellement envoyé par le
navigateur, les cookies `__Host-`, les redirections et la politique de référent.
"""

from __future__ import annotations

import secrets

import pytest

pytest.importorskip("playwright.sync_api", reason="Playwright n'est pas installé (extra « navigateur »)")

from playwright.sync_api import expect  # noqa: E402

pytestmark = pytest.mark.navigateur


def _connecter(page, site, mot_de_passe=None):
    page.goto(f"{site.origine}/connexion")
    page.get_by_label("Identifiant").fill(site.identifiant)
    page.get_by_label("Mot de passe").fill(mot_de_passe or site.mot_de_passe_initial)
    with page.expect_response(lambda r: r.request.method == "POST" and r.url.endswith("/connexion")) as info:
        page.get_by_role("button", name="Se connecter").click()
    return info.value


def test_a_parcours_connexion_changement_mot_de_passe_deconnexion(page, site):
    envoyes = []
    page.on("request", lambda r: envoyes.append(r) if r.method == "POST" else None)

    reponse = _connecter(page, site)
    # Origin réellement envoyé par le navigateur sur le POST de connexion.
    post = [r for r in envoyes if r.url.endswith("/connexion")][0]
    assert post.all_headers().get("origin") == site.origine
    assert reponse.status == 303
    assert reponse.headers["referrer-policy"] == "same-origin"
    page.wait_for_url(f"{site.origine}/formateur/mot-de-passe")
    expect(page.get_by_role("heading", name="Changer mon mot de passe")).to_be_visible()
    assert "Vous devez choisir un nouveau mot de passe" in page.content()

    # Tant que le mot de passe n'est pas changé, le tableau de bord renvoie vers le changement.
    page.goto(f"{site.origine}/formateur")
    assert page.url == f"{site.origine}/formateur/mot-de-passe"

    nouveau = secrets.token_urlsafe(24)
    page.get_by_label("Mot de passe actuel").fill(site.mot_de_passe_initial)
    page.get_by_label("Nouveau mot de passe", exact=False).first.fill(nouveau)
    page.get_by_label("Confirmation du nouveau mot de passe").fill(nouveau)
    page.get_by_role("button", name="Changer le mot de passe").click()
    expect(page.get_by_role("status")).to_have_text("Mot de passe modifié.")

    page.goto(f"{site.origine}/formateur")
    assert page.url == f"{site.origine}/formateur"
    expect(page.get_by_role("heading", name="Tableau de bord")).to_be_visible()

    # Déconnexion par le vrai bouton (POST + CSRF), puis accès refusé.
    page.get_by_role("button", name="Se déconnecter").click()
    page.wait_for_url(f"{site.origine}/connexion")
    page.goto(f"{site.origine}/formateur")
    assert page.url == f"{site.origine}/connexion"

    # Reconnexion avec le nouveau mot de passe : arrivée directe sur le tableau de bord.
    _connecter(page, site, nouveau)
    page.wait_for_url(f"{site.origine}/formateur")


def test_b_sous_no_referrer_le_post_de_connexion_est_refuse(page, site):
    """Preuve que le test voit le défaut : politique forcée à `no-referrer` -> Origin: null -> 403."""

    def forcer(route):
        reponse = route.fetch()
        entetes = {**reponse.headers, "referrer-policy": "no-referrer"}
        route.fulfill(response=reponse, headers=entetes)

    page.route(f"{site.origine}/connexion", lambda route: forcer(route) if route.request.method == "GET" else route.continue_())
    envoyes = []
    page.on("request", lambda r: envoyes.append(r) if r.method == "POST" else None)

    reponse = _connecter(page, site)
    assert envoyes[0].all_headers().get("origin") == "null"
    assert reponse.status == 403
    assert not page.url.endswith("/formateur/mot-de-passe")


def _ouvrir_page_candidat(page, site):
    jeton = secrets.token_urlsafe(24)  # jeton quelconque : la page répond 404, avec les mêmes en-têtes
    reponse = page.goto(f"{site.origine}/e/{jeton}")
    assert reponse.headers["referrer-policy"] == "same-origin"
    return jeton


def test_c_aucun_referer_ni_origin_vers_un_tiers_lien(page, site, tiers):
    jeton = _ouvrir_page_candidat(page, site)
    page.evaluate(
        "(url) => { const a = document.createElement('a'); a.id = 'tiers'; a.href = url; a.textContent = 'tiers'; "
        "document.body.appendChild(a); }",
        tiers.url,
    )
    page.click("#tiers")
    page.wait_for_url(tiers.url)
    assert len(tiers.requetes) == 1
    assert "referer" not in tiers.requetes[0]
    assert "origin" not in tiers.requetes[0]
    assert jeton not in str(tiers.requetes)


def test_c_aucun_referer_ni_origin_vers_un_tiers_navigation(page, site, tiers):
    jeton = _ouvrir_page_candidat(page, site)
    page.evaluate("(url) => { window.location.href = url; }", tiers.url)
    page.wait_for_url(tiers.url)
    assert len(tiers.requetes) == 1
    assert "referer" not in tiers.requetes[0]
    assert "origin" not in tiers.requetes[0]
    assert jeton not in str(tiers.requetes)


def test_d_blocage_apres_cinq_echecs_meme_avec_le_bon_mot_de_passe(page, site):
    for _ in range(5):
        reponse = _connecter(page, site, "mauvais-" + secrets.token_urlsafe(12))
        assert reponse.status == 401
        expect(page.get_by_role("alert")).to_have_text("Identifiant ou mot de passe incorrect.")
    reponse = _connecter(page, site)  # bon mot de passe
    assert reponse.status == 429
    assert "Trop de tentatives" in page.content()
    assert "/formateur" not in page.url
