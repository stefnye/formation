"""Passe en navigateur réel de clôture de l'étape 4 (tâche T6, `docs/conception.md` 12.4).

Page « Accès refusé » sur téléphone (feuille de style appliquée, pas de défilement horizontal), mention
d'information des candidats sur les listes publique et kiosque, règle Q21 (créneau / heure) par le formulaire de
la route 13, page de changement du mot de passe (autocomplete, inaccessible en kiosque). Vrai serveur uvicorn,
Chromium, données fictives, secrets aléatoires (fixtures `site` et `site_reseau_local`, donc `hygiene_e2e`).
"""

from __future__ import annotations

import re

import pytest

pytest.importorskip("playwright.sync_api", reason="Playwright n'est pas installé (extra « navigateur »)")

from playwright.sync_api import expect  # noqa: E402

from tests.e2e.conftest import connecter_en_mode_normal  # noqa: E402
from tests.e2e.test_emargement_navigateur import (  # noqa: E402,F401  (fixtures importées : `telephone`)
    GRAND_TRACE,
    heure_de_seance,
    preparer_seance_ouverte,
    telephone,
    tracer_au_doigt,
)
from tests.e2e.test_gestion_formations_navigateur import (  # noqa: E402,F401  (fixtures : `formateur`, `suivi`)
    Suivi,
    ajouter_candidat,
    ajouter_demi_journee,
    base_du_site,
    creer_formation,
    formateur,
    suivi,
)

pytestmark = pytest.mark.navigateur

KIOSQUE = "/formateur/kiosque"

# Texte exact de la mention (docs/conception.md 12.4, H8), recopié ici : le test ne lit pas le gabarit.
MENTION = (
    "Vos données personnelles : votre formateur, responsable du traitement, enregistre votre nom, votre prénom, "
    "votre signature, la date et l'heure de signature, votre présence et le mode d'émargement (QR code ou "
    "signature assistée). Ces éléments servent uniquement à justifier votre présence à la formation, y compris, "
    "le cas échéant, auprès de son financeur. Ils sont conservés 5 ans après la fin de la formation, puis "
    "supprimés. Pour demander à y accéder, à les faire rectifier ou effacer, ou à en limiter l'usage, "
    "adressez-vous au formateur. Vous pouvez aussi adresser une réclamation à la CNIL (cnil.fr)."
)


class Observateur:
    """Requêtes, réponses, console et erreurs de page d'un onglet."""

    def __init__(self, page):
        self.reponses = []
        self.console = []
        self.erreurs_page = []
        page.on("response", lambda r: self.reponses.append((r.request.method, r.url, r.status)))
        page.on("console", lambda m: self.console.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: self.erreurs_page.append(str(e)))

    def erreurs_csp(self):
        return [m for m in self.console if "Content Security Policy" in m or "Refused" in m]


def verifier_mention(page, largeur_max=None):
    """Le texte exact de la mention est présent, entier, sans lien, et visible (rien de coupé ni de débordant)."""
    mentions = page.locator("p.information")
    assert mentions.count() == 1
    mention = mentions.first
    mention.scroll_into_view_if_needed()
    expect(mention).to_be_visible()
    assert re.sub(r"\s+", " ", mention.inner_text()).strip() == MENTION
    assert mention.locator("a").count() == 0
    boite = mention.bounding_box()
    assert boite["height"] > 0 and boite["x"] >= 0
    geometrie = mention.evaluate(
        "e => ({sw: e.scrollWidth, cw: e.clientWidth, sh: e.scrollHeight, ch: e.clientHeight,"
        " vw: document.documentElement.clientWidth, dw: document.documentElement.scrollWidth,"
        " ov: getComputedStyle(e).overflow, fs: parseFloat(getComputedStyle(e).fontSize)})"
    )
    assert geometrie["sw"] <= geometrie["cw"] + 1 and geometrie["sh"] <= geometrie["ch"] + 1, geometrie
    assert boite["x"] + boite["width"] <= geometrie["vw"] + 1, (boite, geometrie)
    assert geometrie["dw"] <= geometrie["vw"], geometrie  # aucun défilement horizontal de la page
    assert geometrie["fs"] >= 12, geometrie  # lisible


# --- 1. page « Accès refusé » sur téléphone ---------------------------------------------------------


