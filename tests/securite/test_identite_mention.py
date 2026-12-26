"""T9 : identité du responsable et contact sous la mention d'information, par les routes réelles.

Conception : F39 à F44, M21, M26, P3. Les valeurs sont saisies par la route 42 (formulaire des paramètres) et
lues sur la liste publique (route 36), la liste du kiosque (route 28), la page « fermé » et le PDF exporté
(route 34 et 35). `hygiene_sortie` est active (conftest du dossier).

Données choisies pour distinguer les variantes fausses : organisme piégé qui ne devient une balise que si
l'échappement est retiré (`|safe`), nom et organisme tous deux renseignés (ordre et séparateur), valeur modifiée
puis vidée (identité mise en cache), contact en forme de lien HTML, d'adresse électronique, de numéro de
téléphone (aucun `<a` créé), comptage exact des balises avant et après (aucune balise de plus que les deux `<p>`).
"""

from __future__ import annotations

import html
import io
import re
from collections import Counter
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader

from app.modeles import evaluations, jetons_qr
from app.services import fenetre
from tests.conftest import (
    CONTACT_DONNEES_TEST,
    NOM_FORMATEUR_ENTETE_TEST,
    NUMERO_DECLARATION_GROUPE_TEST,
    ORGANISME_ENTETE_TEST,
    URL_PUBLIQUE_TEST,
)

DEBUT = datetime(2027, 1, 11, 8, 0, tzinfo=timezone.utc)  # 09:00 Paris
INSTANT = DEBUT + timedelta(minutes=5)
ORGANISME_PIEGE = "<img src=x onerror=alert(1)>"
CONTACT_LIEN = '<a href="https://exemple.invalid">x</a>'
LIGNE_RESPONSABLE = "Responsable du traitement : "
LIGNE_CONTACT = "Contact pour les données personnelles : "
DEBUT_MENTION = "Vos données personnelles : votre formateur"
BALISE_FORMAT_DETECTION = '<meta name="format-detection" content="telephone=no, email=no, address=no">'
MESSAGE_FERME = "L'émargement par QR code est fermé pour cette demi-journée."


# --- Aides ------------------------------------------------------------------------------------------------


class Balises(HTMLParser):
    """Balises ouvrantes et attributs d'une page, comme le navigateur les lirait."""

    def __init__(self, texte: str):
        super().__init__(convert_charrefs=True)
        self.balises: Counter[str] = Counter()
        self.attributs: list[tuple[str, str, str | None]] = []
        self.feed(texte)

    def handle_starttag(self, balise, attributs):
        self.balises[balise] += 1
        self.attributs.extend((balise, nom, valeur) for nom, valeur in attributs)


def paragraphes(texte: str) -> list[str]:
    """Contenu BRUT (non désechappé) des paragraphes `<p class="information">`, dans l'ordre."""
    return re.findall(r'<p class="information">(.*?)</p>', texte, flags=re.S)


def liens(texte: str) -> int:
    return Balises(texte).balises["a"]


@pytest.fixture
def scene(horloge_figee, donnees, client_dans_l_etat, application, client, connexion):
    """Horloge figée dans la fenêtre du QR avant toute connexion ; formateur connecté ; client public non connecté."""
    horloge_figee(INSTANT)
    formateur, csrf = client_dans_l_etat(application, "normal")
    jeton = jetons_qr.lire_par_demi_journee(connexion, donnees.matin.id).jeton

    def regler(nom="", organisme="", contact="", numero="", **plus):
        reponse = formateur.post(
            "/formateur/parametres",
            data={
                "csrf": csrf,
                "nom_formateur": nom,
                "organisme": organisme,
                "numero_declaration": numero,
                "contact_donnees": contact,
                **plus,
            },
            follow_redirects=False,
        )
        assert reponse.status_code == 303 and reponse.headers["location"] == "/formateur/parametres?enregistre=1"

    def entrer_au_kiosque() -> TestClient:
        """Second formateur connecté (le premier garde sa session pour régler les paramètres), puis kiosque."""
        autre, jeton_csrf = client_dans_l_etat(application, "normal")
        reponse = autre.post(
            f"/formateur/demi-journees/{donnees.matin.id}/kiosque", data={"csrf": jeton_csrf}, follow_redirects=False
        )
        assert reponse.status_code == 303 and reponse.headers["location"] == "/formateur/kiosque"
        return autre

    kiosque = entrer_au_kiosque()
    return SimpleNamespace(
        formateur=formateur,
        csrf=csrf,
        kiosque=kiosque,
        public=client,
        jeton=jeton,
        d=donnees,
        horloge=horloge_figee,
        regler=regler,
        liste_publique=lambda: client.get(f"/e/{jeton}", follow_redirects=False),
        liste_kiosque=lambda: kiosque.get("/formateur/kiosque", follow_redirects=False),
    )


