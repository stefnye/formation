"""Émargement candidat en Chromium réel, émulation téléphone, sur une origine « réseau local » (tâche T4).

Le téléphone du candidat ouvre `http://<A>:<port>` (adresse IPv4 non loopback de la machine, ou à défaut
`emargement.test`) : ce n'est **pas** un contexte sûr (`window.isSecureContext` est faux), il n'y a aucun
cookie, et l'en-tête `Origin` du POST est calculé par le navigateur. Le client de test de FastAPI ne voit rien
de tout cela. Données fictives ; secrets aléatoires (fixtures du conftest).

Si l'adresse n'est pas joignable, la fixture `site_reseau_local` saute le test : « NON VÉRIFIÉ », jamais vert.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from io import BytesIO

import pytest

pytest.importorskip("playwright.sync_api", reason="Playwright n'est pas installé (extra « navigateur »)")

from PIL import Image  # noqa: E402
from playwright.sync_api import expect  # noqa: E402

from app.horloge import FUSEAU  # noqa: E402
from tests.e2e.conftest import connecter_en_mode_normal  # noqa: E402
from tests.e2e.test_gestion_formations_navigateur import (  # noqa: E402
    ajouter_candidat,
    ajouter_demi_journee,
    base_du_site,
    creer_formation,
)

pytestmark = pytest.mark.navigateur

MOTIF_URL_QR = re.compile(r"/e/[A-Za-z0-9_-]{43}$")


# --- aides --------------------------------------------------------------------------------------


class Observateur:
    """Tout ce que fait le navigateur du téléphone : requêtes, réponses, console, erreurs, dialogues."""

    def __init__(self, page):
        self.requetes = []
        self.reponses = []
        self.erreurs_console = []
        self.erreurs_page = []
        self.dialogues = []
        page.on("request", lambda r: self.requetes.append(r))
        page.on("response", lambda r: self.reponses.append((r.request.method, r.url, r.status)))
        page.on("console", lambda m: self.erreurs_console.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: self.erreurs_page.append(str(e)))
        page.on("dialog", self._dialogue)

    def _dialogue(self, dialogue):
        self.dialogues.append(dialogue.message)
        dialogue.dismiss()

    def posts(self):
        return [r for r in self.requetes if r.method == "POST"]

    def verifier_propre(self, origine: str, sans_console_ni_403: bool = True):
        """Aucune requête hors de l'origine du site (donc aucun Referer vers un tiers), aucun dialogue."""
        assert [r.url for r in self.requetes if not r.url.startswith(origine + "/")] == []
        for requete in self.requetes:
            referent = requete.all_headers().get("referer")
            assert referent is None or referent.startswith(origine + "/"), (requete.url, referent)
        assert self.dialogues == []
        assert self.erreurs_page == []
        if sans_console_ni_403:
            assert [m for m in self.erreurs_console if "Content Security Policy" in m or "Refused" in m] == []


def heure_de_seance() -> tuple[str, str, str, str]:
    """(début de formation, fin de formation, créneau, heure) : la demi-journée a commencé il y a 5 minutes,
    donc le QR code est dans sa fenêtre (60 minutes) pendant tout le test."""
    debut = (datetime.now(timezone.utc).astimezone(FUSEAU) - timedelta(minutes=5)).replace(second=0, microsecond=0)
    creneau = "matin" if debut.hour < 12 else "apres_midi"
    return debut.date().isoformat(), (debut.date() + timedelta(days=1)).isoformat(), creneau, debut.strftime("%H:%M")


def preparer_seance_ouverte(navigateur, site, hygiene_e2e) -> str:
    """Contexte « formateur » (bureau, `http://localhost`) : formation, demi-journée ouverte, deux candidats.

    Renvoie l'URL du QR code lue sur la page QR (celle que le téléphone ouvre). Le contexte est refermé.
    """
    contexte = navigateur.new_context(locale="fr-FR", viewport={"width": 1280, "height": 720})
    page = contexte.new_page()
    try:
        hygiene_e2e.append(connecter_en_mode_normal(page, site))
        debut, fin, creneau, heure = heure_de_seance()
        creer_formation(page, site, "Formation réseau local", debut, fin)
        ajouter_demi_journee(page, debut, creneau, heure)
        ajouter_candidat(page, "DUPONT", "Marie")
        ajouter_candidat(page, "MARTIN", "Paul")
        page.get_by_role("link", name="QR code").click()
        page.wait_for_url(re.compile(r"/qr$"))
        return page.locator(".qr-url").inner_text().strip()
    finally:
        contexte.close()


