"""Gestion des formations, demi-journées, candidats et page QR en Chromium réel (étape 3, tâche T3).

Parcours du formateur contre un vrai serveur uvicorn : ce que le client de test de FastAPI ne voit pas
(`Origin` réel de chaque POST, validation native des formulaires, CSP sur l'image du QR code, rendu
mobile, exécution de scripts injectés). Données fictives uniquement ; secrets aléatoires.
Chaque test d'un parcours nominal vérifie à la fin (fixture `suivi`) que tous les POST portent
l'`Origin` exact du serveur, qu'aucune réponse n'est un 403 et qu'aucune erreur CSP n'a été journalisée.
"""

from __future__ import annotations

import re
import sqlite3

import pytest

pytest.importorskip("playwright.sync_api", reason="Playwright n'est pas installé (extra « navigateur »)")

from playwright.sync_api import expect  # noqa: E402

from tests.conftest import PNG_TEST  # noqa: E402
from tests.e2e.conftest import connecter_en_mode_normal  # noqa: E402

pytestmark = pytest.mark.navigateur

DEBUT, FIN = "2027-03-15", "2027-03-17"  # lundi au mercredi
MOTIF_URL_QR = re.compile(r"/e/[A-Za-z0-9_-]{43}$")


# --- aides --------------------------------------------------------------------------------------


class Suivi:
    """Observe tout ce que fait le navigateur : POST envoyés, réponses, erreurs de console et de page."""

    def __init__(self, page):
        self.posts = []
        self.reponses = []
        self.erreurs_console = []
        self.erreurs_page = []
        self.dialogues = []
        page.on("request", lambda r: self.posts.append(r) if r.method == "POST" else None)
        page.on("response", lambda r: self.reponses.append((r.request.method, r.url, r.status)))
        page.on("console", lambda m: self.erreurs_console.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: self.erreurs_page.append(str(e)))
        page.on("dialog", self._dialogue)

    def _dialogue(self, dialogue):
        self.dialogues.append(dialogue.message)
        dialogue.dismiss()


@pytest.fixture
def suivi(page, site):
    observateur = Suivi(page)
    yield observateur
    for requete in observateur.posts:
        assert requete.all_headers().get("origin") == site.origine, requete.url
    assert [r for r in observateur.reponses if r[2] == 403] == []
    assert [m for m in observateur.erreurs_console if "Content Security Policy" in m or "Refused" in m] == []
    assert observateur.erreurs_page == []
    assert observateur.dialogues == []


@pytest.fixture
def formateur(page, site, suivi, hygiene_e2e):
    """Navigateur connecté en mode normal (mot de passe initial déjà changé), sur le tableau de bord."""
    hygiene_e2e.append(connecter_en_mode_normal(page, site))
    return page


def base_du_site(site) -> sqlite3.Connection:
    connexion = sqlite3.connect(site.base, timeout=10, isolation_level=None)
    connexion.execute("PRAGMA foreign_keys = ON")
    return connexion


def creer_formation(page, site, nom="Formation fictive", debut=DEBUT, fin=FIN):
    page.goto(f"{site.origine}/formateur")
    page.get_by_role("link", name="Nouvelle formation").click()
    page.get_by_label("Nom de la formation").fill(nom)
    page.get_by_label("Date de début").fill(debut)
    page.get_by_label("Date de fin").fill(fin)
    page.get_by_role("button", name="Enregistrer").click()
    page.wait_for_url(re.compile(r"/formateur/formations/\d+$"))


def ajouter_demi_journee(page, date, creneau="matin", heure="09:00"):
    page.get_by_label("Date", exact=True).fill(date)
    page.get_by_label("Créneau").select_option(creneau)
    page.get_by_label("Heure de début").fill(heure)
    with page.expect_navigation():
        page.get_by_role("button", name="Ajouter", exact=True).first.click()


def ajouter_candidat(page, nom, prenom):
    page.get_by_label("Nom", exact=True).fill(nom)
    page.get_by_label("Prénom").fill(prenom)
    with page.expect_navigation():
        page.get_by_role("button", name="Ajouter", exact=True).last.click()


def libelles_publics(page) -> list[str]:
    return page.locator("td.libelle-public").all_inner_texts()


def id_dans_url(page, motif: str) -> int:
    return int(re.search(motif, page.url).group(1))


def sans_validation_native(page, rang: int = 0) -> None:
    """Désactive les contrôles natifs (min, max, required) du formulaire « en ligne » de rang donné.

    Atteint ainsi les contrôles du serveur : rang 0 = demi-journée, rang 1 = candidat.
    """
    page.locator("form.formulaire-en-ligne").nth(rang).evaluate("f => { f.noValidate = true; }")


def message_d_alerte(page) -> str:
    return page.get_by_role("alert").inner_text().strip()


# --- 1. parcours nominal ------------------------------------------------------------------------


