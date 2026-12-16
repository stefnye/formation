"""Page des paramètres, logo et cachet, identité du responsable en navigateur réel (tâche T8, parcours 1, 5, 6, 7).

Ce que le client de test de FastAPI ne voit pas : l'en-tête `Origin` calculé par le navigateur sur les POST
`application/x-www-form-urlencoded` (route 42) et `multipart/form-data` (routes 43 et 44), la sélection d'un fichier
(`set_input_files`), l'aperçu affiché (`naturalWidth`), le téléchargement du PDF avec logo et cachet, le comportement
du navigateur devant un envoi trop gros (413 du middleware, avant lecture du corps), la mise en page à 390 x 844 et
les liens que certains navigateurs créent seuls dans un texte (adresse électronique, numéro de téléphone).

WebKit et Firefox sont paramétrés (fixture `moteur`) : un moteur qui ne se lance pas donne un saut déclaré
« NON VÉRIFIÉ », jamais un succès. Données fictives, secrets aléatoires (fixture `site`, donc `hygiene_e2e`).
"""

from __future__ import annotations

import os
import re
import struct
from io import BytesIO

import pytest

pytest.importorskip("playwright.sync_api", reason="Playwright n'est pas installé (extra « navigateur »)")
pytest.importorskip("pypdf", reason="pypdf n'est pas installé (extra « test »)")

from PIL import Image  # noqa: E402
from playwright.sync_api import expect  # noqa: E402

from tests.conftest import (  # noqa: E402
    APPAREIL_IMAGE_TEST,
    CONTACT_DONNEES_TEST,
    NOM_FICHIER_IMAGE_TEST,
    NOM_FORMATEUR_ENTETE_TEST,
    NUMERO_DECLARATION_TEST,
    ORGANISME_ENTETE_TEST,
)
from tests.e2e.conftest import (  # noqa: E402
    CONTACT_TELEPHONE_E2E,
    DONNEES_PARAMETRES_E2E,
    VALEUR_PIEGEE_E2E,
    connecter_en_mode_normal,
)
from tests.e2e.test_emargement_navigateur import heure_de_seance  # noqa: E402
from tests.e2e.test_export_pdf_navigateur import (  # noqa: E402
    enregistrer_parametres,
    images_d_une_page,
    ouvrir_les_parametres,
    telecharger,
    verifier_suivi,
)
from tests.e2e.test_gestion_formations_navigateur import (  # noqa: E402
    Suivi,
    ajouter_candidat,
    ajouter_demi_journee,
    creer_formation,
)
from tests.e2e.test_kiosque_navigateur import KIOSQUE  # noqa: E402

pytestmark = pytest.mark.navigateur

MOTEURS = ["chromium", "webkit", "firefox"]
MESSAGE_TAILLE = "L'image dépasse 400 Kio."
MESSAGE_413 = "Requête trop volumineuse."


@pytest.fixture(params=MOTEURS)
def moteur(request, _playwright):
    """Moteur de navigateur paramétré ; saut déclaré « NON VÉRIFIÉ » s'il ne se lance pas (jamais compté vert)."""
    nom = request.param
    try:
        navigateur = getattr(_playwright, nom).launch()
    except Exception as erreur:
        pytest.skip(f"NON VÉRIFIÉ : {nom} indisponible ({type(erreur).__name__})")
    yield navigateur
    navigateur.close()


def contexte_bureau(navigateur):
    return navigateur.new_context(locale="fr-FR", viewport={"width": 1280, "height": 720})


def image_unie(taille=(300, 200), couleur=(200, 30, 30), format="PNG", exif=False) -> bytes:
    image = Image.new("RGB", taille, couleur)
    sortie = BytesIO()
    image.save(sortie, format=format)
    octets = sortie.getvalue()
    if exif:  # métadonnée qui ne doit ressortir de nulle part : modèle d'appareil, segment APP1 écrit à la main
        octets = octets[:2] + segment_exif_modele(APPAREIL_IMAGE_TEST) + octets[2:]
    return octets


