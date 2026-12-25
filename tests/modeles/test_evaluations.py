"""Modèle de l'évaluation (M37, M39, M43 ; docs/evaluation.md 8.4)."""

import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, replace
from datetime import date

import pytest

from app import db
from app.modeles import candidats, evaluations, formations
from app.modeles.evaluations import Resultat
from tests.conftest import PRECISION_TEST, REMARQUE_TEST

REPONSE = evaluations.ReponseEvaluation(
    suite="oui", suite_precision=PRECISION_TEST, satisfaction=4,
    note_a=1, note_b=2, note_c=3, note_d=4, note_e=5, note_f=1, note_g=2,
    note_h=0, note_i=3, note_j=None, remarques=REMARQUE_TEST,
)
TABLES = ("evaluations", "participations_evaluation", "reponses_evaluation")


def _etat(connexion):
    """Contenu entier des trois tables."""
    return {t: [tuple(r) for r in connexion.execute(f"SELECT * FROM {t} ORDER BY 1, 2")] for t in TABLES}


def _compte(connexion, table):
    return connexion.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


@pytest.fixture
def evaluation(connexion, donnees):
    return evaluations.preparer(connexion, donnees.formation.id)


@pytest.fixture
def autre(connexion):
    """Seconde formation avec son évaluation et un candidat."""
    formation = formations.creer(connexion, "Autre-Formation", date(2027, 2, 1), date(2027, 2, 2))
    candidat = candidats.creer(connexion, formation.id, "Autre-Nom", "Autre-Prenom")
    return formation, candidat, evaluations.preparer(connexion, formation.id)


def test_preparer_cree_un_jeton_de_43_caracteres_et_ne_change_rien_la_seconde_fois(connexion, donnees):
    assert evaluations.lire_par_formation(connexion, donnees.formation.id) is None
    premiere = evaluations.preparer(connexion, donnees.formation.id)
    assert (premiere.formation_id, premiere.version_questionnaire, premiere.close_le) == (donnees.formation.id, 1, None)
    assert len(premiere.jeton) == 43
    avant = _etat(connexion)
    assert evaluations.preparer(connexion, donnees.formation.id) == premiere
    assert _etat(connexion) == avant
    assert evaluations.lire_par_jeton(connexion, premiere.jeton) == premiere
    assert evaluations.lire_par_formation(connexion, donnees.formation.id) == premiere
    assert evaluations.lire_par_jeton(connexion, "x" * 43) is None


def test_deux_evaluations_ont_des_jetons_distincts(evaluation, autre):
    assert autre[2].jeton != evaluation.jeton


def test_preparer_une_formation_inconnue_leve_et_n_ecrit_rien(connexion):
    with pytest.raises(sqlite3.IntegrityError):
        evaluations.preparer(connexion, 999999)
    assert _etat(connexion) == {table: [] for table in TABLES}


def test_enregistrer_ecrit_une_reponse_et_une_participation(connexion, donnees, evaluation):
    resultat = evaluations.enregistrer_reponse(connexion, evaluation.jeton, donnees.premier.id, REPONSE)
    assert resultat is Resultat.ENREGISTREE
    [relue] = evaluations.lister_reponses(connexion, donnees.formation.id)
    attendu = asdict(REPONSE)
    assert {k: v for k, v in asdict(relue).items() if k != "id"} == attendu
    assert len(relue.id) == 16
    assert evaluations.nombre_reponses(connexion, donnees.formation.id) == 1
    assert _etat(connexion)["participations_evaluation"] == [(donnees.formation.id, donnees.premier.id)]


def test_second_envoi_refuse_table_entiere_inchangee_et_temoin_second_candidat(connexion, donnees, evaluation):
    assert evaluations.enregistrer_reponse(connexion, evaluation.jeton, donnees.premier.id, REPONSE) is Resultat.ENREGISTREE
    avant = _etat(connexion)
    autre_reponse = replace(REPONSE, remarques="Autre-texte")
    assert (
        evaluations.enregistrer_reponse(connexion, evaluation.jeton, donnees.premier.id, autre_reponse)
        is Resultat.DEJA_REPONDU
    )
    assert _etat(connexion) == avant
    assert not connexion.in_transaction
    assert evaluations.enregistrer_reponse(connexion, evaluation.jeton, donnees.second.id, REPONSE) is Resultat.ENREGISTREE
    assert evaluations.nombre_reponses(connexion, donnees.formation.id) == 2
    assert _compte(connexion, "participations_evaluation") == 2


def test_vingt_envois_simultanes_du_meme_candidat(configuration, connexion, donnees, evaluation):
    barriere = threading.Barrier(20)

    def envoyer(_):
        base = db.connecter(configuration.chemin_base)
        try:
            barriere.wait(timeout=20)
            return evaluations.enregistrer_reponse(base, evaluation.jeton, donnees.premier.id, REPONSE)
        finally:
            base.close()

    with ThreadPoolExecutor(max_workers=20) as fils:
        resultats = list(fils.map(envoyer, range(20)))
    assert sorted(r.value for r in resultats) == ["deja_repondu"] * 19 + ["enregistree"]
    assert _compte(connexion, "reponses_evaluation") == 1
    assert _compte(connexion, "participations_evaluation") == 1


