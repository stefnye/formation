"""Routes 25 et 26 et page 14 côté formateur (conception 3, 6.1, E18 à E20 ; menaces M10, M22).

`hygiene_sortie` est active (conftest du dossier). Horloge : la demi-journée du matin commence le
11/01/2027 à 09:00 Paris (= 08:00 UTC) ; la fenêtre QR est [08:00 UTC, 09:00 UTC[ (tolérance 0).
"""

import html
import re
from types import SimpleNamespace
from datetime import date, datetime, timezone

import pytest

from app.modeles import candidats, demi_journees, formations, jetons_qr
from app.services import emargement
from tests.conftest import (
    AUTRE_NOM_CANDIDAT_TEST,
    AUTRE_PRENOM_CANDIDAT_TEST,
    NOM_CANDIDAT_TEST,
    PNG_CANVAS_TEST,
    PNG_TEST,
    PRENOM_CANDIDAT_TEST,
    enregistrements_du_test,
)

DEBUT = datetime(2027, 1, 11, 8, 0, tzinfo=timezone.utc)  # 09:00 Paris
TABLES = ("formations", "demi_journees", "candidats", "jetons_qr", "emargements")
PNG_AUTRE = PNG_TEST + b"\x00signature-differente"  # octets distincts : une confusion d'identifiant se voit


def instantane(connexion):
    return {t: connexion.execute(f"SELECT * FROM {t} ORDER BY 1").fetchall() for t in TABLES}


def lignes_emargements(connexion):
    return [tuple(r) for r in connexion.execute("SELECT * FROM emargements ORDER BY id").fetchall()]


@pytest.fixture
def trois(donnees, connexion):
    """Trois émargements dont aucun identifiant ne coïncide avec celui de son candidat ni de sa demi-journée.

    Retourne (id du premier candidat le matin, id du second le matin, id du premier l'après-midi).
    """
    def inserer(identifiant, candidat, seance, mode, signe_le, png):
        connexion.execute(  # identifiants explicites : aucun ne coïncide avec celui d'un candidat ou d'une demi-journée
            "INSERT INTO emargements (id, formation_id, demi_journee_id, candidat_id, signature_png, signe_le, mode) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (identifiant, donnees.formation.id, seance, candidat, png, signe_le, mode),
        )
        return identifiant

    a = inserer(11, donnees.premier.id, donnees.matin.id, "qr", 1_800_000_100, PNG_AUTRE)
    b = inserer(12, donnees.second.id, donnees.matin.id, "assiste", 1_800_000_200, PNG_TEST)
    c = inserer(13, donnees.premier.id, donnees.apres_midi.id, "qr", 1_800_000_300, PNG_TEST)
    assert len({a, b, c}) == 3 and a not in (donnees.premier.id, donnees.second.id)
    return a, b, c


@pytest.fixture
def formateur_a(application, client_dans_l_etat, horloge_figee):
    """`formateur_a(instant)` : horloge figée à `instant` PUIS connexion (la session expire sinon)."""

    def ouvrir(instant):
        horloge_figee(instant)
        client, jeton = client_dans_l_etat(application, "normal")
        return SimpleNamespace(client=client, csrf=jeton)

    return ouvrir


def supprimer(formateur, emargement_id, **champs):
    return formateur.client.post(
        f"/formateur/emargements/{emargement_id}/supprimer",
        data={**champs, "csrf": formateur.csrf},
        follow_redirects=False,
    )


# --- 1 : route 26 -------------------------------------------------------------------------------


def test_signature_octets_identiques_et_entetes(formateur, trois):
    a, b, _ = trois
    reponse = formateur.client.get(f"/formateur/emargements/{a}/signature.png")
    assert reponse.status_code == 200
    assert reponse.content == PNG_AUTRE  # les octets stockés pour CET émargement, pas ceux d'un autre
    assert formateur.client.get(f"/formateur/emargements/{b}/signature.png").content == PNG_TEST
    assert reponse.headers["content-type"] == "image/png"
    assert reponse.headers["x-content-type-options"] == "nosniff"
    assert reponse.headers["cache-control"] == "no-store"
    assert reponse.headers["content-disposition"] == "inline"  # sans nom de fichier
    inexistant = formateur.client.get("/formateur/emargements/999999/signature.png")
    assert inexistant.status_code == 404 and b"\x89PNG" not in inexistant.content


def test_signature_nosniff_pose_par_la_route_elle_meme(connexion, trois):
    """Défense en profondeur : le middleware pose aussi `nosniff` sur toute réponse, ce qui masquerait le retrait
    de l'en-tête dans la route ; on contrôle donc la réponse de la fonction de route, avant tout middleware."""
    from app.routes.emargements import image_signature

    reponse = image_signature(emargement_id=trois[0], base=connexion)
    assert reponse.headers["x-content-type-options"] == "nosniff"
    assert reponse.headers["cache-control"] == "no-store"
    assert reponse.headers["content-disposition"] == "inline"
    assert reponse.media_type == "image/png" and reponse.body == PNG_AUTRE