def segment_exif_modele(modele: str) -> bytes:
    """Segment JPEG APP1 « Exif » portant la seule étiquette Model (0x0110). Écrit sans Pillow : sa journalisation
    de débogage (activée par `hygiene_e2e`) écrirait la valeur dans les journaux du test lui-même."""
    valeur = modele.encode("ascii") + b"\x00"
    tiff = b"II*\x00\x08\x00\x00\x00" + struct.pack("<H", 1) + struct.pack("<HHII", 0x0110, 2, len(valeur), 26)
    tiff += b"\x00\x00\x00\x00" + valeur
    corps = b"Exif\x00\x00" + tiff
    return b"\xff\xe1" + struct.pack(">H", len(corps) + 2) + corps


def image_de_taille(octets_cibles: int) -> bytes:
    """PNG de bruit (incompressible) d'environ `octets_cibles` octets, dans les limites de dimensions."""
    largeur = 500
    hauteur = max(16, octets_cibles // (largeur * 3))
    image = Image.frombytes("RGB", (largeur, hauteur), os.urandom(largeur * hauteur * 3))
    sortie = BytesIO()
    image.save(sortie, format="PNG", compress_level=1)
    return sortie.getvalue()


def charge_utile(octets: bytes, nom: str = "logo.png", type_mime: str = "image/png") -> dict:
    return {"name": nom, "mimeType": type_mime, "buffer": octets}


def envoyer_image(page, nature: str, octets: bytes, nom="logo.png", type_mime="image/png") -> None:
    titre = "logo" if nature == "logo" else "cachet"
    page.get_by_label(f"{titre.capitalize()} (fichier image)", exact=True).set_input_files(charge_utile(octets, nom, type_mime))
    page.get_by_role("button", name=f"Envoyer le {titre}", exact=True).click()


def apercu_visible(page, nature: str) -> bool:
    return page.get_by_role("img", name=f"{nature.capitalize()} enregistré").count() == 1


# --- le site ajoute les données saisies aux interdits des journaux ---------------------------------------


def test_le_site_ajoute_les_donnees_des_parametres_aux_interdits(site, hygiene_e2e):
    """Branchement `_serveur` -> `hygiene_e2e` pour les valeurs saisies par T8 (même garde que celle des noms)."""
    assert set(DONNEES_PARAMETRES_E2E) <= set(hygiene_e2e)
    assert {NOM_FORMATEUR_ENTETE_TEST, ORGANISME_ENTETE_TEST, NUMERO_DECLARATION_TEST, CONTACT_DONNEES_TEST} <= set(
        hygiene_e2e
    )
    assert {NOM_FICHIER_IMAGE_TEST, APPAREIL_IMAGE_TEST, VALEUR_PIEGEE_E2E, CONTACT_TELEPHONE_E2E} <= set(hygiene_e2e)


# --- parcours 1 : paramètres par le formulaire --------------------------------------------------------------


def test_parametres_origin_exact_cases_decochees_recochees_et_valeur_piegee(moteur, site, hygiene_e2e):
    contexte = contexte_bureau(moteur)
    page = contexte.new_page()
    suivi = Suivi(page)
    try:
        hygiene_e2e.append(connecter_en_mode_normal(page, site))
        ouvrir_les_parametres(page, site)
        case = page.get_by_label("Imprimer une case de signature du formateur en bas de chaque feuille", exact=True)
        cachet = page.get_by_label("Imprimer le cachet sur les feuilles", exact=True)

        # Saisie nominale, cases cochées : le formulaire, rechargé, montre les valeurs enregistrées.
        enregistrer_parametres(
            page, nom=NOM_FORMATEUR_ENTETE_TEST, organisme=ORGANISME_ENTETE_TEST, numero=NUMERO_DECLARATION_TEST,
            contact=CONTACT_DONNEES_TEST, case_signature=True, cachet=True,
        )
        assert page.url == f"{site.origine}/formateur/parametres?enregistre=1"
        assert page.get_by_label("Nom du formateur", exact=True).input_value() == NOM_FORMATEUR_ENTETE_TEST
        assert page.get_by_label("Organisme", exact=True).input_value() == ORGANISME_ENTETE_TEST
        assert page.get_by_label("Numéro de déclaration d'activité", exact=True).input_value() == NUMERO_DECLARATION_TEST
        assert case.is_checked() and cachet.is_checked()

        # Cases décochées puis recochées : l'état enregistré suit, à chaque enregistrement.
        enregistrer_parametres(page, case_signature=False, cachet=False)
        page.goto(f"{site.origine}/formateur/parametres")
        assert not case.is_checked() and not cachet.is_checked()
        assert page.get_by_label("Organisme", exact=True).input_value() == ORGANISME_ENTETE_TEST  # champs inchangés
        enregistrer_parametres(page, case_signature=True, cachet=True)
        page.goto(f"{site.origine}/formateur/parametres")
        assert case.is_checked() and cachet.is_checked()

        # Valeur piégée : texte littéral dans le champ, aucun dialogue, aucun élément créé.
        enregistrer_parametres(page, organisme=VALEUR_PIEGEE_E2E)
        assert page.get_by_label("Organisme", exact=True).input_value() == VALEUR_PIEGEE_E2E
        page.wait_for_timeout(300)  # un `onerror` aurait eu le temps de s'exécuter
        assert page.locator("img[src='x'], [onerror]").count() == 0

        # Origin exact sur chaque POST, aucune 403 : trois enregistrements, deux POST de cases, un piégé.
        posts = [p for p in suivi.posts if p.url.endswith("/formateur/parametres")]
        assert len(posts) == 4
        assert {p.all_headers()["origin"] for p in posts} == {site.origine}
        assert [r[2] for r in suivi.reponses if r[0] == "POST" and r[1].endswith("/formateur/parametres")] == [303] * 4
        verifier_suivi(suivi, site.origine)
    finally:
        contexte.close()


# --- parcours 5 : page des paramètres sur téléphone (390 x 844) --------------------------------------------------


def test_page_des_parametres_en_390_x_844_champs_et_boutons_utilisables(chromium, site, hygiene_e2e):
    contexte = chromium.new_context(
        locale="fr-FR", viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True, device_scale_factor=2
    )
    page = contexte.new_page()
    suivi = Suivi(page)
    try:
        hygiene_e2e.append(connecter_en_mode_normal(page, site))
        ouvrir_les_parametres(page, site)
        geometrie = page.evaluate(
            "() => ({sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth})"
        )
        assert geometrie["sw"] <= geometrie["cw"], geometrie  # aucun défilement horizontal
        # Champs de texte, fichiers et boutons : dans la largeur de l'écran, cible tactile d'au moins 44 px de haut.
        for selecteur in ("input[type=text]", "input[type=file]", "button[type=submit]", "a.bouton-secondaire"):
            for element in page.locator(selecteur).all():
                boite = element.bounding_box()
                assert boite is not None
                assert boite["x"] >= 0 and boite["x"] + boite["width"] <= 390, (selecteur, boite)
                assert boite["height"] >= 44, (selecteur, boite)
        # Chaque champ a son libellé (accessibilité de base) ; le libellé d'une case la coche au toucher.
        for libelle in ("Nom du formateur", "Organisme", "Numéro de déclaration d'activité", "Contact pour les données personnelles"):
            expect(page.get_by_label(libelle, exact=True)).to_be_visible()
        etiquette = page.get_by_text("Imprimer le cachet sur les feuilles", exact=True)
        case_cachet = page.get_by_label("Imprimer le cachet sur les feuilles", exact=True)
        avant = case_cachet.is_checked()
        etiquette.tap()
        assert case_cachet.is_checked() is (not avant)
        # Saisie et envoi au toucher.
        page.get_by_label("Nom du formateur", exact=True).fill(NOM_FORMATEUR_ENTETE_TEST)
        page.get_by_role("button", name="Enregistrer", exact=True).scroll_into_view_if_needed()
        with page.expect_navigation():
            page.get_by_role("button", name="Enregistrer", exact=True).tap()
        expect(page.get_by_role("status")).to_have_text("Paramètres enregistrés.")
        assert page.get_by_label("Nom du formateur", exact=True).input_value() == NOM_FORMATEUR_ENTETE_TEST
        assert case_cachet.is_checked() is (not avant)
        verifier_suivi(suivi, site.origine)
    finally:
        contexte.close()


# --- parcours 6 : logo et cachet ---------------------------------------------------------------------------------


def test_logo_et_cachet_envoi_apercu_pdf_taille_et_suppression(moteur, site, hygiene_e2e, tmp_path):
    contexte = contexte_bureau(moteur)
    page = contexte.new_page()
    suivi = Suivi(page)
    reponses_images = []
    page.on("response", lambda r: reponses_images.append(r) if "/formateur/parametres/images/" in r.url else None)
    try:
        hygiene_e2e.append(connecter_en_mode_normal(page, site))
        debut, fin, creneau, heure = heure_de_seance()
        creer_formation(page, site, "Formation images", debut, fin)
        formation_url = page.url
        ajouter_demi_journee(page, debut, creneau, heure)
        ajouter_candidat(page, "DUPONT", "Marie")
        ouvrir_les_parametres(page, site)
        assert not apercu_visible(page, "logo") and not apercu_visible(page, "cachet")

        # --- logo PNG, puis cachet JPEG (nom d'origine et modèle d'appareil à ne jamais retrouver) --------------------
        envoyer_image(page, "logo", image_unie((320, 160)))
        page.wait_for_url(f"{site.origine}/formateur/parametres?enregistre=1")
        expect(page.get_by_role("status")).to_have_text("Paramètres enregistrés.")
        envoyer_image(
            page, "cachet", image_unie((240, 240), (20, 30, 160), "JPEG", exif=True), NOM_FICHIER_IMAGE_TEST, "image/jpeg"
        )
        page.wait_for_url(f"{site.origine}/formateur/parametres?enregistre=1")
        page.wait_for_function("() => [...document.images].every(i => i.complete)")
        for nature, largeur in (("logo", 320), ("cachet", 240)):
            apercu = page.get_by_role("img", name=f"{nature.capitalize()} enregistré")
            expect(apercu).to_be_visible()
            assert apercu.evaluate("i => i.naturalWidth") == largeur  # image décodée par le navigateur
        posts = [p for p in suivi.posts if "/formateur/parametres/images/" in p.url]
        assert [p.url.rsplit("/", 1)[1] for p in posts] == ["logo", "cachet"]
        for post in posts:
            en_tetes = post.all_headers()
            assert en_tetes["origin"] == site.origine
            assert en_tetes["content-type"].startswith("multipart/form-data; boundary=")
        assert [r[2] for r in suivi.reponses if r[0] == "POST" and "/images/" in r[1]] == [303, 303]
        # Aperçu : `image/png`, jamais le type d'origine ni le nom d'origine ; aucune trace du modèle d'appareil.
        apercus = [r for r in reponses_images if r.url.endswith(".png") and r.request.method == "GET"]
        assert {r.url.rsplit("/", 1)[1] for r in apercus} == {"logo.png", "cachet.png"}
        for reponse in apercus:
            assert reponse.status == 200
            assert reponse.headers["content-type"] == "image/png"
            assert reponse.headers["x-content-type-options"] == "nosniff"
            assert "no-store" in reponse.headers["cache-control"]
            assert NOM_FICHIER_IMAGE_TEST not in reponse.headers["content-disposition"]
            octets = page.request.get(reponse.url).body()  # `reponse.body()` n'existe plus après une navigation
            assert octets.startswith(b"\x89PNG") and APPAREIL_IMAGE_TEST.encode() not in octets
        assert NOM_FICHIER_IMAGE_TEST not in page.content()

        # --- case du cachet cochée : PDF avec logo et cachet ; décochée : logo seul --------------------------------
        enregistrer_parametres(page, cachet=True)
        page.goto(formation_url)
        lien = page.get_by_role("link", name="Télécharger toutes les feuilles (PDF)")
        avec = telecharger(page, lien.click, tmp_path)
        assert len(images_d_une_page(avec.lecteur.pages[0])) == 2  # logo et cachet, aucune signature
        assert APPAREIL_IMAGE_TEST.encode() not in avec.octets and NOM_FICHIER_IMAGE_TEST.encode() not in avec.octets
        ouvrir_les_parametres(page, site)
        enregistrer_parametres(page, cachet=False)
        page.goto(formation_url)
        sans = telecharger(page, page.get_by_role("link", name="Télécharger toutes les feuilles (PDF)").click, tmp_path)
        assert len(images_d_une_page(sans.lecteur.pages[0])) == 1  # le logo seul : le cachet enregistré n'est pas imprimé

        # --- 450 Kio : message de la route (400), formulaire utilisable, image enregistrée conservée ------------------
        ouvrir_les_parametres(page, site)
        envoyer_image(page, "logo", image_de_taille(450 * 1024))
        expect(page.get_by_role("alert")).to_have_text(MESSAGE_TAILLE)
        assert [r[2] for r in suivi.reponses if r[0] == "POST" and r[1].endswith("/images/logo")][-1] == 400
        page.wait_for_function("() => [...document.images].every(i => i.complete)")
        assert page.get_by_role("img", name="Logo enregistré").evaluate("i => i.naturalWidth") == 320
        ouvrir_les_parametres(page, site)

        # --- 600 Kio : refus du middleware (F31) ; on rapporte ce que voit le navigateur ----------------------------
        evenements = []
        page.on("response", lambda r: evenements.append(("reponse", r.status, r.url)))
        page.on("requestfailed", lambda r: evenements.append(("coupure", r.failure, r.url)))
        envoyer_image(page, "logo", image_de_taille(600 * 1024))
        page.wait_for_timeout(1500)
        refus = [e for e in evenements if e[2].endswith("/formateur/parametres/images/logo")]
        assert len(refus) == 1, evenements
        if refus[0][0] == "reponse":  # cas observé en Chromium : la page 413 du middleware, lisible
            assert refus[0][1] == 413
            expect(page.get_by_role("heading", name="Erreur 413")).to_be_visible()
            expect(page.get_by_text(MESSAGE_413)).to_be_visible()
            expect(page.get_by_text(MESSAGE_TAILLE)).to_be_visible()  # limite chiffrée (C9)
            lien_retour = page.get_by_role("link", name="Retour aux paramètres")
            assert lien_retour.get_attribute("href") == "/formateur/parametres"
            lien_retour.click()  # le lien (et non l'historique) ramène aux paramètres
            page.wait_for_url(f"{site.origine}/formateur/parametres")
            expect(page.get_by_role("heading", name="Paramètres des feuilles PDF")).to_be_visible()
            page.wait_for_function("() => [...document.images].every(i => i.complete)")
            apercu_logo = page.get_by_role("img", name="Logo enregistré")  # l'ancien logo est toujours affiché
            expect(apercu_logo).to_be_visible()
            assert apercu_logo.evaluate("i => i.naturalWidth") == 320
        else:  # coupure de connexion : la page des paramètres reste affichée, sans message
            expect(page.get_by_role("heading", name="Paramètres des feuilles PDF")).to_be_visible()
        # Rien n'a été écrit : l'aperçu est toujours celui du logo de 320 pixels, et le formulaire fonctionne encore.
        ouvrir_les_parametres(page, site)
        page.wait_for_function("() => [...document.images].every(i => i.complete)")
        assert page.get_by_role("img", name="Logo enregistré").evaluate("i => i.naturalWidth") == 320

        # --- suppression : aperçu absent, route 45 en 404 --------------------------------------------------------------
        for nature in ("logo", "cachet"):
            with page.expect_navigation():
                page.get_by_role("button", name=f"Supprimer le {nature}", exact=True).click()
            assert not apercu_visible(page, nature)
            absent = page.request.get(f"{site.origine}/formateur/parametres/images/{nature}.png")
            assert absent.status == 404
        assert page.get_by_role("button", name="Supprimer le logo").count() == 0
        suppressions = [p for p in suivi.posts if p.url.endswith("/supprimer")]
        assert len(suppressions) == 2 and {p.all_headers()["origin"] for p in suppressions} == {site.origine}
        assert [r[2] for r in suivi.reponses if r[1].endswith("/supprimer")] == [303, 303]
        # Seules les réponses 400 (450 Kio) et 413 / coupure (600 Kio) sont des refus : jamais de 403.
        verifier_suivi(suivi, site.origine)
    finally:
        contexte.close()


# --- parcours 7 : identité du responsable sous la mention ----------------------------------------------------------


LIGNES_IDENTITE = "p.information"


def lignes_de_la_mention(page) -> list[str]:
    return [re.sub(r"\s+", " ", t).strip() for t in page.locator(LIGNES_IDENTITE).all_inner_texts()]


def verifier_sans_lien_de_plus(page, attendus: list[str]) -> None:
    """Aucun lien dans la mention, aucun `tel:` ni `mailto:` dans la page : seuls les liens de navigation attendus."""
    assert page.locator(f"{LIGNES_IDENTITE} a").count() == 0
    liens = page.eval_on_selector_all("a[href]", "els => els.map(e => e.getAttribute('href'))")
    assert not [h for h in liens if h.startswith(("tel:", "mailto:", "http"))], liens
    assert liens == attendus, liens


def test_identite_du_responsable_sur_la_liste_publique_et_celle_du_kiosque(moteur, site, hygiene_e2e):
    contexte = contexte_bureau(moteur)
    page = contexte.new_page()
    suivi = Suivi(page)
    telephone = moteur.new_context(locale="fr-FR", viewport={"width": 390, "height": 844})
    try:
        mot_de_passe = connecter_en_mode_normal(page, site)
        hygiene_e2e.append(mot_de_passe)
        debut, fin, creneau, heure = heure_de_seance()
        creer_formation(page, site, "Formation identité", debut, fin)
        ajouter_demi_journee(page, debut, creneau, heure)
        ajouter_candidat(page, "DUPONT", "Marie")
        page.get_by_role("link", name="QR code").click()
        page.wait_for_url(re.compile(r"/qr$"))
        url_qr = page.locator(".qr-url").inner_text().strip()
        identifiant_dj = re.search(r"/demi-journees/(\d+)/qr$", page.url).group(1)
        demi_journee_url = f"{site.origine}/formateur/demi-journees/{identifiant_dj}"
        ouvrir_les_parametres(page, site)

        mobile = telephone.new_page()
        suivi_mobile = Suivi(mobile)
        liste_publique = ["/e/" + url_qr.rsplit("/", 1)[1] + "/candidats/1"]  # lien du seul candidat

        def ouvrir_liste_publique():
            mobile.goto(url_qr)
            expect(mobile.get_by_role("link", name="DUPONT M.")).to_be_visible()

        # --- identité et contact en forme d'adresse électronique : deux lignes, dans l'ordre, sans lien -----------------
        enregistrer_parametres(
            page, nom=NOM_FORMATEUR_ENTETE_TEST, organisme=ORGANISME_ENTETE_TEST, contact=CONTACT_DONNEES_TEST
        )
        ouvrir_liste_publique()
        lignes = lignes_de_la_mention(mobile)
        assert len(lignes) == 3 and lignes[0].startswith("Vos données personnelles")
        assert lignes[1] == f"Responsable du traitement : {NOM_FORMATEUR_ENTETE_TEST}, {ORGANISME_ENTETE_TEST}"
        assert lignes[2] == f"Contact pour les données personnelles : {CONTACT_DONNEES_TEST}"
        verifier_sans_lien_de_plus(mobile, liste_publique)
        for ligne in mobile.locator(LIGNES_IDENTITE).all():  # visible en entier, rien de coupé à 390 px de large
            boite = ligne.bounding_box()
            assert boite["x"] >= 0 and boite["x"] + boite["width"] <= 390
            assert ligne.evaluate("e => e.scrollWidth <= e.clientWidth + 1")
        assert mobile.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")

        # --- contact en forme de numéro de téléphone : aucun lien créé, WebKit compris -----------------------------------
        enregistrer_parametres(page, contact=f"{CONTACT_TELEPHONE_E2E} ou {CONTACT_DONNEES_TEST}")
        ouvrir_liste_publique()
        assert lignes_de_la_mention(mobile)[2] == (
            f"Contact pour les données personnelles : {CONTACT_TELEPHONE_E2E} ou {CONTACT_DONNEES_TEST}"
        )
        verifier_sans_lien_de_plus(mobile, liste_publique)

        # --- valeur piégée : texte littéral, aucun dialogue, aucun élément créé ----------------------------------------------
        enregistrer_parametres(page, organisme=VALEUR_PIEGEE_E2E)
        ouvrir_liste_publique()
        mobile.wait_for_timeout(300)
        assert lignes_de_la_mention(mobile)[1] == f"Responsable du traitement : {NOM_FORMATEUR_ENTETE_TEST}, {VALEUR_PIEGEE_E2E}"
        assert mobile.locator("img, [onerror]").count() == 0
        assert suivi_mobile.dialogues == []

        # --- liste du kiosque : mêmes lignes, aucun lien hors du kiosque ------------------------------------------------------
        enregistrer_parametres(page, organisme=ORGANISME_ENTETE_TEST, contact=CONTACT_DONNEES_TEST)
        page.goto(demi_journee_url)
        page.get_by_role("button", name="Signature assistée").click()
        page.wait_for_url(f"{site.origine}{KIOSQUE}")
        lignes = lignes_de_la_mention(page)
        assert len(lignes) == 3
        assert lignes[1] == f"Responsable du traitement : {NOM_FORMATEUR_ENTETE_TEST}, {ORGANISME_ENTETE_TEST}"
        assert lignes[2] == f"Contact pour les données personnelles : {CONTACT_DONNEES_TEST}"
        verifier_sans_lien_de_plus(page, [f"{KIOSQUE}/candidats/1", f"{KIOSQUE}/sortie"])
        assert [m for m in suivi.erreurs_console + suivi_mobile.erreurs_console if "Content Security Policy" in m] == []

        # --- champs vidés : les deux lignes disparaissent de la liste du kiosque, puis de la liste publique ------------------
        page.goto(f"{site.origine}{KIOSQUE}/sortie")
        page.get_by_label("Mot de passe").fill(mot_de_passe)
        page.get_by_role("button", name="Quitter le mode assisté").click()
        page.wait_for_url(demi_journee_url)
        enregistrer_parametres_apres_sortie(page, site)
        ouvrir_liste_publique()
        lignes = lignes_de_la_mention(mobile)
        assert len(lignes) == 1 and lignes[0].startswith("Vos données personnelles")
        assert "Responsable du traitement" not in mobile.content() and "Contact pour les données" not in mobile.content()
        verifier_sans_lien_de_plus(mobile, liste_publique)
        page.goto(demi_journee_url)
        page.get_by_role("button", name="Signature assistée").click()
        page.wait_for_url(f"{site.origine}{KIOSQUE}")
        assert len(lignes_de_la_mention(page)) == 1
        verifier_suivi(suivi, site.origine)
        assert suivi_mobile.dialogues == [] and suivi_mobile.erreurs_page == []
    finally:
        telephone.close()
        contexte.close()


def enregistrer_parametres_apres_sortie(page, site) -> None:
    """Vide les quatre champs de l'identité et du contact, enregistre (route 42)."""
    ouvrir_les_parametres(page, site)
    enregistrer_parametres(page, nom="", organisme="", numero="", contact="")