LISTES = ["liste_publique", "liste_kiosque"]


def lire_liste(scene, surface: str):
    reponse = getattr(scene, surface)()
    assert reponse.status_code == 200, (surface, reponse.status_code)
    assert paragraphes(reponse.text)[0].startswith(DEBUT_MENTION)  # la mention elle-même est toujours là, en premier
    return reponse


def exporter(scene, route: str = "demi_journee") -> bytes:
    url = (
        f"/formateur/demi-journees/{scene.d.matin.id}/feuille.pdf"
        if route == "demi_journee"
        else f"/formateur/formations/{scene.d.formation.id}/feuilles.pdf"
    )
    reponse = scene.formateur.get(url)
    assert reponse.status_code == 200 and reponse.headers["content-type"] == "application/pdf"
    return reponse.content


def texte_pdf(pdf: bytes) -> str:
    return " ".join(" ".join(p.extract_text().split()) for p in PdfReader(io.BytesIO(pdf)).pages)


def objets_du_pdf(pdf: bytes) -> list[bytes]:
    lecteur = PdfReader(io.BytesIO(pdf))
    trouves = [pdf]
    for objets in lecteur.xref.values():
        for numero in objets:
            objet = lecteur.get_object(numero)
            if hasattr(objet, "get_data"):
                trouves.append(objet.get_data())
            trouves.append(repr(objet).encode("latin-1", "replace"))
    assert len(trouves) > 10
    return trouves


# --- Identité : échappement, forme exacte, ordre ---------------------------------------------------------------


@pytest.mark.parametrize("surface", LISTES)
def test_identite_et_contact_exacts_dans_l_ordre_sous_la_mention(scene, surface):
    scene.regler(nom=NOM_FORMATEUR_ENTETE_TEST, organisme=ORGANISME_ENTETE_TEST, contact=CONTACT_DONNEES_TEST)
    reponse = lire_liste(scene, surface)
    lignes = paragraphes(reponse.text)
    assert len(lignes) == 3
    # nom puis organisme, séparés par une virgule (ordre inversé ou séparateur différent : échec)
    assert lignes[1] == f"{LIGNE_RESPONSABLE}{NOM_FORMATEUR_ENTETE_TEST}, {ORGANISME_ENTETE_TEST}"
    assert lignes[2] == f"{LIGNE_CONTACT}{CONTACT_DONNEES_TEST}"
    # M21 : le navigateur ne transforme ni l'adresse, ni le numéro de téléphone en lien (Safari sur iPhone)
    assert BALISE_FORMAT_DETECTION in reponse.text


@pytest.mark.parametrize("surface", LISTES)
def test_organisme_piege_est_du_texte_echappe_jamais_une_balise(scene, surface):
    avant = Balises(lire_liste(scene, surface).text).balises
    scene.regler(nom=NOM_FORMATEUR_ENTETE_TEST, organisme=ORGANISME_PIEGE)
    reponse = lire_liste(scene, surface)
    lignes = paragraphes(reponse.text)
    assert len(lignes) == 2  # la mention et la seule ligne d'identité (contact vide : aucune ligne)
    assert lignes[1] == f"{LIGNE_RESPONSABLE}{NOM_FORMATEUR_ENTETE_TEST}, &lt;img src=x onerror=alert(1)&gt;"
    assert ORGANISME_PIEGE not in reponse.text  # la forme brute ne figure nulle part dans la page
    analyse = Balises(reponse.text)
    assert analyse.balises["img"] == avant["img"] == 0
    assert not [a for a in analyse.attributs if a[1].startswith("on")]
    assert analyse.balises - avant == Counter({"p": 1})  # une seule balise de plus : le paragraphe de l'identité
    assert avant - analyse.balises == Counter()
    # désechappé par le navigateur, le texte reste le texte saisi
    assert html.unescape(lignes[1]).endswith(ORGANISME_PIEGE)


