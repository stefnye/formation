"""Routes 14 à 20 : demi-journées, page et image QR, régénération (D5, D8, D9, D14, D17, D19, D20)."""

import dataclasses
import logging
import re
from datetime import date, datetime, timezone

import pytest

from app.main import create_app
from app.modeles import candidats, demi_journees, formations, jetons_qr
from app.services import qr
from tests.conftest import (
    AUTRE_NOM_CANDIDAT_TEST,
    FORMATION_JOURNAL_TEST,
    MOTIF_JETON_43,
    NOM_CANDIDAT_TEST,
    URL_PUBLIQUE_TEST,
    enregistrements_du_test,
)

TABLES = ("formations", "demi_journees", "candidats", "jetons_qr", "emargements")
BASE = "/formateur/demi-journees"


def instantane(connexion):
    return {t: connexion.execute(f"SELECT * FROM {t} ORDER BY 1").fetchall() for t in TABLES}


def jeton_de(connexion, demi_journee_id):
    return jetons_qr.lire_par_demi_journee(connexion, demi_journee_id).jeton


def instant(annee, mois, jour, heure, minute) -> int:
    return int(datetime(annee, mois, jour, heure, minute, tzinfo=timezone.utc).timestamp())


MESSAGE_BORNES = "La date doit être comprise entre le 11/01/2027 et le 12/01/2027 (dates de la formation)."


def modifier(formateur, demi_journee_id, **champs):
    return formateur.client.post(
        f"{BASE}/{demi_journee_id}/modifier",
        data={"date": "2027-01-12", "creneau": "matin", "heure": "09:00", **champs, "csrf": formateur.csrf},
        follow_redirects=False,
    )


def supprimer(formateur, demi_journee_id, **champs):
    return formateur.client.post(
        f"{BASE}/{demi_journee_id}/supprimer", data={**champs, "csrf": formateur.csrf}, follow_redirects=False
    )


def regenerer(formateur, demi_journee_id, csrf=None):
    return formateur.client.post(
        f"{BASE}/{demi_journee_id}/qr/regenerer",
        data={"csrf": formateur.csrf if csrf is None else csrf},
        follow_redirects=False,
    )


def formateur_avec(configuration, application_de, client_dans_l_etat, **changements):
    """Formateur connecté à une application configurée avec `changements` (URL publique, tolérance)."""
    autre = dataclasses.replace(configuration, **changements)
    application = create_app(autre, env=application_de)
    client, jeton = client_dans_l_etat(application, "normal")
    return client


# --- 1 : les routes 14 à 20 existent et sont parcourues ---------------------------------------


def test_les_sept_routes_sont_declarees(application, outils):
    chemins = {(m, r.path) for r in outils.routes(application) for m in r.methods - {"HEAD", "OPTIONS"}}
    attendues = {
        ("GET", f"{BASE}/{{demi_journee_id}}"),
        ("GET", f"{BASE}/{{demi_journee_id}}/modifier"),
        ("POST", f"{BASE}/{{demi_journee_id}}/modifier"),
        ("POST", f"{BASE}/{{demi_journee_id}}/supprimer"),
        ("GET", f"{BASE}/{{demi_journee_id}}/qr"),
        ("GET", f"{BASE}/{{demi_journee_id}}/qr.svg"),
        ("POST", f"{BASE}/{{demi_journee_id}}/qr/regenerer"),
    }
    assert len(attendues) == 7 and attendues <= chemins


# --- 2 : route 14, présents et absents ----------------------------------------------------------


