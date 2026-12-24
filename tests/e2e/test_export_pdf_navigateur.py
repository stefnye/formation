"""Export PDF des feuilles d'émargement en Chromium réel (tâche T8, `docs/conception.md` 13.3, parcours 2 à 4).

Téléchargement réel (`page.expect_download()`) depuis la page d'une demi-journée (route 34) et la page d'une
formation (route 35) : nom de fichier proposé (F15), en-têtes de la réponse lus par `page.on("response")`, fichier
enregistré puis lu par `pypdf`. Signatures tracées pour de vrai : une en mode assisté (kiosque, souris), une par QR
code (téléphone émulé, doigt), un absent. Kiosque : aucune URL d'export tapée dans la barre d'adresse ne télécharge
quoi que ce soit. Vrai serveur uvicorn, données fictives, secrets aléatoires (fixture `site`, donc `hygiene_e2e`).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from io import BytesIO

import pytest

pytest.importorskip("playwright.sync_api", reason="Playwright n'est pas installé (extra « navigateur »)")
pypdf = pytest.importorskip("pypdf", reason="pypdf n'est pas installé (extra « test »)")

from playwright.sync_api import expect  # noqa: E402 - import après importorskip

from app.horloge import FUSEAU  # noqa: E402 - import après importorskip
from tests.conftest import NOM_FORMATEUR_ENTETE_TEST, ORGANISME_ENTETE_TEST  # noqa: E402 - import après importorskip
from tests.e2e.conftest import VALEUR_PIEGEE_E2E, connecter_en_mode_normal  # noqa: E402 - import après importorskip
from tests.e2e.test_emargement_navigateur import GRAND_TRACE, heure_de_seance, tracer_au_doigt  # noqa: E402 - import après importorskip
from tests.e2e.test_gestion_formations_navigateur import (  # noqa: E402 - import après importorskip
    Suivi,
    ajouter_candidat,
    ajouter_demi_journee,
    creer_formation,
)
from tests.e2e.test_kiosque_navigateur import tracer_a_la_souris  # noqa: E402 - import après importorskip

pytestmark = pytest.mark.navigateur

KIOSQUE = "/formateur/kiosque"
CRENEAU_FICHIER = {"matin": "matin", "apres_midi": "apres-midi"}  # F15 : code de créneau du nom de fichier


# --- aides (réutilisées par test_parametres_images_navigateur.py) ----------------------------------------


def verifier_suivi(suivi: Suivi, origine: str, *, attendus_403: int = 0) -> None:
    """Mêmes contrôles que la fixture `suivi` des tests de gestion : `Origin` exact, pas de 403, pas de CSP, pas de dialogue."""
    for requete in suivi.posts:
        assert requete.all_headers().get("origin") == origine, requete.url
    assert len([r for r in suivi.reponses if r[2] == 403]) == attendus_403
    assert [m for m in suivi.erreurs_console if "Content Security Policy" in m or "Refused" in m] == []
    assert suivi.erreurs_page == []
    assert suivi.dialogues == []


def enregistrer_parametres(page, *, nom=None, organisme=None, numero=None, contact=None, case_signature=None, cachet=None):
    """Remplit puis envoie le formulaire de la page des paramètres (route 42) ; `None` laisse le champ tel quel."""
    for libelle, valeur in (
        ("Nom du formateur", nom),
        ("Organisme", organisme),
        ("Numéro de déclaration d'activité", numero),
        ("Contact pour les données personnelles", contact),
    ):
        if valeur is not None:
            page.get_by_label(libelle, exact=True).fill(valeur)
    for libelle, coche in (
        ("Imprimer une case de signature du formateur en bas de chaque feuille", case_signature),
        ("Imprimer le cachet sur les feuilles", cachet),
    ):
        if coche is not None:
            page.get_by_label(libelle, exact=True).set_checked(coche)
    with page.expect_navigation():
        page.get_by_role("button", name="Enregistrer", exact=True).click()
    expect(page.get_by_role("status")).to_have_text("Paramètres enregistrés.")


def ouvrir_les_parametres(page, site) -> None:
    page.goto(f"{site.origine}/formateur")
    page.get_by_role("link", name="Paramètres", exact=True).click()
    page.wait_for_url(f"{site.origine}/formateur/parametres")


@dataclass
class PdfTelecharge:
    nom: str  # `suggested_filename`
    lecteur: pypdf.PdfReader
    octets: bytes
    en_tetes: dict[str, str]  # en-têtes de la réponse du téléchargement (noms en minuscules)
    statut: int


def telecharger(page, declencheur, dossier) -> PdfTelecharge:
    """`declencheur()` clique le lien ; renvoie le fichier enregistré dans `dossier` et les en-têtes de la réponse."""
    reponses = []

    def noter(reponse):
        reponses.append(reponse)

    page.on("response", noter)
    try:
        with page.expect_download() as info:
            declencheur()
        telechargement = info.value
        nom = telechargement.suggested_filename
        cible = dossier / nom
        telechargement.save_as(cible)
    finally:
        page.remove_listener("response", noter)
    octets = cible.read_bytes()
    url = telechargement.url
    correspondantes = [r for r in reponses if r.url == url]
    assert correspondantes, f"aucune réponse observée pour {url}"
    reponse = correspondantes[-1]
    return PdfTelecharge(nom, pypdf.PdfReader(BytesIO(octets)), octets, reponse.headers, reponse.status)


def images_d_une_page(page_pdf) -> list:
    """Objets image de la page (une signature, un logo ou un cachet chacun)."""
    return list(page_pdf.images)


def encre(image_pdf) -> bool:
    """Vrai si l'image n'est pas uniformément blanche : une vraie signature tracée contient de l'encre."""
    pixels = image_pdf.image.convert("L")
    return pixels.getextrema()[0] < 128


