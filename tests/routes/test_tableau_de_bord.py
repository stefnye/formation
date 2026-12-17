"""Tableau de bord du formateur : liste des formations (route 7, D7)."""

import dataclasses
from datetime import date, datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.modeles import formations
from tests.conftest import FORMATION_PURGEE_TEST, FORMATION_RAPPEL_TEST, URL_HTTPS_TEST


def test_tableau_de_bord_en_mode_normal(navigateur_normal, outils):
    reponse = navigateur_normal.get("/formateur")
    assert reponse.status_code == 200
    html = reponse.text
    assert "Tableau de bord" in html
    assert "Se déconnecter" in html and 'action="/deconnexion"' in html
    assert outils.jeton_csrf(html)  # le formulaire de déconnexion porte le jeton de la session
    assert "<script" not in html and "style=" not in html
    assert 'href="/formateur/formations/nouvelle"' in html and "Nouvelle formation" in html
    assert "Aucune formation pour le moment." in html


def test_tableau_de_bord_no_store(navigateur_normal):
    assert navigateur_normal.get("/formateur").headers["cache-control"] == "no-store"


def test_tableau_de_bord_sans_session(navigateur):
    reponse = navigateur.get("/formateur", follow_redirects=False)
    assert reponse.status_code == 303 and reponse.headers["location"] == "/connexion"


def test_tableau_de_bord_refuse_si_mot_de_passe_a_changer(navigateur_a_changer):
    reponse = navigateur_a_changer.get("/formateur", follow_redirects=False)
    assert reponse.status_code == 303 and reponse.headers["location"] == "/formateur/mot-de-passe"


def test_tableau_de_bord_n_accepte_que_get(navigateur_normal):
    assert navigateur_normal.post("/formateur", follow_redirects=False).status_code == 405


def test_liste_des_formations_ordre_d7_et_formats_d1(formateur, connexion):
    ancienne = formations.creer(connexion, "Ancienne", date(2027, 1, 5), date(2027, 1, 6))
    premiere = formations.creer(connexion, "Même jour A", date(2027, 3, 1), date(2027, 3, 2))
    seconde = formations.creer(connexion, "Même jour B", date(2027, 3, 1), date(2027, 3, 4))
    recente = formations.creer(connexion, "Récente", date(2027, 6, 7), date(2027, 6, 8))
    html = formateur.client.get("/formateur").text
    ordre = [html.index(f">{f.nom}</a>") for f in (recente, seconde, premiere, ancienne)]
    assert ordre == sorted(ordre)  # date_debut décroissante, puis id décroissant
    assert f'href="/formateur/formations/{recente.id}"' in html
    assert "<td>07/06/2027</td>" in html and "<td>08/06/2027</td>" in html
    assert "Aucune formation pour le moment." not in html


# --- Bandeau de rappel de suppression automatique (étape 6, P3, Q13, G2, G19) -----------------------------
# `hygiene_sortie` est active (conftest du dossier). Horloge figée au 2026-12-06 (midi à Paris : même jour qu'en UTC).
# Les formations sont insérées directement : la saisie refuse (D4) une `date_fin` antérieure au seuil de purge.

MARQUE = "message-avertissement"
SUFFIXE = " Exportez ses feuilles d'émargement si nécessaire."


def _inserer(connexion, nom: str, date_fin: str) -> None:
    connexion.execute(
        "INSERT INTO formations (nom, date_debut, date_fin) VALUES (?, ?, ?)", (nom, date_fin, date_fin)
    )


@pytest.fixture
def formateur_au(horloge_figee, application, client_dans_l_etat):
    """Fixe l'horloge PUIS ouvre la session (une session ouverte la veille serait expirée) ; renvoie le client."""

    def ouvrir(instant: datetime):
        horloge_figee(instant)
        return client_dans_l_etat(application, "normal")[0]

    return ouvrir


def _phrase_a_venir(nom: str, jour: str) -> str:
    return f"La formation {nom} sera supprimée automatiquement le {jour}." + SUFFIXE


