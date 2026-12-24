"""Routes 41 à 45 : paramètres de l'en-tête des feuilles PDF, logo et cachet (F12, F22, F28 à F35, F42).

CSRF générique et états de session : tests/test_main.py.
"""

import re
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image

from app.modeles import images_entete, parametres
from app.routes import parametres as routes_parametres
from app.services.images_entete import MESSAGES, TAILLE_MAX_IMAGE, valider
from tests.conftest import (
    APPAREIL_IMAGE_TEST,
    CONTACT_DONNEES_TEST,
    GPS_LATITUDE_IMAGE_TEST,
    GPS_LONGITUDE_IMAGE_TEST,
    NOM_FICHIER_IMAGE_TEST,
    NOM_FORMATEUR_ENTETE_TEST,
    NUMERO_DECLARATION_GROUPE_TEST,
    NUMERO_DECLARATION_TEST,
    ORGANISME_ENTETE_TEST,
    PNG_TEST,
    URL_PUBLIQUE_TEST,
)

URL = "/formateur/parametres"


def valides(**remplacements):
    return {
        "nom_formateur": NOM_FORMATEUR_ENTETE_TEST,
        "organisme": ORGANISME_ENTETE_TEST,
        "case_signature_formateur": "oui",
        **remplacements,
    }


def poster(formateur, donnees):
    return formateur.client.post(URL, data={**donnees, "csrf": formateur.csrf}, follow_redirects=False)


def etat(connexion):
    return connexion.execute("SELECT * FROM parametres").fetchall()


def test_page_par_defaut(formateur):
    html = formateur.client.get(URL).text
    for fragment in ('action="/formateur/parametres"', 'name="csrf"', 'maxlength="120"', 'maxlength="200"', "novalidate"):
        assert fragment in html
    assert 'for="nom_formateur"' in html and 'for="organisme"' in html and 'for="case_signature_formateur"' in html
    assert "checked" in html  # défaut de la base : case cochée
    assert "Paramètres enregistrés." not in html


def test_lien_dans_la_navigation(formateur):
    assert 'href="/formateur/parametres"' in formateur.client.get("/formateur").text


def test_nominal(formateur, connexion):
    reponse = poster(formateur, valides(nom_formateur="  Formateur-Entete-Test  ", organisme="Organisme   Entete-Test"))
    assert reponse.status_code == 303 and reponse.headers["location"] == "/formateur/parametres?enregistre=1"
    lu = parametres.lire(connexion)
    assert (lu.nom_formateur, lu.organisme, lu.case_signature_formateur) == (
        "Formateur-Entete-Test", "Organisme Entete-Test", True
    )
    page = formateur.client.get(reponse.headers["location"])
    assert page.status_code == 200 and "Paramètres enregistrés." in page.text
    assert NOM_FORMATEUR_ENTETE_TEST in page.text
    # sans le paramètre d'URL, le message disparaît
    assert "Paramètres enregistrés." not in formateur.client.get(URL).text


REFUS = [
    ("nom de 121 caractères", valides(nom_formateur="a" * 121)),
    ("organisme de 201 caractères", valides(organisme="b" * 201)),
    ("caractère nul", valides(nom_formateur="Nom\x00piégé")),
    ("DEL", valides(organisme="Org\x7fpiégée")),
    ("inversion bidirectionnelle", valides(nom_formateur="Nom\u202epiégé")),
    ("espace de largeur nulle", valides(organisme="Org\u200bpiégée")),
    ("case « 1 »", valides(case_signature_formateur="1")),
    ("case « on »", valides(case_signature_formateur="on")),
    ("case vide", valides(case_signature_formateur="")),
    ("case répétée", valides(case_signature_formateur=["oui", "oui"])),
    ("case « Oui »", valides(case_signature_formateur="Oui")),
]


@pytest.mark.parametrize("cas, donnees", REFUS, ids=[c for c, _ in REFUS])
def test_refus_400_rien_ecrit_valeur_reaffichee_echappee(formateur, connexion, cas, donnees):
    avant = etat(connexion)
    reponse = poster(formateur, donnees)
    assert reponse.status_code == 400, cas
    assert etat(connexion) == avant
    assert 'role="alert"' in reponse.text



def test_message_de_refus_sans_la_valeur(formateur):
    reponse = poster(formateur, valides(nom_formateur="Piege-" + "a" * 130))
    assert reponse.status_code == 400
    assert "Nom du formateur : Ce champ ne doit pas dépasser 120 caractères." in reponse.text
    assert "Piege-" not in reponse.text.split('role="alert"')[1].split("</div>")[0]


def test_bornes_acceptees(formateur, connexion):
    assert poster(formateur, valides(nom_formateur="a" * 120, organisme="b" * 200)).status_code == 303
    lu = parametres.lire(connexion)
    assert (len(lu.nom_formateur), len(lu.organisme)) == (120, 200)


def test_case_absente_donne_zero_et_oui_donne_un(formateur, connexion):
    donnees = valides()
    del donnees["case_signature_formateur"]
    assert poster(formateur, donnees).status_code == 303
    assert connexion.execute("SELECT case_signature_formateur FROM parametres").fetchone()[0] == 0
    assert "checked" not in formateur.client.get(URL).text
    assert poster(formateur, valides()).status_code == 303
    assert connexion.execute("SELECT case_signature_formateur FROM parametres").fetchone()[0] == 1
    assert "checked" in formateur.client.get(URL).text


def test_vider_les_deux_champs_est_permis(formateur, connexion):
    assert poster(formateur, valides()).status_code == 303
    assert poster(formateur, valides(nom_formateur="", organisme="  ")).status_code == 303
    lu = parametres.lire(connexion)
    assert (lu.nom_formateur, lu.organisme) == ("", "")