def test_detail_presents_absents_heures_et_modes(formateur, donnees):
    donnees.emarger(donnees.premier.id, donnees.matin.id, "qr", instant(2027, 1, 11, 8, 5))  # 09:05 à Paris
    reponse = formateur.client.get(f"{BASE}/{donnees.matin.id}")
    html = reponse.text
    assert reponse.status_code == 200
    ligne_presente = re.search(rf"<tr>(?:(?!</tr>).)*{NOM_CANDIDAT_TEST}.*?</tr>", html, re.S).group(0)
    assert "11/01/2027 à 09:05" in ligne_presente and "QR" in ligne_presente
    assert "case-vide" not in ligne_presente
    ligne_absente = re.search(rf"<tr>(?:(?!</tr>).)*{AUTRE_NOM_CANDIDAT_TEST}.*?</tr>", html, re.S).group(0)
    assert 'class="case-vide"' in ligne_absente and 'aria-label="absent"' in ligne_absente
    assert "à " not in ligne_absente.split("</td>", 1)[1]
    assert "lundi" not in ligne_absente  # aucune date de signature pour l'absent
    assert "line-through" not in html and "<del" not in html and "<s>" not in html
    assert 'class="tableau" tabindex="0" aria-label=' in html


def test_detail_mode_assiste_un_autre_jour(formateur, donnees):
    donnees.emarger(donnees.second.id, donnees.apres_midi.id, "assiste", instant(2027, 1, 12, 15, 30))  # 16:30
    html = formateur.client.get(f"{BASE}/{donnees.apres_midi.id}").text
    ligne = re.search(rf"<tr>(?:(?!</tr>).)*{AUTRE_NOM_CANDIDAT_TEST}.*?</tr>", html, re.S).group(0)
    assert "12/01/2027 à 16:30" in ligne and "Assisté" in ligne
    # l'émargement d'une autre demi-journée n'apparaît pas sur celle-ci
    autre = formateur.client.get(f"{BASE}/{donnees.matin.id}").text
    assert "12/01/2027 à 16:30" not in autre and "Assisté" not in autre


def test_detail_sans_signature_ni_jeton(formateur, donnees, connexion):
    donnees.emarger(donnees.premier.id, donnees.matin.id)
    reponse = formateur.client.get(f"{BASE}/{donnees.matin.id}")
    assert b"data:image" not in reponse.content and b"\x89PNG" not in reponse.content
    # l'image n'est jamais intégrée en ligne : seulement une référence à la route 26 (E18)
    assert "<img" in reponse.text and 'src="/formateur/emargements/' in reponse.text
    assert jeton_de(connexion, donnees.matin.id) not in reponse.text


def test_detail_ordre_d7_et_en_tete(formateur, donnees):
    html = formateur.client.get(f"{BASE}/{donnees.matin.id}").text
    assert html.index(AUTRE_NOM_CANDIDAT_TEST) < html.index(NOM_CANDIDAT_TEST)  # Autrenom avant Testnom
    assert FORMATION_JOURNAL_TEST in html and "lundi 11/01/2027" in html and "Matin" in html and "09:00" in html


# --- 3 : routes 15 à 17 -------------------------------------------------------------------------


def test_formulaire_prerempli_et_verrouillage_indique(formateur, donnees):
    html = formateur.client.get(f"{BASE}/{donnees.matin.id}/modifier").text
    assert f'action="{BASE}/{donnees.matin.id}/modifier"' in html and f'action="{BASE}/{donnees.matin.id}/supprimer"' in html
    assert 'value="2027-01-11"' in html and 'value="09:00"' in html and "verrouille" not in html
    assert re.search(r'<option value="matin" selected>', html)
    donnees.emarger(donnees.premier.id, donnees.matin.id)
    assert "Modification impossible : émargements enregistrés" in formateur.client.get(f"{BASE}/{donnees.matin.id}/modifier").text


