"""Routes formateur de l'évaluation, 49 à 56 et « suspendre » (docs/evaluation.md 11 et 13.7 ; M39, M40, M43, M46, M47).

`hygiene_sortie` est active (conftest du dossier). Formation de la fixture `donnees` : du 11 au 12/01/2027.
Le kiosque et les sessions expirées (M44) sont testés par tests/routes/test_kiosque.py.
"""

import base64
import csv
import html
import io
import re
import threading
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader

from app.modeles import candidats, evaluations, formations, parametres
from app.routes import exports
from app.securite import sessions
from app.services import csv_evaluation, evaluation, pdf, pdf_evaluation, qr
from tests.conftest import (
    FORMATION_JOURNAL_TEST,
    NOM_FORMATEUR_ENTETE_TEST,
    ORGANISME_ENTETE_TEST,
    PRECISION_TEST,
    REMARQUE_TEST,
    TEXTE_PIEGE_EVALUATION_TEST,
    URL_HTTPS_TEST,
    URL_PUBLIQUE_TEST,
)
from tests.routes.conftest import INSTANT_EVALUATION, TABLES_EVALUATION

SECONDE = timedelta(seconds=1)
FIN_FENETRE = datetime(2027, 1, 12, 23, 0, tzinfo=timezone.utc)  # 13/01/2027 00:00 Paris
AVANT_FORMATION = datetime(2027, 1, 10, 22, 59, 59, tzinfo=timezone.utc)  # 10/01/2027 23:59:59 Paris
MESSAGE_CLOSE = "L'évaluation est close : elle ne peut plus être rouverte."
MESSAGE_HORS_PERIODE = "L'évaluation s'ouvre pendant la formation, du 11/01 au 12/01."
CLORE = "Clore et voir les résultats"
SUPPRIMER = "Supprimer cette réponse"
MESSAGE_PERIODE_PASSEE = "La période d'ouverture est passée : l'évaluation ne peut plus être ouverte."
# Aucun de ces textes ne doit paraître avant la clôture (M39) : textes libres et libellés des notes enregistrées.
CONTENU = (REMARQUE_TEST, PRECISION_TEST, "Très satisfaisant", "Synthèse", "Fiche 1", "Taux de satisfaction")
REPONSE = {
    "suite": "oui", "suite_precision": PRECISION_TEST, "satisfaction": "4", "note_a": "5", "remarques": REMARQUE_TEST,
}


def texte(reponse) -> str:
    return html.unescape(reponse.text)


def principal(reponse) -> str:
    return re.search(r"<main>(.*)</main>", reponse.text, re.S).group(1)


def boutons(reponse) -> list[str]:
    return [html.unescape(b) for b in re.findall(r"<button[^>]*>(.*?)</button>", principal(reponse), re.S)]


def etat_affiche(reponse) -> str:
    return " ".join(html.unescape(re.search(r"<strong>État :(.*?)</strong>", reponse.text, re.S).group(1)).split())


def sans_contenu(reponse) -> None:
    page = texte(reponse)
    for interdit in CONTENU:
        assert interdit not in page, interdit


@pytest.fixture
def ev(application, connexion, donnees, horloge_figee, client_dans_l_etat):
    """Formateur connecté le 11/01/2027 ; aides pour ouvrir, répondre, clore et appeler les routes."""
    horloge_figee(INSTANT_EVALUATION)
    fid = donnees.formation.id
    s = SimpleNamespace(fid=fid, d=donnees, horloge=horloge_figee, connexion=connexion, application=application)
    s.client, s.csrf = client_dans_l_etat(application, "normal")
    s.base = f"/formateur/formations/{fid}/evaluation"

    def reconnecter(instant):
        """La session expire avec l'inactivité : on se reconnecte à l'instant voulu."""
        horloge_figee(instant)
        s.client, s.csrf = client_dans_l_etat(application, "normal")

    def get(suffixe="", base=None):
        return s.client.get((base or s.base) + suffixe, follow_redirects=False)

    def post(suffixe, donnees_envoyees=None, base=None, csrf=None, entetes=None, client=None):
        corps = {"csrf": s.csrf if csrf is None else csrf, **(donnees_envoyees or {})}
        return (client or s.client).post((base or s.base) + suffixe, data=corps, headers=entetes, follow_redirects=False)

    def ouvrir():
        assert evaluations.ouvrir(connexion, fid, INSTANT_EVALUATION) is evaluations.ResultatOuverture.OUVERTE

    def jeton():
        return evaluations.lire_par_formation(connexion, fid).jeton

    def repondre(candidat_id, **valeurs):
        validation = evaluation.valider(list({**REPONSE, **valeurs}.items()))
        assert validation.reponse is not None
        resultat = evaluations.enregistrer_reponse(connexion, jeton(), candidat_id, validation.reponse)
        assert resultat is evaluations.Resultat.ENREGISTREE

    def clore():
        evaluations.clore(connexion, fid, int(INSTANT_EVALUATION.timestamp()))

    def etat():
        return {
            table: [tuple(x) for x in connexion.execute(f"SELECT * FROM {table} ORDER BY 1, 2")]  # noms constants
            for table in (*TABLES_EVALUATION, "formations")
        }

    def reponses():
        return evaluations.lister_reponses(connexion, fid)

    def candidats_supplementaires(n):
        return [candidats.creer(connexion, fid, f"Candidat{i}", f"Essai{i}") for i in range(n)]

    def public():
        return TestClient(application, base_url=URL_HTTPS_TEST).get(f"/ev/{jeton()}", follow_redirects=False)

    s.__dict__.update(
        reconnecter=reconnecter, get=get, post=post, ouvrir=ouvrir, jeton=jeton, repondre=repondre, clore=clore,
        etat=etat, reponses=reponses, candidats_supplementaires=candidats_supplementaires, public=public,
    )
    return s