def test_xss_echappe_dans_l_attribut_value(formateur, connexion):
    piege = '"><script>alert(1)</script>'
    # refus (case invalide) : valeurs soumises réaffichées
    reponse = poster(formateur, valides(nom_formateur=piege, organisme=piege, case_signature_formateur="1"))
    assert reponse.status_code == 400
    assert "<script>alert(1)</script>" not in reponse.text
    assert reponse.text.count("&#34;&gt;&lt;script&gt;alert(1)&lt;/script&gt;") == 2
    # succès : valeurs relues de la base
    assert poster(formateur, valides(nom_formateur=piege, organisme=piege)).status_code == 303
    page = formateur.client.get(URL).text
    assert "<script>alert(1)</script>" not in page
    assert page.count("&#34;&gt;&lt;script&gt;alert(1)&lt;/script&gt;") == 2


@pytest.mark.parametrize("valeur", ["<script>alert(1)</script>", "0", "oui", "1 ", ""])
def test_parametre_enregistre_jamais_reflete(formateur, valeur):
    page = formateur.client.get(URL, params={"enregistre": valeur}).text
    assert "<script>" not in page and "alert(1)" not in page
    assert "Paramètres enregistrés." not in page


def test_enregistre_un_affiche_le_message(formateur):
    assert "Paramètres enregistrés." in formateur.client.get(URL, params={"enregistre": "1"}).text


def test_journal_sans_valeur(formateur, caplog):
    poster(formateur, valides())
    messages = [r.getMessage() for r in caplog.get_records("call") if r.name == "emargement.parametres"]
    assert messages == ["Paramètres des feuilles enregistrés"]


# =====================================================================================================
# Numéro de déclaration d'activité, contact, case du cachet : route 42 étendue (F28, F29, F42, F44)
# =====================================================================================================


def alerte(html):
    """Texte du bandeau d'erreur, apostrophes et guillemets décodés."""
    import html as outil_html

    assert 'role="alert"' in html
    return outil_html.unescape(html.split('role="alert"')[1].split("</div>")[0])


def champ(html, nom):
    """Valeur (échappée) de l'attribut `value` du champ `nom`."""
    trouve = re.search(rf'<input[^>]*name="{nom}"[^>]*value="([^"]*)"', html)
    assert trouve, nom
    return trouve.group(1)


def lu(connexion):
    return parametres.lire(connexion)


@pytest.mark.parametrize(
    "saisi, stocke",
    [
        ("", ""),
        ("   ", ""),
        (" 11 75 12345 75 ", "11 75 12345 75"),  # espaces internes conservées
        ("11   75  12345 75", "11 75 12345 75"),  # suites d'espaces réduites seulement
        ("1234567890a", "1234567890a"),  # aucun contrôle de chiffres (F28 révisée)
        ("NDA 75/2027", "NDA 75/2027"),
        ("a" * 20, "a" * 20),
        ("  " + "a" * 20 + "  ", "a" * 20),  # 20 caractères après normalisation
        ("a" * 10 + "     " + "b" * 9, "a" * 10 + " " + "b" * 9),  # 24 bruts, 20 après réduction
        ("é" * 20, "é" * 20),
    ],
)
def test_numero_normalise_et_accepte(formateur, connexion, saisi, stocke):
    reponse = poster(formateur, valides(numero_declaration=saisi))
    assert reponse.status_code == 303, saisi
    assert lu(connexion).numero_declaration == stocke
    assert champ(formateur.client.get(URL).text, "numero_declaration") == stocke  # réaffiché tel que stocké


@pytest.mark.parametrize(
    "saisi, message",
    [
        ("a" * 21, "Ce champ ne doit pas dépasser 20 caractères."),
        ("1234567890123456789 0", "Ce champ ne doit pas dépasser 20 caractères."),
        ("11\x0075", "Ce champ contient un caractère non autorisé."),
        ("11\u202e75", "Ce champ contient un caractère non autorisé."),
        ("11\u200b75", "Ce champ contient un caractère non autorisé."),
    ],
    ids=["21-caracteres", "21-avec-espace", "nul", "inversion-bidirectionnelle", "largeur-nulle"],
)
def test_numero_refuse_400_message_sans_la_valeur_rien_ecrit(formateur, connexion, saisi, message):
    assert poster(formateur, valides(numero_declaration="AVANT-OK")).status_code == 303
    avant = etat(connexion)
    reponse = poster(formateur, valides(numero_declaration=saisi, nom_formateur="Autre"))
    assert reponse.status_code == 400
    assert f"Numéro de déclaration d'activité : {message}" in alerte(reponse.text)
    assert saisi.strip() not in alerte(reponse.text)  # la valeur n'est pas reprise dans le message
    assert etat(connexion) == avant
    assert lu(connexion).numero_declaration == "AVANT-OK"


def test_numero_de_20_caracteres_accepte_et_de_21_refuse_borne_exacte(formateur, connexion):
    assert poster(formateur, valides(numero_declaration="x" * 20)).status_code == 303
    assert poster(formateur, valides(numero_declaration="x" * 21)).status_code == 400
    assert len(lu(connexion).numero_declaration) == 20


@pytest.mark.parametrize(
    "saisi, stocke",
    [
        ("", ""),
        ("  ", ""),
        ("mailto:x@exemple.invalid", "mailto:x@exemple.invalid"),  # du texte, jamais un lien
        ("12 rue des Tests\n75000 Ville\nFrance", "12 rue des Tests 75000 Ville France"),
        ("12 rue des Tests\r\n75000 Ville", "12 rue des Tests 75000 Ville"),
        ("b" * 200, "b" * 200),
        (" " + "b" * 200 + " ", "b" * 200),
        ("b" * 100 + "     " + "c" * 99, "b" * 100 + " " + "c" * 99),  # 205 bruts, 200 après réduction
    ],
)
def test_contact_normalise_et_accepte(formateur, connexion, saisi, stocke):
    assert poster(formateur, valides(contact_donnees=saisi)).status_code == 303, saisi
    assert lu(connexion).contact_donnees == stocke
    assert champ(formateur.client.get(URL).text, "contact_donnees") == stocke


