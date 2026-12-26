"""Routes publiques de l'évaluation, 46 à 48 (docs/evaluation.md 1.2, 10.6 ; menaces M37 à M40, M42, M43, M45).

`hygiene_sortie` est active (conftest du dossier), qui fournit aussi la fixture `ev` : l'évaluation y est ouverte
ou fermée par le seul point d'entrée `fenetre.evaluation_ouverte` (`ev.ouverture.ouverte`). Les délais de lecture
du corps (408) sont testés sur un vrai serveur par tests/securite/test_entetes.py.
"""

import html
import io
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlencode

import pytest
from fastapi.testclient import TestClient

from app import horloge
from app.modeles import candidats, demi_journees, evaluations, formations, jetons_qr, parametres
from app.routes import evaluation_publique
from app.securite import csrf
from app.services import evaluation
from app.services.evaluation import QUESTIONNAIRE_V1, QUESTIONS
from tests.conftest import (
    PRECISION_TEST,
    REMARQUE_TEST,
    TEXTE_PIEGE_EVALUATION_TEST,
    URL_PUBLIQUE_TEST,
    enregistrements_du_test,
)
from tests.routes.conftest import INSTANT_EVALUATION

SECONDE = timedelta(seconds=1)
DANS_UNE_HEURE = int((INSTANT_EVALUATION + timedelta(hours=1)).timestamp())
JETON_INCONNU = "Zz9" + "k" * 30 + "_-" + "Q" * 8  # 43 caractères URL-safe, absent de la base
LIBELLE_PREMIER = "TESTNOM-CANDIDAT P."
LIBELLE_SECOND = "AUTRENOM-CANDIDAT A."
GABARIT = Path(__file__).parents[2] / "app" / "templates" / "evaluation" / "questionnaire.html"
SCRIPT = Path(__file__).parents[2] / "app" / "static" / "js" / "evaluation.js"
BALISE_SCRIPT_ATTENDUE = '<script src="/static/js/evaluation.js" defer></script>'
QUESTIONS_A_CHOIX = [q for q in QUESTIONS if q.choix]
REPONSE_COMPLETE = {
    "suite": "oui",
    "suite_precision": PRECISION_TEST,
    "satisfaction": "4",
    "note_a": "5",
    "note_h": "0",
    "remarques": REMARQUE_TEST,
}


def principal(reponse) -> str:
    """Contenu de `<main>` sans balises, entités décodées."""
    contenu = re.search(r"<main>(.*)</main>", reponse.text, re.S).group(1)
    return html.unescape(re.sub(r"<[^>]+>", " ", contenu))


def valeurs_cochees(page: str) -> set[tuple[str, str]]:
    return set(re.findall(r'<input type="radio" name="([^"]+)" value="([^"]*)"[^>]*? checked', page))


def contenu_zone(page: str, code: str) -> str:
    """Valeur qu'un navigateur renverrait : le premier saut de ligne après `<textarea>` est ignoré (HTML)."""
    brut = re.search(rf'<textarea[^>]*name="{code}"[^>]*>(.*?)</textarea>', page, re.S).group(1)
    return html.unescape(brut.removeprefix("\n"))


def champ_de(page: str) -> str:
    return re.search(r'name="csrf" value="([^"]*)"', page).group(1)


def sans_reponses(ev) -> bool:
    etat = ev.etat()
    return etat["participations_evaluation"] == [] and etat["reponses_evaluation"] == []


def page_generique(reponse, message: str) -> bool:
    return f"<p>{message}</p>" in reponse.text and "<form" not in reponse.text


def controler_entetes(reponse):
    assert reponse.headers["cache-control"] == "no-store"
    assert reponse.headers["referrer-policy"] == "same-origin"
    assert "set-cookie" not in reponse.headers


def verifier_un_seul_script(page: str):
    assert len(re.findall(r"<script\b", page, re.I)) == 1
    assert page.count(BALISE_SCRIPT_ATTENDUE) == 1


def poster_paires(ev, paires):
    return ev.client.post(
        f"/ev/{ev.jeton}",
        content=urlencode(paires).encode(),
        headers={"content-type": "application/x-www-form-urlencoded"},
        follow_redirects=False,
    )


# --- Parcours (1.2) -------------------------------------------------------------------------------