def deplacer_la_formation(ev, debut, fin):
    ev.connexion.execute("UPDATE formations SET date_debut = ?, date_fin = ? WHERE id = ?", (debut, fin, ev.fid))


# --- Page 49 : états et boutons exacts ------------------------------------------------------------


def test_non_ouverte_sans_evaluation(ev):
    page = ev.get()
    assert page.status_code == 200
    assert boutons(page) == ["Ouvrir l'évaluation"]
    assert "Non ouverte" in texte(page) and "du 11/01 au 12/01" in texte(page)
    assert "/evaluation/qr" not in page.text and "Réponses reçues" not in texte(page)
    assert ev.etat()["evaluations"] == []  # un GET ne crée rien
    assert page.headers["cache-control"] == "no-store"


def test_lien_evaluation_sur_la_page_de_la_formation(ev):
    page = ev.client.get(f"/formateur/formations/{ev.fid}")
    assert f'href="{ev.base}">Évaluation</a>' in page.text


def test_ouverte_nombre_seul_et_boutons(ev):
    ev.ouvrir()
    ev.repondre(ev.d.premier.id)
    ev.repondre(ev.d.second.id)
    page = ev.get()
    assert boutons(page) == ["Suspendre", "Régénérer le QR", CLORE]
    assert "Ouverte" in texte(page) and "à partir du" not in texte(page)
    assert "Réponses reçues : 2" in texte(page)
    assert f'href="{ev.base}/qr"' in page.text
    sans_contenu(page)


def test_ouverte_avant_le_premier_jour_annonce_la_date_d_acces(ev):
    ev.ouvrir()
    deplacer_la_formation(ev, "2027-04-07", "2027-04-09")  # report de toute la formation (Q79)
    page = ev.get()
    assert "Ouverte, accessible aux candidats à partir du 07/04" in texte(page)
    assert boutons(page) == ["Suspendre", "Régénérer le QR", CLORE]


def test_suspendue_reprendre_et_clore_seulement(ev):
    ev.ouvrir()
    evaluations.suspendre(ev.connexion, ev.fid)
    page = ev.get()
    assert boutons(page) == ["Reprendre", CLORE]
    assert "Suspendue" in texte(page) and f'href="{ev.base}/qr"' in page.text
    assert f'action="{ev.base}/ouvrir"' in page.text  # « Reprendre » emploie la route 50


@pytest.mark.parametrize(
    "instant, boutons_attendus",
    [(FIN_FENETRE - SECONDE, ["Suspendre", "Régénérer le QR", CLORE]), (FIN_FENETRE, [CLORE])],
    ids=["dernier-jour-23h59m59", "lendemain-0h"],
)
def test_terminee_sans_cloture_a_la_fin_du_dernier_jour(ev, instant, boutons_attendus):
    ev.ouvrir()
    ev.repondre(ev.d.premier.id)
    ev.reconnecter(instant)
    page = ev.get()
    assert boutons(page) == boutons_attendus
    assert ("Terminée" in texte(page)) == (boutons_attendus == [CLORE])
    assert (f'href="{ev.base}/qr"' in page.text) == (boutons_attendus != [CLORE])  # Q82
    assert "Réponses reçues : 1" in texte(page)
    sans_contenu(page)


@pytest.mark.parametrize(
    "instant, etat_attendu, boutons_attendus",
    [
        (AVANT_FORMATION, "Suspendue", ["Reprendre", CLORE]),
        (FIN_FENETRE - SECONDE, "Suspendue", ["Reprendre", CLORE]),
        (FIN_FENETRE, "Terminée", [CLORE]),
    ],
    ids=["veille-du-premier-jour", "dernier-jour-23h59m59", "lendemain-0h"],
)
def test_suspendue_devient_terminee_apres_le_dernier_jour(ev, instant, etat_attendu, boutons_attendus):
    ev.ouvrir()
    ev.repondre(ev.d.premier.id)
    evaluations.suspendre(ev.connexion, ev.fid)
    ev.reconnecter(instant)
    page = ev.get()
    assert boutons(page) == boutons_attendus
    assert etat_affiche(page) == etat_attendu
    assert (f'action="{ev.base}/ouvrir"' in page.text) == ("Reprendre" in boutons_attendus)
    assert f'action="{ev.base}/clore"' in page.text
    assert (f'href="{ev.base}/qr"' in page.text) == (etat_attendu == "Suspendue")  # Q82
    assert "Réponses reçues : 1" in texte(page)
    sans_contenu(page)


def test_terminee_apres_suspension_se_clot(ev):
    ev.ouvrir()
    ev.repondre(ev.d.premier.id)
    evaluations.suspendre(ev.connexion, ev.fid)
    ev.reconnecter(FIN_FENETRE)
    assert ev.post("/clore", {"confirmation": "oui"}).status_code == 303
    assert etat_affiche(ev.get()) == "Close"


def test_date_fin_reportee_fait_revenir_reprendre(ev):
    ev.ouvrir()
    evaluations.suspendre(ev.connexion, ev.fid)
    ev.reconnecter(FIN_FENETRE)
    terminee = ev.get()
    assert etat_affiche(terminee) == "Terminée"
    assert "/evaluation/qr" not in terminee.text  # Q82 : ni lien ni formulaire du QR
    deplacer_la_formation(ev, "2027-01-11", "2027-01-13")
    page = ev.get()
    assert etat_affiche(page) == "Suspendue"
    assert f'href="{ev.base}/qr"' in page.text  # date de fin reportée : le lien revient
    assert boutons(page) == ["Reprendre", CLORE]
    assert ev.post("/ouvrir").status_code == 303
    assert etat_affiche(ev.get()) == "Ouverte"