def ligne_de(texte: str, nom: str) -> str:
    lignes = [ligne for ligne in texte.splitlines() if nom in ligne]
    assert len(lignes) == 1, (nom, lignes)
    return lignes[0]


# --- séance préparée : trois candidats, un assisté, un par QR, un absent -----------------------------------


@dataclass
class Seance:
    page: object
    contexte: object
    site: object
    suivi: Suivi
    mot_de_passe: str
    formation_id: int
    demi_journee_id: int
    date: str
    creneau: str
    heure: str


@pytest.fixture
def seance(chromium, site, hygiene_e2e, _playwright):
    """Formateur (bureau) connecté ; formation de deux jours, deux demi-journées (une ouverte, une demain),
    trois candidats : DUPONT signe en mode assisté (kiosque), MARTIN par QR (téléphone), BERNARD reste absent.

    En-tête des feuilles saisi par le formulaire de la page des paramètres. Revient sur la page de la demi-journée.
    """
    contexte = chromium.new_context(locale="fr-FR", viewport={"width": 1280, "height": 720})
    page = contexte.new_page()
    suivi = Suivi(page)
    mot_de_passe = connecter_en_mode_normal(page, site)
    hygiene_e2e.append(mot_de_passe)
    ouvrir_les_parametres(page, site)
    enregistrer_parametres(page, nom=NOM_FORMATEUR_ENTETE_TEST, organisme=ORGANISME_ENTETE_TEST)
    debut, fin, creneau, heure = heure_de_seance()
    creer_formation(page, site, "Formation PDF", debut, fin)
    formation_id = int(re.search(r"/formations/(\d+)$", page.url).group(1))
    ajouter_demi_journee(page, debut, creneau, heure)
    ajouter_demi_journee(page, fin, "apres_midi", "14:00")
    ajouter_candidat(page, "DUPONT", "Marie")
    ajouter_candidat(page, "MARTIN", "Paul")
    ajouter_candidat(page, "BERNARD", "Luc")

    # QR code de la première demi-journée (celle du jour), puis signature de MARTIN sur un « téléphone ».
    page.get_by_role("link", name="QR code").first.click()
    page.wait_for_url(re.compile(r"/qr$"))
    demi_journee_id = int(re.search(r"/demi-journees/(\d+)/qr$", page.url).group(1))
    url_qr = page.locator(".qr-url").inner_text().strip()
    appareil = dict(_playwright.devices["Pixel 7"])
    telephone = chromium.new_context(**appareil, locale="fr-FR")
    try:
        mobile = telephone.new_page()
        mobile.goto(url_qr)
        mobile.get_by_role("link", name="MARTIN P.").click()
        tracer_au_doigt(telephone, mobile, GRAND_TRACE)
        mobile.get_by_role("button", name="Valider ma signature").tap()
        expect(mobile.get_by_text("Votre émargement est enregistré.")).to_be_visible()
    finally:
        telephone.close()

    # DUPONT signe en mode assisté sur l'appareil du formateur (kiosque), puis le formateur en sort.
    page.goto(f"{site.origine}/formateur/demi-journees/{demi_journee_id}")
    page.get_by_role("button", name="Signature assistée").click()
    page.wait_for_url(f"{site.origine}{KIOSQUE}")
    page.get_by_role("link", name="DUPONT M.").click()
    tracer_a_la_souris(page)
    page.get_by_role("button", name="Valider ma signature").click()
    page.wait_for_url(f"{site.origine}{KIOSQUE}/confirmation")
    page.goto(f"{site.origine}{KIOSQUE}/sortie")
    page.get_by_label("Mot de passe").fill(mot_de_passe)
    page.get_by_role("button", name="Quitter le mode assisté").click()
    page.wait_for_url(f"{site.origine}/formateur/demi-journees/{demi_journee_id}")
    yield Seance(page, contexte, site, suivi, mot_de_passe, formation_id, demi_journee_id, debut, creneau, heure)
    contexte.close()