@pytest.mark.parametrize(
    "champs",
    [{"date": "2027-03-03"}, {"heure": "10:00"}, {"creneau": "apres_midi"}],
    ids=["date seule", "heure seule", "créneau seul"],
)
def test_modification_refusee_si_emargements(formateur, donnees, connexion, champs):
    """Chaque valeur change seule, vers une valeur libre, dans les bornes et cohérente (Q21) : seul le verrou peut refuser."""
    formation = formations.creer(connexion, "Trois jours", date(2027, 3, 1), date(2027, 3, 3))
    seance = demi_journees.creer(connexion, formation.id, date(2027, 3, 2), "matin", "12:30")
    candidat = candidats.creer(connexion, formation.id, "Candidat", "Trois")
    donnees.emarger(candidat.id, seance.demi_journee_id)
    avant = instantane(connexion)
    reponse = modifier(formateur, seance.demi_journee_id, **{"date": "2027-03-02", "heure": "12:30", **champs})
    assert reponse.status_code == 409 and "émargements sont enregistrés" in reponse.text
    assert instantane(connexion) == avant
    # témoin : sans émargement, la même modification est acceptée et écrite (le refus vient bien du verrou)
    libre = demi_journees.creer(connexion, formation.id, date(2027, 3, 1), "matin", "12:30")
    reponse = modifier(
        formateur, libre.demi_journee_id,
        **{"date": "2027-03-01", "creneau": "matin", "heure": "12:30", **champs},
    )
    assert reponse.status_code == 303
    ecrite = demi_journees.lire(connexion, libre.demi_journee_id)
    attendu = {"date": "2027-03-01", "creneau": "matin", "heure_debut": "12:30"}
    attendu.update({("heure_debut" if k == "heure" else k): v for k, v in champs.items()})
    assert (ecrite.date, ecrite.creneau, ecrite.heure_debut) == (
        attendu["date"], attendu["creneau"], attendu["heure_debut"]
    )
    assert (ecrite.date, ecrite.creneau, ecrite.heure_debut) != ("2027-03-01", "matin", "12:30")


def test_modification_valeurs_identiques_sur_demi_journee_verrouillee(formateur, donnees, connexion):
    donnees.emarger(donnees.premier.id, donnees.matin.id)
    avant = instantane(connexion)
    reponse = modifier(formateur, donnees.matin.id, date="2027-01-11", creneau="matin", heure="09:00")
    assert reponse.status_code == 303 and reponse.headers["location"] == f"{BASE}/{donnees.matin.id}"
    assert instantane(connexion) == avant


def test_modification_nominale(formateur, donnees, connexion):
    reponse = modifier(formateur, donnees.matin.id, date="2027-01-12", creneau="apres_midi", heure="13:30")
    assert reponse.status_code == 303 and reponse.headers["location"] == f"{BASE}/{donnees.matin.id}"
    d = demi_journees.lire(connexion, donnees.matin.id)
    assert (d.date, d.creneau, d.heure_debut) == ("2027-01-12", "apres_midi", "13:30")
    assert jeton_de(connexion, donnees.matin.id)  # le jeton suit la demi-journée


@pytest.mark.parametrize("jour", ["2027-01-10", "2027-01-13"], ids=["veille du début", "lendemain de la fin"])
def test_modification_hors_bornes_409(formateur, donnees, connexion, jour):
    avant = instantane(connexion)
    reponse = modifier(formateur, donnees.matin.id, date=jour)
    assert reponse.status_code == 409 and MESSAGE_BORNES in reponse.text
    assert instantane(connexion) == avant


def test_modification_doublon_409(formateur, donnees, connexion):
    avant = instantane(connexion)
    reponse = modifier(formateur, donnees.matin.id, date="2027-01-11", creneau="apres_midi", heure="14:30")
    assert reponse.status_code == 409 and "existe déjà" in reponse.text
    assert instantane(connexion) == avant


@pytest.mark.parametrize(
    "champs",
    [{"date": ""}, {"date": "2027-1-12"}, {"creneau": "Matin"}, {"creneau": ""}, {"heure": "9:00"}, {"heure": "24:00"}],
)
def test_modification_saisie_invalide_400(formateur, donnees, connexion, champs):
    avant = instantane(connexion)
    reponse = modifier(formateur, donnees.matin.id, **champs)
    assert reponse.status_code == 400 and 'role="alert"' in reponse.text
    assert instantane(connexion) == avant


MESSAGE_MATIN = "Heure de début : Le matin doit commencer avant 13:00."
MESSAGE_APRES_MIDI = "Heure de début : L&#39;après-midi doit commencer à 12:00 ou plus tard."