@pytest.mark.parametrize(
    "etat, destination", [("aucune", "/connexion"), ("mdp", "/formateur/mot-de-passe"), ("kiosque", "/formateur/kiosque")]
)
def test_signature_fermee_hors_mode_normal(
    application, client_dans_l_etat, navigateur, trois, etat, destination
):
    """Sans session, en « mot de passe à changer » et en kiosque : 303 sans aucun octet de signature."""
    client = navigateur if etat == "aucune" else client_dans_l_etat(application, etat)[0]
    for identifiant in (trois[0], 999999):  # même réponse pour un identifiant existant ou non
        reponse = client.get(f"/formateur/emargements/{identifiant}/signature.png", follow_redirects=False)
        assert (reponse.status_code, reponse.headers["location"]) == (303, destination)
        assert b"\x89PNG" not in reponse.content and not reponse.headers.get("content-type", "").startswith("image/")


# --- 2 : route 25 -------------------------------------------------------------------------------


@pytest.mark.parametrize("champs", [{}, {"confirmation": ""}, {"confirmation": "non"}, {"confirmation": "on"}])
def test_marquer_absent_sans_confirmation_400(formateur, donnees, connexion, trois, champs):
    avant = instantane(connexion)
    reponse = supprimer(formateur, trois[0], **champs)
    assert reponse.status_code == 400 and "Cochez la case pour confirmer" in reponse.text
    assert instantane(connexion) == avant  # émargement conservé, signature comprise
    assert "TESTNOM-CANDIDAT" in reponse.text.upper() or NOM_CANDIDAT_TEST in reponse.text  # page 14 réaffichée


def test_marquer_absent_supprime_seulement_cet_emargement(formateur, donnees, connexion, trois, caplog):
    a, b, c = trois
    avant = lignes_emargements(connexion)
    reponse = supprimer(formateur, a, confirmation="oui")
    assert (reponse.status_code, reponse.headers["location"]) == (303, f"/formateur/demi-journees/{donnees.matin.id}")
    # exactement la ligne visée a disparu ; les autres sont strictement identiques (octets de signature compris)
    assert lignes_emargements(connexion) == [ligne for ligne in avant if ligne[0] != a]
    assert {ligne[0] for ligne in lignes_emargements(connexion)} == {b, c}
    # aucun journal avec identifiant : seule la phrase fixe
    messages = [r.getMessage() for r in enregistrements_du_test(caplog) if r.name == "emargement.emargements"]
    assert messages == ["Émargement supprimé"]
    # la page montre à nouveau le candidat comme absent (case vide, sans image ni bouton)
    page = formateur.client.get(f"/formateur/demi-journees/{donnees.matin.id}").text
    ligne = re.search(rf"<tr>(?:(?!</tr>).)*{NOM_CANDIDAT_TEST}.*?</tr>", page, re.S).group(0)
    assert 'class="case-vide"' in ligne and "<img" not in ligne and "Marquer absent" not in ligne


def test_marquer_absent_deverrouille_la_demi_journee_et_permet_de_resigner(
    formateur_a, donnees, connexion, configuration, horloge_figee
):
    formateur = formateur_a(DEBUT)
    jeton = jetons_qr.lire_par_demi_journee(connexion, donnees.matin.id).jeton
    assert emargement.enregistrer_qr(connexion, configuration, jeton, donnees.premier.id, PNG_CANVAS_TEST) is (
        emargement.Resultat.ENREGISTRE
    )
    identifiant = connexion.execute("SELECT id FROM emargements").fetchone()[0]
    # verrouillée : la modification de l'heure est refusée
    champs = {"date": "2027-01-11", "creneau": "matin", "heure": "09:30", "csrf": formateur.csrf}
    modification = f"/formateur/demi-journees/{donnees.matin.id}/modifier"
    assert formateur.client.post(modification, data=champs, follow_redirects=False).status_code == 409
    assert supprimer(formateur, identifiant, confirmation="oui").status_code == 303
    assert connexion.execute("SELECT COUNT(*) FROM emargements").fetchone()[0] == 0
    assert formateur.client.post(modification, data=champs, follow_redirects=False).status_code == 303
    # le même candidat peut signer de nouveau (fenêtre QR rouverte par la nouvelle heure : 09:30 -> 07:00 UTC refusé)
    horloge_figee(datetime(2027, 1, 11, 8, 40, tzinfo=timezone.utc))  # 09:40 Paris, dans la fenêtre de 09:30
    resultat = emargement.enregistrer_qr(connexion, configuration, jeton, donnees.premier.id, PNG_CANVAS_TEST)
    assert resultat is emargement.Resultat.ENREGISTRE
    assert connexion.execute("SELECT COUNT(*) FROM emargements").fetchone()[0] == 1