@pytest.mark.parametrize(
    "instant, boutons_attendus",
    [(AVANT_FORMATION, ["Ouvrir l'évaluation"]), (FIN_FENETRE - SECONDE, ["Ouvrir l'évaluation"]), (FIN_FENETRE, [])],
    ids=["veille-du-premier-jour", "dernier-jour-23h59m59", "lendemain-0h"],
)
def test_jamais_ouverte_sans_bouton_apres_le_dernier_jour(ev, instant, boutons_attendus):
    ev.reconnecter(instant)
    page = ev.get()
    assert page.status_code == 200
    assert boutons(page) == boutons_attendus
    assert etat_affiche(page) == "Non ouverte"
    assert (MESSAGE_PERIODE_PASSEE in texte(page)) == (boutons_attendus == [])
    assert (f'action="{ev.base}/' in page.text) == bool(boutons_attendus)  # aucun formulaire de l'évaluation
    assert ev.etat()["evaluations"] == []


def test_jamais_ouverte_date_fin_reportee_fait_revenir_ouvrir(ev):
    ev.reconnecter(FIN_FENETRE)
    assert boutons(ev.get()) == []
    deplacer_la_formation(ev, "2027-01-11", "2027-01-13")
    page = ev.get()
    assert boutons(page) == ["Ouvrir l'évaluation"]
    assert MESSAGE_PERIODE_PASSEE not in texte(page)


def test_close_synthese_et_fiches_sans_bouton_d_ouverture(ev):
    ev.ouvrir()
    ev.repondre(ev.d.premier.id)
    ev.repondre(ev.d.second.id)
    ev.clore()
    page = ev.get()
    assert boutons(page) == [SUPPRIMER, SUPPRIMER]
    contenu = texte(page)
    for attendu in (REMARQUE_TEST, PRECISION_TEST, "Synthèse", "Fiche 1 sur 2", "Fiche 2 sur 2",
                    "Taux de satisfaction : 100 % des réponses exprimées (2) ; moyenne indicative : 4,0 sur 5",
                    "Réponses reçues : 2"):
        assert attendu in contenu, attendu
    assert "/evaluation/qr" not in page.text
    # aucun identifiant ni date visibles sur les fiches
    visible = html.unescape(re.sub(r"<[^>]+>", " ", principal(page)))
    for reponse in ev.reponses():
        assert reponse.id.hex() not in visible


def test_les_fiches_suivent_l_ordre_des_cles(ev):
    ev.ouvrir()
    for rang, c in enumerate(ev.candidats_supplementaires(5)):
        ev.repondre(c.id, remarques=f"ordre-{rang}")
    ev.clore()
    page = ev.get()
    actions = re.findall(r'/reponses/([0-9a-f]{32})/supprimer', page.text)
    assert actions == [r.id.hex() for r in ev.reponses()]


# --- M39 : aucun contenu avant la clôture ---------------------------------------------------------


def test_aucun_contenu_avant_la_cloture_sur_aucune_reponse_du_formateur(ev):
    ev.ouvrir()
    ev.repondre(ev.d.premier.id)
    identifiant = ev.reponses()[0].id.hex()
    pages = [
        ev.get(),
        ev.get("/qr"),
        ev.post("/clore"),  # 400
        ev.post(f"/reponses/{identifiant}/supprimer"),  # 400
        ev.post(f"/reponses/{identifiant}/supprimer", {"confirmation": "oui"}),  # 409
    ]
    ev.reconnecter(FIN_FENETRE)
    pages += [ev.get(), ev.post("/ouvrir")]  # 200 et 409
    assert [p.status_code for p in pages] == [200, 200, 400, 400, 409, 200, 409]
    for page in pages:
        sans_contenu(page)


# --- 50 et suspendre : ouverture, hors période, après clôture -------------------------------------


@pytest.mark.parametrize("instant", [AVANT_FORMATION, FIN_FENETRE], ids=["veille", "lendemain"])
def test_ouvrir_hors_periode_409_et_rien_d_ecrit(ev, instant):
    ev.reconnecter(instant)
    avant = ev.etat()
    reponse = ev.post("/ouvrir")
    assert reponse.status_code == 409
    assert MESSAGE_HORS_PERIODE in texte(reponse)
    assert boutons(reponse) == (["Ouvrir l'évaluation"] if instant == AVANT_FORMATION else [])
    assert ev.etat() == avant and avant["evaluations"] == []


def test_ouvrir_cree_puis_ouvre_et_le_double_clic_ne_change_rien(ev):
    reponse = ev.post("/ouvrir")
    assert (reponse.status_code, reponse.headers["location"]) == (303, ev.base)
    assert evaluations.lire_par_formation(ev.connexion, ev.fid).ouverte
    avant = ev.etat()
    assert ev.post("/ouvrir").status_code == 303
    assert ev.etat() == avant


def test_suspendre_puis_reprendre_suit_l_acces_des_candidats(ev):
    ev.ouvrir()
    jeton = ev.jeton()
    assert ev.public().status_code == 200
    reponse = ev.post("/suspendre")
    assert (reponse.status_code, reponse.headers["location"]) == (303, ev.base)
    assert ev.public().status_code == 403
    avant = ev.etat()
    assert ev.post("/suspendre").status_code == 303  # déjà suspendue : sans effet
    assert ev.etat() == avant
    assert ev.post("/ouvrir").status_code == 303  # « Reprendre »
    assert ev.public().status_code == 200
    assert ev.jeton() == jeton


def test_suspendre_sans_evaluation_404_et_rien_d_ecrit(ev):
    avant = ev.etat()
    assert ev.post("/suspendre").status_code == 404
    assert ev.etat() == avant


