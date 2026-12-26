"""Évaluation de la formation en navigateur réel, contre un vrai serveur uvicorn (tâche T13, docs/evaluation.md 16.8).

Ce que le client de test de FastAPI ne voit pas : le rendu à 320 px sur un téléphone, le script du bouton
« Effacer », les téléchargements interprétés par le navigateur (`Content-Disposition`), la page expirée
renvoyée par un vrai formulaire, le mode kiosque. Les adresses candidates sont lues sur la page du QR,
jamais construites. La formation couvre le jour réel (le serveur emploie l'heure réelle) ; l'état « après
le dernier jour » n'est pas testé ici. Données fictives, secrets aléatoires.

Les variantes WebKit et Firefox se sautent si le moteur ne se lance pas (jamais comptées vertes).
"""

from __future__ import annotations

import re
from datetime import timedelta
from pathlib import Path

import pytest

pytest.importorskip("playwright.sync_api", reason="Playwright n'est pas installé (extra « navigateur »)")

from playwright.sync_api import expect

from app.securite import csrf
from tests.e2e.conftest import connecter_en_mode_normal
from tests.e2e.test_emargement_navigateur import heure_de_seance
from tests.e2e.test_gestion_formations_navigateur import (
    ajouter_candidat,
    ajouter_demi_journee,
    creer_formation,
    id_dans_url,
)

pytestmark = pytest.mark.navigateur

MOTEURS = ["chromium", "webkit", "firefox"]
KIOSQUE = "/formateur/kiosque"
MENTION = "Ce questionnaire est facultatif."
FERMEE = "L'évaluation est fermée. Adressez-vous au formateur."
MERCI = "Merci, votre réponse est enregistrée. Vous pouvez fermer cette page."
DEJA = "Vous avez déjà répondu à cette évaluation"
PAGE_EXPIREE = "La page a expiré : vos réponses sont conservées, renvoyez le formulaire."
CONFIRMER_CLOTURE = "Cochez la case pour confirmer la clôture."
CONFIRMER_SUPPRESSION = "Cochez la case pour confirmer la suppression."
# Textes libres saisis par les parcours : jamais attendus dans un journal (ajoutés à `hygiene_e2e`).
TEXTE_REMARQUE = "Remarque-fictive-evaluation-e2e"
TEXTE_PRECISION = "Precision-fictive-evaluation-e2e"
TAILLE_TELEPHONE = {"width": 320, "height": 640}


# --- aides --------------------------------------------------------------------------------------


@pytest.fixture
def contextes(chromium):
    """Fabrique de contextes (refermés à la fin). La console de chaque page est relevée dans `page.console`."""
    ouverts = []

    def ouvrir(navigateur=None, **options):
        contexte = (navigateur or chromium).new_context(locale="fr-FR", **options)
        ouverts.append(contexte)
        page = contexte.new_page()
        page.console = []
        page.erreurs = []
        page.on("console", lambda m, p=page: p.console.append(m.text))
        page.on("pageerror", lambda e, p=page: p.erreurs.append(str(e)))
        return page

    yield ouvrir
    for contexte in ouverts:
        contexte.close()


def sans_erreur_csp(*pages):
    for page in pages:
        assert [m for m in page.console if "Content Security Policy" in m] == []
        assert page.erreurs == []


def preparer(page, site, hygiene_e2e, demi_journee=False) -> int:
    """Formateur connecté, formation couvrant aujourd'hui, deux candidats. Renvoie l'identifiant de formation."""
    hygiene_e2e.extend([TEXTE_REMARQUE, TEXTE_PRECISION])
    hygiene_e2e.append(connecter_en_mode_normal(page, site))
    debut, fin, creneau, heure = heure_de_seance()
    creer_formation(page, site, "Formation évaluation", debut, fin)
    formation_id = id_dans_url(page, r"/formations/(\d+)$")
    if demi_journee:
        ajouter_demi_journee(page, debut, creneau, heure)
    ajouter_candidat(page, "DUPONT", "Marie")
    ajouter_candidat(page, "MARTIN", "Paul")
    return formation_id


def page_evaluation(page, site, formation_id):
    """Par le lien « Évaluation » de la page de la formation."""
    page.goto(f"{site.origine}/formateur/formations/{formation_id}")
    page.get_by_role("link", name="Évaluation", exact=True).click()
    page.wait_for_url(f"{site.origine}/formateur/formations/{formation_id}/evaluation")