# --- parcours 2 et 3 : téléchargement réel depuis la page d'une demi-journée -----------------------------


def test_telechargement_de_la_feuille_d_une_demi_journee_contenu_et_en_tetes(seance, tmp_path):
    page, site = seance.page, seance.site
    page.goto(f"{site.origine}/formateur/demi-journees/{seance.demi_journee_id}")
    lien = page.get_by_role("link", name="Télécharger la feuille (PDF)")
    pdf = telecharger(page, lien.click, tmp_path)

    # Nom proposé (F15) : date validée, créneau, identifiant ; jamais l'intitulé ni un nom de personne.
    attendu = f"emargement-{seance.date}-{CRENEAU_FICHIER[seance.creneau]}-dj{seance.demi_journee_id}.pdf"
    assert pdf.nom == attendu
    assert (tmp_path / pdf.nom).is_file() and pdf.octets.startswith(b"%PDF-")
    # En-têtes réellement reçus par le navigateur.
    assert pdf.statut == 200
    assert pdf.en_tetes["content-disposition"] == f'attachment; filename="{attendu}"'
    assert pdf.en_tetes["content-type"] == "application/pdf"
    assert "no-store" in pdf.en_tetes["cache-control"]
    assert pdf.en_tetes.get("x-content-type-options") == "nosniff"

    # Contenu : une page, en-tête saisi dans les paramètres, noms complets, présents et absent.
    assert len(pdf.lecteur.pages) == 1
    premiere = pdf.lecteur.pages[0]
    texte = premiere.extract_text(extraction_mode="layout")
    assert ORGANISME_ENTETE_TEST in texte and NOM_FORMATEUR_ENTETE_TEST in texte
    for nom in ("DUPONT", "Marie", "MARTIN", "Paul", "BERNARD", "Luc"):
        assert nom in texte
    assert "Présents : 2 sur 3" in texte
    # Assisté : date et heure réelles de la signature (aujourd'hui, après le début de la demi-journée).
    ligne_dupont = ligne_de(texte, "DUPONT")
    assert "Assisté" in ligne_dupont and "QR" not in ligne_dupont
    correspondance = re.search(r"(\d{2}/\d{2}/\d{4}) à (\d{2}:\d{2})", ligne_dupont)
    assert correspondance, ligne_dupont
    maintenant = datetime.now(timezone.utc).astimezone(FUSEAU)
    assert correspondance.group(1) == maintenant.strftime("%d/%m/%Y")
    signe = datetime.strptime(f"{correspondance.group(1)} {correspondance.group(2)}", "%d/%m/%Y %H:%M")
    debut = datetime.strptime(f"{seance.date} {seance.heure}", "%Y-%m-%d %H:%M")
    assert debut + timedelta(minutes=5) <= signe <= maintenant.replace(tzinfo=None) + timedelta(minutes=1)
    # QR : une ligne « QR » avec sa date ; absent : cellules vides (ni mode, ni date, ni heure).
    ligne_martin = ligne_de(texte, "MARTIN")
    assert re.search(r"\bQR\b", ligne_martin) and "Assisté" not in ligne_martin
    assert re.search(r"\d{2}/\d{2}/\d{4} à \d{2}:\d{2}", ligne_martin)
    ligne_bernard = ligne_de(texte, "BERNARD")
    assert "QR" not in ligne_bernard and "Assisté" not in ligne_bernard
    assert not re.search(r"\d{1,2}[:/]\d{2}", ligne_bernard)

    # Parcours 3 : une image par présent, avec de l'encre (le tracé réel), aucune pour l'absent.
    images = images_d_une_page(premiere)
    assert len(images) == 2 and all(encre(i) for i in images)
    verifier_suivi(seance.suivi, site.origine)