def test_parcours_complet(ev, connexion, caplog):
    page = ev.get()
    assert page.status_code == 200
    controler_entetes(page)
    verifier_un_seul_script(page.text)
    assert page.text.index("Ce questionnaire est facultatif") < page.text.index("<form")
    assert "Je suis :" in page.text and LIBELLE_PREMIER in page.text and LIBELLE_SECOND in page.text
    assert page.text.index(LIBELLE_SECOND) < page.text.index(LIBELLE_PREMIER)  # tri des listes publiques
    assert "Du 11/01/2027 au 12/01/2027" in page.text and ev.d.formation.nom in page.text
    assert f'action="/ev/{ev.jeton}"' in page.text

    envoi = ev.poster(ev.d.premier.id, ev.champ(), **REPONSE_COMPLETE)
    assert (envoi.status_code, envoi.headers["location"]) == (303, f"/ev/{ev.jeton}/merci")
    controler_entetes(envoi)
    assert ev.etat()["participations_evaluation"] == [(ev.d.formation.id, ev.d.premier.id)]
    (reponse,) = evaluations.lister_reponses(connexion, ev.d.formation.id)
    assert (reponse.suite, reponse.suite_precision, reponse.satisfaction) == ("oui", PRECISION_TEST, 4)
    assert (reponse.note_a, reponse.note_b, reponse.note_h, reponse.remarques) == (5, None, 0, REMARQUE_TEST)

    merci = ev.get(envoi.headers["location"])
    assert merci.status_code == 200 and "Merci, votre réponse est enregistrée" in principal(merci)
    controler_entetes(merci)
    for texte in (LIBELLE_PREMIER, LIBELLE_SECOND, REMARQUE_TEST, PRECISION_TEST, ev.d.formation.nom):
        assert texte not in merci.text

    messages = [r.getMessage() for r in enregistrements_du_test(caplog) if r.name == "emargement.evaluation"]
    assert messages == ["Réponse d'évaluation enregistrée"]  # exactement : ni nom, ni identifiant


def test_page_construite_depuis_le_questionnaire(ev):
    page = ev.get().text
    texte = html.unescape(page)
    for bloc in QUESTIONNAIRE_V1:
        assert bloc.titre in texte
    for question in QUESTIONS:
        assert question.libelle in texte
        if question.choix:
            valeurs = re.findall(rf'name="{question.code}" value="([^"]*)"', page)
            assert valeurs == [choix.valeur for choix in question.choix]
            for choix in question.choix:
                assert choix.libelle in texte
        else:
            assert f'name="{question.code}"' in page
    visible = html.unescape(re.sub(r"<[^>]+>", "\n", page))
    assert [ligne for ligne in visible.splitlines() if ligne.strip() == "Remarques et suggestions"] == [
        "Remarques et suggestions"
    ]
    assert valeurs_cochees(page) == set()
    for classe in ("questionnaire", "question", "echelle"):
        assert f'class="{classe}"' in page


def test_aucun_libelle_recopie_dans_le_gabarit():
    source = GABARIT.read_text(encoding="utf-8")
    libelles = [b.titre for b in QUESTIONNAIRE_V1] + [q.libelle for q in QUESTIONS]
    libelles += [c.libelle for q in QUESTIONS for c in q.choix if len(c.libelle) > 3]
    assert len(libelles) > 20
    assert [libelle for libelle in libelles if libelle in source] == []


def test_noms_echappes_et_formation_sans_candidat(ev, connexion):
    candidats.creer(connexion, ev.d.formation.id, "<b>x", "Paul")
    page = ev.get()
    assert "<b>x" not in page.text.casefold() and "&lt;B&gt;X" in page.text
    autre = formations.creer(connexion, "Sans inscrit", date(2027, 1, 11), date(2027, 1, 12))
    demi_journees.creer(connexion, autre.id, date(2027, 1, 11), "matin", "09:00")
    evaluations.ouvrir(connexion, autre.id, INSTANT_EVALUATION)
    jeton = evaluations.lire_par_formation(connexion, autre.id).jeton
    vide = ev.get(jeton=jeton)
    assert vide.status_code == 200 and "Aucun candidat" in vide.text and "<form" not in vide.text


# --- Bouton « Effacer » (Q80) ---------------------------------------------------------------------


def test_un_bouton_effacer_masque_par_question_a_choix(ev):
    page = ev.get().text
    groupes = re.findall(r"<fieldset[^>]*>(.*?)</fieldset>", page, re.S)
    assert QUESTIONS_A_CHOIX and len(groupes) == len(QUESTIONS_A_CHOIX) + 1
    identite, questions = groupes[0], groupes[1:]
    assert 'name="candidat"' in identite and "<button" not in identite
    for question, groupe in zip(QUESTIONS_A_CHOIX, questions, strict=True):
        assert f'name="{question.code}"' in groupe
        (attributs,) = re.findall(r"<button\b([^>]*)>Effacer</button>", groupe)
        assert set(attributs.split()) == {'type="button"', "data-effacer", "hidden"}
    assert page.count("data-effacer") == len(QUESTIONS_A_CHOIX)