def bouton(page, nom):
    return page.get_by_role("button", name=nom, exact=True)


def cliquer(page, nom):
    """Bouton d'un formulaire : attend la page servie en retour."""
    with page.expect_navigation():
        bouton(page, nom).click()


def etat(page, attendu):
    expect(page.locator("main > p > strong").first).to_have_text(f"État : {attendu}")


def adresse_du_qr(page, site) -> str:
    """Adresse en clair de la page du QR (celle qu'un candidat peut saisir)."""
    page.get_by_role("link", name="Afficher le QR code").click()
    page.wait_for_url(re.compile(r"/evaluation/qr$"))
    adresse = page.locator(".qr-url").inner_text().strip()
    assert re.fullmatch(re.escape(site.origine) + r"/ev/[A-Za-z0-9_-]{43}", adresse), adresse
    page.go_back()
    page.wait_for_url(re.compile(r"/evaluation$"))
    return adresse


def ouvrir_evaluation(page, site, formation_id) -> str:
    page_evaluation(page, site, formation_id)
    etat(page, "Non ouverte")
    cliquer(page, "Ouvrir l'évaluation")
    etat(page, "Ouverte")
    return adresse_du_qr(page, site)


def groupe(page, debut_de_legende):
    return page.locator("fieldset.question").filter(
        has=page.locator("legend", has_text=re.compile("^" + re.escape(debut_de_legende)))
    )


def cocher(page, champ, valeur):
    page.locator(f"input[name='{champ}'][value='{valeur}']").check()


def coches(page) -> dict[str, str]:
    return page.evaluate(
        "() => Object.fromEntries([...document.querySelectorAll('input[type=radio]:checked')]"
        ".map(e => [e.name, e.value]))"
    )


def choisir_nom(page, nom):
    page.get_by_role("radio", name=nom).check()


def envoyer(page):
    cliquer(page, "Envoyer ma réponse")


def repondre(page, adresse, nom, remarque=None, satisfaction="4"):
    page.goto(adresse)
    choisir_nom(page, nom)
    cocher(page, "satisfaction", satisfaction)
    if remarque:
        page.locator("textarea[name=remarques]").fill(remarque)
    envoyer(page)
    expect(page.get_by_text(MERCI)).to_be_visible()


def clore(page):
    page.get_by_label("Je confirme la clôture définitive").check()
    cliquer(page, "Clore et voir les résultats")
    etat(page, "Close")


def verifier_320(page, ou):
    """Critère du §9.6 : aucun défilement horizontal à 320 px."""
    assert page.viewport_size["width"] == 320
    largeur = page.evaluate("document.documentElement.scrollWidth")
    assert largeur <= 320, f"{ou} : défilement horizontal, scrollWidth = {largeur}"


def verifier_cibles_de_l_echelle(page):
    libelles = page.locator(".echelle label")
    assert libelles.count() == 2 + 5 * 8 + 6 * 3  # Oui/Non, satisfaction et A à G, H à J avec « Sans objet »
    for i in range(libelles.count()):
        boite = libelles.nth(i).bounding_box()
        assert boite["width"] >= 44 and boite["height"] >= 44, (libelles.nth(i).inner_text(), boite)
        assert boite["x"] >= 0 and boite["x"] + boite["width"] <= 320.5, (libelles.nth(i).inner_text(), boite)


# --- 1. téléphone de 320 px ----------------------------------------------------------------------


@pytest.fixture(params=MOTEURS)
def moteur(request, _playwright):
    nom = request.param
    try:
        navigateur = getattr(_playwright, nom).launch()
    except Exception as erreur:  # noqa: BLE001 - navigateur absent ou non lançable : test sauté, jamais compté vert
        pytest.skip(f"NON VÉRIFIÉ : {nom} indisponible ({type(erreur).__name__})")
    yield nom, navigateur
    navigateur.close()