def test_bandeau_j_moins_30_present_avec_l_echeance(horloge_figee, formateur, connexion):
    # échéance 2027-01-05 = aujourd'hui (2026-12-06) + 30 jours
    nom = f"{FORMATION_RAPPEL_TEST}-Rappel-J30"
    _inserer(connexion, nom, "2022-01-04")
    html = formateur.client.get("/formateur").text
    assert f'<div class="{MARQUE}" role="status">' in html
    assert f"<p>{_phrase_a_venir(nom, '05/01/2027')}</p>" in html


def test_bandeau_j_moins_31_absent(horloge_figee, formateur, connexion):
    _inserer(connexion, f"{FORMATION_RAPPEL_TEST}-Rappel-J31", "2022-01-05")  # échéance 2027-01-06 = aujourd'hui + 31 jours
    html = formateur.client.get("/formateur").text
    assert MARQUE not in html and "sera supprimée automatiquement" not in html
    assert f"{FORMATION_RAPPEL_TEST}-Rappel-J31" in html  # la formation reste listée


def test_bandeau_date_de_g2_et_non_formule_naive(formateur_au, connexion):
    client = formateur_au(datetime(2028, 2, 1, 11, 0, tzinfo=timezone.utc))
    _inserer(connexion, f"{FORMATION_RAPPEL_TEST}-Bissextile", "2023-02-28")
    html = client.get("/formateur").text
    assert _phrase_a_venir(f"{FORMATION_RAPPEL_TEST}-Bissextile", "01/03/2028") in html  # la formule naïve donnerait 29/02/2028
    assert "29/02/2028" not in html


def test_bandeau_echeance_atteinte_dit_aujourd_hui(formateur_au, connexion):
    client = formateur_au(datetime(2026, 12, 7, 11, 0, tzinfo=timezone.utc))
    _inserer(connexion, f"{FORMATION_RAPPEL_TEST}-Echue", "2021-12-06")  # échéance 2026-12-07 = aujourd'hui
    html = client.get("/formateur").text
    assert f"<p>La formation {FORMATION_RAPPEL_TEST}-Echue doit être supprimée automatiquement aujourd'hui.{SUFFIXE}</p>" in html
    assert "sera supprimée automatiquement" not in html


def test_bandeau_echeance_depassee_dit_aujourd_hui(formateur_au, connexion):
    client = formateur_au(datetime(2026, 12, 10, 11, 0, tzinfo=timezone.utc))
    _inserer(connexion, f"{FORMATION_RAPPEL_TEST}-En-retard", "2021-12-06")  # échéance 2026-12-07, purge en attente ou en échec
    html = client.get("/formateur").text
    assert f"<p>La formation {FORMATION_RAPPEL_TEST}-En-retard doit être supprimée automatiquement aujourd'hui.{SUFFIXE}</p>" in html
    assert "07/12/2026" not in html


def test_bandeau_utilise_la_date_de_paris(formateur_au, connexion):
    # 23:30 UTC le 2026-12-06 = 00:30 à Paris le 2026-12-07 : la formation à échéance le 07/12 est « aujourd'hui »
    client = formateur_au(datetime(2026, 12, 6, 23, 30, tzinfo=timezone.utc))
    _inserer(connexion, f"{FORMATION_RAPPEL_TEST}-Minuit", "2021-12-06")
    assert "doit être supprimée automatiquement aujourd'hui." in client.get("/formateur").text


def test_bandeau_une_ligne_par_formation_ordre_echeance_puis_nom_au_dessus_de_la_liste(
    horloge_figee, formateur, connexion
):
    _inserer(connexion, f"{FORMATION_RAPPEL_TEST}-B-Meme-Jour", "2022-01-04")  # 05/01/2027
    _inserer(connexion, f"{FORMATION_RAPPEL_TEST}-A-Meme-Jour", "2022-01-04")  # 05/01/2027
    _inserer(connexion, f"{FORMATION_RAPPEL_TEST}-Plus-Tot", "2022-01-01")  # 02/01/2027
    _inserer(connexion, f"{FORMATION_RAPPEL_TEST}-Hors-Bandeau", "2030-01-01")
    html = formateur.client.get("/formateur").text
    phrases = [_phrase_a_venir(n, j) for n, j in ((f"{FORMATION_RAPPEL_TEST}-Plus-Tot", "02/01/2027"), (f"{FORMATION_RAPPEL_TEST}-A-Meme-Jour", "05/01/2027"), (f"{FORMATION_RAPPEL_TEST}-B-Meme-Jour", "05/01/2027"))]
    positions = [html.index(p) for p in phrases]
    assert positions == sorted(positions)
    assert html.count("<p>La formation ") == 3
    assert html.count(f'class="{MARQUE}"') == 1
    assert positions[-1] < html.index("<h2>Formations</h2>")
    assert f"{FORMATION_RAPPEL_TEST}-Hors-Bandeau" not in html[: html.index("<h2>Formations</h2>")]
    assert html.count("/formateur/formations/") >= 4  # liens de la liste inchangés


