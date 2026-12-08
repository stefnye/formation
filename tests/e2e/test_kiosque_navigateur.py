"""Signature assistée (mode kiosque) en Chromium réel, bureau 1280 x 720, contre un vrai serveur uvicorn (tâche T4).

Ce que le client de test de FastAPI ne voit pas : l'en-tête `Origin` réellement calculé par le navigateur sur
les POST 27 (entrée), 30 (signature) et 33 (sortie), la navigation (retour arrière, `/connexion` tapé à la main),
le champ de mot de passe de la sortie, les pages d'erreur du kiosque. Données fictives, secrets aléatoires.
"""

from __future__ import annotations

import re

import pytest

pytest.importorskip("playwright.sync_api", reason="Playwright n'est pas installé (extra « navigateur »)")

from playwright.sync_api import expect  # noqa: E402

from tests.e2e.conftest import connecter_en_mode_normal  # noqa: E402
from tests.e2e.test_emargement_navigateur import heure_de_seance  # noqa: E402
from tests.e2e.test_gestion_formations_navigateur import (  # noqa: E402
    Suivi,
    ajouter_candidat,
    ajouter_demi_journee,
    base_du_site,
    creer_formation,
)

pytestmark = pytest.mark.navigateur

KIOSQUE = "/formateur/kiosque"


@pytest.fixture
def bureau(chromium, site, hygiene_e2e):
    """Navigateur de bureau (1280 x 720) connecté en mode normal, sur une demi-journée ouverte, deux candidats."""
    contexte = chromium.new_context(locale="fr-FR", viewport={"width": 1280, "height": 720})
    page = contexte.new_page()
    suivi = Suivi(page)
    nouveau_mot_de_passe = connecter_en_mode_normal(page, site)
    hygiene_e2e.append(nouveau_mot_de_passe)
    debut, fin, creneau, heure = heure_de_seance()
    creer_formation(page, site, "Formation kiosque", debut, fin)
    ajouter_demi_journee(page, debut, creneau, heure)
    ajouter_candidat(page, "DUPONT", "Marie")
    ajouter_candidat(page, "MARTIN", "Paul")
    page.get_by_role("link", name="Détail").click()
    page.wait_for_url(re.compile(r"/formateur/demi-journees/\d+$"))
    yield page, suivi, nouveau_mot_de_passe
    contexte.close()


def tracer_a_la_souris(page, selecteur="#zone-signature"):
    page.locator(selecteur).scroll_into_view_if_needed()
    boite = page.locator(selecteur).bounding_box()
    points = [(0.1, 0.5), (0.25, 0.2), (0.4, 0.8), (0.55, 0.25), (0.7, 0.75), (0.9, 0.4)]
    x0, y0 = points[0]
    page.mouse.move(boite["x"] + x0 * boite["width"], boite["y"] + y0 * boite["height"])
    page.mouse.down()
    for fx, fy in points[1:]:
        page.mouse.move(boite["x"] + fx * boite["width"], boite["y"] + fy * boite["height"], steps=8)
    page.mouse.up()


def post_vers(suivi, fin_d_url):
    trouves = [p for p in suivi.posts if re.search(fin_d_url, p.url)]
    assert trouves, f"aucun POST vers {fin_d_url}"
    return trouves


def emargements(site):
    base = base_du_site(site)
    try:
        return base.execute(
            "SELECT c.nom, e.mode FROM emargements e JOIN candidats c ON c.id = e.candidat_id ORDER BY e.id"
        ).fetchall()
    finally:
        base.close()


def liens_de_la_page(page) -> list[str]:
    return page.eval_on_selector_all("a[href]", "els => els.map(e => e.getAttribute('href'))")