def test_telephone_320px_ouverture_reponse_deja_repondu_puis_resultats(site, moteur, contextes, hygiene_e2e):
    nom_moteur, navigateur = moteur
    options = {"viewport": TAILLE_TELEPHONE, "has_touch": True}
    if nom_moteur != "firefox":  # Firefox ne connaît pas `is_mobile`
        options["is_mobile"] = True
    formateur = contextes(navigateur, **options)
    formation_id = preparer(formateur, site, hygiene_e2e)
    adresse = ouvrir_evaluation(formateur, site, formation_id)

    candidat = contextes(navigateur, **options)
    reponse = candidat.goto(adresse)
    assert reponse.status == 200
    # Mention d'information en tête : visible et au-dessus du formulaire.
    mention = candidat.locator("p.information").first
    expect(mention).to_contain_text(MENTION)
    assert mention.bounding_box()["y"] < candidat.locator("form.questionnaire").bounding_box()["y"]
    verifier_320(candidat, "questionnaire")
    verifier_cibles_de_l_echelle(candidat)

    candidat.get_by_role("radio", name="DUPONT M.").tap()
    for champ, valeur in (("suite", "oui"), ("satisfaction", "5"), ("note_a", "4"), ("note_h", "0")):
        candidat.locator(f"input[name='{champ}'][value='{valeur}']").tap()
    candidat.locator("textarea[name=suite_precision]").fill(TEXTE_PRECISION)
    candidat.locator("textarea[name=remarques]").fill(TEXTE_REMARQUE + " : une remarque de plusieurs mots." * 5)
    with candidat.expect_navigation():
        bouton(candidat, "Envoyer ma réponse").tap()
    expect(candidat.get_by_text(MERCI)).to_be_visible()
    assert candidat.url == f"{adresse}/merci"
    verifier_320(candidat, "merci")

    # Nouvelle visite et nouvel envoi avec le même nom.
    candidat.goto(adresse)
    assert coches(candidat) == {}
    choisir_nom(candidat, "DUPONT M.")
    cocher(candidat, "satisfaction", "1")
    with candidat.expect_navigation() as info:
        bouton(candidat, "Envoyer ma réponse").tap()
    assert info.value.status == 409
    expect(candidat.get_by_role("alert")).to_contain_text(DEJA)
    verifier_320(candidat, "déjà répondu")

    # Synthèse et fiche (page 49 close) sur le même téléphone de 320 px.
    page_evaluation(formateur, site, formation_id)
    expect(formateur.get_by_text("Réponses reçues : 1")).to_be_visible()
    clore(formateur)
    expect(formateur.get_by_role("heading", name="Synthèse")).to_be_visible()
    expect(formateur.locator(".fiche-reponse")).to_have_count(1)
    expect(formateur.locator(".fiche-reponse")).to_contain_text(TEXTE_REMARQUE)
    verifier_320(formateur, "synthèse et fiche")
    sans_erreur_csp(candidat, formateur)


@pytest.mark.xfail(
    strict=True,
    reason="Défaut T13 ouvert : les textes libres de la synthèse (`ul`/`li` de la page « Évaluation » close) ne "
    "passent pas à la ligne ; une adresse web écrite en remarque élargit la page à 320 px",
)
def test_synthese_320px_avec_une_adresse_web_en_remarque(site, contextes, hygiene_e2e):
    options = {"viewport": TAILLE_TELEPHONE, "has_touch": True, "is_mobile": True}
    formateur = contextes(**options)
    formation_id = preparer(formateur, site, hygiene_e2e)
    adresse = ouvrir_evaluation(formateur, site, formation_id)
    remarque = "https://exemple.invalid/formation/support-de-cours-2027"
    hygiene_e2e.append(remarque)
    repondre(contextes(**options), adresse, "DUPONT M.", remarque)
    page_evaluation(formateur, site, formation_id)
    clore(formateur)
    expect(formateur.locator(".fiche-reponse")).to_contain_text(remarque)
    verifier_320(formateur, "synthèse et fiche")


# --- 2. page fermée ------------------------------------------------------------------------------


def verifier_fermee(page, adresse):
    reponse = page.goto(adresse)
    assert reponse.status == 403
    expect(page.get_by_text(FERMEE)).to_be_visible()
    assert page.locator("input, textarea, form, button").count() == 0
    contenu = page.content()
    assert "DUPONT" not in contenu and "MARTIN" not in contenu