@pytest.mark.parametrize(
    "fautive",
    [replace(REPONSE, note_a=6), replace(REPONSE, suite=None), replace(REPONSE, remarques="x" * 2001)],
    ids=["note", "precision-sans-suite", "texte-trop-long"],
)
def test_reponse_refusee_par_la_base_aucune_participation(connexion, donnees, evaluation, fautive):
    avant = _etat(connexion)
    with pytest.raises(sqlite3.IntegrityError):
        evaluations.enregistrer_reponse(connexion, evaluation.jeton, donnees.premier.id, fautive)
    assert _etat(connexion) == avant
    assert not connexion.in_transaction
    # le candidat peut donc répondre ensuite
    assert evaluations.enregistrer_reponse(connexion, evaluation.jeton, donnees.premier.id, REPONSE) is Resultat.ENREGISTREE


def test_insertion_directe_d_une_seconde_participation_refusee(connexion, donnees, evaluation):
    evaluations.enregistrer_reponse(connexion, evaluation.jeton, donnees.premier.id, REPONSE)
    with pytest.raises(sqlite3.IntegrityError):
        connexion.execute(
            "INSERT INTO participations_evaluation (formation_id, candidat_id) VALUES (?, ?)",
            (donnees.formation.id, donnees.premier.id),
        )


@pytest.mark.parametrize("cas", ["autre-formation", "inexistant"])
def test_candidat_etranger_a_la_formation(connexion, donnees, evaluation, autre, cas):
    candidat_id = autre[1].id if cas == "autre-formation" else 999999
    avant = _etat(connexion)
    assert (
        evaluations.enregistrer_reponse(connexion, evaluation.jeton, candidat_id, REPONSE) is Resultat.CANDIDAT_INCONNU
    )
    assert _etat(connexion) == avant


def test_jeton_inconnu_et_evaluation_close(connexion, donnees, evaluation):
    avant = _etat(connexion)
    assert evaluations.enregistrer_reponse(connexion, "x" * 43, donnees.premier.id, REPONSE) is Resultat.JETON_INCONNU
    assert _etat(connexion) == avant
    evaluations.clore(connexion, donnees.formation.id, 1_800_000_000)
    avant = _etat(connexion)
    assert evaluations.enregistrer_reponse(connexion, evaluation.jeton, donnees.premier.id, REPONSE) is Resultat.FERMEE
    assert _etat(connexion) == avant


def _avant_la_transaction(monkeypatch, configuration, action):
    """Joue `action` par une connexion voisine juste avant la prochaine transaction d'écriture (après tout
    contrôle fait hors transaction, et après celui de la route)."""
    reelle = db.transaction
    joue = []

    def transaction(connexion):
        if not joue:
            joue.append(True)
            voisine = db.connecter(configuration.chemin_base)
            try:
                action(voisine)
            finally:
                voisine.close()
        return reelle(connexion)

    monkeypatch.setattr(db, "transaction", transaction)
    return joue


def test_cloture_entre_le_controle_de_la_route_et_l_insertion(
    monkeypatch, configuration, connexion, donnees, evaluation
):
    assert evaluations.lire_par_jeton(connexion, evaluation.jeton).close_le is None  # contrôle de la route
    joue = _avant_la_transaction(
        monkeypatch, configuration, lambda v: evaluations.clore(v, donnees.formation.id, 1_800_000_000)
    )
    resultat = evaluations.enregistrer_reponse(connexion, evaluation.jeton, donnees.premier.id, REPONSE)
    assert joue and resultat is Resultat.FERMEE
    assert _compte(connexion, "reponses_evaluation") == _compte(connexion, "participations_evaluation") == 0


def test_regeneration_entre_le_controle_et_l_insertion(monkeypatch, configuration, connexion, donnees, evaluation):
    joue = _avant_la_transaction(
        monkeypatch, configuration, lambda v: evaluations.regenerer_jeton(v, donnees.formation.id)
    )
    resultat = evaluations.enregistrer_reponse(connexion, evaluation.jeton, donnees.premier.id, REPONSE)
    assert joue and resultat is Resultat.JETON_INCONNU
    assert _compte(connexion, "reponses_evaluation") == _compte(connexion, "participations_evaluation") == 0


def test_regenerer_remplace_le_jeton(connexion, donnees, evaluation, autre):
    nouvelle = evaluations.regenerer_jeton(connexion, donnees.formation.id)
    assert nouvelle.jeton != evaluation.jeton and len(nouvelle.jeton) == 43
    assert evaluations.lire_par_jeton(connexion, evaluation.jeton) is None
    assert evaluations.enregistrer_reponse(connexion, evaluation.jeton, donnees.premier.id, REPONSE) is Resultat.JETON_INCONNU
    assert evaluations.enregistrer_reponse(connexion, nouvelle.jeton, donnees.premier.id, REPONSE) is Resultat.ENREGISTREE
    assert evaluations.lire_par_formation(connexion, autre[0].id) == autre[2]  # l'autre évaluation est intacte