def test_parcours_formateur_creation_demi_journees_candidats(formateur, site, suivi):
    page = formateur
    expect(page.get_by_text("Aucune formation pour le moment.")).to_be_visible()
    creer_formation(page, site, "Sécurité incendie")
    expect(page.get_by_role("heading", name="Sécurité incendie", level=1)).to_be_visible()
    expect(page.get_by_text("Du 15/03/2027 au 17/03/2027")).to_be_visible()
    expect(page.get_by_text("Aucune demi-journée pour le moment.")).to_be_visible()
    expect(page.get_by_text("Aucun candidat pour le moment.")).to_be_visible()
    formation_id = id_dans_url(page, r"/formations/(\d+)$")

    ajouter_demi_journee(page, "2027-03-15", "matin", "09:00")
    page.wait_for_url(f"{site.origine}/formateur/formations/{formation_id}")
    ajouter_demi_journee(page, "2027-03-15", "apres_midi", "14:00")
    lignes = page.locator("table").first.locator("tbody tr")
    expect(lignes).to_have_count(2)
    expect(lignes.nth(0)).to_contain_text("lundi 15/03/2027")
    expect(lignes.nth(0)).to_contain_text("Matin")
    expect(lignes.nth(0)).to_contain_text("09:00")
    expect(lignes.nth(1)).to_contain_text("Après-midi")
    expect(lignes.nth(1)).to_contain_text("14:00")

    ajouter_candidat(page, "DUPONT", "Jean")
    ajouter_candidat(page, "DUPONT", "Jacques")
    ajouter_candidat(page, "MARTIN", "Alice")
    assert libelles_publics(page) == ["DUPONT Ja.", "DUPONT Je.", "MARTIN A."]
    expect(page.get_by_role("status")).to_have_count(0)  # pas d'homonyme complet : pas d'avertissement
    page.goto(f"{site.origine}/formateur")
    expect(page.get_by_role("link", name="Sécurité incendie")).to_be_visible()
    gestion = [p.url.removeprefix(site.origine) for p in suivi.posts if "/formateur/formations" in p.url]
    assert len(gestion) == 6, gestion  # création, 2 demi-journées, 3 candidats


def test_champs_de_formulaire_associes_a_un_libelle_sur_toutes_les_pages(formateur, site):
    """Accessibilité de base : chaque champ visible a un libellé associé (`label`), langue française."""
    page = formateur
    creer_formation(page, site)
    formation_id = id_dans_url(page, r"/formations/(\d+)$")
    ajouter_demi_journee(page, "2027-03-16")
    ajouter_candidat(page, "MARTIN", "Alice")
    detail = page.get_by_role("link", name="Détail").get_attribute("href")
    page.goto(f"{site.origine}/formateur/formations/{formation_id}")
    candidat = page.get_by_role("link", name="Modifier MARTIN Alice", exact=True).get_attribute("href")
    adresses = [
        f"/formateur/formations/{formation_id}",
        "/formateur/formations/nouvelle",
        f"/formateur/formations/{formation_id}/modifier",
        "/formateur/mot-de-passe",
        detail,
        f"{detail}/modifier",
        f"{detail}/qr",
        candidat,
    ]
    for adresse in adresses:
        page.goto(f"{site.origine}{adresse}")
        assert page.locator("html").get_attribute("lang") == "fr", adresse
        sans_libelle = page.evaluate(
            "() => [...document.querySelectorAll('input:not([type=hidden]), select, textarea')]"
            ".filter(e => e.labels.length === 0).map(e => e.name)"
        )
        assert sans_libelle == [], adresse


# --- 2. demi-journées : refus hors bornes et doublon ----------------------------------------------


def test_demi_journee_hors_bornes_et_doublon(formateur, site, suivi):
    page = formateur
    creer_formation(page, site)
    adresse = page.url

    # Le navigateur lui-même refuse une date hors bornes : aucun POST n'est envoyé.
    posts_avant = len(suivi.posts)
    page.get_by_label("Date", exact=True).fill("2027-03-20")
    page.get_by_label("Heure de début").fill("09:00")
    assert page.evaluate("() => document.getElementById('dj_date').validity.rangeOverflow") is True
    page.get_by_role("button", name="Ajouter", exact=True).first.click()
    assert len(suivi.posts) == posts_avant
    assert page.url == adresse

    # Contrôle du serveur, validation native retirée : refus clair, saisie conservée, statut 409.
    sans_validation_native(page, 0)
    with page.expect_response(lambda r: r.request.method == "POST") as info:
        page.get_by_role("button", name="Ajouter", exact=True).first.click()
    assert info.value.status == 409
    assert message_d_alerte(page) == "La date doit être comprise entre le 15/03/2027 et le 17/03/2027 (dates de la formation)."
    assert page.get_by_label("Date", exact=True).input_value() == "2027-03-20"
    page.reload()  # un rechargement après un POST refusé ne renvoie rien (GET) et la liste reste vide
    expect(page.get_by_text("Aucune demi-journée pour le moment.")).to_be_visible()

    # Doublon : même date et même créneau.
    ajouter_demi_journee(page, "2027-03-16", "matin", "09:00")
    expect(page.locator("table").first.locator("tbody tr")).to_have_count(1)
    ajouter_demi_journee(page, "2027-03-16", "matin", "10:30")
    expect(page.get_by_role("alert")).to_have_text("Une demi-journée existe déjà pour cette date et ce créneau.")
    page.goto(adresse)
    expect(page.locator("table").first.locator("tbody tr")).to_have_count(1)
    expect(page.locator("table").first).to_contain_text("09:00")  # la première n'a pas été modifiée
    # Même date, autre créneau : accepté.
    ajouter_demi_journee(page, "2027-03-16", "apres_midi", "14:00")
    expect(page.locator("table").first.locator("tbody tr")).to_have_count(2)