def test_un_seul_champ_une_seule_ligne_sans_separateur(scene):
    scene.regler(organisme=ORGANISME_ENTETE_TEST)
    lignes = paragraphes(lire_liste(scene, "liste_publique").text)
    assert lignes[1:] == [f"{LIGNE_RESPONSABLE}{ORGANISME_ENTETE_TEST}"]
    scene.regler(contact=CONTACT_DONNEES_TEST)  # le contact seul : pas de ligne « Responsable » vide
    lignes = paragraphes(lire_liste(scene, "liste_publique").text)
    assert lignes[1:] == [f"{LIGNE_CONTACT}{CONTACT_DONNEES_TEST}"]
    assert LIGNE_RESPONSABLE not in lire_liste(scene, "liste_kiosque").text


# --- Fenêtre fermée ou pas ouverte ------------------------------------------------------------------------------


@pytest.mark.parametrize("decalage", [timedelta(minutes=-6), timedelta(minutes=56), timedelta(hours=5)])
def test_page_fermee_ou_pas_encore_ouverte_sans_aucune_identite(scene, decalage):
    scene.regler(nom=NOM_FORMATEUR_ENTETE_TEST, organisme=ORGANISME_PIEGE, contact=CONTACT_LIEN)
    assert lire_liste(scene, "liste_publique")  # témoin : fenêtre ouverte, l'identité est bien enregistrée
    scene.horloge(INSTANT + decalage)
    reponse = scene.liste_publique()
    assert reponse.status_code == 403
    for fragment in (
        NOM_FORMATEUR_ENTETE_TEST,
        "exemple.invalid",
        "onerror",
        "&lt;img",
        LIGNE_RESPONSABLE,
        LIGNE_CONTACT,
        DEBUT_MENTION,
    ):
        assert fragment not in reponse.text, fragment
    assert paragraphes(reponse.text) == []


# --- Kiosque ------------------------------------------------------------------------------------------------


def test_le_kiosque_affiche_l_identite_et_la_mention_seulement_sur_sa_liste(scene):
    scene.regler(nom=NOM_FORMATEUR_ENTETE_TEST, organisme=ORGANISME_ENTETE_TEST, contact=CONTACT_DONNEES_TEST)
    assert LIGNE_RESPONSABLE in lire_liste(scene, "liste_kiosque").text
    # pages du kiosque autres que la liste : aucune identité (F40)
    cid = scene.d.premier.id
    for chemin in (f"/formateur/kiosque/candidats/{cid}",):
        page = scene.kiosque.get(chemin)
        assert page.status_code == 200
        assert LIGNE_RESPONSABLE not in page.text and NOM_FORMATEUR_ENTETE_TEST not in page.text
        assert CONTACT_DONNEES_TEST not in page.text


# --- Vidage par la route 42 ---------------------------------------------------------------------------------


@pytest.mark.parametrize("surface", LISTES)
def test_valeur_modifiee_puis_videe_est_relue_a_chaque_chargement(scene, surface):
    scene.regler(nom="Premier-Nom", organisme="Premier-Organisme", contact="premier-contact@exemple.invalid")
    texte = lire_liste(scene, surface).text
    assert "Premier-Organisme" in texte and "premier-contact@exemple.invalid" in texte
    scene.regler(nom="Second-Nom", organisme="Second-Organisme", contact="second-contact@exemple.invalid")
    texte = lire_liste(scene, surface).text
    assert "Second-Organisme" in texte and "second-contact@exemple.invalid" in texte
    assert "Premier" not in texte and "premier-contact" not in texte  # aucune valeur gardée en mémoire
    scene.regler()  # tous les champs vidés par la route 42
    reponse = lire_liste(scene, surface)
    assert len(paragraphes(reponse.text)) == 1
    for fragment in ("Second", "second-contact", LIGNE_RESPONSABLE, LIGNE_CONTACT):
        assert fragment not in reponse.text, fragment