def test_page_fermee_avant_le_premier_jour_et_pendant_une_suspension(site, contextes, hygiene_e2e):
    formateur = contextes()
    formation_id = preparer(formateur, site, hygiene_e2e)
    # Jamais ouverte : la page n'offre aucun QR code, donc aucune adresse à un candidat.
    page_evaluation(formateur, site, formation_id)
    etat(formateur, "Non ouverte")
    expect(formateur.get_by_role("link", name="Afficher le QR code")).to_have_count(0)
    cliquer(formateur, "Ouvrir l'évaluation")
    adresse = adresse_du_qr(formateur, site)

    candidat = contextes(viewport=TAILLE_TELEPHONE, has_touch=True, is_mobile=True)
    cliquer(formateur, "Suspendre")
    etat(formateur, "Suspendue")
    verifier_fermee(candidat, adresse)

    cliquer(formateur, "Reprendre")
    etat(formateur, "Ouverte")
    assert candidat.goto(adresse).status == 200
    expect(candidat.locator("form.questionnaire")).to_be_visible()
    expect(candidat.get_by_role("radio", name="DUPONT M.")).to_be_visible()

    # « Avant l'ouverture » avec une adresse déjà connue : formation reportée en entier (Q79).
    debut, fin, _, _ = heure_de_seance()
    plus_tard = [f"{int(j[:4]) + 1}{j[4:]}".replace("-02-29", "-03-01") for j in (debut, fin)]
    formateur.goto(f"{site.origine}/formateur/formations/{formation_id}/modifier")
    formateur.get_by_label("Date de début").fill(plus_tard[0])
    formateur.get_by_label("Date de fin").fill(plus_tard[1])
    cliquer(formateur, "Enregistrer")
    verifier_fermee(candidat, adresse)
    sans_erreur_csp(candidat, formateur)


# --- 3. page expirée -----------------------------------------------------------------------------


def test_page_expiree_reponses_conservees_puis_second_envoi_accepte(site, contextes, hygiene_e2e, monkeypatch):
    formateur = contextes()
    formation_id = preparer(formateur, site, hygiene_e2e)
    adresse = ouvrir_evaluation(formateur, site, formation_id)

    candidat = contextes(viewport=TAILLE_TELEPHONE, has_touch=True, is_mobile=True)
    # Le serveur tourne dans ce processus : le champ signé de la page chargée ne dure que 2 s.
    monkeypatch.setattr(csrf, "DUREE_CHAMP_EVALUATION", timedelta(seconds=2))
    candidat.goto(adresse)
    choisir_nom(candidat, "MARTIN P.")
    for champ, valeur in (("suite", "non"), ("satisfaction", "3"), ("note_b", "2"), ("note_j", "0")):
        cocher(candidat, champ, valeur)
    candidat.locator("textarea[name=suite_precision]").fill(TEXTE_PRECISION)
    candidat.locator("textarea[name=remarques]").fill(TEXTE_REMARQUE)
    avant = coches(candidat)
    assert len(avant) == 5
    candidat.wait_for_timeout(3000)
    monkeypatch.undo()  # la page réaffichée reçoit un champ de durée normale

    with candidat.expect_navigation() as info:
        bouton(candidat, "Envoyer ma réponse").click()
    assert info.value.status == 400
    expect(candidat.get_by_role("alert")).to_have_text(PAGE_EXPIREE)
    assert coches(candidat) == avant
    expect(candidat.locator("textarea[name=suite_precision]")).to_have_value(TEXTE_PRECISION)
    expect(candidat.locator("textarea[name=remarques]")).to_have_value(TEXTE_REMARQUE)

    envoyer(candidat)
    expect(candidat.get_by_text(MERCI)).to_be_visible()
    page_evaluation(formateur, site, formation_id)
    expect(formateur.get_by_text("Réponses reçues : 1")).to_be_visible()
    sans_erreur_csp(candidat, formateur)


# --- 4. « Effacer » ------------------------------------------------------------------------------


def sans_reponse(page, titre_de_question) -> str:
    """Nombre « Sans réponse » de la synthèse pour la question dont le titre `h4` commence ainsi."""
    tableau = page.locator(f"xpath=//h4[starts-with(normalize-space(), '{titre_de_question}')]/following::table[1]")
    return tableau.locator("tr").filter(has_text="Sans réponse").locator("td").nth(1).inner_text().strip()