@pytest.mark.parametrize("suffixe", ["/ouvrir", "/suspendre"])
def test_apres_la_cloture_409_et_rien_d_ecrit(ev, suffixe):
    ev.ouvrir()
    ev.clore()
    avant = ev.etat()
    reponse = ev.post(suffixe)
    assert reponse.status_code == 409
    assert MESSAGE_CLOSE in texte(reponse)
    assert "Reprendre" not in boutons(reponse) and "Ouvrir l'évaluation" not in boutons(reponse)
    assert ev.etat() == avant


def test_date_fin_reportee_apres_la_cloture_reste_close(ev):
    ev.ouvrir()
    ev.repondre(ev.d.premier.id)
    ev.clore()
    deplacer_la_formation(ev, "2027-01-11", "2027-03-30")
    page = ev.get()
    assert boutons(page) == [SUPPRIMER]
    assert REMARQUE_TEST in texte(page)
    assert ev.post("/ouvrir").status_code == 409
    assert ev.public().status_code == 403


def test_aucune_route_de_reouverture(application, outils):
    chemins = {
        (m, r.path) for r in outils.routes(application) for m in r.methods - {"HEAD", "OPTIONS"}
        if r.path.startswith("/formateur/") and "evaluation" in r.path
    }
    base = "/formateur/formations/{formation_id}/evaluation"
    assert chemins == {
        ("GET", base), ("POST", base + "/ouvrir"), ("POST", base + "/suspendre"), ("GET", base + "/qr"),
        ("POST", base + "/qr/regenerer"), ("POST", base + "/clore"),
        ("POST", base + "/reponses/{reponse_id}/supprimer"),
        ("GET", base + ".pdf"), ("GET", base + ".csv"),
    }


# --- 51 et 52 : QR et régénération ----------------------------------------------------------------


def test_page_qr_image_dans_la_page_et_adresse_en_clair(ev):
    ev.ouvrir()
    page = ev.get("/qr")
    url = f"{URL_PUBLIQUE_TEST}/ev/{ev.jeton()}"
    assert page.status_code == 200
    assert f'<p class="qr-url">{url}</p>' in page.text
    donnee = re.search(r'<img src="data:image/svg\+xml;base64,([^"]+)"', page.text).group(1)
    assert base64.b64decode(donnee) == qr.svg(url)
    assert "img-src 'self' data:" in page.headers["content-security-policy"]
    assert page.headers["cache-control"] == "no-store"


def test_page_qr_sans_evaluation_404(ev):
    assert ev.get("/qr").status_code == 404
    assert ev.etat()["evaluations"] == []


def test_regenerer_remplace_le_jeton(ev):
    ev.ouvrir()
    ancien = ev.jeton()
    reponse = ev.post("/qr/regenerer")
    assert (reponse.status_code, reponse.headers["location"]) == (303, ev.base)
    assert ev.jeton() != ancien
    assert TestClient(ev.application, base_url=URL_HTTPS_TEST).get(f"/ev/{ancien}").status_code == 404


def test_regenerer_apres_la_cloture_409_jeton_inchange(ev):
    ev.ouvrir()
    ev.clore()
    avant = ev.etat()
    reponse = ev.post("/qr/regenerer")
    assert reponse.status_code == 409 and "ne se régénère plus" in texte(reponse)
    assert ev.etat() == avant


def test_regenerer_sans_evaluation_404(ev):
    avant = ev.etat()
    assert ev.post("/qr/regenerer").status_code == 404
    assert ev.etat() == avant


# --- 53 : clôture ---------------------------------------------------------------------------------


@pytest.mark.parametrize("envoye", [{}, {"confirmation": "on"}, {"confirmation": ""}], ids=["absente", "on", "vide"])
def test_clore_sans_confirmation_400_et_rien_d_ecrit(ev, envoye):
    ev.ouvrir()
    avant = ev.etat()
    reponse = ev.post("/clore", envoye)
    assert reponse.status_code == 400
    assert "Cochez la case pour confirmer la clôture." in texte(reponse)
    assert CLORE in boutons(reponse)  # chemin de retour
    assert ev.etat() == avant


def test_clore_date_la_cloture_et_la_seconde_ne_change_rien(ev):
    ev.ouvrir()
    reponse = ev.post("/clore", {"confirmation": "oui"})
    assert (reponse.status_code, reponse.headers["location"]) == (303, ev.base)
    lue = evaluations.lire_par_formation(ev.connexion, ev.fid)
    assert (lue.close_le, lue.ouverte) == (int(INSTANT_EVALUATION.timestamp()), False)
    ev.horloge(INSTANT_EVALUATION + 5 * SECONDE)
    assert ev.post("/clore", {"confirmation": "oui"}).status_code == 303
    assert evaluations.lire_par_formation(ev.connexion, ev.fid).close_le == lue.close_le


def test_clore_une_evaluation_jamais_ouverte_est_admis(ev):
    ev.connexion.execute(
        "INSERT INTO evaluations (formation_id, jeton, version_questionnaire) VALUES (?, ?, 1)", (ev.fid, "j" * 43)
    )
    assert ev.post("/clore", {"confirmation": "oui"}).status_code == 303
    assert evaluations.lire_par_formation(ev.connexion, ev.fid).close_le is not None


def test_clore_sans_evaluation_409_et_rien_de_cree(ev):
    avant = ev.etat()
    reponse = ev.post("/clore", {"confirmation": "oui"})
    assert reponse.status_code == 409 and "Aucune évaluation à clore." in texte(reponse)
    assert ev.etat() == avant and avant["evaluations"] == []


# --- 54 : suppression d'une réponse ---------------------------------------------------------------