# --- Contact en forme de lien HTML ou de coordonnée cliquable -------------------------------------------------------


@pytest.mark.parametrize("surface", LISTES)
def test_contact_en_forme_de_lien_est_du_texte_et_ne_cree_aucun_lien(scene, surface):
    avant = lire_liste(scene, surface).text
    scene.regler(contact=CONTACT_LIEN)
    reponse = lire_liste(scene, surface)
    lignes = paragraphes(reponse.text)
    assert len(lignes) == 2 and lignes[1].startswith(LIGNE_CONTACT)
    assert CONTACT_LIEN not in reponse.text and '<a href="https://exemple.invalid"' not in reponse.text
    assert "&lt;a href=" in lignes[1] and "&lt;/a&gt;" in lignes[1]  # texte échappé, balise fermante comprise
    assert html.unescape(lignes[1]) == LIGNE_CONTACT + CONTACT_LIEN  # le texte saisi, lu tel quel
    analyse = Balises(reponse.text)
    assert analyse.balises["a"] == liens(avant)  # aucun `<a` de plus
    assert not [a for a in analyse.attributs if a[1] == "href" and "exemple.invalid" in (a[2] or "")]
    assert analyse.balises - Balises(avant).balises == Counter({"p": 1})


@pytest.mark.parametrize(
    "contact",
    [
        "mailto:contact@exemple.invalid",
        "contact@exemple.invalid",
        "tel:+33100000000",
        "+33 1 00 00 00 00",
        "1 rue de l'Exemple 75000 Ville",
    ],
)
@pytest.mark.parametrize("surface", LISTES)
def test_adresse_electronique_postale_ou_numero_ne_creent_aucun_lien(scene, surface, contact):
    avant = lire_liste(scene, surface).text
    scene.regler(contact=contact)
    reponse = lire_liste(scene, surface)
    ligne = paragraphes(reponse.text)[1]
    assert html.unescape(ligne) == f"{LIGNE_CONTACT}{contact}" and "<" not in ligne  # texte brut, aucune balise
    assert liens(reponse.text) == liens(avant)
    assert not [a for a in Balises(reponse.text).attributs if a[1] == "href" and not a[2].startswith(("/", "#"))]
    assert Balises(reponse.text).balises - Balises(avant).balises == Counter({"p": 1})


def test_contact_lien_absent_de_la_page_fermee(scene):
    scene.regler(contact=CONTACT_LIEN)
    scene.horloge(INSTANT + timedelta(minutes=56))
    reponse = scene.liste_publique()
    assert reponse.status_code == 403 and MESSAGE_FERME in html.unescape(reponse.text)
    assert "exemple.invalid" not in reponse.text and LIGNE_CONTACT not in reponse.text
    assert liens(reponse.text) == liens(scene.public.get(f"/e/{'A' * 43}").text)  # même nombre de liens que sans identité


# --- PDF exporté (routes 34 et 35) -------------------------------------------------------------------------------


@pytest.mark.parametrize("route", ["demi_journee", "formation"])
def test_le_contact_n_est_jamais_imprime_ni_lie_dans_le_pdf(scene, route):
    scene.regler(
        nom=NOM_FORMATEUR_ENTETE_TEST,
        organisme=ORGANISME_ENTETE_TEST,
        contact=CONTACT_LIEN + CONTACT_DONNEES_TEST,
        numero=NUMERO_DECLARATION_GROUPE_TEST,
    )
    pdf = exporter(scene, route)
    texte = texte_pdf(pdf)
    assert NOM_FORMATEUR_ENTETE_TEST in texte and ORGANISME_ENTETE_TEST in texte  # témoin : l'en-tête est bien extrait
    # le numéro, lui, est imprimé tel que saisi (espaces comprises) ; le contact ne l'est jamais (F43)
    assert f"N° de déclaration d'activité : {NUMERO_DECLARATION_GROUPE_TEST}" in texte
    for fragment in ("exemple.invalid", CONTACT_DONNEES_TEST, "Contact", "données personnelles"):
        assert fragment not in texte, fragment
    for objet in objets_du_pdf(pdf):
        assert b"exemple.invalid" not in objet and CONTACT_DONNEES_TEST.encode() not in objet
    assert b"/URI" not in pdf and b"/Annots" not in pdf  # aucun lien actif sur la feuille