def test_marquer_absent_sans_csrf_403_ligne_conservee(formateur, donnees, connexion, trois):
    avant = instantane(connexion)
    for envoye in ({"confirmation": "oui"}, {"confirmation": "oui", "csrf": "0" * 43}):
        reponse = formateur.client.post(
            f"/formateur/emargements/{trois[0]}/supprimer", data=envoye, follow_redirects=False
        )
        assert reponse.status_code == 403
        assert instantane(connexion) == avant


def test_marquer_absent_inexistant_404(formateur, connexion, trois):
    avant = instantane(connexion)
    assert supprimer(formateur, 999999, confirmation="oui").status_code == 404
    assert supprimer(formateur, 999999).status_code == 404  # inexistant d'abord : aucun oracle sur la confirmation
    assert instantane(connexion) == avant


def test_marquer_absent_apres_la_fin_de_la_formation(formateur_a, connexion, donnees):
    """Possible à tout moment (E20), y compris bien après la fin de la formation."""
    identifiant = donnees.emarger(donnees.premier.id, donnees.matin.id)
    formateur = formateur_a(datetime(2031, 6, 1, 8, 0, tzinfo=timezone.utc))
    assert supprimer(formateur, identifiant, confirmation="oui").status_code == 303
    assert lignes_emargements(connexion) == []


# --- 3 : page 14 --------------------------------------------------------------------------------


def ligne_de(page: str, nom: str) -> str:
    return re.search(rf"<tr>(?:(?!</tr>).)*{re.escape(nom)}.*?</tr>", page, re.S).group(0)


def test_page_14_images_boutons_et_absents(formateur, donnees, connexion, trois):
    a, b, c = trois
    page = formateur.client.get(f"/formateur/demi-journees/{donnees.matin.id}").text
    ligne_premier = ligne_de(page, NOM_CANDIDAT_TEST)
    assert f'src="/formateur/emargements/{a}/signature.png"' in ligne_premier
    assert f'alt="Signature de {NOM_CANDIDAT_TEST} {PRENOM_CANDIDAT_TEST}"' in ligne_premier
    assert 'width="300" height="100"' in ligne_premier
    assert f'action="/formateur/emargements/{a}/supprimer"' in ligne_premier
    assert 'name="confirmation" value="oui"' in ligne_premier and "Marquer absent" in ligne_premier
    ligne_second = ligne_de(page, AUTRE_NOM_CANDIDAT_TEST)
    assert f'src="/formateur/emargements/{b}/signature.png"' in ligne_second and "Assisté" in ligne_second
    assert f"/emargements/{c}/" not in page  # l'émargement de l'après-midi n'apparaît pas sur le matin
    assert page.count("<img") == 2 and page.count("Marquer absent") == 2
    # une absence reste une case vide : ni image, ni bouton, ni signature
    tout = formateur.client.get(f"/formateur/demi-journees/{donnees.apres_midi.id}").text
    assert ligne_de(tout, NOM_CANDIDAT_TEST).count("<img") == 1
    absent = ligne_de(tout, AUTRE_NOM_CANDIDAT_TEST)
    assert 'class="case-vide"' in absent and "<img" not in absent and "Marquer absent" not in absent
    assert "line-through" not in tout and "<del" not in tout and "<s>" not in tout
    # jamais de signature en ligne ni de jeton QR
    jeton = jetons_qr.lire_par_demi_journee(connexion, donnees.matin.id).jeton
    assert "data:image" not in page and jeton not in page


def test_page_14_bouton_assiste_selon_la_plage(formateur_a, donnees):
    chemin = f"/formateur/demi-journees/{donnees.matin.id}"
    ouverte = html.unescape(formateur_a(DEBUT).client.get(chemin).text)  # plage ouverte
    assert f'action="/formateur/demi-journees/{donnees.matin.id}/kiosque"' in ouverte
    assert "Signature assistée possible jusqu'au 12/01/2027 à 23:59" in ouverte
    avant = formateur_a(datetime(2027, 1, 11, 7, 59, tzinfo=timezone.utc)).client.get(chemin).text  # avant 09:00 Paris
    avant = html.unescape(avant)
    assert "/demi-journees/1/kiosque" not in avant and "la demi-journée n'a pas encore commencé" in avant
    apres = formateur_a(datetime(2027, 1, 12, 23, 0, tzinfo=timezone.utc)).client.get(chemin).text  # 13/01 00:00 Paris
    assert "/demi-journees/1/kiosque" not in apres and "la formation est terminée" in apres


# --- 4 : XSS ------------------------------------------------------------------------------------


def test_xss_alt_de_la_signature_echappe(formateur, donnees, connexion):
    piege = candidats.creer(connexion, donnees.formation.id, '"><img src=x onerror=alert(1)>', '"><b>p')
    donnees.emarger(piege.id, donnees.matin.id)
    page = formateur.client.get(f"/formateur/demi-journees/{donnees.matin.id}").text
    assert "<img src=x" not in page and "<b>p" not in page and 'onerror=alert(1)>"' not in page
    assert 'alt="Signature de &#34;&gt;&lt;img src=x onerror=alert(1)&gt; &#34;&gt;&lt;b&gt;p"' in page