@pytest.mark.parametrize(
    "saisi, message",
    [
        ("b" * 201, "Ce champ ne doit pas dépasser 200 caractères."),
        ("b" * 100 + " " + "c" * 100, "Ce champ ne doit pas dépasser 200 caractères."),
        ("x@exemple.invalid\u202e", "Ce champ contient un caractère non autorisé."),
        ("x\x00y", "Ce champ contient un caractère non autorisé."),
    ],
    ids=["201", "201-avec-espace", "inversion-bidirectionnelle", "nul"],
)
def test_contact_refuse_400_rien_ecrit(formateur, connexion, saisi, message):
    assert poster(formateur, valides(contact_donnees=CONTACT_DONNEES_TEST)).status_code == 303
    avant = etat(connexion)
    reponse = poster(formateur, valides(contact_donnees=saisi, organisme="Autre"))
    assert reponse.status_code == 400
    assert f"Contact pour les données personnelles : {message}" in alerte(reponse.text)
    assert saisi.strip() not in alerte(reponse.text)
    assert etat(connexion) == avant
    assert lu(connexion).contact_donnees == CONTACT_DONNEES_TEST


def test_contact_et_numero_piegés_echappes_au_refus_et_au_succes(formateur, connexion):
    piege = '"><script>alert(1)</script>'
    echappe = "&#34;&gt;&lt;script&gt;alert(1)&lt;/script&gt;"
    # refus (numéro de 26 caractères) : valeurs soumises réaffichées, échappées
    reponse = poster(formateur, valides(numero_declaration=piege, contact_donnees=piege))
    assert reponse.status_code == 400
    assert "<script>alert(1)</script>" not in reponse.text
    assert reponse.text.count(echappe) == 2
    # succès : contact relu de la base, échappé ; numéro court piégé aussi
    assert poster(formateur, valides(contact_donnees=piege, numero_declaration='"><b>x</b>')).status_code == 303
    page = formateur.client.get(URL).text
    assert "<script>alert(1)</script>" not in page and "<b>x</b>" not in page
    assert page.count(echappe) == 1 and "&#34;&gt;&lt;b&gt;x&lt;/b&gt;" in page


def test_case_cachet_absente_zero_oui_un_et_la_page_la_reflete(formateur, connexion):
    donnees = valides()
    assert "cachet_sur_feuilles" not in donnees
    assert poster(formateur, donnees).status_code == 303
    assert lu(connexion).cachet_sur_feuilles is False  # décochée par défaut
    assert re.search(r'id="cachet_sur_feuilles"[^>]*checked', formateur.client.get(URL).text) is None
    assert poster(formateur, valides(cachet_sur_feuilles="oui")).status_code == 303
    assert lu(connexion).cachet_sur_feuilles is True
    assert re.search(r'id="cachet_sur_feuilles"[^>]*checked', formateur.client.get(URL).text)
    assert poster(formateur, valides()).status_code == 303
    assert lu(connexion).cachet_sur_feuilles is False  # une case décochée enregistre 0


def test_case_cachet_par_defaut_de_la_page_decochee(formateur):
    assert re.search(r'id="cachet_sur_feuilles"[^>]*checked', formateur.client.get(URL).text) is None
    assert 'for="cachet_sur_feuilles"' in formateur.client.get(URL).text


@pytest.mark.parametrize("valeur", ["1", "on", "", "Oui", "true", ["oui", "oui"], ["oui", ""]], ids=repr)
def test_case_cachet_autre_valeur_400_rien_ecrit(formateur, connexion, valeur):
    avant = etat(connexion)
    reponse = poster(formateur, valides(cachet_sur_feuilles=valeur, nom_formateur="Autre"))
    assert reponse.status_code == 400
    assert "La case du cachet n'est pas valide." in alerte(reponse.text)
    assert etat(connexion) == avant


def test_refus_reaffiche_les_trois_nouveaux_champs_et_la_case(formateur):
    reponse = poster(
        formateur,
        valides(numero_declaration="11 75 12345 75", contact_donnees="12 rue X", cachet_sur_feuilles="oui", organisme="o" * 201),
    )
    assert reponse.status_code == 400
    assert champ(reponse.text, "numero_declaration") == "11 75 12345 75"
    assert champ(reponse.text, "contact_donnees") == "12 rue X"
    assert re.search(r'id="cachet_sur_feuilles"[^>]*checked', reponse.text)


def test_valeurs_f12_inchangees(formateur, connexion):
    assert poster(formateur, valides(nom_formateur="  Nom   Test ", organisme="Org  Test")).status_code == 303
    assert (lu(connexion).nom_formateur, lu(connexion).organisme) == ("Nom Test", "Org Test")
    assert poster(formateur, valides(nom_formateur="a" * 121)).status_code == 400
    assert poster(formateur, valides(organisme="b" * 201)).status_code == 400


def test_journal_du_succes_sans_numero_ni_contact(formateur, caplog):
    poster(
        formateur,
        valides(numero_declaration=NUMERO_DECLARATION_GROUPE_TEST, contact_donnees=CONTACT_DONNEES_TEST),
    )
    messages = [r.getMessage() for r in caplog.get_records("call") if r.name == "emargement.parametres"]
    assert messages == ["Paramètres des feuilles enregistrés"]
    tout = " ".join(r.getMessage() for r in caplog.get_records("call"))
    assert NUMERO_DECLARATION_GROUPE_TEST not in tout and CONTACT_DONNEES_TEST not in tout