def test_organisme_piege_imprime_litteralement_sans_image_ni_lien(scene):
    scene.regler(nom=NOM_FORMATEUR_ENTETE_TEST, organisme=ORGANISME_PIEGE, contact=CONTACT_LIEN)
    pdf = exporter(scene)
    assert ORGANISME_PIEGE in texte_pdf(pdf)  # imprimé tel quel : le mini-langage de ReportLab ne l'interprète pas
    assert b"/Subtype /Image" not in pdf and b"/URI" not in pdf and b"/Annots" not in pdf
    assert "exemple.invalid" not in texte_pdf(pdf)


# Le client public ne partage aucun cookie avec le formateur : la page publique ne dépend pas de la session.
def test_la_liste_publique_ne_depend_pas_de_la_session_du_formateur(scene):
    scene.regler(organisme=ORGANISME_ENTETE_TEST)
    anonyme = TestClient(scene.public.app, base_url=URL_PUBLIQUE_TEST)
    reponse = anonyme.get(f"/e/{scene.jeton}")
    assert reponse.status_code == 200 and ORGANISME_ENTETE_TEST in reponse.text
    assert "set-cookie" not in reponse.headers


# --- Page du questionnaire d'évaluation (version 2) : identité et contact sous sa mention ------------------------


@pytest.fixture
def evaluation_publique_ouverte(scene, connexion, monkeypatch):
    """Jeton d'évaluation de la formation ; ouverture fixée par le seul point d'entrée `fenetre.evaluation_ouverte`."""
    evaluations.ouvrir(connexion, scene.d.formation.id, datetime(2027, 1, 11, 12, 0, tzinfo=timezone.utc))
    etat = SimpleNamespace(ouverte=True, jeton=evaluations.lire_par_formation(connexion, scene.d.formation.id).jeton)
    monkeypatch.setattr(fenetre, "evaluation_ouverte", lambda *a: etat.ouverte)
    return etat


def test_identite_et_contact_sous_la_mention_de_l_evaluation(scene, evaluation_publique_ouverte):
    scene.regler(NOM_FORMATEUR_ENTETE_TEST, "<b>Org</b>", CONTACT_DONNEES_TEST)
    reponse = scene.public.get(f"/ev/{evaluation_publique_ouverte.jeton}")
    assert reponse.status_code == 200
    mention, responsable, contact = paragraphes(reponse.text)
    assert mention.startswith("Ce questionnaire est facultatif.")
    assert responsable == f"Responsable du traitement : {NOM_FORMATEUR_ENTETE_TEST}, &lt;b&gt;Org&lt;/b&gt;"
    assert contact == f"Contact pour les données personnelles : {CONTACT_DONNEES_TEST}"
    assert "<b>Org" not in reponse.text and liens(reponse.text) == 0


def test_evaluation_fermee_ou_hors_questionnaire_sans_identite(scene, evaluation_publique_ouverte):
    scene.regler(NOM_FORMATEUR_ENTETE_TEST, ORGANISME_ENTETE_TEST, CONTACT_DONNEES_TEST)
    jeton = evaluation_publique_ouverte.jeton
    merci = scene.public.get(f"/ev/{jeton}/merci")
    evaluation_publique_ouverte.ouverte = False
    fermee = scene.public.get(f"/ev/{jeton}")
    assert (merci.status_code, fermee.status_code) == (200, 403)
    for reponse in (merci, fermee):
        for donnee in (NOM_FORMATEUR_ENTETE_TEST, ORGANISME_ENTETE_TEST, CONTACT_DONNEES_TEST):
            assert donnee not in reponse.text