@pytest.fixture
def telephone(chromium_reseau, _playwright):
    """Fabrique `ouvrir(viewport=None)` : contexte Pixel 7 (mobile, tactile), aucun cookie au départ."""
    ouverts = []

    def ouvrir(viewport=None):
        appareil = dict(_playwright.devices["Pixel 7"])
        if viewport is not None:
            appareil["viewport"] = viewport
        contexte = chromium_reseau.new_context(**appareil, locale="fr-FR")
        ouverts.append(contexte)
        assert contexte.cookies() == []
        page = contexte.new_page()
        return contexte, page, Observateur(page)

    yield ouvrir
    for contexte in ouverts:
        contexte.close()


def tracer_au_doigt(contexte, page, points_relatifs, selecteur="#zone-signature"):
    """Vrai tracé tactile : CDP `Input.dispatchTouchEvent` (touchStart, touchMove…, touchEnd).

    `points_relatifs` : positions (0..1, 0..1) dans le canvas. Le navigateur émet des Pointer Events de type
    « touch », ce que `signature.js` écoute. Les segments sont découpés en petits pas espacés de 8 ms, comme un
    doigt : des sauts instantanés de plusieurs dizaines de pixels sont pris pour un « fling » par Chromium, qui
    supprimerait alors le clic du toucher suivant (artefact d'émulation, sans rapport avec l'application).
    """
    page.locator(selecteur).scroll_into_view_if_needed()
    boite = page.locator(selecteur).bounding_box()
    sommets = [(boite["x"] + fx * boite["width"], boite["y"] + fy * boite["height"]) for fx, fy in points_relatifs]
    points = [sommets[0]]
    for (x0, y0), (x1, y1) in zip(sommets, sommets[1:]):
        pas = max(1, int(max(abs(x1 - x0), abs(y1 - y0)) // 4))
        points += [(x0 + (x1 - x0) * i / pas, y0 + (y1 - y0) * i / pas) for i in range(1, pas + 1)]
    cdp = contexte.new_cdp_session(page)
    cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": points[0][0], "y": points[0][1]}]})
    for x, y in points[1:]:
        page.wait_for_timeout(8)
        cdp.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [{"x": x, "y": y}]})
    page.wait_for_timeout(8)
    cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
    cdp.detach()
    page.wait_for_timeout(400)  # fin de l'élan éventuel avant le toucher suivant


GRAND_TRACE = [(0.1, 0.5), (0.25, 0.2), (0.4, 0.8), (0.55, 0.25), (0.7, 0.75), (0.9, 0.4)]
TRACE_MINUSCULE = [(0.5, 0.5), (0.505, 0.5)]  # quelques pixels : sous le seuil d'encre du serveur


def libelles_de_la_liste(page) -> list[str]:
    return page.locator("a.libelle-public").all_inner_texts()


def emargements_en_base(site):
    base = base_du_site(site)
    try:
        return base.execute(
            "SELECT c.nom, e.mode, e.signature_png FROM emargements e JOIN candidats c ON c.id = e.candidat_id "
            "ORDER BY e.id"
        ).fetchall()
    finally:
        base.close()


# --- 1. parcours nominal ------------------------------------------------------------------------