def test_script_effacer_servi_et_coherent_avec_la_csp(ev):
    page = ev.get()
    directives = [d.strip() for d in page.headers["content-security-policy"].split(";")]
    (script_src,) = [d for d in directives if d.startswith("script-src")]
    assert script_src == "script-src 'self'"
    assert "unsafe-inline" not in page.headers["content-security-policy"]
    assert "unsafe-eval" not in page.headers["content-security-policy"]
    verifier_un_seul_script(page.text)
    script = ev.client.get("/static/js/evaluation.js")
    assert script.status_code in (200, 304) and "javascript" in script.headers["content-type"]
    assert script.content == SCRIPT.read_bytes()


def test_envoi_sans_aucune_question_a_choix_accepte(ev, connexion):
    """Sans JavaScript (ou après « Effacer » partout), aucun champ de question à choix n'est envoyé."""
    envoi = ev.poster(ev.d.premier.id, ev.champ(), remarques=REMARQUE_TEST)
    assert envoi.status_code == 303
    (reponse,) = evaluations.lister_reponses(connexion, ev.d.formation.id)
    assert reponse.remarques == REMARQUE_TEST
    assert all(getattr(reponse, question.code) is None for question in QUESTIONS_A_CHOIX)


# --- Ouverture et clôture (M43) -------------------------------------------------------------------


def verifier_fermee(reponse):
    assert reponse.status_code == 403
    controler_entetes(reponse)
    texte = principal(reponse)
    assert "L'évaluation est fermée." in texte
    for absent in (LIBELLE_PREMIER, LIBELLE_SECOND, "TESTNOM", "<form", 'name="candidat"', "Formation-Journal"):
        assert absent not in reponse.text
    assert not re.search(r"\d", texte)  # aucun nombre de réponses


def test_fermee_au_get_sans_noms_ni_identite(ev, connexion):
    parametres.modifier(connexion, "Nom-Ferme", "Org-Ferme", False)
    ev.ouverture.ouverte = False
    reponse = ev.get()
    verifier_fermee(reponse)
    assert "Nom-Ferme" not in reponse.text and "Org-Ferme" not in reponse.text


def test_fermee_au_post_avec_un_champ_valable_rien_d_ecrit(ev):
    champ = ev.champ()
    ev.ouverture.ouverte = False
    avant = ev.etat()
    verifier_fermee(ev.poster(ev.d.premier.id, champ, **REPONSE_COMPLETE))
    assert ev.etat() == avant and sans_reponses(ev)


def test_fermeture_prime_sur_le_champ_et_la_saisie(ev):
    ev.ouverture.ouverte = False
    verifier_fermee(ev.poster(None, "faux"))


def test_les_routes_transmettent_l_evaluation_la_formation_et_l_heure_du_serveur(ev):
    champ = ev.champ()
    ev.horloge(INSTANT_EVALUATION + SECONDE)
    assert ev.poster(ev.d.premier.id, champ, satisfaction="3").status_code == 303
    assert len(ev.ouverture.appels) == 2  # au GET et au POST
    for instant, appel in zip((INSTANT_EVALUATION, INSTANT_EVALUATION + SECONDE), ev.ouverture.appels, strict=True):
        trouvee, formation, recu = appel
        assert trouvee.formation_id == formation.id == ev.d.formation.id
        assert recu == instant


def test_cloture_reelle_concurrente_403_rien_d_ecrit(ev, connexion, monkeypatch):
    """Close entre le contrôle de la route et l'écriture : la transaction du modèle refuse."""
    champ = ev.champ()
    _entre_le_controle_et_l_ecriture(monkeypatch, lambda: evaluations.clore(connexion, ev.d.formation.id, 1))
    verifier_fermee(ev.poster(ev.d.premier.id, champ, **REPONSE_COMPLETE))
    assert sans_reponses(ev)


def test_suspension_concurrente_403_rien_d_ecrit(ev, connexion, monkeypatch):
    champ = ev.champ()
    _entre_le_controle_et_l_ecriture(monkeypatch, lambda: evaluations.suspendre(connexion, ev.d.formation.id))
    verifier_fermee(ev.poster(ev.d.premier.id, champ, **REPONSE_COMPLETE))
    assert sans_reponses(ev)


# --- Règle réelle d'ouverture, sans remplacement de `fenetre.evaluation_ouverte` (EV1c) ---------------------