@pytest.mark.parametrize(
    "champs, message",
    [
        ({"creneau": "matin", "heure": "13:00"}, MESSAGE_MATIN),
        ({"creneau": "apres_midi", "heure": "11:59"}, MESSAGE_APRES_MIDI),
    ],
    ids=["matin à 13:00", "après-midi à 11:59"],
)
def test_modification_incoherente_400_sans_ecriture(formateur, donnees, connexion, champs, message):
    """Q21 : date libre et dans les bornes ; seule la cohérence créneau / heure peut refuser."""
    avant = instantane(connexion)
    reponse = modifier(formateur, donnees.matin.id, date="2027-01-12", **champs)
    assert reponse.status_code == 400 and message in reponse.text and 'role="alert"' in reponse.text
    assert instantane(connexion) == avant


def test_modification_coherence_controlee_avant_le_modele(formateur, donnees, connexion):
    """Incohérente ET hors bornes ou doublon : 400 de saisie, pas 409 du modèle."""
    avant = instantane(connexion)
    assert modifier(formateur, donnees.matin.id, date="2027-01-13", heure="13:00").status_code == 400
    assert modifier(formateur, donnees.matin.id, date="2027-01-11", creneau="apres_midi", heure="09:00").status_code == 400
    assert instantane(connexion) == avant


def test_modification_bornes_de_coherence_acceptees(formateur, donnees, connexion):
    assert modifier(formateur, donnees.matin.id, date="2027-01-12", creneau="matin", heure="12:59").status_code == 303
    assert demi_journees.lire(connexion, donnees.matin.id).heure_debut == "12:59"
    assert modifier(formateur, donnees.matin.id, date="2027-01-12", creneau="apres_midi", heure="12:00").status_code == 303
    d = demi_journees.lire(connexion, donnees.matin.id)
    assert (d.creneau, d.heure_debut) == ("apres_midi", "12:00")


@pytest.fixture
def incoherente(donnees, connexion):
    """Demi-journée déjà incohérente (matin à 14:00), insérée par le modèle qui ne contrôle pas (aucune migration)."""
    return demi_journees.creer(connexion, donnees.formation.id, date(2027, 1, 12), "matin", "14:00").demi_journee_id


def test_incoherente_non_verrouillee_envoi_identique_sans_ecriture(formateur, incoherente, connexion):
    avant = instantane(connexion)
    reponse = modifier(formateur, incoherente, date="2027-01-12", creneau="matin", heure="14:00")
    assert reponse.status_code == 303 and reponse.headers["location"] == f"{BASE}/{incoherente}"
    assert instantane(connexion) == avant


def test_incoherente_non_verrouillee_date_seule_refusee_creneau_corrige_ecrit(formateur, incoherente, connexion):
    avant = instantane(connexion)
    reponse = modifier(formateur, incoherente, date="2027-01-11", creneau="matin", heure="14:00")
    assert reponse.status_code == 400 and MESSAGE_MATIN in reponse.text
    assert instantane(connexion) == avant
    reponse = modifier(formateur, incoherente, date="2027-01-12", creneau="apres_midi", heure="14:00")
    assert reponse.status_code == 303
    d = demi_journees.lire(connexion, incoherente)
    assert (d.date, d.creneau, d.heure_debut) == ("2027-01-12", "apres_midi", "14:00")


def test_incoherente_verrouillee_reste_telle_quelle(formateur, donnees, incoherente, connexion):
    donnees.emarger(donnees.premier.id, incoherente)
    avant = instantane(connexion)
    identique = modifier(formateur, incoherente, date="2027-01-12", creneau="matin", heure="14:00")
    assert identique.status_code == 303 and instantane(connexion) == avant
    incoherent = modifier(formateur, incoherente, date="2027-01-12", creneau="matin", heure="15:00")
    assert incoherent.status_code == 400 and instantane(connexion) == avant
    coherent = modifier(formateur, incoherente, date="2027-01-12", creneau="apres_midi", heure="14:00")
    assert coherent.status_code == 409 and "émargements sont enregistrés" in coherent.text
    assert instantane(connexion) == avant