@pytest.mark.parametrize("site_reseau_local", ["divergent"], indirect=True)
@pytest.mark.parametrize("viewport", [None, {"width": 360, "height": 640}], ids=["pixel7", "360x640"])
def test_page_acces_refuse_sur_telephone_feuille_de_style_appliquee_sans_defilement_horizontal(
    site_reseau_local, chromium_reseau, telephone, hygiene_e2e, viewport
):
    """`url_publique` différente de l'adresse ouverte : le POST est refusé par le middleware (403)."""
    site = site_reseau_local
    url_affichee = preparer_seance_ouverte(chromium_reseau, site, hygiene_e2e)
    contexte, page, _ = telephone(viewport)
    suivi_page = Observateur(page)
    page.goto(site.origine_reseau + url_affichee[len(site.origine):])
    page.get_by_role("link", name="DUPONT M.").click()
    tracer_au_doigt(contexte, page, GRAND_TRACE)
    with page.expect_response(lambda r: r.request.method == "POST") as info:
        page.get_by_role("button", name="Valider ma signature").tap()
    assert info.value.status == 403
    expect(page.get_by_role("heading", name="Erreur 403")).to_be_visible()
    expect(page.get_by_text("Si le problème persiste, prévenez le formateur.")).to_be_visible()

    # La feuille de style est chargée (200 ou 304 : revalidation légitime) et appliquée : la désactiver change l'apparence.
    feuilles = [r for r in suivi_page.reponses if r[1].endswith("/static/css/style.css")]
    assert feuilles and all(statut in (200, 304) for _, _, statut in feuilles), feuilles
    assert page.evaluate("document.styleSheets.length") >= 1
    avec = page.evaluate(
        "() => { const s = getComputedStyle(document.body), h = getComputedStyle(document.querySelector('h1'));"
        " return [s.fontFamily, s.backgroundColor, s.color, h.fontSize, h.color].join('|'); }"
    )
    page.evaluate("[...document.styleSheets].forEach(s => { s.disabled = true; })")
    sans = page.evaluate(
        "() => { const s = getComputedStyle(document.body), h = getComputedStyle(document.querySelector('h1'));"
        " return [s.fontFamily, s.backgroundColor, s.color, h.fontSize, h.color].join('|'); }"
    )
    assert avec != sans, "la feuille de style n'a aucun effet sur la page 403"
    page.evaluate("[...document.styleSheets].forEach(s => { s.disabled = false; })")

    # Balise viewport : la page n'est pas rendue en 980 px zoomée ; texte lisible, aucun défilement horizontal.
    largeur = viewport["width"] if viewport else page.evaluate("window.innerWidth")
    assert page.evaluate("document.documentElement.clientWidth") == largeur
    assert page.evaluate("document.documentElement.scrollWidth") <= largeur
    assert page.evaluate("document.body.scrollWidth") <= largeur
    assert page.evaluate("parseFloat(getComputedStyle(document.querySelector('p')).fontSize)") >= 14
    assert suivi_page.erreurs_csp() == []
    assert suivi_page.erreurs_page == []
    assert contexte.cookies() == []


# --- 2. mention d'information -----------------------------------------------------------------------


@pytest.mark.parametrize("viewport", [None, {"width": 360, "height": 640}], ids=["pixel7", "360x640"])
def test_mention_visible_en_entier_sur_la_liste_publique(
    site_reseau_local, chromium_reseau, telephone, hygiene_e2e, viewport
):
    site = site_reseau_local
    url_qr = preparer_seance_ouverte(chromium_reseau, site, hygiene_e2e)
    _, page, _ = telephone(viewport)
    suivi_page = Observateur(page)
    page.goto(url_qr)
    expect(page.get_by_role("link", name="DUPONT M.")).to_be_visible()
    verifier_mention(page)
    assert suivi_page.erreurs_csp() == [] and suivi_page.erreurs_page == []


def test_mention_visible_en_entier_sur_la_liste_du_kiosque(chromium, site, hygiene_e2e):
    contexte = chromium.new_context(locale="fr-FR", viewport={"width": 1280, "height": 720})
    page = contexte.new_page()
    try:
        hygiene_e2e.append(connecter_en_mode_normal(page, site))
        debut, fin, creneau, heure = heure_de_seance()
        creer_formation(page, site, "Formation clôture", debut, fin)
        ajouter_demi_journee(page, debut, creneau, heure)
        ajouter_candidat(page, "DUPONT", "Marie")
        page.get_by_role("link", name="Détail").click()
        page.wait_for_url(re.compile(r"/formateur/demi-journees/\d+$"))
        page.get_by_role("button", name="Signature assistée").click()
        page.wait_for_url(f"{site.origine}{KIOSQUE}")
        expect(page.get_by_role("link", name="DUPONT M.")).to_be_visible()
        verifier_mention(page)
        # Liens du kiosque : aucun ne sort du kiosque (la mention n'ajoute aucun lien, M21).
        liens = page.eval_on_selector_all("a[href]", "els => els.map(e => e.getAttribute('href'))")
        assert all(lien.startswith(KIOSQUE) for lien in liens), liens
    finally:
        contexte.close()