@pytest.fixture
def reelle(client, connexion, configuration, donnees, horloge_figee, outils):
    """Évaluation créée et fermée (jamais ouverte), règle d'ouverture réelle."""
    horloge_figee(INSTANT_EVALUATION)
    jeton = "f" * 43
    connexion.execute(
        "INSERT INTO evaluations (formation_id, jeton, version_questionnaire) VALUES (?, ?, 1)",
        (donnees.formation.id, jeton),
    )

    def get():
        return client.get(f"/ev/{jeton}", follow_redirects=False)

    def poster():
        """Envoi avec un champ signé valable à l'instant courant de l'horloge."""
        champ = csrf.champ_evaluation(
            configuration.cle_secrete, jeton, int(horloge.maintenant().timestamp()) + 600
        )
        formulaire = {"csrf": champ, "candidat": str(donnees.premier.id), "satisfaction": "4"}
        return client.post(f"/ev/{jeton}", data=formulaire, follow_redirects=False)

    def nombre():
        return evaluations.nombre_reponses(connexion, donnees.formation.id)

    return SimpleNamespace(get=get, poster=poster, nombre=nombre, d=donnees, horloge=horloge_figee)


def _fermee_sans_rien_ecrire(reelle):
    verifier_fermee(reelle.get())
    verifier_fermee(reelle.poster())
    assert reelle.nombre() == 0


def test_jamais_ouverte_page_fermee_au_get_et_au_post(reelle):
    _fermee_sans_rien_ecrire(reelle)


def test_ouverte_suspendue_reprise_puis_close(reelle, connexion):
    formation_id = reelle.d.formation.id
    assert evaluations.ouvrir(connexion, formation_id, INSTANT_EVALUATION) is evaluations.ResultatOuverture.OUVERTE
    assert reelle.get().status_code == 200
    evaluations.suspendre(connexion, formation_id)
    _fermee_sans_rien_ecrire(reelle)
    evaluations.reprendre(connexion, formation_id, INSTANT_EVALUATION)
    assert reelle.get().status_code == 200
    assert reelle.poster().status_code == 303 and reelle.nombre() == 1
    evaluations.clore(connexion, formation_id, 1)
    verifier_fermee(reelle.get())
    verifier_fermee(reelle.poster())
    assert reelle.nombre() == 1


def test_date_de_fin_reportee_reste_ouverte_et_ferme_au_nouveau_lendemain(reelle, connexion):
    formation_id = reelle.d.formation.id  # du 11/01/2027 au 12/01/2027
    evaluations.ouvrir(connexion, formation_id, INSTANT_EVALUATION)
    lendemain = datetime(2027, 1, 12, 23, 0, tzinfo=timezone.utc)  # 13/01 00:00 Paris
    reelle.horloge(lendemain)
    _fermee_sans_rien_ecrire(reelle)
    connexion.execute("UPDATE formations SET date_fin = '2027-01-15' WHERE id = ?", (formation_id,))
    assert reelle.get().status_code == 200  # reste ouverte, sans nouvelle ouverture
    reelle.horloge(datetime(2027, 1, 15, 23, 0, tzinfo=timezone.utc))
    _fermee_sans_rien_ecrire(reelle)
    reelle.horloge(datetime(2027, 1, 15, 22, 59, 59, tzinfo=timezone.utc))
    assert reelle.poster().status_code == 303
    evaluations.clore(connexion, formation_id, 1)
    connexion.execute("UPDATE formations SET date_fin = '2027-01-20' WHERE id = ?", (formation_id,))
    verifier_fermee(reelle.get())  # reportée après clôture : reste close


def test_formation_entiere_reportee_fermee_jusqu_au_nouveau_premier_jour(reelle, connexion):
    """Q79 : fermée avant le nouveau `date_debut` 00:00 Paris, puis de nouveau accessible sans action."""
    formation_id = reelle.d.formation.id
    evaluations.ouvrir(connexion, formation_id, INSTANT_EVALUATION)
    assert reelle.get().status_code == 200  # témoin avant le report
    connexion.execute(
        "UPDATE formations SET date_debut = '2027-04-07', date_fin = '2027-04-09' WHERE id = ?", (formation_id,)
    )

    def tables():
        return [
            [tuple(ligne) for ligne in connexion.execute(requete)]
            for requete in (
                "SELECT * FROM evaluations ORDER BY 1, 2",
                "SELECT * FROM participations_evaluation ORDER BY 1, 2",
                "SELECT * FROM reponses_evaluation ORDER BY 1, 2",
            )
        ]

    avant = tables()
    minuit = datetime(2027, 4, 6, 22, 0, tzinfo=timezone.utc)  # 07/04 00:00 Paris (UTC+2)
    for instant in (INSTANT_EVALUATION, datetime(2027, 3, 20, 9, 0, tzinfo=timezone.utc), minuit - SECONDE):
        reelle.horloge(instant)
        verifier_fermee(reelle.get())
        verifier_fermee(reelle.poster())
        assert tables() == avant, instant
    reelle.horloge(minuit)
    page = reelle.get()
    assert page.status_code == 200 and LIBELLE_PREMIER in page.text
    assert reelle.poster().status_code == 303 and reelle.nombre() == 1