def test_incoherente_pages_inchangees(formateur, incoherente):
    assert formateur.client.get(f"{BASE}/{incoherente}").status_code == 200
    page = formateur.client.get(f"{BASE}/{incoherente}/qr")
    assert page.status_code == 200 and "14:00" in page.text


def test_suppression_sans_confirmation_400(formateur, donnees, connexion):
    avant = instantane(connexion)
    for champs in ({}, {"confirmation": "1"}, {"confirmation": "Oui"}, {"confirmation": ""}):
        assert supprimer(formateur, donnees.matin.id, **champs).status_code == 400
    assert instantane(connexion) == avant


def test_suppression_sans_emargement_supprime_aussi_le_jeton(formateur, donnees, connexion):
    ancien = jeton_de(connexion, donnees.matin.id)
    reponse = supprimer(formateur, donnees.matin.id, confirmation="oui")
    assert reponse.status_code == 303 and reponse.headers["location"] == f"/formateur/formations/{donnees.formation.id}"
    assert demi_journees.lire(connexion, donnees.matin.id) is None
    assert jetons_qr.trouver(connexion, ancien) is None
    assert connexion.execute("SELECT COUNT(*) FROM jetons_qr").fetchone()[0] == 1  # celui de l'après-midi reste
    assert demi_journees.lire(connexion, donnees.apres_midi.id) is not None


def test_suppression_avec_emargement_409_tout_conserve(formateur, donnees, connexion):
    donnees.emarger(donnees.premier.id, donnees.matin.id)
    avant = instantane(connexion)
    reponse = supprimer(formateur, donnees.matin.id, confirmation="oui")
    assert reponse.status_code == 409 and "émargements sont enregistrés" in reponse.text
    assert instantane(connexion) == avant
    assert connexion.execute("SELECT COUNT(*) FROM emargements").fetchone()[0] == 1


# --- 4 : route 18 --------------------------------------------------------------------------------


@pytest.mark.parametrize("url_publique", [URL_PUBLIQUE_TEST, "https://emargement.example"])
def test_page_qr_url_exacte_et_image(
    configuration, env_formateur, client_dans_l_etat, donnees, connexion, url_publique
):
    client = formateur_avec(configuration, env_formateur, client_dans_l_etat, url_publique=url_publique)
    html = client.get(f"{BASE}/{donnees.matin.id}/qr").text
    url = f"{url_publique}/e/{jeton_de(connexion, donnees.matin.id)}"
    assert f'<p class="qr-url">{url}</p>' in html
    assert f'<div class="qr"><img src="{BASE}/{donnees.matin.id}/qr.svg" alt="' in html
    assert FORMATION_JOURNAL_TEST in html and "lundi 11/01/2027" in html and "Matin" in html
    assert "L'ancien QR code ne fonctionnera plus." in html and "Régénérer le QR code" in html
    assert f'action="{BASE}/{donnees.matin.id}/qr/regenerer"' in html and 'name="csrf"' in html
    autre = f"{BASE}/{donnees.apres_midi.id}/qr"
    assert jeton_de(connexion, donnees.apres_midi.id) not in client.get(f"{BASE}/{donnees.matin.id}/qr").text
    assert client.get(autre).status_code == 200


@pytest.mark.parametrize(
    "tolerance, fermeture", [(0, "10:00"), (15, "10:15"), (30, "10:30")]
)
def test_page_qr_fenetre_selon_la_tolerance(
    configuration, env_formateur, client_dans_l_etat, donnees, tolerance, fermeture
):
    client = formateur_avec(configuration, env_formateur, client_dans_l_etat, tolerance_qr_minutes=tolerance)
    html = client.get(f"{BASE}/{donnees.matin.id}/qr").text
    attendu = (
        f"Ouverture : lundi 11/01/2027 à 09:00 — Fermeture : {fermeture} (tolérance : {tolerance} min)"
    )
    assert f'<p class="fenetre-qr">{attendu}</p>' in html