# --- 3. règle Q21 par le formulaire de la route 13 ---------------------------------------------------

MESSAGE_MATIN = "Heure de début : Le matin doit commencer avant 13:00."
MESSAGE_APRES_MIDI = "Heure de début : L'après-midi doit commencer à 12:00 ou plus tard."


def _lignes(site):
    base = base_du_site(site)
    try:
        return base.execute("SELECT date, creneau, heure_debut FROM demi_journees ORDER BY date, creneau").fetchall()
    finally:
        base.close()


def _saisir(page, creneau, heure):
    page.get_by_label("Date", exact=True).fill("2027-03-15")
    page.get_by_label("Créneau").select_option(creneau)
    page.get_by_label("Heure de début").fill(heure)
    page.get_by_role("button", name="Ajouter", exact=True).first.click()


def test_q21_route_13_par_le_formulaire_bornes_exactes(formateur, site):
    page = formateur
    creer_formation(page, site)
    formation = page.url

    # Refus : matin à 13:00 et après-midi à 11:59, message exact, rien d'écrit.
    for creneau, heure, message in (("matin", "13:00", MESSAGE_MATIN), ("apres_midi", "11:59", MESSAGE_APRES_MIDI)):
        with page.expect_response(lambda r: r.request.method == "POST") as info:
            _saisir(page, creneau, heure)
        assert info.value.status == 400, (creneau, heure)
        expect(page.get_by_role("alert")).to_have_text(message)
        assert _lignes(site) == [], (creneau, heure)
        page.goto(formation)

    # Acceptation : matin à 12:59 et après-midi à 12:00.
    for creneau, heure in (("matin", "12:59"), ("apres_midi", "12:00")):
        with page.expect_response(lambda r: r.request.method == "POST") as info:
            _saisir(page, creneau, heure)
        assert info.value.status in (200, 303)
        assert page.get_by_role("alert").count() == 0, (creneau, heure)
        page.goto(formation)
    assert sorted(_lignes(site)) == [("2027-03-15", "apres_midi", "12:00"), ("2027-03-15", "matin", "12:59")]


# --- 4. page de changement du mot de passe -----------------------------------------------------------


def test_page_mot_de_passe_autocomplete_et_inaccessible_en_kiosque(chromium, site, hygiene_e2e):
    contexte = chromium.new_context(locale="fr-FR", viewport={"width": 1280, "height": 720})
    page = contexte.new_page()
    try:
        hygiene_e2e.append(connecter_en_mode_normal(page, site))
        page.goto(f"{site.origine}/formateur/mot-de-passe")
        assert page.url == f"{site.origine}/formateur/mot-de-passe"
        champs = {
            "Mot de passe actuel": "current-password",
            "Nouveau mot de passe": "new-password",
            "Confirmation du nouveau mot de passe": "new-password",
        }
        assert page.locator("input[type=password]").count() == 3
        for libelle, valeur in champs.items():
            champ = page.get_by_label(libelle, exact=False).first
            assert champ.get_attribute("type") == "password", libelle
            assert champ.get_attribute("autocomplete") == valeur, libelle

        # Kiosque : la page n'est plus accessible, aucun champ de mot de passe n'est servi.
        debut, fin, creneau, heure = heure_de_seance()
        creer_formation(page, site, "Formation mot de passe", debut, fin)
        ajouter_demi_journee(page, debut, creneau, heure)
        ajouter_candidat(page, "DUPONT", "Marie")
        page.get_by_role("link", name="Détail").click()
        page.wait_for_url(re.compile(r"/formateur/demi-journees/\d+$"))
        page.get_by_role("button", name="Signature assistée").click()
        page.wait_for_url(f"{site.origine}{KIOSQUE}")
        page.goto(f"{site.origine}/formateur/mot-de-passe")
        assert page.url == f"{site.origine}{KIOSQUE}"
        assert page.locator("input[type=password]").count() == 0
        assert "Changer mon mot de passe" not in page.content()
    finally:
        contexte.close()