def _entre_le_controle_et_l_ecriture(monkeypatch, action):
    originale = evaluation.valider

    def valider(champs):
        action()
        return originale(champs)

    monkeypatch.setattr(evaluation, "valider", valider)


def test_regeneration_concurrente_404_rien_d_ecrit(ev, connexion, monkeypatch):
    champ = ev.champ()
    _entre_le_controle_et_l_ecriture(monkeypatch, lambda: evaluations.regenerer_jeton(connexion, ev.d.formation.id))
    assert ev.poster(ev.d.premier.id, champ, **REPONSE_COMPLETE).status_code == 404
    assert sans_reponses(ev)


def test_candidat_supprime_entre_temps_400_rien_d_ecrit(ev, connexion, monkeypatch):
    champ = ev.champ()
    original = evaluations.enregistrer_reponse

    def enregistrer(base, jeton, candidat_id, reponse):
        connexion.execute("DELETE FROM candidats WHERE id = ?", (candidat_id,))
        return original(base, jeton, candidat_id, reponse)

    monkeypatch.setattr(evaluations, "enregistrer_reponse", enregistrer)
    reponse = ev.poster(ev.d.premier.id, champ, **REPONSE_COMPLETE)
    assert reponse.status_code == 400 and evaluation_publique.MESSAGE_CHOIX_DU_NOM in principal(reponse)
    assert LIBELLE_PREMIER not in reponse.text and sans_reponses(ev)


# --- Jetons (M38, M45) ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    "jeton", [JETON_INCONNU, JETON_INCONNU[:42], JETON_INCONNU + "a", "abc", JETON_INCONNU[:-1] + "é"]
)
def test_jeton_inconnu_ou_mal_forme_404_identique_au_404_de_l_emargement(ev, jeton):
    reference = ev.client.get(f"/e/{JETON_INCONNU}")
    champ = csrf.champ_evaluation(ev.configuration.cle_secrete, jeton, DANS_UNE_HEURE)
    for reponse in (ev.get(jeton=jeton), ev.get(f"/ev/{jeton}/merci"), ev.poster(ev.d.premier.id, champ, jeton=jeton)):
        assert reponse.status_code == 404 and reponse.content == reference.content
        controler_entetes(reponse)
    assert sans_reponses(ev)


def test_ancien_jeton_apres_regeneration(ev, connexion):
    champ_ancien = ev.champ()
    nouveau = evaluations.regenerer_jeton(connexion, ev.d.formation.id).jeton
    assert nouveau != ev.jeton
    assert ev.get().status_code == 404
    assert ev.get(f"/ev/{ev.jeton}/merci").status_code == 404
    assert ev.poster(ev.d.premier.id, champ_ancien, **REPONSE_COMPLETE).status_code == 404
    # champ de l'ancien jeton présenté sur le nouveau : refusé
    assert ev.poster(ev.d.premier.id, champ_ancien, jeton=nouveau, **REPONSE_COMPLETE).status_code == 403
    assert sans_reponses(ev)
    assert ev.get(jeton=nouveau).status_code == 200


def test_jetons_qr_et_d_evaluation_non_interchangeables(ev, connexion):
    jeton_qr = jetons_qr.lire_par_demi_journee(connexion, ev.d.apres_midi.id).jeton
    inconnu = ev.get(jeton=JETON_INCONNU)
    ev.horloge(INSTANT_EVALUATION + timedelta(minutes=5))  # l'après-midi (14:00 Paris) a commencé
    assert ev.client.get(f"/e/{jeton_qr}").status_code == 200  # témoin : ce jeton QR est ouvert sur `/e/`
    champ = csrf.champ_evaluation(ev.configuration.cle_secrete, jeton_qr, DANS_UNE_HEURE)
    for reponse in (
        ev.get(jeton=jeton_qr),
        ev.get(f"/ev/{jeton_qr}/merci"),
        ev.poster(ev.d.premier.id, champ, jeton=jeton_qr, **REPONSE_COMPLETE),
    ):
        assert reponse.status_code == 404 and reponse.content == inconnu.content
    for chemin in (f"/e/{ev.jeton}", f"/e/{ev.jeton}/confirmation", f"/e/{ev.jeton}/candidats/{ev.d.premier.id}"):
        reponse = ev.client.get(chemin)
        assert reponse.status_code == 404 and reponse.content == inconnu.content
    assert sans_reponses(ev)