def test_journal_du_refus_sans_numero_ni_contact(formateur, caplog):
    assert poster(formateur, valides(numero_declaration=NUMERO_DECLARATION_TEST + "x" * 20)).status_code == 400
    assert poster(formateur, valides(contact_donnees=CONTACT_DONNEES_TEST + "b" * 200)).status_code == 400
    tout = " ".join(r.getMessage() for r in caplog.get_records("call"))
    assert NUMERO_DECLARATION_TEST not in tout and CONTACT_DONNEES_TEST not in tout


# =====================================================================================================
# Page 41 : sections, aperçus, formulaires (F32, F34, F41, F42)
# =====================================================================================================

ENVOI = "/formateur/parametres/images"


def test_page_champs_sections_et_phrases_f41(formateur):
    html = formateur.client.get(URL).text
    assert re.search(r'<input type="text" id="contact_donnees" name="contact_donnees"[^>]*maxlength="200"', html)
    assert 'type="email"' not in html and 'type="password"' not in html and "mailto:" not in html
    assert re.search(r'name="numero_declaration"[^>]*maxlength="20"', html)
    assert "Tel qu'il figure sur votre récépissé" in html
    for phrase in (
        (
            "Le nom du formateur, l'organisme et le contact pour les données personnelles s'affichent aussi aux "
            "candidats, sous la mention d'information des listes d'émargement."
        ),
        (
            "Adresse électronique ou postale à laquelle les candidats peuvent exercer leurs droits pendant les 5 ans "
            "de conservation."
        ),
        "PNG ou JPEG, 400 Kio et 1 million de pixels au plus.",
        "Imprimer le cachet sur les feuilles",
    ):
        assert phrase in html, phrase
    for titre in ("En-tête des feuilles", "Informations affichées aux candidats", "Logo", "Cachet"):
        assert f">{titre}</h2>" in html


def test_aucun_apercu_ni_suppression_sans_image(formateur):
    html = formateur.client.get(URL).text
    assert "<img" not in html and "/supprimer" not in html
    assert html.count('enctype="multipart/form-data"') == 2


def test_apercu_seulement_pour_l_image_presente_dimensions_reduites(formateur, connexion):
    images_entete.enregistrer(connexion, "logo", valider(png((400, 200))))
    html = formateur.client.get(URL).text
    assert html.count("<img") == 1
    assert '<img src="/formateur/parametres/images/logo.png" alt="Logo enregistré" width="120" height="60">' in html
    assert f"{ENVOI}/logo/supprimer" in html and f"{ENVOI}/cachet/supprimer" not in html
    images_entete.enregistrer(connexion, "cachet", valider(png((30, 20))))
    html = formateur.client.get(URL).text
    assert html.count("<img") == 2 and 'src="/formateur/parametres/images/cachet.png" alt="Cachet enregistré" width="30" height="20"' in html


def test_formulaires_d_envoi_et_de_suppression(formateur, connexion):
    images_entete.enregistrer(connexion, "logo", valider(PNG_TEST))
    html = formateur.client.get(URL).text
    formulaires = [f for f in re.findall(r"<form .*?</form>", html, re.S) if 'action="/formateur/parametres' in f]
    assert len(formulaires) == 4  # paramètres, envoi du logo, envoi du cachet, suppression du logo
    for formulaire in formulaires:
        assert 'method="post"' in formulaire and "novalidate" in formulaire and f'name="csrf" value="{formateur.csrf}"' in formulaire
        assert re.search(r'action="/formateur/parametres[^"]*"', formulaire)  # action relative
    multipart = [f for f in formulaires if "multipart/form-data" in f]
    assert len(multipart) == 2
    for formulaire in multipart:
        assert 'type="file" id="fichier-' in formulaire and 'name="fichier"' in formulaire
        assert 'accept="image/png,image/jpeg"' in formulaire
    assert "Envoyer le logo" in html and "Envoyer le cachet" in html
    # le formulaire de la route 42 reste séparé et non `multipart`
    assert "multipart" not in formulaires[0]


# =====================================================================================================
# Route 43 : envoi
# =====================================================================================================


def image(format, taille=(64, 48), couleur="red", mode="RGB", **options):
    sortie = BytesIO()
    Image.new(mode, taille, couleur).save(sortie, format=format, **options)
    return sortie.getvalue()


def png(taille=(64, 48), couleur="red"):
    return image("PNG", taille, couleur)


def jpeg(taille=(64, 48), couleur="red"):
    return image("JPEG", taille, couleur)


def photo_indiscrete(format, **options):
    """JPEG ou MPO portant modèle d'appareil et GPS en EXIF. Fabriqué à l'import : Pillow journalise (DEBUG)
    ce qu'il écrit ; les tests n'en lisent que les journaux de la phase « call »."""
    exif = Image.Exif()
    exif[0x0110] = APPAREIL_IMAGE_TEST
    exif[0x0112] = 6
    gps = exif.get_ifd(0x8825)
    gps[1], gps[2], gps[3], gps[4] = "N", (48.0, 51.0, 30.1), "E", (2.0, 17.0, 40.0)
    exif[0x010E] = f"GPS {GPS_LATITUDE_IMAGE_TEST},{GPS_LONGITUDE_IMAGE_TEST}"
    base = Image.new("RGB", (60, 30), "white")
    base.paste((255, 0, 0), (0, 0, 20, 10))
    sortie = BytesIO()
    base.save(sortie, format=format, exif=exif, **options)
    return sortie.getvalue()


JPEG_SANS_DENSITE = photo_indiscrete("JPEG")  # aucun `dpi=` : pas de densité JFIF (photo de téléphone)
MPO_INDISCRET = photo_indiscrete(
    "MPO", save_all=True, append_images=[Image.new("RGB", (60, 30), "blue")]
)