@pytest.fixture
def close_avec_deux_formations(ev):
    """Deux évaluations closes : la formation de `ev` (2 réponses) et une autre (1 réponse)."""
    ev.ouvrir()
    ev.repondre(ev.d.premier.id)
    ev.repondre(ev.d.second.id)
    ev.clore()
    autre = formations.creer(ev.connexion, "Autre formation", date(2027, 1, 11), date(2027, 1, 12))
    candidat = candidats.creer(ev.connexion, autre.id, "Etranger", "Essai")
    evaluations.ouvrir(ev.connexion, autre.id, INSTANT_EVALUATION)
    jeton = evaluations.lire_par_formation(ev.connexion, autre.id).jeton
    reponse = evaluation.valider([("satisfaction", "2")]).reponse
    assert evaluations.enregistrer_reponse(ev.connexion, jeton, candidat.id, reponse) is evaluations.Resultat.ENREGISTREE
    evaluations.clore(ev.connexion, autre.id, int(INSTANT_EVALUATION.timestamp()))
    ev.autre_reponse = evaluations.lister_reponses(ev.connexion, autre.id)[0].id.hex()
    return ev


def test_supprimer_retire_la_reponse_et_garde_la_participation(close_avec_deux_formations):
    ev = close_avec_deux_formations
    cible, gardee = [r.id for r in ev.reponses()]
    participations = ev.etat()["participations_evaluation"]
    reponse = ev.post(f"/reponses/{cible.hex()}/supprimer", {"confirmation": "oui"})
    assert (reponse.status_code, reponse.headers["location"]) == (303, ev.base)
    assert [r.id for r in ev.reponses()] == [gardee]
    assert ev.etat()["participations_evaluation"] == participations


@pytest.mark.parametrize("cible", ["autre_formation", "inconnue"])
def test_supprimer_une_reponse_d_une_autre_formation_ou_inconnue_404(close_avec_deux_formations, cible):
    ev = close_avec_deux_formations
    identifiant = ev.autre_reponse if cible == "autre_formation" else "0" * 32
    avant = ev.etat()
    assert ev.post(f"/reponses/{identifiant}/supprimer", {"confirmation": "oui"}).status_code == 404
    assert ev.etat() == avant


@pytest.mark.parametrize("identifiant", ["A" * 32, "a" * 31, "a" * 33, "g" * 32, "abc"])
def test_supprimer_identifiant_mal_forme_422(close_avec_deux_formations, identifiant):
    ev = close_avec_deux_formations
    avant = ev.etat()
    assert ev.post(f"/reponses/{identifiant}/supprimer", {"confirmation": "oui"}).status_code == 422
    assert ev.etat() == avant


def test_supprimer_sans_confirmation_400_et_rien_d_ecrit(close_avec_deux_formations):
    ev = close_avec_deux_formations
    avant = ev.etat()
    reponse = ev.post(f"/reponses/{ev.reponses()[0].id.hex()}/supprimer")
    assert reponse.status_code == 400 and "Cochez la case pour confirmer la suppression." in texte(reponse)
    assert ev.etat() == avant


@pytest.mark.parametrize("situation", ["ouverte", "suspendue", "terminee", "aucune"])
def test_supprimer_avant_la_cloture_409_et_rien_d_ecrit(ev, situation):
    identifiant = "0" * 32
    if situation != "aucune":
        ev.ouvrir()
        ev.repondre(ev.d.premier.id)
        identifiant = ev.reponses()[0].id.hex()
    if situation == "suspendue":
        evaluations.suspendre(ev.connexion, ev.fid)
    if situation == "terminee":
        ev.reconnecter(FIN_FENETRE)
    avant = ev.etat()
    reponse = ev.post(f"/reponses/{identifiant}/supprimer", {"confirmation": "oui"})
    assert reponse.status_code == 409
    assert ev.etat() == avant


@pytest.mark.parametrize(
    "suffixe",
    ["", "/qr", ".pdf", ".csv", "/ouvrir", "/suspendre", "/qr/regenerer", "/clore",
     "/reponses/" + "0" * 32 + "/supprimer"],
)
def test_formation_inexistante_404(ev, suffixe):
    base = "/formateur/formations/999999/evaluation"
    avant = ev.etat()
    if suffixe in ("", "/qr", ".pdf", ".csv"):
        reponse = ev.get(suffixe, base=base)
    else:
        reponse = ev.post(suffixe, {"confirmation": "oui"}, base=base)
    assert reponse.status_code == 404
    assert ev.etat() == avant


# --- M46 : petit effectif, aucun répondant désigné ------------------------------------------------


@pytest.mark.parametrize("nombre, attendu", [(0, True), (2, True), (3, False)])
def test_bandeau_peu_de_reponses(ev, nombre, attendu):
    ev.ouvrir()
    for c in ev.candidats_supplementaires(nombre):
        ev.repondre(c.id)
    ev.clore()
    assert (evaluation.MESSAGE_PETIT_EFFECTIF in texte(ev.get())) is attendu


def test_aucune_page_ne_designe_un_repondant(ev):
    ev.ouvrir()

    def instantane():
        formation = ev.client.get(f"/formateur/formations/{ev.fid}")
        page = ev.get()
        return principal(formation), re.sub(r"Réponses reçues : \d+", "", principal(page))

    avant = instantane()
    ev.repondre(ev.d.premier.id)
    assert instantane() == avant
    ev.clore()
    for page in (ev.get(),):
        for c in (ev.d.premier, ev.d.second):
            assert c.nom not in texte(page) and c.prenom not in texte(page)


# --- M40 : échappement ----------------------------------------------------------------------------


def test_saisie_hostile_echappee_dans_la_synthese_et_la_fiche(ev):
    ev.ouvrir()
    ev.repondre(ev.d.premier.id, remarques=TEXTE_PIEGE_EVALUATION_TEST, suite_precision="")
    ev.clore()
    page = ev.get()
    assert "<script>alert(1)</script>" not in page.text
    assert page.text.count("&lt;script&gt;alert(1)&lt;/script&gt;") == 2  # synthèse et fiche