def test_merci_lisible_apres_fermeture(ev):
    ev.ouverture.ouverte = False
    assert ev.get(f"/ev/{ev.jeton}/merci").status_code == 200


# --- Réponse unique (M37, M38) --------------------------------------------------------------------


def test_second_envoi_409_sans_contenu_ni_nombre(ev):
    assert ev.poster(ev.d.second.id, ev.champ(), satisfaction="5").status_code == 303
    assert ev.poster(ev.d.premier.id, ev.champ(), **REPONSE_COMPLETE).status_code == 303
    avant = ev.etat()
    reponse = ev.poster(ev.d.premier.id, ev.champ(), satisfaction="1", remarques="seconde")
    assert reponse.status_code == 409
    controler_entetes(reponse)
    texte = principal(reponse)
    assert "Vous avez déjà répondu" in texte and "prévenez le formateur" in texte
    assert not re.search(r"\d", texte)  # ni nombre de réponses, ni contenu
    for absent in (LIBELLE_PREMIER, LIBELLE_SECOND, REMARQUE_TEST, PRECISION_TEST, "seconde"):
        assert absent not in texte
    assert ev.etat() == avant


def test_deux_envois_simultanes_un_303_et_un_409(ev, app):
    champ = ev.champ()
    barriere = threading.Barrier(2)

    def envoyer(_):
        client = TestClient(app, base_url=URL_PUBLIQUE_TEST)
        barriere.wait()
        donnees = {"csrf": champ, "candidat": str(ev.d.premier.id), "satisfaction": "4"}
        return client.post(f"/ev/{ev.jeton}", data=donnees, follow_redirects=False).status_code

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(envoyer, range(2))) == [303, 409]
    assert len(ev.etat()["reponses_evaluation"]) == len(ev.etat()["participations_evaluation"]) == 1


def test_aucune_page_ne_montre_la_reponse_d_un_autre(ev):
    assert ev.poster(ev.d.premier.id, ev.champ(), **REPONSE_COMPLETE).status_code == 303
    pages = [
        ev.get(),
        ev.get(f"/ev/{ev.jeton}/merci"),
        ev.poster(ev.d.premier.id, ev.champ(), satisfaction="1"),
        ev.poster(ev.d.second.id, ev.champ()),  # formulaire réaffiché (aucune réponse)
    ]
    assert [p.status_code for p in pages] == [200, 200, 409, 400]
    for page in pages:
        assert REMARQUE_TEST not in html.unescape(page.text) and PRECISION_TEST not in html.unescape(page.text)
    assert valeurs_cochees(pages[0].text) == set()


# --- Saisie refusée : message, réponses conservées (M40) ------------------------------------------


def test_texte_refuse_reaffiche_echappe_et_reponses_conservees(ev):
    saisie = TEXTE_PIEGE_EVALUATION_TEST + "\u202e"
    reponse = ev.poster(
        ev.d.premier.id, ev.champ(), suite="oui", suite_precision=PRECISION_TEST, satisfaction="4", note_h="0",
        remarques=saisie,
    )
    assert reponse.status_code == 400
    controler_entetes(reponse)
    assert TEXTE_PIEGE_EVALUATION_TEST not in reponse.text and "&lt;script&gt;" in reponse.text
    verifier_un_seul_script(reponse.text)
    assert contenu_zone(reponse.text, "remarques") == saisie
    assert contenu_zone(reponse.text, "suite_precision") == PRECISION_TEST
    assert valeurs_cochees(reponse.text) == {
        ("candidat", str(ev.d.premier.id)), ("suite", "oui"), ("satisfaction", "4"), ("note_h", "0")
    }
    assert evaluation.MESSAGE_CARACTERE_INTERDIT in principal(reponse)
    assert evaluation_publique.MESSAGE_A_CORRIGER in principal(reponse)
    assert sans_reponses(ev)
    # le formulaire réaffiché porte un champ valable : la saisie corrigée est acceptée
    champ = champ_de(reponse.text)
    assert ev.poster(ev.d.premier.id, champ, satisfaction="4", remarques="corrigé").status_code == 303


def test_saut_de_ligne_initial_conserve_au_reaffichage(ev):
    reponse = ev.poster(None, ev.champ(), remarques="\nDeuxième ligne")
    assert reponse.status_code == 400 and contenu_zone(reponse.text, "remarques") == "\nDeuxième ligne"