def envoyer(formateur, nature, octets, nom="x.png", type_="image/png", csrf=None, **options):
    donnees = {"csrf": formateur.csrf if csrf is None else csrf}
    return formateur.client.post(
        f"{ENVOI}/{nature}", data=donnees, files={"fichier": (nom, octets, type_)}, follow_redirects=False, **options
    )


def tables(connexion):
    return {
        t: connexion.execute(f"SELECT * FROM {t} ORDER BY 1").fetchall() for t in ("parametres", "images_entete")
    }


def octets_bruit():
    """Image de bruit (ne se compresse pas) : un fichier tronqué perd de vraies données."""
    import random

    alea = random.Random(7)
    sortie = BytesIO()
    Image.frombytes("RGB", (200, 200), bytes(alea.randrange(256) for _ in range(120000))).save(sortie, format="PNG")
    return sortie.getvalue()


@pytest.mark.parametrize("nature", ["logo", "cachet"])
@pytest.mark.parametrize("fabrique", [png, jpeg], ids=["png", "jpeg"])
def test_envoi_valide_303_et_ligne_egale_a_valider(formateur, connexion, nature, fabrique):
    octets = fabrique((120, 80), "green")
    reponse = envoyer(formateur, nature, octets)
    assert (reponse.status_code, reponse.headers["location"]) == (303, "/formateur/parametres?enregistre=1")
    attendu = valider(octets)
    ligne = connexion.execute("SELECT png, largeur, hauteur FROM images_entete WHERE nature = ?", (nature,)).fetchone()
    assert (bytes(ligne["png"]), ligne["largeur"], ligne["hauteur"]) == (attendu.png, attendu.largeur, attendu.hauteur)
    assert connexion.execute("SELECT COUNT(*) FROM images_entete").fetchone()[0] == 1
    assert "Paramètres enregistrés." in formateur.client.get(reponse.headers["location"]).text


def test_un_remplacement_est_une_seule_ligne(formateur, connexion):
    envoyer(formateur, "logo", png((64, 48), "red"))
    envoyer(formateur, "logo", png((50, 40), "blue"))
    ligne = connexion.execute("SELECT largeur, hauteur FROM images_entete").fetchall()
    assert [tuple(r) for r in ligne] == [(50, 40)]


def faux_gif():
    return image("GIF", (64, 48))


def faux_trop_petit():
    return png((10, 10))