def test_bandeau_aucun_lien_ni_bouton_de_suppression(horloge_figee, formateur, connexion):
    _inserer(connexion, f"{FORMATION_RAPPEL_TEST}-Rappel-J30", "2022-01-04")
    html = formateur.client.get("/formateur").text
    bandeau = html[html.index(f'<div class="{MARQUE}"') : html.index("<h2>Formations</h2>")]
    assert "<a " not in bandeau and "<form" not in bandeau and "<button" not in bandeau


def test_bandeau_nom_piege_echappe(horloge_figee, formateur, connexion):
    piege = "<script>alert(1)</script><b>x"
    _inserer(connexion, piege, "2022-01-04")
    html = formateur.client.get("/formateur").text
    assert piege not in html and "<script" not in html
    assert "La formation &lt;script&gt;alert(1)&lt;/script&gt;&lt;b&gt;x sera supprimée" in html


def test_aucune_formation_a_rappeler_aucun_bandeau(horloge_figee, formateur, connexion):
    _inserer(connexion, f"{FORMATION_RAPPEL_TEST}-Recente", "2026-12-01")
    _inserer(connexion, f"{FORMATION_RAPPEL_TEST}-Future", "2027-06-01")
    html = formateur.client.get("/formateur").text
    assert MARQUE not in html and "supprimée automatiquement" not in html
    assert f"{FORMATION_RAPPEL_TEST}-Recente" in html and f"{FORMATION_RAPPEL_TEST}-Future" in html


def test_aucune_formation_aucun_bandeau(horloge_figee, formateur):
    html = formateur.client.get("/formateur").text
    assert MARQUE not in html and "Aucune formation pour le moment." in html


@pytest.mark.parametrize(
    "rappel_jours, fin_dans_le_bandeau, fin_hors_bandeau",
    [
        (1, "2021-12-06", "2021-12-07"),  # échéances 07/12/2026 (+1 j) et 08/12/2026 (+2 j)
        (180, "2022-06-03", "2022-06-04"),  # échéances 2027-06-04 (+180 j) et 2027-06-05 (+181 j)
    ],
)
def test_rappel_jours_vient_de_la_configuration(
    rappel_jours, fin_dans_le_bandeau, fin_hors_bandeau, configuration, env_formateur, connexion, outils, horloge_figee
):
    app = create_app(dataclasses.replace(configuration, rappel_jours=rappel_jours), env=env_formateur)
    with TestClient(app, base_url=URL_HTTPS_TEST) as client:
        connexion.execute("UPDATE formateur SET doit_changer_mdp = 0")
        assert outils.se_connecter(client).headers["location"] == "/formateur"
        _inserer(connexion, f"{FORMATION_RAPPEL_TEST}-Dans-Le-Bandeau", fin_dans_le_bandeau)
        _inserer(connexion, f"{FORMATION_RAPPEL_TEST}-Hors-Du-Bandeau", fin_hors_bandeau)
        html = client.get("/formateur").text
    assert f"La formation {FORMATION_RAPPEL_TEST}-Dans-Le-Bandeau " in html
    assert f"La formation {FORMATION_RAPPEL_TEST}-Hors-Du-Bandeau " not in html
    assert f"{FORMATION_RAPPEL_TEST}-Hors-Du-Bandeau" in html  # listée, sans rappel


def test_kiosque_reste_redirige_vers_le_kiosque_sans_bandeau(horloge_figee, application, client_dans_l_etat, connexion):
    client, _ = client_dans_l_etat(application, "kiosque")
    _inserer(connexion, FORMATION_PURGEE_TEST, "2022-01-04")
    reponse = client.get("/formateur", follow_redirects=False)
    assert (reponse.status_code, reponse.headers["location"]) == (303, "/formateur/kiosque")
    assert MARQUE not in reponse.text and FORMATION_PURGEE_TEST not in reponse.text
    assert FORMATION_PURGEE_TEST not in client.get("/formateur/kiosque").text