def test_demi_journee_saisie_invalide_message_comprehensible(formateur, site):
    page = formateur
    creer_formation(page, site)
    sans_validation_native(page, 0)
    page.get_by_label("Date", exact=True).fill("2027-03-16")
    # heure laissée vide
    with page.expect_response(lambda r: r.request.method == "POST") as info:
        page.get_by_role("button", name="Ajouter", exact=True).first.click()
    assert info.value.status == 400
    message = message_d_alerte(page)
    assert message.startswith("Heure de début : ")
    assert "Traceback" not in page.content() and "detail" not in page.content().lower()


# --- 3. formations : modification --------------------------------------------------------------


def test_modification_de_la_formation(formateur, site):
    page = formateur
    creer_formation(page, site, "Ancien nom")
    ajouter_demi_journee(page, "2027-03-16", "matin", "09:00")
    adresse = page.url

    page.get_by_role("link", name="Modifier la formation").click()
    expect(page.get_by_role("heading", name="Modifier la formation")).to_be_visible()
    assert page.get_by_label("Nom de la formation").input_value() == "Ancien nom"
    assert page.get_by_label("Date de fin").input_value() == FIN

    # Date de fin avant la date de début : message clair, formulaire réaffiché avec la saisie.
    page.get_by_label("Date de fin").fill("2027-03-10")
    page.get_by_role("button", name="Enregistrer").click()
    expect(page.get_by_role("alert")).to_have_text("Date de fin : La date de fin ne peut pas précéder la date de début.")
    assert page.get_by_label("Date de fin").input_value() == "2027-03-10"

    # Dates qui laisseraient une demi-journée dehors : refus, rien n'est enregistré.
    page.get_by_label("Date de début").fill("2027-03-17")
    page.get_by_label("Date de fin").fill("2027-03-18")
    page.get_by_role("button", name="Enregistrer").click()
    expect(page.get_by_role("alert")).to_have_text(
        "1 demi-journée(s) se trouveraient hors des nouvelles dates : aucune modification n'a été enregistrée."
    )
    page.goto(adresse)
    expect(page.get_by_text("Du 15/03/2027 au 17/03/2027")).to_be_visible()

    # Formation trop ancienne (conservation de 5 ans dépassée, README 6.1) : refus expliqué.
    page.get_by_role("link", name="Modifier la formation").click()
    page.get_by_label("Date de début").fill("2015-01-05")
    page.get_by_label("Date de fin").fill("2015-01-07")
    page.get_by_role("button", name="Enregistrer").click()
    expect(page.get_by_role("alert")).to_contain_text("serait supprimée immédiatement")

    # Modification valide.
    page.get_by_label("Nom de la formation").fill("Nouveau nom")
    page.get_by_label("Date de début").fill("2027-03-16")
    page.get_by_label("Date de fin").fill("2027-03-19")
    page.get_by_role("button", name="Enregistrer").click()
    page.wait_for_url(adresse)
    expect(page.get_by_role("heading", name="Nouveau nom", level=1)).to_be_visible()
    expect(page.get_by_text("Du 16/03/2027 au 19/03/2027")).to_be_visible()
    # « Annuler » ramène à la formation sans rien enregistrer.
    page.get_by_role("link", name="Modifier la formation").click()
    page.get_by_label("Nom de la formation").fill("Jamais enregistré")
    page.get_by_role("link", name="Annuler").click()
    page.wait_for_url(adresse)
    expect(page.get_by_role("heading", name="Nouveau nom", level=1)).to_be_visible()


# --- 4. candidats : homonymes, libellés allongés, modification, suppression ---------------------


def test_candidats_homonymes_et_libelles_allonges(formateur, site):
    page = formateur
    creer_formation(page, site)
    ajouter_candidat(page, "DUPONT", "Jean")
    ajouter_candidat(page, "DUPONT", "Jean")  # homonyme complet
    ajouter_candidat(page, "DUPONT", "Jacques")
    ajouter_candidat(page, "Dupont", "Jeanne")
    avertissement = page.get_by_role("status")
    expect(avertissement).to_contain_text("Deux candidats portent le même nom")
    lignes = page.get_by_role("table").locator("tbody tr")
    textes = [ligne.inner_text() for ligne in lignes.all()]
    assert any("DUPONT Jean" in t and "(1)" in t for t in textes), textes
    assert any("DUPONT Jean" in t and "(2)" in t for t in textes), textes
    libelles = libelles_publics(page)
    assert len(libelles) == 4 and len(set(libelles)) == 4, libelles  # jamais deux libellés identiques
    assert "DUPONT Ja." in libelles
    assert all(libelle.startswith(("DUPONT", "Dupont")) for libelle in libelles)