def test_parcours_candidat_sur_telephone_en_http_hors_contexte_sur(site_reseau_local, chromium_reseau, telephone, hygiene_e2e):
    site = site_reseau_local
    url_qr = preparer_seance_ouverte(chromium_reseau, site, hygiene_e2e)
    assert url_qr.startswith(f"{site.origine_reseau}/e/") and MOTIF_URL_QR.search(url_qr), url_qr
    jeton = url_qr.rsplit("/", 1)[1]

    contexte, page, observateur = telephone()
    page.goto(url_qr)
    # Origine et contexte : la preuve que le test voit bien un téléphone en « http » non sûr.
    assert page.evaluate("window.isSecureContext") is False
    assert page.evaluate("location.origin") == site.origine_reseau
    assert page.evaluate("'ontouchstart' in window || navigator.maxTouchPoints > 0") is True
    assert libelles_de_la_liste(page) == ["DUPONT M.", "MARTIN P."]
    assert "Marie" not in page.content() and "Paul" not in page.content()  # jamais le prénom complet

    # Premier candidat : le bouton est désactivé tant que rien n'est tracé, puis tracé tactile et validation.
    page.get_by_role("link", name="DUPONT M.").click()
    expect(page.get_by_role("heading", name="Vous signez pour : DUPONT M.")).to_be_visible()
    valider = page.get_by_role("button", name="Valider ma signature")
    expect(valider).to_be_disabled()
    tracer_au_doigt(contexte, page, GRAND_TRACE)
    expect(valider).to_be_enabled()
    page_signature = page.url
    valider.tap()
    expect(page.get_by_text("Votre émargement est enregistré.")).to_be_visible()
    assert page.url == f"{url_qr}/confirmation"

    # `Origin` réellement envoyé par le navigateur sur le POST de signature : exactement l'origine réseau.
    (post,) = observateur.posts()
    assert post.url == page_signature
    assert post.all_headers()["origin"] == site.origine_reseau
    assert post.all_headers().get("referer", "").startswith(site.origine_reseau + "/")
    assert [r[2] for r in observateur.reponses if r[0] == "POST" and r[1] == post.url] == [303]

    # En base : une ligne `qr`, PNG 600 x 200 en niveaux de gris avec alpha (`LA`), jamais renvoyé au téléphone.
    (ligne,) = emargements_en_base(site)
    assert (ligne[0], ligne[1]) == ("DUPONT", "qr")
    image = Image.open(BytesIO(ligne[2]))
    assert (image.size, image.mode) == ((600, 200), "LA")
    assert image.getchannel("A").getextrema()[1] > 0  # il y a bien de l'encre

    # Retour arrière depuis la confirmation : la page de signature n'est jamais rejouée (409, sans canvas).
    page.go_back()
    expect(page.get_by_text("Un émargement est déjà enregistré pour ce nom.")).to_be_visible()
    assert page.locator("canvas").count() == 0
    assert page.get_by_role("button", name="Valider ma signature").count() == 0
    assert [r[2] for r in observateur.reponses if r[1] == page_signature and r[0] == "GET"][-1] == 409
    page.get_by_role("link", name="Retour à la liste").click()
    expect(page.get_by_role("heading", name="Choisissez votre nom")).to_be_visible()

    # Même téléphone, même nom : « déjà émargé » (sans canvas), et rien de plus en base.
    page.get_by_role("link", name="DUPONT M.").click()
    expect(page.get_by_text("Un émargement est déjà enregistré pour ce nom.")).to_be_visible()
    assert page.locator("canvas").count() == 0
    assert len(emargements_en_base(site)) == 1
    page.get_by_role("link", name="Retour à la liste").click()

    # Second candidat : un tracé minuscule est refusé avec un message compréhensible, rien n'est enregistré.
    page.get_by_role("link", name="MARTIN P.").click()
    expect(page.get_by_role("button", name="Valider ma signature")).to_be_disabled()
    tracer_au_doigt(contexte, page, TRACE_MINUSCULE)
    page.get_by_role("button", name="Valider ma signature").tap()
    expect(page.get_by_role("alert")).to_contain_text("La signature est vide.")
    assert len(emargements_en_base(site)) == 1
    # Le candidat peut recommencer sur la même page : vrai tracé, validation, confirmation.
    tracer_au_doigt(contexte, page, GRAND_TRACE)
    page.get_by_role("button", name="Valider ma signature").tap()
    expect(page.get_by_text("Votre émargement est enregistré.")).to_be_visible()
    assert [(n, m) for n, m, _ in emargements_en_base(site)] == [("DUPONT", "qr"), ("MARTIN", "qr")]

    # Bilan : aucun cookie (ni via l'API, ni côté page), tous les POST avec l'Origin exact, aucune erreur.
    assert contexte.cookies() == []
    assert page.evaluate("document.cookie") == ""
    assert {r.all_headers()["origin"] for r in observateur.posts()} == {site.origine_reseau}
    assert len(observateur.posts()) == 3  # signature, signature vide, signature
    assert jeton in post.url
    observateur.verifier_propre(site.origine_reseau)