def test_effacer_ne_vide_que_sa_question_puis_sans_reponse_en_synthese(site, contextes, hygiene_e2e):
    formateur = contextes()
    formation_id = preparer(formateur, site, hygiene_e2e)
    adresse = ouvrir_evaluation(formateur, site, formation_id)

    candidat = contextes(viewport=TAILLE_TELEPHONE, has_touch=True, is_mobile=True)
    candidat.goto(adresse)
    effacer = candidat.get_by_role("button", name="Effacer")
    expect(effacer).to_have_count(12)  # suite, satisfaction, A à J
    for i in range(12):
        boite = effacer.nth(i).bounding_box()
        assert boite["width"] >= 44 and boite["height"] >= 44, boite
    choisir_nom(candidat, "DUPONT M.")
    for champ, valeur in (("note_a", "2"), ("note_b", "4"), ("satisfaction", "5")):
        candidat.locator(f"input[name='{champ}'][value='{valeur}']").tap()
    candidat.locator("textarea[name=remarques]").fill(TEXTE_REMARQUE)
    nom_choisi = coches(candidat)["candidat"]

    groupe(candidat, "A. ").get_by_role("button", name="Effacer").tap()
    assert coches(candidat) == {"candidat": nom_choisi, "note_b": "4", "satisfaction": "5"}
    expect(candidat.locator("textarea[name=remarques]")).to_have_value(TEXTE_REMARQUE)
    assert candidat.url == adresse  # le bouton n'envoie rien

    envoyer(candidat)
    expect(candidat.get_by_text(MERCI)).to_be_visible()
    page_evaluation(formateur, site, formation_id)
    clore(formateur)
    assert sans_reponse(formateur, "A. ") == "1"
    assert sans_reponse(formateur, "B. ") == "0"
    sans_erreur_csp(candidat, formateur)


def test_sans_javascript_aucun_bouton_effacer_et_envoi_possible(site, contextes, hygiene_e2e):
    formateur = contextes()
    formation_id = preparer(formateur, site, hygiene_e2e)
    adresse = ouvrir_evaluation(formateur, site, formation_id)

    candidat = contextes(java_script_enabled=False, viewport=TAILLE_TELEPHONE, has_touch=True, is_mobile=True)
    candidat.goto(adresse)
    assert candidat.locator("button[data-effacer]").count() == 12
    assert [candidat.locator("button[data-effacer]").nth(i).is_visible() for i in range(12)] == [False] * 12
    choisir_nom(candidat, "DUPONT M.")
    cocher(candidat, "note_a", "3")
    envoyer(candidat)
    expect(candidat.get_by_text(MERCI)).to_be_visible()
    sans_erreur_csp(candidat, formateur)


# --- 5. parcours formateur -----------------------------------------------------------------------


def test_parcours_formateur_ouvrir_suspendre_reprendre_clore_supprimer(site, contextes, hygiene_e2e):
    formateur = contextes()
    formation_id = preparer(formateur, site, hygiene_e2e)
    adresse = ouvrir_evaluation(formateur, site, formation_id)
    cliquer(formateur, "Suspendre")
    etat(formateur, "Suspendue")
    expect(bouton(formateur, "Suspendre")).to_have_count(0)
    cliquer(formateur, "Reprendre")
    etat(formateur, "Ouverte")

    candidat = contextes(viewport=TAILLE_TELEPHONE, has_touch=True, is_mobile=True)
    repondre(candidat, adresse, "DUPONT M.", "Alpha " + TEXTE_REMARQUE, "4")
    repondre(candidat, adresse, "MARTIN P.", "Beta " + TEXTE_REMARQUE, "2")

    page_evaluation(formateur, site, formation_id)
    expect(formateur.get_by_text("Réponses reçues : 2")).to_be_visible()
    assert TEXTE_REMARQUE not in formateur.content()  # aucun contenu avant la clôture

    # Clôture sans la case : message, rien ne change.
    cliquer(formateur, "Clore et voir les résultats")
    expect(formateur.get_by_role("alert")).to_have_text(CONFIRMER_CLOTURE)
    etat(formateur, "Ouverte")
    assert TEXTE_REMARQUE not in formateur.content()
    assert candidat.goto(adresse).status == 200

    clore(formateur)
    expect(formateur.get_by_role("heading", name="Synthèse")).to_be_visible()
    fiches = formateur.locator(".fiche-reponse")
    expect(fiches).to_have_count(2)
    verifier_fermee(candidat, adresse)

    alpha = fiches.filter(has_text="Alpha " + TEXTE_REMARQUE)
    with formateur.expect_navigation():
        alpha.get_by_role("button", name="Supprimer cette réponse").click()
    expect(formateur.get_by_role("alert")).to_have_text(CONFIRMER_SUPPRESSION)
    expect(fiches).to_have_count(2)

    alpha.get_by_label("Je confirme la suppression de cette réponse").check()
    with formateur.expect_navigation():
        alpha.get_by_role("button", name="Supprimer cette réponse").click()
    expect(fiches).to_have_count(1)
    expect(fiches).to_contain_text("Beta " + TEXTE_REMARQUE)
    assert "Alpha " + TEXTE_REMARQUE not in formateur.content()
    etat(formateur, "Close")
    for nom in ("Reprendre", "Ouvrir l'évaluation", "Suspendre", "Clore et voir les résultats"):
        expect(bouton(formateur, nom)).to_have_count(0)
    sans_erreur_csp(candidat, formateur)