def test_texte_sur_plusieurs_lignes_garde_ses_lignes(ev):
    ev.ouvrir()
    ev.repondre(ev.d.premier.id, remarques="ligne-une\nligne-deux")
    ev.clore()
    assert ev.get().text.count("ligne-une<br>ligne-deux") == 2


def test_retour_a_la_ligne_reserve_a_la_liste_des_textes_libres(ev):
    """C1b : la règle CSS vise la classe `textes-libres`, pas toute liste directe de la page (listes de noms)."""
    ev.ouvrir()
    ev.repondre(ev.d.premier.id)
    ev.clore()
    assert re.search(r'<ul class="textes-libres">\s*<li>' + re.escape(REMARQUE_TEST), ev.get().text)
    feuille = ev.client.get("/static/css/style.css")
    assert feuille.status_code == 200
    regles = re.findall(r"([^{}]+)\{([^{}]*)\}", re.sub(r"/\*.*?\*/", "", feuille.text, flags=re.S))
    selecteurs = {" ".join(selecteur.split()): corps.strip() for selecteur, corps in regles}
    assert selecteurs[".textes-libres li"] == "overflow-wrap: anywhere;"
    assert not [s for s in selecteurs if "main > ul" in s]


# --- M47 : CSRF sur chaque POST -------------------------------------------------------------------

POSTS = ["ouvrir", "suspendre", "regenerer", "clore", "supprimer"]


def _preparer(ev, action) -> tuple[str, dict]:
    """Un état dans lequel ce POST, sans la protection, modifierait la base."""
    ev.ouvrir()
    ev.repondre(ev.d.premier.id)
    if action == "ouvrir":
        evaluations.suspendre(ev.connexion, ev.fid)
        return "/ouvrir", {}
    if action == "suspendre":
        return "/suspendre", {}
    if action == "regenerer":
        return "/qr/regenerer", {}
    if action == "clore":
        return "/clore", {"confirmation": "oui"}
    ev.clore()
    return f"/reponses/{ev.reponses()[0].id.hex()}/supprimer", {"confirmation": "oui"}


@pytest.mark.parametrize("action", POSTS)
def test_post_sans_jeton_faux_d_une_autre_session_ou_origine_etrangere_403(ev, client_dans_l_etat, action):
    suffixe, envoye = _preparer(ev, action)
    _, csrf_autre = client_dans_l_etat(ev.application, "normal")
    assert csrf_autre != ev.csrf
    avant = ev.etat()
    for cas, reponse in (
        ("sans jeton", ev.client.post(ev.base + suffixe, data=envoye, follow_redirects=False)),
        ("jeton faux", ev.post(suffixe, envoye, csrf="0" * 43)),
        ("autre session", ev.post(suffixe, envoye, csrf=csrf_autre)),
        ("origine étrangère", ev.post(suffixe, envoye, entetes={"Origin": "https://evil.example"})),
    ):
        assert reponse.status_code == 403, cas
        assert ev.etat() == avant, cas
    assert ev.post(suffixe, envoye).status_code == 303  # témoin : avec le bon jeton, l'action a lieu
    assert ev.etat() != avant


# --- 55 et 56 : exports PDF et CSV ----------------------------------------------------------------

FORMATS = ["pdf", "csv"]
MESSAGE_EXPORT_AVANT = "Les résultats ne s'exportent qu'après la clôture de l'évaluation."
TYPES = {"pdf": "application/pdf", "csv": "text/csv; charset=utf-8"}


def texte_pdf(octets: bytes) -> str:
    return " ".join(" ".join(p.extract_text() for p in PdfReader(io.BytesIO(octets)).pages).split())


def lignes_csv(octets: bytes) -> list[list[str]]:
    return list(csv.reader(io.StringIO(octets.decode("utf-8-sig"), newline=""), delimiter=";"))


def aucun_fichier(reponse) -> None:
    assert "content-disposition" not in reponse.headers
    assert reponse.headers["content-type"].startswith("text/html")
    assert not reponse.content.startswith((b"%PDF", b"\xef\xbb\xbf"))


def close(ev, nombre: int = 2, **valeurs):
    """Évaluation close avec `nombre` réponses."""
    ev.ouvrir()
    for c in ev.candidats_supplementaires(nombre):
        ev.repondre(c.id, **valeurs)
    ev.clore()


@pytest.fixture
def espions_export(monkeypatch):
    """Compte les lectures de réponses et les constructions de fichier (sans les empêcher)."""
    appels = SimpleNamespace(lister=0, pdf=0, csv=0)

    def espion(module, nom, champ):
        original = getattr(module, nom)

        def enveloppe(*args, **kwargs):
            setattr(appels, champ, getattr(appels, champ) + 1)
            return original(*args, **kwargs)

        monkeypatch.setattr(module, nom, enveloppe)

    espion(evaluations, "lister_reponses", "lister")
    espion(pdf_evaluation, "construire", "pdf")
    espion(csv_evaluation, "construire", "csv")
    return appels


def rien_lu(appels) -> None:
    assert (appels.lister, appels.pdf, appels.csv) == (0, 0, 0)


@pytest.mark.parametrize("format_", FORMATS)
def test_export_en_tetes_exacts_et_nom_sans_donnee(ev, format_):
    ev.connexion.execute("UPDATE formations SET nom = ? WHERE id = ?", (FORMATION_JOURNAL_TEST, ev.fid))
    close(ev)
    avant = ev.etat()
    reponse = ev.get(f".{format_}")
    assert reponse.status_code == 200
    assert reponse.headers["content-type"] == TYPES[format_]
    assert reponse.headers["content-disposition"] == f'attachment; filename="evaluation-formation-{ev.fid}.{format_}"'
    assert reponse.headers["cache-control"] == "no-store"
    assert reponse.headers["x-content-type-options"] == "nosniff"
    assert reponse.content.startswith(b"%PDF-" if format_ == "pdf" else b"\xef\xbb\xbf")
    assert ev.etat() == avant  # un GET n'écrit rien