@pytest.mark.parametrize(
    "champs, message",
    [
        ({}, evaluation.MESSAGE_AUCUNE_REPONSE),
        ({"suite_precision": "x"}, evaluation.MESSAGE_PRECISION_SANS_SUITE),
        ({"satisfaction": "9"}, evaluation.MESSAGE_CHOIX_INVALIDE),
        ({"remarques": "x" * 2001}, evaluation.MESSAGE_TEXTE_TROP_LONG.format(maximum=2000)),
    ],
)
def test_reponses_invalides_400_message_et_rien_d_ecrit(ev, champs, message):
    reponse = ev.poster(ev.d.premier.id, ev.champ(), **champs)
    assert reponse.status_code == 400 and message in principal(reponse)
    assert "<form" in reponse.text and sans_reponses(ev)


def test_aucun_nom_choisi_400_avec_message_et_reponses_conservees(ev):
    reponse = ev.poster(None, ev.champ(), satisfaction="2", remarques=REMARQUE_TEST)
    assert reponse.status_code == 400 and evaluation_publique.MESSAGE_CHOIX_DU_NOM in principal(reponse)
    assert contenu_zone(reponse.text, "remarques") == REMARQUE_TEST
    assert valeurs_cochees(reponse.text) == {("satisfaction", "2")}
    assert sans_reponses(ev)


def test_candidat_etranger_inconnu_ou_mal_forme_meme_refus(ev, connexion):
    autre = formations.creer(connexion, "Autre formation", date(2027, 1, 11), date(2027, 1, 12))
    etranger = candidats.creer(connexion, autre.id, "Etranger", "Paul")
    champ = ev.champ()
    corps = set()
    for valeur in (etranger.id, 987654, "abc", "0", "-1", "01", "9223372036854775808", "9" * 30, "", "\u0661"):
        reponse = ev.poster(valeur, champ, satisfaction="4")
        assert reponse.status_code == 400, valeur
        assert evaluation_publique.MESSAGE_CHOIX_DU_NOM in principal(reponse)
        assert "ETRANGER" not in reponse.text
        corps.add(reponse.text)
    assert len(corps) == 1
    assert sans_reponses(ev)


# --- Champ signé et origine (M4, D9) --------------------------------------------------------------


def test_page_expiree_formulaire_reaffiche_puis_acceptee(ev):
    champ = ev.champ()
    ev.horloge(INSTANT_EVALUATION + timedelta(hours=2))
    reponse = ev.poster(ev.d.premier.id, champ, **REPONSE_COMPLETE)
    assert reponse.status_code == 400
    controler_entetes(reponse)
    assert evaluation_publique.MESSAGE_PAGE_EXPIREE == (
        "La page a expiré : vos réponses sont conservées, renvoyez le formulaire."
    )
    assert evaluation_publique.MESSAGE_PAGE_EXPIREE in principal(reponse)
    assert contenu_zone(reponse.text, "remarques") == REMARQUE_TEST
    assert contenu_zone(reponse.text, "suite_precision") == PRECISION_TEST
    assert ("candidat", str(ev.d.premier.id)) in valeurs_cochees(reponse.text)
    assert ("note_a", "5") in valeurs_cochees(reponse.text)
    assert sans_reponses(ev)
    neuf = champ_de(reponse.text)
    assert neuf != champ
    assert ev.poster(ev.d.premier.id, neuf, **REPONSE_COMPLETE).status_code == 303


def test_champ_accepte_une_seconde_avant_son_expiration(ev):
    champ = ev.champ()
    ev.horloge(INSTANT_EVALUATION + timedelta(hours=2) - SECONDE)
    assert ev.poster(ev.d.premier.id, champ, satisfaction="4").status_code == 303


def test_le_post_appelle_la_verification_signee_avec_la_cle_et_le_jeton(ev, monkeypatch):
    """Espion : sans ce contrôle la réponse serait écrite (évaluation ouverte, candidat et saisie valides)."""
    vraie = csrf.verifier_evaluation
    appels = []

    def espion(cle, jeton, champ, maintenant):
        appels.append((cle, jeton, champ, vraie(cle, jeton, champ, maintenant)))
        return appels[-1][-1]

    monkeypatch.setattr(csrf, "verifier_evaluation", espion)
    assert ev.poster(ev.d.premier.id, "", satisfaction="4").status_code == 403
    assert appels == [(ev.configuration.cle_secrete, ev.jeton, "", csrf.Verification.INVALIDE)]
    assert sans_reponses(ev)


def test_champ_faux_ou_d_emargement_403_generique(ev):
    cle = ev.configuration.cle_secrete
    fautifs = [
        "",
        "faux",
        f"{DANS_UNE_HEURE}." + "0" * 64,
        csrf.champ_emargement(cle, ev.jeton, ev.d.premier.id, DANS_UNE_HEURE),
        csrf.champ_evaluation(cle, JETON_INCONNU, DANS_UNE_HEURE),
        csrf.champ_evaluation(cle, ev.jeton, DANS_UNE_HEURE + 7200),  # au-delà de la durée admise
    ]
    for champ in fautifs:
        reponse = ev.poster(ev.d.premier.id, champ, **REPONSE_COMPLETE)
        assert reponse.status_code == 403 and page_generique(reponse, "Accès refusé."), champ
    assert sans_reponses(ev)