def test_candidat_modification_suppression_avec_case_de_confirmation(formateur, site):
    page = formateur
    creer_formation(page, site)
    formation = page.url
    ajouter_candidat(page, "MARTIN", "Alice")
    ajouter_candidat(page, "BERNARD", "Luc")

    ligne = page.get_by_role("row").filter(has_text="MARTIN")
    ligne.get_by_role("link", name="Modifier").click()
    expect(page.get_by_role("heading", name="Modifier un candidat")).to_be_visible()
    assert page.get_by_label("Prénom").input_value() == "Alice"
    page.get_by_label("Prénom").fill("Alicia")
    page.get_by_role("button", name="Enregistrer").click()
    page.wait_for_url(formation)
    expect(page.get_by_role("row").filter(has_text="MARTIN")).to_contain_text("MARTIN Alicia")

    # Suppression sans case cochée : refusée (message), le candidat reste.
    page.get_by_role("row").filter(has_text="MARTIN").get_by_role("link", name="Modifier").click()
    with page.expect_response(lambda r: r.request.method == "POST") as info:
        page.get_by_role("button", name="Supprimer").click()
    assert info.value.status == 400
    expect(page.get_by_role("alert")).to_have_text("Cochez la case pour confirmer la suppression.")
    page.goto(formation)
    expect(page.get_by_role("row").filter(has_text="MARTIN")).to_have_count(1)

    # Case cochée : le candidat disparaît.
    page.get_by_role("row").filter(has_text="MARTIN").get_by_role("link", name="Modifier").click()
    page.get_by_label("Je confirme la suppression de ce candidat").check()
    page.get_by_role("button", name="Supprimer").click()
    page.wait_for_url(formation)
    expect(page.get_by_role("row").filter(has_text="MARTIN")).to_have_count(0)
    expect(page.get_by_role("row").filter(has_text="BERNARD")).to_have_count(1)


def test_candidat_champ_vide_refuse_avec_message(formateur, site):
    page = formateur
    creer_formation(page, site)
    sans_validation_native(page, 1)
    page.get_by_label("Nom", exact=True).fill("   ")
    page.get_by_label("Prénom").fill("Alice")
    with page.expect_response(lambda r: r.request.method == "POST") as info:
        page.get_by_role("button", name="Ajouter", exact=True).last.click()
    assert info.value.status == 400
    assert message_d_alerte(page).startswith("Nom : ")
    expect(page.get_by_text("Aucun candidat pour le moment.")).to_be_visible()


# --- 5. demi-journées : modification et suppression -----------------------------------------------


def test_demi_journee_modification_suppression(formateur, site):
    page = formateur
    creer_formation(page, site)
    formation = page.url
    ajouter_demi_journee(page, "2027-03-15", "matin", "09:00")
    ajouter_demi_journee(page, "2027-03-15", "apres_midi", "14:00")
    page.get_by_role("row").filter(has_text="Matin").get_by_role("link", name="Détail").click()
    expect(page.get_by_text("Aucun candidat dans cette formation.")).to_be_visible()
    page.get_by_role("link", name="Modifier la demi-journée").click()
    # Passer le matin à l'après-midi : doublon refusé avec message.
    # L'heure est portée à 14:30 pour rester cohérente avec l'après-midi (Q21) et garder le message de doublon.
    page.get_by_label("Créneau").select_option("apres_midi")
    page.get_by_label("Heure de début").fill("14:30")
    page.get_by_role("button", name="Enregistrer").click()
    expect(page.get_by_role("alert")).to_have_text("Une demi-journée existe déjà pour cette date et ce créneau.")
    # Après-midi à 09:00 : incohérent (Q21), refusé avec message exact.
    page.get_by_label("Heure de début").fill("09:00")
    page.get_by_role("button", name="Enregistrer").click()
    expect(page.get_by_role("alert")).to_have_text(
        "Heure de début : L'après-midi doit commencer à 12:00 ou plus tard."
    )
    # Heure modifiée : acceptée.
    page.get_by_label("Créneau").select_option("matin")
    page.get_by_label("Heure de début").fill("08:30")
    page.get_by_role("button", name="Enregistrer").click()
    expect(page.get_by_role("heading", name=re.compile("Matin, début à 08:30"), level=2)).to_be_visible()
    # Suppression sans case : refusée ; avec case : disparue.
    page.get_by_role("link", name="Modifier la demi-journée").click()
    page.get_by_role("button", name="Supprimer").click()
    expect(page.get_by_role("alert")).to_have_text("Cochez la case pour confirmer la suppression.")
    page.get_by_label("Je confirme la suppression de cette demi-journée").check()
    page.get_by_role("button", name="Supprimer").click()
    page.wait_for_url(formation)
    expect(page.locator("table").first.locator("tbody tr")).to_have_count(1)
    expect(page.locator("table").first).to_contain_text("Après-midi")