def test_regenerer_refuse_une_evaluation_absente_ou_close(connexion, donnees, evaluation, autre):
    assert evaluations.regenerer_jeton(connexion, 999999) is None
    evaluations.clore(connexion, donnees.formation.id, 1_800_000_000)
    avant = _etat(connexion)
    assert evaluations.regenerer_jeton(connexion, donnees.formation.id) is None
    assert _etat(connexion) == avant


def test_clore_garde_la_premiere_date(connexion, donnees, evaluation, autre):
    assert evaluations.clore(connexion, 999999, 1_800_000_000) is None
    close = evaluations.clore(connexion, donnees.formation.id, 1_800_000_000)
    assert close.close_le == 1_800_000_000
    assert evaluations.clore(connexion, donnees.formation.id, 1_900_000_000) == close
    assert evaluations.lire_par_formation(connexion, autre[0].id).close_le is None


def test_les_reponses_sortent_dans_l_ordre_des_cles_pas_d_insertion(monkeypatch, connexion, donnees, evaluation):
    cles = iter(bytes([255 - i]) * 16 for i in range(30))  # clés décroissantes : ordre inverse de l'insertion
    monkeypatch.setattr(evaluations.secrets, "token_bytes", lambda n: next(cles))
    for i in range(30):
        candidat = candidats.creer(connexion, donnees.formation.id, f"Nom{i}", "P")
        reponse = replace(REPONSE, remarques=f"insertion-{i:02d}")
        assert evaluations.enregistrer_reponse(connexion, evaluation.jeton, candidat.id, reponse) is Resultat.ENREGISTREE
    requetes = []
    connexion.set_trace_callback(requetes.append)
    relues = evaluations.lister_reponses(connexion, donnees.formation.id)
    connexion.set_trace_callback(None)
    # L'index (formation_id, id) donne déjà cet ordre : la clause est gardée par un espion (défense en profondeur).
    assert any("ORDER BY id" in r for r in requetes)
    assert [r.id for r in relues] == sorted(r.id for r in relues)
    assert [r.remarques for r in relues] == [f"insertion-{i:02d}" for i in reversed(range(30))]


def test_l_identifiant_de_reponse_est_aleatoire(connexion, donnees, evaluation):
    for candidat in (donnees.premier, donnees.second):
        evaluations.enregistrer_reponse(connexion, evaluation.jeton, candidat.id, REPONSE)
    identifiants = [r.id for r in evaluations.lister_reponses(connexion, donnees.formation.id)]
    assert len(set(identifiants)) == 2 and all(len(i) == 16 for i in identifiants)


def test_nombre_liste_et_suppression_filtres_par_formation(connexion, donnees, evaluation, autre):
    formation, candidat, seconde = autre
    evaluations.enregistrer_reponse(connexion, evaluation.jeton, donnees.premier.id, REPONSE)
    evaluations.enregistrer_reponse(connexion, seconde.jeton, candidat.id, REPONSE)
    assert evaluations.nombre_reponses(connexion, donnees.formation.id) == 1
    [a] = evaluations.lister_reponses(connexion, donnees.formation.id)
    [b] = evaluations.lister_reponses(connexion, formation.id)
    assert a.id != b.id
    avant = _etat(connexion)
    assert evaluations.supprimer_reponse(connexion, donnees.formation.id, b.id) is False
    assert evaluations.supprimer_reponse(connexion, donnees.formation.id, b"\x00" * 16) is False
    assert _etat(connexion) == avant
    assert evaluations.supprimer_reponse(connexion, donnees.formation.id, a.id) is True
    assert evaluations.lister_reponses(connexion, donnees.formation.id) == []
    assert evaluations.lister_reponses(connexion, formation.id) == [b]
    assert _compte(connexion, "participations_evaluation") == 2  # la participation reste
    assert (
        evaluations.enregistrer_reponse(connexion, evaluation.jeton, donnees.premier.id, REPONSE)
        is Resultat.DEJA_REPONDU
    )


def test_repr_sans_jeton_ni_texte_libre_ni_identifiant(connexion, donnees, evaluation):
    evaluations.enregistrer_reponse(connexion, evaluation.jeton, donnees.premier.id, REPONSE)
    [relue] = evaluations.lister_reponses(connexion, donnees.formation.id)
    assert evaluation.jeton not in repr(evaluation) and "jeton" not in repr(evaluation)
    for objet in (REPONSE, relue):
        texte = repr(objet)
        assert REMARQUE_TEST not in texte and PRECISION_TEST not in texte
        assert "remarques" not in texte and "suite_precision" not in texte
    assert "id=" not in repr(relue) and repr(relue.id) not in repr(relue)