def test_sans_session_aucun_bandeau(horloge_figee, navigateur, connexion):
    _inserer(connexion, FORMATION_PURGEE_TEST, "2022-01-04")
    reponse = navigateur.get("/formateur", follow_redirects=False)
    assert reponse.status_code == 303 and FORMATION_PURGEE_TEST not in reponse.text


# --- Alerte d'échec de la purge (étape 6, P4, Q35) ---------------------------------------------------------

TEXTE_ALERTE = (
    "La suppression automatique des données anciennes n'a pas pu se faire ; elle sera retentée dans l'heure. "
    "Si ce message reste affiché plus d'un jour, prévenez la personne qui gère l'hébergement."
)
BALISE_ALERTE = f'<div class="message-erreur" role="alert"><p>{TEXTE_ALERTE}</p></div>'


def test_alerte_absente_apres_un_demarrage_normal(formateur):
    html = formateur.client.get("/formateur").text
    assert TEXTE_ALERTE not in html and 'role="alert"' not in html


def test_alerte_presente_avant_la_liste_et_avant_le_bandeau(horloge_figee, application, formateur, connexion):
    _inserer(connexion, f"{FORMATION_RAPPEL_TEST}-Rappel-J30", "2022-01-04")  # un rappel existe
    application.state.purge.en_echec = True
    html = formateur.client.get("/formateur").text
    assert html.count(TEXTE_ALERTE) == 1 and BALISE_ALERTE in html
    assert html.count('role="alert"') == 1
    assert html.index(BALISE_ALERTE) < html.index(MARQUE) < html.index("<h2>Formations</h2>")
    assert html.index("Nouvelle formation") < html.index(BALISE_ALERTE)


def test_alerte_presente_sans_aucune_formation_a_rappeler(application, formateur):
    application.state.purge.en_echec = True
    html = formateur.client.get("/formateur").text
    assert BALISE_ALERTE in html and MARQUE not in html


def test_vidage_incomplet_seul_n_affiche_aucune_alerte(application, formateur):
    application.state.purge.vidage_incomplet = True
    assert application.state.purge.en_echec is False
    html = formateur.client.get("/formateur").text
    assert TEXTE_ALERTE not in html and 'role="alert"' not in html


def test_alerte_apres_echec_au_demarrage_puis_disparait_a_la_purge_suivante(
    monkeypatch, application, client_dans_l_etat, configuration
):
    from app import tache_purge
    from app.services import purge

    reel = purge.executer
    monkeypatch.setattr(purge, "executer", lambda chemin: None)  # échec avant l'entrée dans le TestClient
    client, _ = client_dans_l_etat(application, "normal")
    assert application.state.purge.en_echec is True
    assert BALISE_ALERTE in client.get("/formateur").text

    monkeypatch.setattr(purge, "executer", reel)
    client.portal.call(tache_purge.demarrer, configuration.chemin_base, application.state.purge)
    assert application.state.purge.en_echec is False
    html = client.get("/formateur").text
    assert TEXTE_ALERTE not in html and 'role="alert"' not in html


def test_alerte_ne_cite_aucune_cause_technique(application, formateur):
    application.state.purge.en_echec = True
    application.state.purge.vidage_incomplet = True
    html = formateur.client.get("/formateur").text
    bloc = html[html.index('<div class="message-erreur"') : html.index("</div>", html.index('role="alert"'))]
    assert bloc == BALISE_ALERTE[: -len("</div>")]


def test_kiosque_reste_redirige_meme_si_la_purge_a_echoue(application, client_dans_l_etat):
    client, _ = client_dans_l_etat(application, "kiosque")
    application.state.purge.en_echec = True
    reponse = client.get("/formateur", follow_redirects=False)
    assert (reponse.status_code, reponse.headers["location"]) == (303, "/formateur/kiosque")
    assert TEXTE_ALERTE not in reponse.text
    assert TEXTE_ALERTE not in client.get("/formateur/kiosque").text