# --- 6. verrouillage par émargement (inséré directement en base) ----------------------------------


def test_verrouillage_par_emargement(formateur, site):
    page = formateur
    creer_formation(page, site)
    formation = page.url
    ajouter_demi_journee(page, "2027-03-15", "matin", "09:00")
    ajouter_demi_journee(page, "2027-03-16", "matin", "09:00")
    ajouter_candidat(page, "MARTIN", "Alice")
    ajouter_candidat(page, "BERNARD", "Luc")

    base = base_du_site(site)
    try:
        formation_id, demi_journee_id = base.execute(
            "SELECT formation_id, id FROM demi_journees ORDER BY date LIMIT 1"
        ).fetchone()
        candidat_id = base.execute("SELECT id FROM candidats WHERE nom = 'MARTIN'").fetchone()[0]
        base.execute(
            "INSERT INTO emargements (formation_id, demi_journee_id, candidat_id, signature_png, signe_le, mode) "
            "VALUES (?, ?, ?, ?, 1805000000, 'qr')",
            (formation_id, demi_journee_id, candidat_id, PNG_TEST),
        )
    finally:
        base.close()

    page.goto(formation)
    lignes = page.locator("table").first.locator("tbody tr")
    expect(lignes.nth(0)).to_contain_text("Verrouillée : émargements enregistrés")
    expect(lignes.nth(1)).not_to_contain_text("Verrouillée")

    # Détail : 1 présent sur 2, la case d'absence est vide, ni barrée ni signée.
    lignes.nth(0).get_by_role("link", name="Détail").click()
    expect(page.get_by_text("1 présent(s) sur 2 candidat(s).")).to_be_visible()
    ligne_martin = page.get_by_role("row").filter(has_text="MARTIN")
    expect(ligne_martin).to_contain_text("QR")
    absent = page.locator("td.case-vide")
    expect(absent).to_have_count(1)
    assert absent.inner_text().strip() == ""
    assert absent.evaluate("e => getComputedStyle(e).textDecorationLine") == "none"
    assert page.get_by_role("row").filter(has=absent).inner_text().strip().startswith("BERNARD")

    # Modification et suppression de la demi-journée refusées, avec un message.
    page.get_by_role("link", name="Modifier la demi-journée").click()
    expect(page.get_by_text("Modification impossible : émargements enregistrés.")).to_be_visible()
    page.get_by_label("Heure de début").fill("10:00")
    page.get_by_role("button", name="Enregistrer").click()
    expect(page.get_by_role("alert")).to_have_text(
        "Modification impossible : des émargements sont enregistrés pour cette demi-journée."
    )
    page.get_by_label("Je confirme la suppression de cette demi-journée").check()
    page.get_by_role("button", name="Supprimer").click()
    expect(page.get_by_role("alert")).to_have_text(
        "Suppression impossible : des émargements sont enregistrés pour cette demi-journée."
    )

    # Suppression du candidat qui a émargé refusée ; l'autre candidat reste supprimable.
    page.goto(formation)
    page.get_by_role("row").filter(has_text="MARTIN").get_by_role("link", name="Modifier").click()
    page.get_by_label("Je confirme la suppression de ce candidat").check()
    page.get_by_role("button", name="Supprimer").click()
    expect(page.get_by_role("alert")).to_have_text(
        "Suppression impossible : des émargements sont enregistrés pour ce candidat."
    )
    page.goto(formation)
    expect(page.get_by_role("row").filter(has_text="MARTIN")).to_have_count(1)
    page.get_by_role("row").filter(has_text="BERNARD").get_by_role("link", name="Modifier").click()
    page.get_by_label("Je confirme la suppression de ce candidat").check()
    page.get_by_role("button", name="Supprimer").click()
    page.wait_for_url(formation)
    expect(page.get_by_role("row").filter(has_text="BERNARD")).to_have_count(0)

    # La formation modifiée ne peut pas exclure la demi-journée verrouillée (dates réduites).
    page.get_by_role("link", name="Modifier la formation").click()
    page.get_by_label("Date de début").fill("2027-03-16")
    page.get_by_role("button", name="Enregistrer").click()
    expect(page.get_by_role("alert")).to_contain_text("hors des nouvelles dates")
    # La demi-journée libre de la même formation reste modifiable.
    page.goto(formation)
    page.locator("table").first.locator("tbody tr").nth(1).get_by_role("link", name="Détail").click()
    page.get_by_role("link", name="Modifier la demi-journée").click()
    page.get_by_label("Heure de début").fill("09:30")
    page.get_by_role("button", name="Enregistrer").click()
    expect(page.get_by_role("heading", name=re.compile("début à 09:30"), level=2)).to_be_visible()


# --- 7. page QR ---------------------------------------------------------------------------------


def _ouvrir_page_qr(page, site, heure="09:00"):
    creer_formation(page, site, "Formation QR")
    ajouter_demi_journee(page, "2027-03-15", "matin", heure)
    page.get_by_role("link", name="QR code").click()
    page.wait_for_url(re.compile(r"/qr$"))