def test_page_qr_fenetre_apres_midi_heure_d_ete(formateur, connexion, donnees):
    """L'heure affichée est l'heure murale de Paris (UTC+2 en été), pas l'heure UTC."""
    seance = demi_journees.creer(connexion, donnees.formation.id, date(2027, 1, 12), "apres_midi", "14:30")
    html = formateur.client.get(f"{BASE}/{seance.demi_journee_id}/qr").text
    assert "Ouverture : mardi 12/01/2027 à 14:30 — Fermeture : 15:30 (tolérance : 0 min)" in html
    ete = formations.creer(connexion, "Été", date(2027, 7, 5), date(2027, 7, 6))
    d = demi_journees.creer(connexion, ete.id, date(2027, 7, 5), "matin", "09:00")
    assert "Ouverture : lundi 05/07/2027 à 09:00 — Fermeture : 10:00" in formateur.client.get(
        f"{BASE}/{d.demi_journee_id}/qr"
    ).text


# --- 5 : route 19 --------------------------------------------------------------------------------


@pytest.mark.parametrize("url_publique", [URL_PUBLIQUE_TEST, "https://emargement.example"])
def test_image_svg_statut_entetes_et_corps(
    configuration, env_formateur, client_dans_l_etat, donnees, connexion, url_publique
):
    client = formateur_avec(configuration, env_formateur, client_dans_l_etat, url_publique=url_publique)
    reponse = client.get(f"{BASE}/{donnees.matin.id}/qr.svg")
    assert reponse.status_code == 200
    assert reponse.headers["content-type"].split(";")[0] == "image/svg+xml"
    assert reponse.headers["cache-control"] == "no-store"
    assert reponse.headers["x-content-type-options"] == "nosniff"
    attendu = qr.svg(qr.url_emargement(url_publique, jeton_de(connexion, donnees.matin.id)))
    assert reponse.content == attendu
    autre = client.get(f"{BASE}/{donnees.apres_midi.id}/qr.svg").content
    assert autre != attendu  # un autre jeton donne un autre SVG
    assert reponse.content != qr.svg(qr.url_emargement("https://autre.example", jeton_de(connexion, donnees.matin.id)))


# --- 6 : route 20 --------------------------------------------------------------------------------


def test_regeneration_remplace_le_jeton(formateur, donnees, connexion):
    ancien = jeton_de(connexion, donnees.matin.id)
    svg_ancien = formateur.client.get(f"{BASE}/{donnees.matin.id}/qr.svg").content
    reponse = regenerer(formateur, donnees.matin.id)
    assert reponse.status_code == 303 and reponse.headers["location"] == f"{BASE}/{donnees.matin.id}/qr"
    nouveau = jeton_de(connexion, donnees.matin.id)
    assert nouveau != ancien and len(nouveau) == 43
    assert jetons_qr.trouver(connexion, ancien) is None
    assert jetons_qr.trouver(connexion, nouveau).id == donnees.matin.id
    assert connexion.execute(
        "SELECT COUNT(*) FROM jetons_qr WHERE demi_journee_id = ?", (donnees.matin.id,)
    ).fetchone()[0] == 1
    page = formateur.client.get(reponse.headers["location"]).text
    assert nouveau in page and ancien not in page
    svg = formateur.client.get(f"{BASE}/{donnees.matin.id}/qr.svg").content
    assert svg == qr.svg(qr.url_emargement(URL_PUBLIQUE_TEST, nouveau)) and svg != svg_ancien


def test_regeneration_permise_avec_emargements_et_sans_toucher_aux_autres(formateur, donnees, connexion):
    donnees.emarger(donnees.premier.id, donnees.matin.id)
    autre_jeton = jeton_de(connexion, donnees.apres_midi.id)
    assert regenerer(formateur, donnees.matin.id).status_code == 303
    assert jeton_de(connexion, donnees.apres_midi.id) == autre_jeton
    assert connexion.execute("SELECT COUNT(*) FROM emargements").fetchone()[0] == 1