def test_telechargement_de_toutes_les_feuilles_d_une_formation(seance, tmp_path):
    page, site = seance.page, seance.site
    page.goto(f"{site.origine}/formateur/formations/{seance.formation_id}")
    lien = page.get_by_role("link", name="Télécharger toutes les feuilles (PDF)")
    pdf = telecharger(page, lien.click, tmp_path)
    assert pdf.nom == f"emargement-formation-{seance.formation_id}.pdf"
    assert pdf.statut == 200
    assert pdf.en_tetes["content-disposition"] == f'attachment; filename="{pdf.nom}"'
    assert "no-store" in pdf.en_tetes["cache-control"]
    assert len(pdf.lecteur.pages) == 2  # une feuille par demi-journée
    premiere, seconde = (p.extract_text(extraction_mode="layout") for p in pdf.lecteur.pages)
    assert "Présents : 2 sur 3" in premiere and "Présents : 0 sur 3" in seconde
    assert "après-midi" in seconde.lower() or "apres-midi" in seconde.lower()
    assert len(images_d_une_page(pdf.lecteur.pages[0])) == 2 and images_d_une_page(pdf.lecteur.pages[1]) == []
    for texte in (premiere, seconde):
        assert ORGANISME_ENTETE_TEST in texte and "BERNARD" in texte
    verifier_suivi(seance.suivi, site.origine)


def test_organisme_pieges_imprime_litteralement_dans_le_pdf(seance, tmp_path):
    """Parcours 1 (volet PDF) : le texte saisi dans le formulaire est imprimé tel quel, jamais interprété."""
    page, site = seance.page, seance.site
    ouvrir_les_parametres(page, site)
    enregistrer_parametres(page, organisme=VALEUR_PIEGEE_E2E)
    page.goto(f"{site.origine}/formateur/demi-journees/{seance.demi_journee_id}")
    pdf = telecharger(page, page.get_by_role("link", name="Télécharger la feuille (PDF)").click, tmp_path)
    texte = pdf.lecteur.pages[0].extract_text()
    assert VALEUR_PIEGEE_E2E in re.sub(r"\s+", " ", texte)
    assert len(images_d_une_page(pdf.lecteur.pages[0])) == 2  # les deux signatures seulement : pas d'image « x »
    verifier_suivi(seance.suivi, site.origine)


# --- parcours 4 : le kiosque ne télécharge rien -----------------------------------------------------------


def test_kiosque_aucune_url_d_export_ne_telecharge_et_aucune_page_n_a_de_lien_vers_l_export(seance):
    page, site = seance.page, seance.site
    telechargements = []
    page.on("download", lambda d: telechargements.append(d.suggested_filename))
    reponses = []
    page.on("response", lambda r: reponses.append((r.url, r.status, r.headers.get("content-disposition"))))
    page.goto(f"{site.origine}/formateur/demi-journees/{seance.demi_journee_id}")
    page.get_by_role("button", name="Signature assistée").click()
    page.wait_for_url(f"{site.origine}{KIOSQUE}")

    # URLs tapées dans la barre d'adresse : retour à la liste du kiosque, jamais un fichier.
    interdites = [
        f"/formateur/demi-journees/{seance.demi_journee_id}/feuille.pdf",
        f"/formateur/formations/{seance.formation_id}/feuilles.pdf",
        "/formateur/parametres",
        "/formateur/parametres/images/logo.png",
        "/formateur/parametres/images/cachet.png",
    ]
    for chemin in interdites:
        reponses.clear()
        page.goto(f"{site.origine}{chemin}")
        assert page.url == f"{site.origine}{KIOSQUE}", chemin
        expect(page.get_by_role("link", name="BERNARD L.")).to_be_visible()
        propres = [r for r in reponses if r[0] == f"{site.origine}{chemin}"]
        assert [(statut, disposition) for _, statut, disposition in propres] == [(303, None)], (chemin, propres)
    page.wait_for_timeout(500)  # un téléchargement tardif aurait eu le temps de démarrer
    assert telechargements == []

    # Aucun lien vers l'export ni vers les paramètres dans les pages du kiosque : liste, signature, sortie, erreur.
    def verifier_liens(nom_de_page: str) -> None:
        liens = page.eval_on_selector_all("a[href]", "els => els.map(e => [e.getAttribute('href'), e.textContent.trim()])")
        for href, texte in liens:
            assert href.startswith(KIOSQUE), (nom_de_page, href)
            assert not href.endswith(".pdf") and "parametres" not in href, (nom_de_page, href)
            assert "Paramètres" not in texte and "PDF" not in texte, (nom_de_page, texte)
        assert page.locator("a[href$='.pdf'], a[href*='feuille']").count() == 0, nom_de_page

    verifier_liens("liste")
    page.get_by_role("link", name="BERNARD L.").click()
    expect(page.get_by_role("heading", name="Vous signez pour : BERNARD L.")).to_be_visible()
    verifier_liens("signature")
    page.goto(f"{site.origine}{KIOSQUE}/sortie")
    verifier_liens("sortie")
    page.goto(f"{site.origine}/formateur/demi-journees/999999/feuille.pdf")  # identifiant inconnu : même refus
    assert page.url == f"{site.origine}{KIOSQUE}"
    verifier_liens("liste après refus")
    assert telechargements == []
    verifier_suivi(seance.suivi, site.origine)