def test_page_qr_image_url_fenetre_et_regeneration(formateur, site, suivi):
    page = formateur
    page.set_viewport_size({"width": 1280, "height": 720})
    _ouvrir_page_qr(page, site)
    image = page.get_by_role("img", name="QR code d'émargement de la demi-journée")
    expect(image).to_be_visible()
    page.wait_for_function("() => document.images[0].complete")
    assert image.evaluate("i => i.naturalWidth") > 0  # la CSP laisse passer le SVG

    # URL de repli basée sur `url_publique` du site de test, avec un jeton de 43 caractères.
    url = page.locator(".qr-url").inner_text().strip()
    assert url.startswith(f"{site.origine}/e/") and MOTIF_URL_QR.search(url), url

    # Fenêtre affichée : 60 minutes après l'heure de début, tolérance 0 par défaut.
    fenetre = page.locator(".fenetre-qr").inner_text()
    assert "Ouverture : lundi 15/03/2027 à 09:00" in fenetre
    assert "Fermeture : 10:00" in fenetre
    assert "tolérance : 0 min" in fenetre

    boite = page.locator(".qr").bounding_box()
    assert boite["x"] >= 0 and boite["x"] + boite["width"] <= 1280, boite
    assert abs(boite["width"] - boite["height"]) < 1  # carré : le QR code n'est pas déformé
    svg_avant = page.request.get(f"{site.origine}{image.get_attribute('src')}").body()
    assert b"<svg" in svg_avant[:300]

    base = base_du_site(site)
    try:
        jeton_avant = base.execute("SELECT jeton FROM jetons_qr").fetchone()[0]
    finally:
        base.close()
    assert url.endswith(jeton_avant)

    # Régénération : bouton réel (POST + CSRF), nouvelle URL, nouvelle image, ancien jeton disparu.
    page.get_by_role("button", name="Régénérer le QR code").click()
    page.wait_for_url(re.compile(r"/qr$"))
    page.wait_for_function("() => document.images[0].complete")
    nouvelle_url = page.locator(".qr-url").inner_text().strip()
    assert nouvelle_url != url and MOTIF_URL_QR.search(nouvelle_url)
    assert page.get_by_role("img", name="QR code d'émargement de la demi-journée").evaluate("i => i.naturalWidth") > 0
    svg_apres = page.request.get(f"{site.origine}{image.get_attribute('src')}").body()
    assert svg_apres != svg_avant
    base = base_du_site(site)
    try:
        jetons = [ligne[0] for ligne in base.execute("SELECT jeton FROM jetons_qr")]
    finally:
        base.close()
    assert jetons == [nouvelle_url.rsplit("/", 1)[1]]
    assert jeton_avant not in jetons
    assert page.request.get(f"{site.origine}/e/{jeton_avant}").status == 404  # l'ancien lien ne fonctionne plus
    assert [p.url for p in suivi.posts if p.url.endswith("/qr/regenerer")]  # POST réel, Origin vérifié par `suivi`
    # Le jeton n'apparaît dans aucune page autre que la page QR (liste de la formation, détail).
    page.goto(site.origine + page.get_by_role("link", name="Retour à la demi-journée").get_attribute("href"))
    assert nouvelle_url.rsplit("/", 1)[1] not in page.content()


def test_page_qr_entierement_visible_a_1280_x_720(formateur, site):
    """Projection : le QR code doit tenir dans l'écran sans défilement (point laissé ouvert par H2)."""
    page = formateur
    page.set_viewport_size({"width": 1280, "height": 720})
    _ouvrir_page_qr(page, site)
    page.wait_for_function("() => document.images[0].complete")
    boite = page.locator(".qr").bounding_box()
    assert boite["y"] >= 0 and boite["y"] + boite["height"] <= 720, boite


@pytest.mark.parametrize("site", [15], indirect=True)
def test_page_qr_tolerance_dans_la_fenetre_affichee(formateur, site):
    """La tolérance configurée (15 minutes) prolonge la fermeture affichée : 09:00 + 60 + 15 = 10:15."""
    _ouvrir_page_qr(formateur, site, "09:00")
    fenetre = formateur.locator(".fenetre-qr").inner_text()
    assert "Fermeture : 10:15" in fenetre and "tolérance : 15 min" in fenetre


# --- 8. nom piégé (XSS) -------------------------------------------------------------------------

NOMS_PIEGES = ["<script>alert(1)</script>", '"><img src=x onerror=alert(2)>']