def test_regeneration_sans_csrf_403_jeton_inchange(formateur, donnees, connexion):
    avant = instantane(connexion)
    for csrf in ("", "0" * 43):
        assert regenerer(formateur, donnees.matin.id, csrf=csrf).status_code == 403
    assert formateur.client.post(f"{BASE}/{donnees.matin.id}/qr/regenerer", follow_redirects=False).status_code == 403
    assert instantane(connexion) == avant


def test_journal_de_regeneration_sans_jeton(formateur, donnees, connexion, caplog):
    ancien = jeton_de(connexion, donnees.matin.id)
    regenerer(formateur, donnees.matin.id)
    nouveau = jeton_de(connexion, donnees.matin.id)
    messages = [r.getMessage() for r in enregistrements_du_test(caplog) if r.name == "emargement.demi_journees"]
    assert messages == ["QR régénéré"]  # le journal existe et ne contient aucun identifiant
    for r in enregistrements_du_test(caplog):
        if not r.name.startswith("httpx"):
            assert ancien not in r.getMessage() and nouveau not in r.getMessage()
            assert not MOTIF_JETON_43.search(r.getMessage())


# --- 7 : le jeton n'apparaît que sur la page QR et dans le SVG (D14) -----------------------------


def test_jeton_absent_des_autres_pages(formateur, donnees, connexion):
    jeton = jeton_de(connexion, donnees.matin.id)
    pages = (
        f"/formateur/formations/{donnees.formation.id}",
        f"/formateur/formations/{donnees.formation.id}/modifier",
        f"{BASE}/{donnees.matin.id}",
        f"{BASE}/{donnees.matin.id}/modifier",
        "/formateur",
    )
    for chemin in pages:
        reponse = formateur.client.get(chemin)
        assert reponse.status_code == 200 and jeton not in reponse.text, chemin
    assert jeton in formateur.client.get(f"{BASE}/{donnees.matin.id}/qr").text
    # réponses d'erreur (409, 400) : jamais le jeton non plus
    assert jeton not in modifier(formateur, donnees.matin.id, date="2030-01-01").text
    assert jeton not in supprimer(formateur, donnees.matin.id).text


# --- 8 : XSS -------------------------------------------------------------------------------------


def test_xss_nom_de_formation_echappe(formateur, connexion):
    piege = "<script>alert(1)</script>"
    formation = formations.creer(connexion, piege, date(2027, 3, 1), date(2027, 3, 2))
    seance = demi_journees.creer(connexion, formation.id, date(2027, 3, 1), "matin", "09:00")
    for chemin in (f"{BASE}/{seance.demi_journee_id}", f"{BASE}/{seance.demi_journee_id}/modifier",
                   f"{BASE}/{seance.demi_journee_id}/qr"):
        html = formateur.client.get(chemin).text
        assert piege not in html and "&lt;script&gt;alert(1)&lt;/script&gt;" in html, chemin
    html = modifier(formateur, seance.demi_journee_id, date="2030-01-01").text  # 409 : formulaire réaffiché
    assert piege not in html


def test_xss_candidat_piege_sur_la_page_de_detail(formateur, donnees, connexion):
    candidats.creer(connexion, donnees.formation.id, '"><img src=x onerror=alert(1)>', "<b>a")
    html = formateur.client.get(f"{BASE}/{donnees.matin.id}").text
    assert "<img src=x" not in html and "<b>a" not in html and "&lt;img src=x onerror=alert(1)&gt;" in html


def test_xss_saisie_reaffichee_echappee(formateur, donnees):
    html = modifier(formateur, donnees.matin.id, date='"><script>alert(1)</script>').text
    assert "<script>alert(1)</script>" not in html and "&lt;script&gt;" in html


@pytest.mark.parametrize("champ, valeur", [("date", ""), ("date", "   "), ("heure", ""), ("heure", "  ")])
def test_modification_champ_vide_message_obligatoire(formateur, donnees, connexion, champ, valeur):
    avant = instantane(connexion)
    reponse = modifier(formateur, donnees.matin.id, **{champ: valeur})
    assert reponse.status_code == 400 and "Ce champ est obligatoire." in reponse.text
    assert instantane(connexion) == avant