def test_parcours_kiosque_entree_signature_sortie_puis_absence(bureau, site):
    page, suivi, mot_de_passe = bureau
    page_demi_journee = page.url
    demi_journee_id = int(page_demi_journee.rsplit("/", 1)[1])

    # --- Entrée (POST 27) depuis la page de la demi-journée --------------------------------------------
    page.get_by_role("button", name="Signature assistée").click()
    page.wait_for_url(f"{site.origine}{KIOSQUE}")
    (entree,) = post_vers(suivi, rf"/demi-journees/{demi_journee_id}/kiosque$")
    assert entree.all_headers()["origin"] == site.origine
    assert [r[2] for r in suivi.reponses if r[0] == "POST" and r[1] == entree.url] == [303]
    assert [a.inner_text() for a in page.locator("a.libelle-public").all()] == ["DUPONT M.", "MARTIN P."]
    assert "Marie" not in page.content()  # jamais le prénom complet sur l'appareil remis au candidat
    expect(page.get_by_role("link", name="Sortie formateur")).to_be_visible()

    # --- `/connexion` tapé à la main : retour à la liste du kiosque (jamais le formulaire) ----------------
    page.goto(f"{site.origine}/connexion")
    assert page.url == f"{site.origine}{KIOSQUE}"
    assert page.locator("input[type=password]").count() == 0

    # --- Page d'erreur du kiosque : POST 30 avec un CSRF altéré par interception -------------------------
    page.get_by_role("link", name="DUPONT M.").click()
    expect(page.get_by_role("heading", name="Vous signez pour : DUPONT M.")).to_be_visible()
    cible_signature = page.url
    tracer_a_la_souris(page)
    valider = page.get_by_role("button", name="Valider ma signature")
    expect(valider).to_be_enabled()

    def alterer_csrf(route):
        corps = route.request.post_data
        route.continue_(post_data=re.sub(r"csrf=[^&]*", "csrf=altere", corps, count=1))

    page.route("**/formateur/kiosque/candidats/*", alterer_csrf)
    with page.expect_response(lambda r: r.request.method == "POST") as info:
        valider.click()
    page.unroute("**/formateur/kiosque/candidats/*")
    assert info.value.status == 403
    assert emargements(site) == []
    expect(page.get_by_role("heading", name="Erreur 403")).to_be_visible()
    liens = liens_de_la_page(page)
    assert liens == [KIOSQUE], liens  # aucun lien vers le tableau de bord ni vers la déconnexion
    assert page.get_by_role("link", name="Retour à la liste").count() == 1
    page.get_by_role("link", name="Retour à la liste").click()
    page.wait_for_url(f"{site.origine}{KIOSQUE}")

    # --- Signature à la souris (POST 30), confirmation --------------------------------------------------
    page.goto(cible_signature)
    tracer_a_la_souris(page)
    valider = page.get_by_role("button", name="Valider ma signature")
    expect(valider).to_be_enabled()
    valider.click()
    page.wait_for_url(f"{site.origine}{KIOSQUE}/confirmation")
    expect(page.get_by_role("link", name="Retour à la liste")).to_be_visible()
    assert emargements(site) == [("DUPONT", "assiste")]
    signatures = [p for p in suivi.posts if "/formateur/kiosque/candidats/" in p.url]
    assert len(signatures) == 2  # le POST altéré (403) puis le POST légitime
    assert {p.all_headers()["origin"] for p in signatures[1:]} == {site.origine}
    # Même navigateur, même nom : la liste ne dit pas qui a signé, mais la page de signature refuse (409).
    page.goto(f"{site.origine}{KIOSQUE}")
    page.get_by_role("link", name="DUPONT M.").click()
    expect(page.get_by_text("Un émargement est déjà enregistré pour ce nom.")).to_be_visible()
    assert page.locator("canvas").count() == 0
    assert len(emargements(site)) == 1

    # --- Navigation hors kiosque et retour arrière : toujours dans le kiosque, aucune signature visible ----
    page.goto(f"{site.origine}/formateur")
    assert page.url == f"{site.origine}{KIOSQUE}"
    page.goto(f"{site.origine}/formateur/demi-journees/{demi_journee_id}/qr")
    assert page.url == f"{site.origine}{KIOSQUE}"
    # Retours arrière successifs : chaque page rejouée est une page du kiosque (les pages formateur de l'historique
    # sont renvoyées vers le kiosque par le serveur : `no-store`), jamais une signature ni un formulaire de connexion.
    for _ in range(4):
        page.go_back()
        assert page.url.startswith(f"{site.origine}{KIOSQUE}"), page.url
        contenu = page.content()
        assert "signature.png" not in contenu and "signature-apercu" not in contenu
        assert page.locator("img").count() == 0
        assert page.locator("input[type=password]").count() == 0 or page.url.endswith("/sortie")
    page.goto(f"{site.origine}{KIOSQUE}")
    assert page.url == f"{site.origine}{KIOSQUE}"

    # --- Sortie : champ new-password, mauvais mot de passe (reste en kiosque), puis bon (POST 33) -----------
    page.get_by_role("link", name="Sortie formateur").click()
    page.wait_for_url(f"{site.origine}{KIOSQUE}/sortie")
    champ = page.get_by_label("Mot de passe")
    assert champ.get_attribute("autocomplete") == "new-password"
    assert champ.get_attribute("type") == "password"
    # Chromium ne remplit pas le champ avec un mot de passe enregistré : il est vide à l'ouverture.
    assert champ.input_value() == ""
    champ.fill("mauvais-" + mot_de_passe[::-1])
    with page.expect_response(lambda r: r.request.method == "POST" and r.url.endswith("/sortie")) as info:
        page.get_by_role("button", name="Quitter le mode assisté").click()
    assert info.value.status == 401
    expect(page.get_by_role("alert")).to_have_text("Mot de passe incorrect.")
    assert page.url == f"{site.origine}{KIOSQUE}/sortie"
    assert liens_de_la_page(page) == [KIOSQUE]  # même page d'échec : aucun lien hors du kiosque
    page.goto(f"{site.origine}/formateur")
    assert page.url == f"{site.origine}{KIOSQUE}"  # toujours verrouillé après l'échec

    page.goto(f"{site.origine}{KIOSQUE}/sortie")
    page.get_by_label("Mot de passe").fill(mot_de_passe)
    page.get_by_role("button", name="Quitter le mode assisté").click()
    page.wait_for_url(page_demi_journee)
    sorties = post_vers(suivi, r"/formateur/kiosque/sortie$")
    assert len(sorties) == 2 and {p.all_headers()["origin"] for p in sorties} == {site.origine}

    # --- Côté formateur (page 14) : la signature est visible ; « Marquer absent » avec confirmation ---------
    ligne = page.get_by_role("row").filter(has_text="DUPONT")
    expect(ligne).to_contain_text("Assisté")
    image = ligne.locator("img.signature-apercu")
    expect(image).to_have_attribute("alt", "Signature de DUPONT Marie")
    page.wait_for_function("() => [...document.images].every(i => i.complete)")
    assert image.evaluate("i => i.naturalWidth") > 0  # la CSP laisse passer l'image de signature
    expect(page.get_by_text("1 présent(s) sur 2 candidat(s).")).to_be_visible()
    assert page.get_by_role("row").filter(has_text="MARTIN").locator("td.case-vide").count() == 1

    # Sans la case « Confirmer », la validation native bloque : rien n'est supprimé.
    ligne.get_by_role("button", name="Marquer absent").click()
    assert emargements(site) == [("DUPONT", "assiste")]
    ligne.get_by_label("Confirmer").check()
    ligne.get_by_role("button", name="Marquer absent").click()
    page.wait_for_url(re.compile(r"/formateur/demi-journees/\d+(\?.*)?$"))
    expect(page.get_by_text("0 présent(s) sur 2 candidat(s).")).to_be_visible()
    cases_vides = page.locator("td.case-vide")
    expect(cases_vides).to_have_count(2)
    for i in range(2):
        assert cases_vides.nth(i).inner_text().strip() == ""
        assert cases_vides.nth(i).evaluate("e => getComputedStyle(e).textDecorationLine") == "none"
    assert page.locator("img.signature-apercu").count() == 0
    assert emargements(site) == []
    absence = post_vers(suivi, r"/formateur/emargements/\d+/supprimer$")
    assert absence[-1].all_headers()["origin"] == site.origine
    assert suivi.dialogues == [] and suivi.erreurs_page == []
    assert [m for m in suivi.erreurs_console if "Content Security Policy" in m or "Refused" in m] == []
    # Aucun 403 inattendu : le seul est le POST altéré volontairement.
    assert [r[1] for r in suivi.reponses if r[2] == 403] == [cible_signature]