def test_export_pdf_contient_l_en_tete_la_synthese_et_les_fiches_sans_nom_de_candidat(ev):
    parametres.modifier(ev.connexion, NOM_FORMATEUR_ENTETE_TEST, ORGANISME_ENTETE_TEST, False)
    ev.ouvrir()
    ev.repondre(ev.d.premier.id)
    ev.repondre(ev.d.second.id)
    ev.clore()
    contenu = texte_pdf(ev.get(".pdf").content)
    for attendu in (ev.d.formation.nom, "du 11/01/2027 au 12/01/2027", NOM_FORMATEUR_ENTETE_TEST,
                    ORGANISME_ENTETE_TEST, "Synthèse", "Nombre de réponses : 2", "Fiche 2 sur 2", REMARQUE_TEST):
        assert attendu in contenu, attendu
    assert evaluation.MESSAGE_PETIT_EFFECTIF in contenu
    for c in (ev.d.premier, ev.d.second):
        assert c.nom not in contenu and c.prenom not in contenu


def test_export_csv_une_ligne_par_reponse_dans_l_ordre_des_cles(ev):
    ev.ouvrir()
    for rang, c in enumerate(ev.candidats_supplementaires(5)):
        ev.repondre(c.id, remarques=f"ordre-{rang}")
    ev.clore()
    lignes = lignes_csv(ev.get(".csv").content)
    assert [ligne[-1] for ligne in lignes[1:]] == [r.remarques for r in ev.reponses()]
    assert len(lignes) == 6


@pytest.mark.parametrize("format_", FORMATS)
def test_export_d_une_evaluation_close_sans_reponse(ev, format_):
    close(ev, 0)
    assert ev.get(f".{format_}").status_code == 200


@pytest.mark.parametrize("charge", ['=HYPERLINK("https://evil.example/";"x")', "+1", "-1", "@somme"])
def test_export_csv_neutralise_les_formules_a_travers_la_route(ev, charge):
    close(ev, 1, remarques=charge)
    assert lignes_csv(ev.get(".csv").content)[1][-1] == "'" + charge


def test_export_pdf_imprime_une_saisie_hostile_telle_quelle(ev):
    close(ev, 1, remarques=TEXTE_PIEGE_EVALUATION_TEST, suite_precision="")
    assert "<script>alert(1)</script>" in texte_pdf(ev.get(".pdf").content)


def test_boutons_d_export_seulement_une_fois_close(ev):
    liens = [f'href="{ev.base}.{format_}"' for format_ in FORMATS]
    for etape in (lambda: None, ev.ouvrir, lambda: evaluations.suspendre(ev.connexion, ev.fid)):
        etape()
        assert not any(lien in ev.get().text for lien in liens)
    ev.clore()
    assert all(lien in ev.get().text for lien in liens)


# --- 55 et 56 : avant la clôture ------------------------------------------------------------------


@pytest.mark.parametrize("format_", FORMATS)
@pytest.mark.parametrize("situation", ["aucune", "ouverte", "suspendue", "terminee"])
def test_export_avant_la_cloture_409_sans_lecture(ev, espions_export, situation, format_):
    if situation != "aucune":
        ev.ouvrir()
        ev.repondre(ev.d.premier.id)
    if situation == "suspendue":
        evaluations.suspendre(ev.connexion, ev.fid)
    if situation == "terminee":
        ev.reconnecter(FIN_FENETRE)
    avant = ev.etat()
    reponse = ev.get(f".{format_}")
    assert reponse.status_code == 409
    aucun_fichier(reponse)
    assert MESSAGE_EXPORT_AVANT in texte(reponse)
    assert f'href="/formateur/formations/{ev.fid}">Retour à la formation</a>' in reponse.text  # chemin de retour
    sans_contenu(reponse)
    rien_lu(espions_export)
    assert ev.etat() == avant


# --- M42 : borne du nombre de réponses, avant toute lecture ---------------------------------------


@pytest.mark.parametrize("format_", FORMATS)
def test_export_au_dela_de_la_borne_409_sans_lecture_ni_construction(ev, monkeypatch, espions_export, format_):
    monkeypatch.setattr(pdf_evaluation, "MAX_REPONSES_EXPORT", 1)
    close(ev, 2)
    avant = ev.etat()
    reponse = ev.get(f".{format_}")
    assert reponse.status_code == 409
    aucun_fichier(reponse)
    assert "Export impossible au-delà de 1 réponses" in texte(reponse)
    assert f'<a href="{ev.base}">Afficher les résultats</a>' in reponse.text  # chemin de retour
    sans_contenu(reponse)
    rien_lu(espions_export)
    assert ev.etat() == avant
    assert REMARQUE_TEST in texte(ev.get())  # la page, elle, montre toujours les résultats


@pytest.mark.parametrize("format_", FORMATS)
def test_export_a_la_borne_exacte_accepte(ev, monkeypatch, format_):
    monkeypatch.setattr(pdf_evaluation, "MAX_REPONSES_EXPORT", 2)
    close(ev, 2)
    assert ev.get(f".{format_}").status_code == 200


def test_borne_des_exports_sans_remplacement(ev, espions_export):
    close(ev, 201)
    for format_ in FORMATS:
        reponse = ev.get(f".{format_}")
        assert reponse.status_code == 409, format_
        assert "Export impossible au-delà de 200 réponses" in texte(reponse)
    rien_lu(espions_export)
    assert evaluations.supprimer_reponse(ev.connexion, ev.fid, ev.reponses()[0].id)
    assert len(lignes_csv(ev.get(".csv").content)) == 201  # en-tête et 200 réponses
    assert ev.get(".pdf").status_code == 200


# --- M28, M42 : sémaphore d'export commun ----------------------------------------------------------