def test_page_de_signature_a_360_x_640(site_reseau_local, chromium_reseau, telephone, hygiene_e2e):
    """Petit téléphone : canvas entièrement visible, aucun défilement horizontal, cibles tactiles >= 44 px."""
    site = site_reseau_local
    url_qr = preparer_seance_ouverte(chromium_reseau, site, hygiene_e2e)
    _, page, observateur = telephone({"width": 360, "height": 640})
    page.goto(url_qr)
    page.get_by_role("link", name="DUPONT M.").click()
    expect(page.get_by_role("button", name="Valider ma signature")).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth") <= 360
    boite = page.locator("#zone-signature").bounding_box()
    assert boite["x"] >= 0 and boite["x"] + boite["width"] <= 360, boite
    assert boite["y"] >= 0 and boite["y"] + boite["height"] <= 640, boite
    for nom in ("Valider ma signature", "Effacer"):
        cadre = page.get_by_role("button", name=nom).bounding_box()
        assert cadre["height"] >= 44 - 0.5, (nom, cadre)
        assert cadre["x"] >= 0 and cadre["x"] + cadre["width"] <= 360, (nom, cadre)
    page.goto(url_qr)  # liste : cibles tactiles des noms
    for lien in page.locator("a.libelle-public").all():
        assert lien.bounding_box()["height"] >= 44 - 0.5
    assert page.evaluate("document.documentElement.scrollWidth") <= 360
    observateur.verifier_propre(site.origine_reseau)


# --- 2. contre-épreuve Origin -----------------------------------------------------------------------


@pytest.mark.parametrize("site_reseau_local", ["divergent"], indirect=True)
def test_contre_epreuve_url_publique_differente_le_post_du_telephone_est_refuse(
    site_reseau_local, chromium_reseau, telephone, hygiene_e2e
):
    """`url_publique` = localhost alors que le téléphone utilise `http://<A>:<port>` : le POST est refusé (403).

    Prouve que le contrôle `Origin` accepte le téléphone du nominal *parce que* `url_publique` correspond.
    """
    site = site_reseau_local
    assert site.url_publique == site.origine and site.origine_reseau != site.origine
    # Le QR code est lu sur la page du formateur, qui affiche `url_publique` (localhost) : on y reprend le
    # jeton, mais le téléphone ouvre le même chemin par l'adresse réseau.
    url_affichee = preparer_seance_ouverte(chromium_reseau, site, hygiene_e2e)
    assert url_affichee.startswith(site.origine + "/e/")
    url_telephone = site.origine_reseau + url_affichee[len(site.origine):]

    contexte, page, observateur = telephone()
    page.goto(url_telephone)  # un GET n'est pas soumis au contrôle Origin : la liste s'affiche
    assert page.evaluate("window.isSecureContext") is False
    assert page.evaluate("location.origin") == site.origine_reseau
    page.get_by_role("link", name="DUPONT M.").click()
    tracer_au_doigt(contexte, page, GRAND_TRACE)
    with page.expect_response(lambda r: r.request.method == "POST") as info:
        page.get_by_role("button", name="Valider ma signature").tap()
    assert info.value.status == 403
    assert info.value.request.all_headers()["origin"] == site.origine_reseau
    expect(page.get_by_role("heading", name="Erreur 403")).to_be_visible()  # la navigation vers la page d'erreur est finie
    expect(page.get_by_text("prévenez le formateur")).to_be_visible()
    assert emargements_en_base(site) == []
    assert "Votre émargement est enregistré" not in page.content()
    assert contexte.cookies() == []