def test_coherence_politique_de_referent_et_controle_d_origine(ev):
    """En-tête servi / contrôle serveur : sous `same-origin`, le navigateur envoie l'origine de l'application."""
    page = ev.get()
    assert page.headers["referrer-policy"] == "same-origin"
    assert 'name="referrer"' not in page.text and "referrerpolicy" not in page.text
    champ = ev.champ()
    for origine in ("null", "https://evil.example", URL_PUBLIQUE_TEST + ".evil.example"):
        reponse = ev.poster(ev.d.premier.id, champ, entetes={"Origin": origine}, satisfaction="4")
        assert reponse.status_code == 403, origine
    assert sans_reponses(ev)
    accepte = ev.poster(ev.d.premier.id, champ, entetes={"Origin": URL_PUBLIQUE_TEST}, satisfaction="4")
    assert accepte.status_code == 303


def test_hote_etranger_refuse(ev):
    reponse = ev.client.get(f"/ev/{ev.jeton}", headers={"host": "autre.example"})
    assert reponse.status_code == 400 and LIBELLE_PREMIER not in reponse.text


# --- Envois hostiles (M42) ------------------------------------------------------------------------


def test_corps_de_1_mio_413(ev):
    reponse = ev.poster(ev.d.premier.id, ev.champ(), remarques="x" * (1024 * 1024))
    assert reponse.status_code == 413
    assert sans_reponses(ev)


def test_plus_de_1000_champs_400(ev):
    base = [("csrf", ev.champ()), ("candidat", str(ev.d.premier.id)), ("satisfaction", "4")]
    trop = poster_paires(ev, base + [(f"x{i}", "") for i in range(998)])  # 1 001 champs
    assert trop.status_code == 400 and page_generique(trop, "Requête invalide.")
    juste = poster_paires(ev, base + [(f"x{i}", "") for i in range(997)])  # 1 000 : analysés, puis refusés
    assert juste.status_code == 400 and evaluation.MESSAGE_FORMULAIRE_INVALIDE in principal(juste)
    assert sans_reponses(ev)


@pytest.mark.parametrize(
    "en_trop", [("inconnu", "1"), ("note_a", "2"), ("candidat", "1"), ("csrf", "x"), ("mode", "kiosque")]
)
def test_champ_inconnu_ou_repete_400(ev, en_trop):
    paires = [("csrf", ev.champ()), ("candidat", str(ev.d.premier.id)), ("note_a", "4"), en_trop]
    assert poster_paires(ev, paires).status_code == 400
    assert sans_reponses(ev)


def test_champ_signe_absent_400(ev):
    reponse = poster_paires(ev, [("candidat", str(ev.d.premier.id)), ("satisfaction", "4")])
    assert reponse.status_code == 400 and page_generique(reponse, "Requête invalide.")
    assert sans_reponses(ev)


@pytest.mark.parametrize("nom", ["fichier", "remarques", "csrf"])
def test_fichier_envoye_400(ev, nom):
    donnees = {"csrf": ev.champ(), "candidat": str(ev.d.premier.id), "satisfaction": "4"}
    donnees.pop(nom, None)
    reponse = ev.client.post(
        f"/ev/{ev.jeton}", data=donnees, files={nom: ("a.txt", io.BytesIO(b"x"), "text/plain")}, follow_redirects=False
    )
    assert reponse.status_code == 400 and page_generique(reponse, "Requête invalide.")
    assert sans_reponses(ev)


def test_multipart_sans_fichier_accepte(ev):
    """Témoin du test précédent : c'est le fichier qui est refusé, pas l'encodage."""
    donnees = {"csrf": ev.champ(), "candidat": str(ev.d.premier.id), "satisfaction": "4"}
    champs = {nom: (None, valeur) for nom, valeur in donnees.items()}
    assert ev.client.post(f"/ev/{ev.jeton}", files=champs, follow_redirects=False).status_code == 303


# --- Identité (F40) -------------------------------------------------------------------------------


def test_identite_dans_l_en_tete(ev, connexion):
    parametres.modifier(connexion, "<i>Nom", "<u>Org", False)
    page = ev.get().text
    assert "Animé par : &lt;i&gt;Nom" in page and "&lt;u&gt;Org" in page
    assert "<i>Nom" not in page and "<u>Org" not in page
    parametres.modifier(connexion, "", "", False)
    assert "Animé par" not in ev.get().text