@pytest.mark.parametrize("nom_piege", NOMS_PIEGES)
def test_noms_pieges_affiches_litteralement_sans_execution(formateur, site, suivi, nom_piege):
    page = formateur
    creer_formation(page, site, nom_piege)
    formation = page.url
    ajouter_demi_journee(page, "2027-03-15", "matin", "09:00")
    ajouter_candidat(page, "DUPONT", "<b>a")
    ajouter_candidat(page, "DUPONT", "<b>c")
    ajouter_candidat(page, nom_piege[:60], "Jean")  # nom et libellé allongé piégés
    pages = [
        "/formateur",
        formation.removeprefix(site.origine),
        formation.removeprefix(site.origine) + "/modifier",
    ]
    page.goto(formation)
    page.get_by_role("link", name="Détail").click()
    detail = page.url.removeprefix(site.origine)
    pages += [detail, detail + "/modifier", detail + "/qr"]
    page.goto(formation)
    page.get_by_role("row").filter(has_text="Jean").get_by_role("link", name="Modifier").click()
    pages.append(page.url.removeprefix(site.origine))
    for adresse in pages:
        page.goto(f"{site.origine}{adresse}")
        page.wait_for_load_state("load")
        # Aucun script ni image injectés dans le DOM, aucun gestionnaire d'événement.
        assert page.evaluate("() => document.querySelectorAll('main script, main img[src=x]').length") == 0, adresse
        assert page.evaluate("() => document.querySelectorAll('[onerror]').length") == 0, adresse
        assert nom_piege not in page.content(), adresse  # jamais sous forme de balise brute
    # Texte littéral visible sur la page de la formation et dans la valeur du champ de modification.
    page.goto(formation)
    expect(page.get_by_role("heading", level=1)).to_have_text(nom_piege)
    assert any("<b>a" in t for t in libelles_publics(page)), libelles_publics(page)
    page.goto(f"{site.origine}{pages[2]}")
    assert page.get_by_label("Nom de la formation").input_value() == nom_piege
    page.get_by_role("button", name="Enregistrer").click()  # réenregistrer le nom piégé : rien ne s'exécute
    page.wait_for_url(formation)
    assert suivi.dialogues == []


# --- 9. mobile ----------------------------------------------------------------------------------


@pytest.fixture
def page_mobile(playwright_instance_mobile):
    contexte, page = playwright_instance_mobile
    yield page
    contexte.close()


@pytest.fixture
def playwright_instance_mobile(chromium, _playwright):
    appareil = _playwright.devices["Pixel 7"]  # Chromium, 412 x 915, écran tactile
    contexte = chromium.new_context(**appareil, locale="fr-FR")
    yield contexte, contexte.new_page()


def _cibles_trop_petites(page, minimum=44):
    return page.evaluate(
        """(min) => [...document.querySelectorAll(
            'main a, main button, main input:not([type=hidden]), main select, nav a, nav button')]
          .filter(e => e.getClientRects().length)
          .map(e => { const b = (e.closest('label') && e.type === 'checkbox' ? e.closest('label') : e).getBoundingClientRect();
                      return [e.tagName + ':' + (e.textContent.trim().slice(0, 30) || e.name), Math.round(b.height * 10) / 10]; })
          .filter(([, h]) => h < min - 0.5)""",
        minimum,
    )


def test_parcours_mobile_cibles_tactiles_et_tableaux_defilants(page_mobile, site, hygiene_e2e):
    page = page_mobile
    suivi = Suivi(page)
    hygiene_e2e.append(connecter_en_mode_normal(page, site))
    page.goto(f"{site.origine}/formateur")
    # Création sur téléphone, avec appuis tactiles.
    page.get_by_role("link", name="Nouvelle formation").tap()
    page.get_by_label("Nom de la formation").fill("Formation mobile")
    page.get_by_label("Date de début").fill(DEBUT)
    page.get_by_label("Date de fin").fill(FIN)
    assert _cibles_trop_petites(page) == []
    page.get_by_role("button", name="Enregistrer").tap()
    page.wait_for_url(re.compile(r"/formateur/formations/\d+$"))
    formation = page.url
    ajouter = page.get_by_role("button", name="Ajouter", exact=True)
    page.get_by_label("Date", exact=True).fill("2027-03-15")
    page.get_by_label("Heure de début").fill("09:00")
    with page.expect_navigation():
        ajouter.first.tap()
    for prenom in ("Jean", "Jacques"):
        page.get_by_label("Nom", exact=True).fill("DUPONT")
        page.get_by_label("Prénom").fill(prenom)
        with page.expect_navigation():
            ajouter.last.tap()
    assert libelles_publics(page) == ["DUPONT Ja.", "DUPONT Je."]

    # Aucun défilement horizontal de la page ; les tableaux défilent dans leur enveloppe.
    largeur_page = page.evaluate("() => [document.documentElement.scrollWidth, document.documentElement.clientWidth]")
    assert largeur_page[0] <= largeur_page[1], largeur_page
    tableaux = page.evaluate(
        "() => [...document.querySelectorAll('.tableau')].map(t => [t.scrollWidth, t.clientWidth, getComputedStyle(t).overflowX])"
    )
    assert len(tableaux) == 2
    for defilement, visible, debordement in tableaux:
        assert debordement == "auto"
        assert defilement > visible  # le contenu est plus large que l'écran : il faut pouvoir le faire défiler
    # Les actions du tableau (dernière colonne) sont atteignables par défilement horizontal.
    dernier = page.get_by_role("link", name="Modifier DUPONT Jean", exact=True)
    dernier.scroll_into_view_if_needed()
    boite = dernier.bounding_box()
    assert 0 <= boite["x"] and boite["x"] + boite["width"] <= 412

    # Cibles tactiles : tout ce qui se touche mesure au moins 44 px de haut.
    assert _cibles_trop_petites(page) == []
    page.get_by_role("link", name="QR code").tap()
    page.wait_for_url(re.compile(r"/qr$"))
    assert _cibles_trop_petites(page) == []
    boite = page.locator(".qr").bounding_box()
    assert boite["x"] >= 0 and boite["x"] + boite["width"] <= 412  # QR code entier dans la largeur du téléphone
    page.wait_for_function("() => document.images[0].complete")
    assert page.locator(".qr img").evaluate("i => i.naturalWidth") > 0
    page.get_by_role("link", name="Retour à la demi-journée").tap()
    page.wait_for_url(re.compile(r"/demi-journees/\d+$"))
    assert _cibles_trop_petites(page) == []
    page.get_by_role("link", name="Modifier la demi-journée").tap()
    page.wait_for_url(re.compile(r"/modifier$"))
    assert _cibles_trop_petites(page) == [], "modification de la demi-journée"
    page.goto(formation)
    page.get_by_role("link", name="Modifier DUPONT Jean", exact=True).tap()
    page.wait_for_url(re.compile(r"/candidats/\d+/modifier$"))
    assert _cibles_trop_petites(page) == [], "modification du candidat"
    page.goto(f"{site.origine}/formateur/mot-de-passe")
    assert _cibles_trop_petites(page) == [], "changement du mot de passe"
    assert suivi.erreurs_page == []
    for requete in suivi.posts:
        assert requete.all_headers().get("origin") == site.origine
    assert [r for r in suivi.reponses if r[2] == 403] == []