def faux_tronque():
    donnees = octets_bruit()
    return donnees[: len(donnees) * 6 // 10]


CAS_REFUS = [
    ("format", faux_gif, "Format non accepté : envoyez une image PNG ou JPEG."),
    ("format-texte", lambda: b"<html><script>alert(1)</script></html>", "Format non accepté : envoyez une image PNG ou JPEG."),
    ("taille", lambda: b"\x89PNG\r\n\x1a\n" + bytes(TAILLE_MAX_IMAGE), "L'image dépasse 400 Kio."),
    (
        "dimensions",
        faux_trop_petit,
        "L'image est trop grande : 1 million de pixels au plus (par exemple 1000 × 1000), 16 à 4000 pixels de côté.",
    ),
    ("illisible", faux_tronque, "L'image n'a pas pu être lue."),
]


@pytest.mark.parametrize("code, fabrique, message", CAS_REFUS, ids=[c[0] for c in CAS_REFUS])
def test_chaque_refus_f26_400_message_exact_rien_ecrit_valeurs_reaffichees(
    formateur, connexion, caplog, code, fabrique, message
):
    parametres.modifier(connexion, NOM_FORMATEUR_ENTETE_TEST, ORGANISME_ENTETE_TEST, True, numero_declaration="NDA 75/2027")
    images_entete.enregistrer(connexion, "logo", valider(PNG_TEST))
    avant = tables(connexion)
    reponse = envoyer(formateur, "logo", fabrique())
    assert reponse.status_code == 400
    assert message in alerte(reponse.text)
    assert tables(connexion) == avant  # rien écrit : l'ancien logo est conservé
    assert champ(reponse.text, "numero_declaration") == "NDA 75/2027"  # valeurs courantes réaffichées
    assert NOM_FORMATEUR_ENTETE_TEST in reponse.text
    assert "<img" in reponse.text  # l'aperçu de l'image conservée reste affiché
    journaux = [r.getMessage() for r in caplog.get_records("call") if r.name == "emargement.parametres"]
    code_journal = {"format-texte": "format"}.get(code, code)
    assert journaux == [f"Image d'en-tête refusée (logo, {code_journal})"]


def test_les_messages_f26_sont_ceux_du_service():
    assert {c[2] for c in CAS_REFUS} <= set(MESSAGES.values())


@pytest.mark.parametrize(
    "envoi",
    [
        lambda f: f.client.post(f"{ENVOI}/logo", data={"csrf": f.csrf}, follow_redirects=False),
        lambda f: f.client.post(
            f"{ENVOI}/logo", data={"csrf": f.csrf}, files={"fichier": ("", b"", "application/octet-stream")},
            follow_redirects=False,
        ),
        lambda f: f.client.post(
            f"{ENVOI}/logo", data={"csrf": f.csrf}, files={"fichier": ("x.png", b"", "image/png")},
            follow_redirects=False,
        ),
    ],
    ids=["champ-absent", "nom-vide-contenu-vide", "fichier-vide"],
)
def test_fichier_absent_ou_vide_400_choisissez_un_fichier(formateur, connexion, envoi):
    avant = tables(connexion)
    reponse = envoi(formateur)
    assert reponse.status_code == 400
    assert "Choisissez un fichier." in alerte(reponse.text)
    assert tables(connexion) == avant


def test_champ_fichier_envoye_comme_texte_simple_ne_cree_rien(formateur, connexion):
    avant = tables(connexion)
    reponse = formateur.client.post(
        f"{ENVOI}/logo", data={"csrf": formateur.csrf, "fichier": "pas-un-fichier"}, follow_redirects=False
    )
    assert reponse.status_code == 422  # page d'erreur générique ; un navigateur n'envoie jamais cela
    assert tables(connexion) == avant


def test_la_lecture_est_bornee_a_400_kio_plus_un_octet(formateur, connexion, monkeypatch):
    recus = []
    reel = routes_parametres.valider

    def espion(octets):
        recus.append(len(octets))
        return reel(octets)

    monkeypatch.setattr(routes_parametres, "valider", espion)
    avant = tables(connexion)
    reponse = envoyer(formateur, "logo", b"\x89PNG\r\n\x1a\n" + bytes(450 * 1024))  # entre 400 Kio et le middleware
    assert reponse.status_code == 400 and "L'image dépasse 400 Kio." in alerte(reponse.text)
    assert recus == [TAILLE_MAX_IMAGE + 1]  # jamais plus d'un octet de trop lu
    assert tables(connexion) == avant


def test_exactement_400_kio_et_un_octet_de_plus(formateur, connexion):
    valide = png_bruit_de_taille()
    assert len(valide) <= TAILLE_MAX_IMAGE
    assert envoyer(formateur, "logo", valide).status_code == 303
    assert envoyer(formateur, "cachet", b"\x89PNG\r\n\x1a\n" + bytes(TAILLE_MAX_IMAGE - 8 + 1)).status_code == 400


def png_bruit_de_taille():
    """Un PNG légitime proche de la limite (bruit 300 x 300 : environ 270 Kio)."""
    import random

    alea = random.Random(3)
    sortie = BytesIO()
    Image.frombytes("RGB", (300, 300), bytes(alea.randrange(256) for _ in range(270000))).save(sortie, format="PNG")
    return sortie.getvalue()


@pytest.mark.parametrize("nature", ["logo", "cachet"])
def test_600_kio_refuses_par_le_middleware_413_rien_ecrit(formateur, connexion, nature):
    avant = tables(connexion)
    reponse = envoyer(formateur, nature, b"\x89PNG\r\n\x1a\n" + bytes(600 * 1024))
    assert reponse.status_code == 413
    assert "Requête trop volumineuse." in reponse.text
    assert "L'image dépasse 400 Kio." in reponse.text
    assert 'href="/formateur/parametres"' in reponse.text and "Retour aux paramètres" in reponse.text
    assert tables(connexion) == avant


@pytest.mark.parametrize("nature", ["photo", "Logo", "logo%20", "cachet.png", "999999", "%2e%2e"])
def test_nature_inconnue_404_sans_lecture_ni_ecriture(formateur, connexion, monkeypatch, nature):
    appels = []
    monkeypatch.setattr(routes_parametres, "valider", lambda octets: appels.append(octets))
    monkeypatch.setattr(routes_parametres.images_entete, "enregistrer", lambda *a, **k: appels.append(a))
    avant = tables(connexion)
    reponse = formateur.client.post(
        f"{ENVOI}/{nature}", data={"csrf": formateur.csrf}, files={"fichier": ("x.png", PNG_TEST, "image/png")},
        follow_redirects=False,
    )
    assert reponse.status_code == 404
    assert appels == [] and tables(connexion) == avant


def test_nom_et_type_declares_ne_comptent_pas_et_ne_sont_jamais_conserves(formateur, connexion, caplog, configuration):
    reponse = envoyer(formateur, "cachet", PNG_TEST, nom=NOM_FICHIER_IMAGE_TEST, type_="text/html")
    assert reponse.status_code == 303  # le format est jugé sur les octets
    assert NOM_FICHIER_IMAGE_TEST not in reponse.text and reponse.headers["location"] == "/formateur/parametres?enregistre=1"
    page = formateur.client.get(reponse.headers["location"])
    apercu = formateur.client.get(f"{ENVOI}/cachet.png")
    for corps in (page.text.encode(), apercu.content, reponse.content):
        assert NOM_FICHIER_IMAGE_TEST.encode() not in corps
    assert "text/html" not in apercu.headers["content-type"] and apercu.headers["content-type"] == "image/png"
    connexion.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    base = Path(configuration.chemin_base)
    for fichier in (base, base.with_name(base.name + "-wal")):
        if fichier.exists():
            assert NOM_FICHIER_IMAGE_TEST.encode() not in fichier.read_bytes()
    tout = " ".join(r.getMessage() for r in caplog.get_records("call"))
    assert NOM_FICHIER_IMAGE_TEST not in tout and "text/html" not in tout
    assert [r.getMessage() for r in caplog.get_records("call") if r.name == "emargement.parametres"] == [
        "Image d'en-tête enregistrée (cachet)"
    ]


def test_vrai_format_malgre_une_extension_et_un_type_trompeurs(formateur, connexion):
    assert envoyer(formateur, "logo", faux_gif(), nom="logo.png", type_="image/png").status_code == 400
    assert envoyer(formateur, "logo", jpeg(), nom="logo.gif", type_="image/gif").status_code == 303


def test_journal_du_succes_nature_seule(formateur, caplog):
    envoyer(formateur, "logo", PNG_TEST)
    assert [r.getMessage() for r in caplog.get_records("call") if r.name == "emargement.parametres"] == [
        "Image d'en-tête enregistrée (logo)"
    ]


# --- CSRF : dans le corps `multipart`, jamais en chaîne de requête --------------------------------------


def test_csrf_absent_faux_ou_d_une_autre_session_403_rien_ecrit(formateur, connexion, application, client_dans_l_etat):
    _, jeton_autre = client_dans_l_etat(application, "normal")
    assert jeton_autre != formateur.csrf
    avant = tables(connexion)
    fichier = {"fichier": ("x.png", PNG_TEST, "image/png")}
    envois = [
        formateur.client.post(f"{ENVOI}/logo", files=fichier, follow_redirects=False),  # champ absent
        formateur.client.post(f"{ENVOI}/logo", data={"csrf": ""}, files=fichier, follow_redirects=False),
        formateur.client.post(f"{ENVOI}/logo", data={"csrf": "0" * 43}, files=fichier, follow_redirects=False),
        formateur.client.post(f"{ENVOI}/logo", data={"csrf": jeton_autre}, files=fichier, follow_redirects=False),
    ]
    assert [r.status_code for r in envois] == [403, 403, 403, 403]
    assert tables(connexion) == avant


def test_csrf_en_chaine_de_requete_seulement_403(formateur, connexion):
    avant = tables(connexion)
    reponse = formateur.client.post(
        f"{ENVOI}/logo?csrf={formateur.csrf}", files={"fichier": ("x.png", PNG_TEST, "image/png")},
        follow_redirects=False,
    )
    assert reponse.status_code == 403 and tables(connexion) == avant
    # la même chaîne de requête ne compense pas non plus un jeton faux dans le corps
    reponse = formateur.client.post(
        f"{ENVOI}/logo?csrf={formateur.csrf}", data={"csrf": "x"}, files={"fichier": ("x.png", PNG_TEST, "image/png")},
        follow_redirects=False,
    )
    assert reponse.status_code == 403 and tables(connexion) == avant


def test_csrf_faux_ne_lit_ni_ne_valide_le_fichier(formateur, monkeypatch):
    appels = []
    monkeypatch.setattr(routes_parametres, "valider", lambda octets: appels.append(octets))
    assert envoyer(formateur, "logo", PNG_TEST, csrf="0" * 43).status_code == 403
    assert appels == []


# --- Test 9 : métadonnées de l'appareil par la route (dépend de X5b) ------------------------------------


@pytest.mark.parametrize("octets", [JPEG_SANS_DENSITE, MPO_INDISCRET], ids=["jpeg-sans-densite-jfif", "mpo"])
def test_jpeg_sans_densite_et_mpo_avec_exif_aucune_valeur_ni_journal_ni_base_ni_reponse(
    formateur, connexion, caplog, octets
):
    assert b"JFIF\x00\x01\x01\x01" not in octets
    assert APPAREIL_IMAGE_TEST.encode() in octets
    caplog.set_level("DEBUG")
    reponse = envoyer(formateur, "logo", octets, nom=NOM_FICHIER_IMAGE_TEST, type_="image/jpeg")
    assert reponse.status_code == 303
    apercu = formateur.client.get(f"{ENVOI}/logo.png")
    stocke = connexion.execute("SELECT png FROM images_entete WHERE nature = 'logo'").fetchone()[0]
    marques = (APPAREIL_IMAGE_TEST, GPS_LATITUDE_IMAGE_TEST, GPS_LONGITUDE_IMAGE_TEST, NOM_FICHIER_IMAGE_TEST, "GPS")
    for corps in (bytes(stocke), apercu.content, reponse.content, formateur.client.get(URL).content):
        for marque in marques:
            assert marque.encode() not in corps, marque
    enregistrements = list(caplog.get_records("call"))
    assert [r.name for r in enregistrements if "Tiff" in r.name or "Exif" in r.name] == []
    texte = " ".join(f"{r.name} {r.getMessage()}" for r in enregistrements)
    for marque in marques:
        assert marque not in texte, marque
    assert apercu.content == bytes(stocke)


# =====================================================================================================
# Route 44 : suppression
# =====================================================================================================


def test_suppression_presente_303_supprimee_cachet_inchange(formateur, connexion):
    parametres.modifier(connexion, "", "", True, cachet_sur_feuilles=True)
    images_entete.enregistrer(connexion, "cachet", valider(PNG_TEST))
    images_entete.enregistrer(connexion, "logo", valider(PNG_TEST))
    reponse = formateur.client.post(f"{ENVOI}/cachet/supprimer", data={"csrf": formateur.csrf}, follow_redirects=False)
    assert (reponse.status_code, reponse.headers["location"]) == (303, "/formateur/parametres?enregistre=1")
    assert set(images_entete.presentes(connexion)) == {"logo"}  # l'autre image est conservée
    assert parametres.lire(connexion).cachet_sur_feuilles is True  # la case n'est pas modifiée (F35)
    assert formateur.client.get(f"{ENVOI}/cachet.png").status_code == 404


def test_suppression_effacee_du_fichier_de_la_base(formateur, connexion, configuration):
    marque = bytes(range(256)) * 20  # contenu reconnaissable dans le fichier de la base
    sortie = BytesIO()
    Image.frombytes("RGB", (60, 60), (marque * 3)[:10800]).save(sortie, format="PNG", compress_level=0)
    envoyer(formateur, "logo", sortie.getvalue())
    connexion.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    stocke = bytes(connexion.execute("SELECT png FROM images_entete").fetchone()[0])
    sentinelle = stocke[100:140]
    base = Path(configuration.chemin_base)
    assert sentinelle in base.read_bytes()
    reponse = formateur.client.post(f"{ENVOI}/logo/supprimer", data={"csrf": formateur.csrf}, follow_redirects=False)
    assert reponse.status_code == 303
    connexion.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    assert sentinelle not in base.read_bytes()  # `secure_delete` : octets effacés du fichier


def test_suppression_absente_303_idempotente(formateur, connexion, caplog):
    for _ in range(2):
        reponse = formateur.client.post(f"{ENVOI}/logo/supprimer", data={"csrf": formateur.csrf}, follow_redirects=False)
        assert (reponse.status_code, reponse.headers["location"]) == (303, "/formateur/parametres?enregistre=1")
    assert not [r for r in caplog.get_records("call") if "supprimée" in r.getMessage()]


def test_suppression_journal_nature_seule(formateur, connexion, caplog):
    images_entete.enregistrer(connexion, "cachet", valider(PNG_TEST))
    formateur.client.post(f"{ENVOI}/cachet/supprimer", data={"csrf": formateur.csrf}, follow_redirects=False)
    assert [r.getMessage() for r in caplog.get_records("call") if r.name == "emargement.parametres"] == [
        "Image d'en-tête supprimée (cachet)"
    ]


def test_suppression_csrf_faux_403_image_conservee(formateur, connexion, application, client_dans_l_etat):
    _, jeton_autre = client_dans_l_etat(application, "normal")
    images_entete.enregistrer(connexion, "logo", valider(PNG_TEST))
    avant = tables(connexion)
    for envoye in ({}, {"csrf": ""}, {"csrf": "0" * 43}, {"csrf": jeton_autre}):
        reponse = formateur.client.post(f"{ENVOI}/logo/supprimer", data=envoye, follow_redirects=False)
        assert reponse.status_code == 403, envoye
    reponse = formateur.client.post(f"{ENVOI}/logo/supprimer?csrf={formateur.csrf}", follow_redirects=False)
    assert reponse.status_code == 403
    assert tables(connexion) == avant


@pytest.mark.parametrize("nature", ["photo", "Logo", "999999"])
def test_suppression_nature_inconnue_404(formateur, connexion, nature):
    images_entete.enregistrer(connexion, "logo", valider(PNG_TEST))
    avant = tables(connexion)
    assert formateur.client.post(f"{ENVOI}/{nature}/supprimer", data={"csrf": formateur.csrf}).status_code == 404
    assert tables(connexion) == avant


# =====================================================================================================
# Route 45 : aperçu
# =====================================================================================================


def test_apercu_entetes_exacts_et_corps_egal_aux_octets_stockes(formateur, connexion):
    images_entete.enregistrer(connexion, "logo", valider(png((90, 60), "navy")))
    reponse = formateur.client.get(f"{ENVOI}/logo.png")
    assert reponse.status_code == 200
    assert reponse.headers["content-type"] == "image/png"
    assert reponse.headers["x-content-type-options"] == "nosniff"
    assert reponse.headers["cache-control"] == "no-store"
    assert reponse.headers["content-disposition"] == 'inline; filename="logo.png"'
    assert reponse.content == images_entete.lire_png(connexion, "logo")
    images_entete.enregistrer(connexion, "cachet", valider(png((40, 40), "red")))
    autre = formateur.client.get(f"{ENVOI}/cachet.png")
    assert autre.headers["content-disposition"] == 'inline; filename="cachet.png"'
    assert autre.content != reponse.content


def test_apercu_type_fixe_meme_si_le_fichier_envoye_declarait_html(formateur):
    envoyer(formateur, "logo", PNG_TEST, nom="a.html", type_="text/html")
    reponse = formateur.client.get(f"{ENVOI}/logo.png")
    assert reponse.headers["content-type"] == "image/png"
    assert reponse.content.startswith(b"\x89PNG\r\n\x1a\n")


def test_apercu_absent_404_et_nature_inconnue_404(formateur, connexion):
    assert formateur.client.get(f"{ENVOI}/logo.png").status_code == 404
    images_entete.enregistrer(connexion, "logo", valider(PNG_TEST))
    for nature in ("photo", "Logo", "999999", "logo.png"):
        assert formateur.client.get(f"{ENVOI}/{nature}.png").status_code == 404, nature
    for chemin in (f"{ENVOI}/logo.jpg", f"{ENVOI}/logo"):
        assert formateur.client.get(chemin).status_code in (404, 405), chemin


def test_apercu_nature_controlee_avant_la_lecture(formateur, connexion, monkeypatch):
    images_entete.enregistrer(connexion, "logo", valider(PNG_TEST))
    appels = []
    reel = images_entete.lire_png
    monkeypatch.setattr(images_entete, "lire_png", lambda base, nature: appels.append(nature) or reel(base, nature))
    assert formateur.client.get(f"{ENVOI}/logo.png").status_code == 200
    assert formateur.client.get(f"{ENVOI}/photo.png").status_code == 404
    assert appels == ["logo"]


# --- Cohérence en-tête servi / contrôle serveur (envoi `multipart`, CLAUDE.md : en-têtes calculés par le navigateur) ---


def test_coherence_politique_de_referent_servie_et_controle_origin_des_routes_42_a_44(formateur, connexion, configuration):
    """Le navigateur envoie `Origin` = origine de la page (politique `same-origin` servie) ; `Origin: null` est refusé.

    Le POST `multipart` réel en Chromium est vérifié par `-m navigateur` (T8) et par l'essai de X1b (rapport).
    """
    assert formateur.client.get(URL).headers["referrer-policy"] == "same-origin"
    origine = URL_PUBLIQUE_TEST
    assert origine in configuration.origines_autorisees
    avant = tables(connexion)
    fichier = {"fichier": ("x.png", PNG_TEST, "image/png")}
    donnees = {"csrf": formateur.csrf}
    for mauvaise in ("null", "https://evil.example"):
        entetes = {"Origin": mauvaise}
        assert formateur.client.post(f"{ENVOI}/logo", data=donnees, files=fichier, headers=entetes).status_code == 403
        assert formateur.client.post(f"{ENVOI}/logo/supprimer", data=donnees, headers=entetes).status_code == 403
        assert formateur.client.post(URL, data={**valides(), **donnees}, headers=entetes).status_code == 403
    assert tables(connexion) == avant
    entetes = {"Origin": origine}
    reponse = formateur.client.post(f"{ENVOI}/logo", data=donnees, files=fichier, headers=entetes, follow_redirects=False)
    assert reponse.status_code == 303 and "logo" in images_entete.presentes(connexion)
    reponse = formateur.client.post(f"{ENVOI}/logo/supprimer", data=donnees, headers=entetes, follow_redirects=False)
    assert reponse.status_code == 303 and images_entete.presentes(connexion) == {}