@pytest.mark.parametrize("format_", FORMATS)
def test_semaphore_tenu_503_sans_lecture_puis_repasse(ev, monkeypatch, espions_export, format_):
    close(ev)
    monkeypatch.setattr(exports, "ATTENTE_EXPORT_S", 0)
    assert exports.SEMAPHORE_EXPORT.acquire(blocking=False)
    try:
        reponse = ev.get(f".{format_}")
        assert reponse.status_code == 503
        aucun_fichier(reponse)
        assert "Service momentanément occupé : réessayez dans un instant." in reponse.text
        rien_lu(espions_export)
    finally:
        exports.SEMAPHORE_EXPORT.release()
    assert ev.get(f".{format_}").status_code == 200


@pytest.mark.parametrize("format_", FORMATS)
def test_refus_avant_le_semaphore(ev, monkeypatch, format_):
    """Export avant clôture ou trop volumineux : 409 sans attendre le sémaphore."""
    monkeypatch.setattr(exports, "ATTENTE_EXPORT_S", 0)
    monkeypatch.setattr(pdf_evaluation, "MAX_REPONSES_EXPORT", 1)
    assert exports.SEMAPHORE_EXPORT.acquire(blocking=False)
    try:
        ev.ouvrir()
        assert ev.get(f".{format_}").status_code == 409
        for c in ev.candidats_supplementaires(2):
            ev.repondre(c.id)
        ev.clore()
        assert ev.get(f".{format_}").status_code == 409
    finally:
        exports.SEMAPHORE_EXPORT.release()


@pytest.mark.parametrize("format_", FORMATS)
def test_semaphore_libere_apres_une_erreur_de_construction(ev, monkeypatch, format_):
    close(ev)
    module = {"pdf": pdf_evaluation, "csv": csv_evaluation}[format_]

    def echoue(*args, **kwargs):
        raise RuntimeError("défaut simulé")

    monkeypatch.setattr(module, "construire", echoue)
    with pytest.raises(RuntimeError):
        ev.get(f".{format_}")
    assert exports.SEMAPHORE_EXPORT.acquire(blocking=False)
    exports.SEMAPHORE_EXPORT.release()


@pytest.mark.parametrize("premier", ["emargement", "pdf", "csv"])
def test_export_d_emargement_et_d_evaluation_se_bornent_mutuellement(ev, monkeypatch, client_dans_l_etat, premier):
    """Un export en cours de construction bloque l'autre famille (503), dans les deux sens."""
    close(ev)
    feuilles = f"/formateur/formations/{ev.fid}/feuilles.pdf"
    autre_client, _ = client_dans_l_etat(ev.application, "normal")
    module = {"emargement": pdf, "pdf": pdf_evaluation, "csv": csv_evaluation}[premier]
    construire = module.construire
    en_cours, reprendre, resultats = threading.Event(), threading.Event(), []

    def construire_bloque(*args, **kwargs):
        en_cours.set()
        assert reprendre.wait(30)
        return construire(*args, **kwargs)

    monkeypatch.setattr(module, "construire", construire_bloque)
    monkeypatch.setattr(exports, "ATTENTE_EXPORT_S", 0)
    url = feuilles if premier == "emargement" else f"{ev.base}.{premier}"
    fil = threading.Thread(target=lambda: resultats.append(autre_client.get(url).status_code))
    fil.start()
    try:
        assert en_cours.wait(30)
        autres = [f"{ev.base}.pdf", f"{ev.base}.csv"] if premier == "emargement" else [feuilles]
        for autre in autres:
            assert ev.client.get(autre).status_code == 503, autre
    finally:
        reprendre.set()
        fil.join(30)
    assert resultats == [200]


# --- M47 : accès aux exports -----------------------------------------------------------------------


@pytest.mark.parametrize(
    "etat, destination", [("aucune", "/connexion"), ("mdp", "/formateur/mot-de-passe"), ("kiosque", "/formateur/kiosque")]
)
def test_exports_fermes_hors_mode_normal(ev, client_dans_l_etat, espions_export, etat, destination):
    close(ev)
    if etat == "mdp":
        ev.connexion.execute("UPDATE formateur SET doit_changer_mdp = 1")
    client = (
        TestClient(ev.application, base_url=URL_HTTPS_TEST) if etat == "aucune"
        else client_dans_l_etat(ev.application, etat)[0]
    )
    for format_ in FORMATS:
        reponse = client.get(f"{ev.base}.{format_}", follow_redirects=False)
        assert (reponse.status_code, reponse.headers["location"]) == (303, destination), format_
        assert "content-disposition" not in reponse.headers
    rien_lu(espions_export)


def test_export_session_expiree_redirige_puis_reconnexion_possible(ev, espions_export):
    close(ev)
    ev.horloge(INSTANT_EVALUATION + timedelta(days=7))
    for format_ in FORMATS:
        reponse = ev.get(f".{format_}")
        assert (reponse.status_code, reponse.headers["location"]) == (303, "/connexion")
    rien_lu(espions_export)
    ev.reconnecter(INSTANT_EVALUATION + timedelta(days=7))
    assert ev.get(".csv").status_code == 200


@pytest.mark.parametrize("cookie", ["invalide", "x" * 5000], ids=["invalide", "5000-caracteres"])
def test_export_cookie_invalide_ou_demesure_puis_connexion_possible(ev, outils, espions_export, cookie):
    close(ev)
    with TestClient(ev.application, base_url=URL_HTTPS_TEST) as client:  # le démarrage crée le compte
        client.cookies.set(sessions.NOM_COOKIE, cookie)
        for format_ in FORMATS:
            reponse = client.get(f"{ev.base}.{format_}", follow_redirects=False)
            assert (reponse.status_code, reponse.headers["location"]) == (303, "/connexion")
        rien_lu(espions_export)
        assert outils.se_connecter(client).status_code == 303