def test_cibles_tactiles_du_tableau_de_bord_sur_telephone(page_mobile, site, hygiene_e2e):
    page = page_mobile
    hygiene_e2e.append(connecter_en_mode_normal(page, site))
    creer_formation(page, site, "Formation mobile")
    page.goto(f"{site.origine}/formateur")
    assert _cibles_trop_petites(page) == []


# --- 10. alignement des formulaires « en ligne » (régression M-2) ------------------------------------


def _geometrie_des_formulaires_en_ligne(page):
    """Pour chaque formulaire en ligne : boîtes de chaque champ, de son libellé `label[for]` et du bouton."""
    return page.evaluate(
        """() => [...document.querySelectorAll('form.formulaire-en-ligne')].map(f => {
            const boite = e => { const b = e.getBoundingClientRect();
                return {x: b.left, haut: b.top, bas: b.bottom, h: b.height}; };
            const champs = [...f.querySelectorAll('input:not([type=hidden]), select')].map(c => {
                const l = f.querySelector('label[for="' + c.id + '"]');
                return {id: c.id, champ: boite(c), libelle: l ? boite(l) : null};
            });
            return {champs, bouton: boite(f.querySelector('button'))};
        })"""
    )


def _verifier_alignement_des_formulaires_en_ligne(page, sur_une_ligne: bool):
    formulaires = _geometrie_des_formulaires_en_ligne(page)
    assert len(formulaires) == 2
    assert [len(f["champs"]) for f in formulaires] == [3, 2]
    for numero, formulaire in enumerate(formulaires):
        for element in formulaire["champs"]:
            assert element["libelle"] is not None, element["id"]
            libelle, champ = element["libelle"], element["champ"]
            assert libelle["bas"] <= champ["haut"] + 0.5, ("libellé pas au-dessus", element["id"], libelle, champ)
            assert abs(libelle["x"] - champ["x"]) <= 2, ("libellé pas aligné à gauche", element["id"], libelle, champ)
            assert champ["h"] >= 44 - 0.5, ("cible trop petite", element["id"], champ)
        assert formulaire["bouton"]["h"] >= 44 - 0.5
        if sur_une_ligne:
            hauts = [e["champ"]["haut"] for e in formulaire["champs"]]
            assert max(hauts) - min(hauts) <= 2, ("champs pas sur une même ligne", numero, hauts)
    largeurs = page.evaluate("() => [document.documentElement.scrollWidth, document.documentElement.clientWidth]")
    assert largeurs[0] <= largeurs[1], ("défilement horizontal", largeurs)


def test_formulaires_en_ligne_libelles_alignes_a_1280_px(formateur, site):
    """M-2 : sur la page d'une formation, chaque libellé est juste au-dessus de son champ, aligné à gauche."""
    page = formateur
    page.set_viewport_size({"width": 1280, "height": 720})
    creer_formation(page, site)
    _verifier_alignement_des_formulaires_en_ligne(page, sur_une_ligne=True)


def test_formulaires_en_ligne_libelles_alignes_sur_telephone(page_mobile, site, hygiene_e2e):
    page = page_mobile
    hygiene_e2e.append(connecter_en_mode_normal(page, site))
    creer_formation(page, site)
    _verifier_alignement_des_formulaires_en_ligne(page, sur_une_ligne=False)