# --- 6. téléchargements --------------------------------------------------------------------------


def test_telechargements_pdf_et_csv_apres_cloture_seulement(site, contextes, hygiene_e2e):
    formateur = contextes(accept_downloads=True)
    formation_id = preparer(formateur, site, hygiene_e2e)
    adresse = ouvrir_evaluation(formateur, site, formation_id)
    candidat = contextes(viewport=TAILLE_TELEPHONE, has_touch=True, is_mobile=True)
    repondre(candidat, adresse, "DUPONT M.", TEXTE_REMARQUE)

    page_evaluation(formateur, site, formation_id)
    liens = formateur.get_by_role("link", name=re.compile("^Télécharger"))
    expect(liens).to_have_count(0)
    clore(formateur)
    expect(liens).to_have_count(2)

    reponses = []
    formateur.on("response", lambda r: reponses.append(r))
    url_avant = formateur.url
    for libelle, extension, debut in (("PDF", "pdf", b"%PDF-"), ("CSV", "csv", b"\xef\xbb\xbf")):
        nom = f"evaluation-formation-{formation_id}.{extension}"
        with formateur.expect_download() as info:
            formateur.get_by_role("link", name=f"Télécharger les résultats ({libelle})").click()
        telechargement = info.value
        assert telechargement.suggested_filename == nom
        assert telechargement.url == f"{site.origine}/formateur/formations/{formation_id}/evaluation.{extension}"
        contenu = Path(telechargement.path()).read_bytes()
        assert contenu.startswith(debut), contenu[:20]
        if extension == "csv":
            assert TEXTE_REMARQUE.encode() in contenu
        assert formateur.url == url_avant  # téléchargé, pas affiché
        # En-tête reçu par le navigateur : Chromium sans lecteur intégré téléchargerait même un PDF `inline`.
        entetes = telechargement_entetes(reponses, telechargement.url)
        assert entetes["content-disposition"] == f'attachment; filename="{nom}"'
    sans_erreur_csp(candidat, formateur)


def telechargement_entetes(reponses, url) -> dict[str, str]:
    (reponse,) = [r for r in reponses if r.url == url]
    return reponse.all_headers()


# --- 7. kiosque ----------------------------------------------------------------------------------


def test_kiosque_page_evaluation_et_export_renvoient_a_la_liste(site, contextes, hygiene_e2e):
    formateur = contextes(accept_downloads=True)
    formation_id = preparer(formateur, site, hygiene_e2e, demi_journee=True)
    adresse = ouvrir_evaluation(formateur, site, formation_id)
    candidat = contextes(viewport=TAILLE_TELEPHONE, has_touch=True, is_mobile=True)
    repondre(candidat, adresse, "DUPONT M.", TEXTE_REMARQUE)
    page_evaluation(formateur, site, formation_id)
    clore(formateur)
    base_evaluation = f"{site.origine}/formateur/formations/{formation_id}/evaluation"

    formateur.goto(f"{site.origine}/formateur/formations/{formation_id}")
    formateur.get_by_role("link", name="Détail").click()
    formateur.wait_for_url(re.compile(r"/formateur/demi-journees/\d+$"))
    cliquer(formateur, "Signature assistée")
    assert formateur.url == f"{site.origine}{KIOSQUE}"

    telechargements = []
    formateur.on("download", lambda d: telechargements.append(d))
    for url in (base_evaluation, f"{base_evaluation}.pdf", f"{base_evaluation}.csv", f"{base_evaluation}/qr"):
        formateur.goto(url)
        assert formateur.url == f"{site.origine}{KIOSQUE}", url
        contenu = formateur.content()
        for interdit in (TEXTE_REMARQUE, "Synthèse", "Réponses reçues", "Télécharger", "/ev/"):
            assert interdit not in contenu, (url, interdit)
        expect(formateur.get_by_role("link", name="Sortie formateur")).to_be_visible()
    assert telechargements == []
    sans_erreur_csp(candidat, formateur)
