"""Modèle de l'évaluation (M37, M39, M43 ; docs/evaluation.md 8.4)."""

import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, replace
from datetime import date, datetime, timedelta, timezone

import pytest

from app import db
from app.horloge import FUSEAU
from app.modeles import candidats, evaluations, formations
from app.modeles.evaluations import Resultat, ResultatOuverture, ResultatSuspension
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


def _paris(jour, heure=12, minute=0, seconde=0):
    return datetime(jour.year, jour.month, jour.day, heure, minute, seconde, tzinfo=FUSEAU).astimezone(timezone.utc)


# `donnees` : formation du 11/01/2027 au 12/01/2027.
PREMIER_JOUR, DERNIER_JOUR = date(2027, 1, 11), date(2027, 1, 12)
PENDANT = _paris(PREMIER_JOUR)
SECONDE = timedelta(seconds=1)


def _ouvrir(connexion, formation_id, instant=PENDANT):
    assert evaluations.ouvrir(connexion, formation_id, instant) is ResultatOuverture.OUVERTE
    return evaluations.lire_par_formation(connexion, formation_id)


@pytest.fixture
def evaluation(connexion, donnees):
    return _ouvrir(connexion, donnees.formation.id)


@pytest.fixture
def autre(connexion):
    """Seconde formation avec son évaluation et un candidat."""
    formation = formations.creer(connexion, "Autre-Formation", date(2027, 2, 1), date(2027, 2, 2))
    candidat = candidats.creer(connexion, formation.id, "Autre-Nom", "Autre-Prenom")
    return formation, candidat, _ouvrir(connexion, formation.id, _paris(date(2027, 2, 1)))


def test_ouvrir_cree_un_jeton_de_43_caracteres_et_ne_change_rien_la_seconde_fois(connexion, donnees):
    assert evaluations.lire_par_formation(connexion, donnees.formation.id) is None
    premiere = _ouvrir(connexion, donnees.formation.id)
    assert (premiere.formation_id, premiere.version_questionnaire, premiere.close_le, premiere.ouverte) == (
        donnees.formation.id, 1, None, True
    )
    assert len(premiere.jeton) == 43
    avant = _etat(connexion)
    assert evaluations.ouvrir(connexion, donnees.formation.id, PENDANT + SECONDE) is ResultatOuverture.DEJA_OUVERTE
    assert _etat(connexion) == avant
    assert evaluations.lire_par_jeton(connexion, premiere.jeton) == premiere
    assert evaluations.lire_par_formation(connexion, donnees.formation.id) == premiere
    assert evaluations.lire_par_jeton(connexion, "x" * 43) is None


def test_deux_evaluations_ont_des_jetons_distincts(evaluation, autre):
    assert autre[2].jeton != evaluation.jeton


def test_ouvrir_une_formation_inconnue_n_ecrit_rien(connexion):
    assert evaluations.ouvrir(connexion, 999999, PENDANT) is ResultatOuverture.ABSENTE
    assert _etat(connexion) == {table: [] for table in TABLES}


@pytest.mark.parametrize(
    "instant, attendu",
    [
        (_paris(PREMIER_JOUR, 0) - SECONDE, ResultatOuverture.HORS_PERIODE),  # veille, 23:59:59 à Paris
        (_paris(PREMIER_JOUR, 0), ResultatOuverture.OUVERTE),
        (_paris(DERNIER_JOUR, 23, 59, 59), ResultatOuverture.OUVERTE),
        (_paris(DERNIER_JOUR, 23, 59, 59) + SECONDE, ResultatOuverture.HORS_PERIODE),
    ],
    ids=["veille", "premier-jour-minuit", "dernier-jour-fin", "lendemain"],
)
def test_ouvrir_aux_bornes_de_la_periode(connexion, donnees, instant, attendu):
    assert evaluations.ouvrir(connexion, donnees.formation.id, instant) is attendu
    assert (_compte(connexion, "evaluations") == 1) is (attendu is ResultatOuverture.OUVERTE)  # hors période : rien


@pytest.mark.parametrize(
    "jour, debut_utc, fin_utc",
    [
        # Passage à l'heure d'été (28/03) : journée de 23 h.
        (date(2027, 3, 28), datetime(2027, 3, 27, 23, 0, tzinfo=timezone.utc), datetime(2027, 3, 28, 22, 0, tzinfo=timezone.utc)),
        # Retour à l'heure d'hiver (31/10) : journée de 25 h.
        (date(2027, 10, 31), datetime(2027, 10, 30, 22, 0, tzinfo=timezone.utc), datetime(2027, 10, 31, 23, 0, tzinfo=timezone.utc)),
    ],
    ids=["ete", "hiver"],
)
def test_ouvrir_aux_changements_d_heure(connexion, jour, debut_utc, fin_utc):
    for instant, attendu in (
        (debut_utc - SECONDE, ResultatOuverture.HORS_PERIODE),
        (debut_utc, ResultatOuverture.OUVERTE),
        (fin_utc - SECONDE, ResultatOuverture.OUVERTE),
        (fin_utc, ResultatOuverture.HORS_PERIODE),
    ):
        formation = formations.creer(connexion, "Changement d'heure", jour, jour)
        assert evaluations.ouvrir(connexion, formation.id, instant) is attendu, instant


def test_ouvrir_exige_un_instant_avec_fuseau(connexion, donnees):
    with pytest.raises(ValueError):
        evaluations.ouvrir(connexion, donnees.formation.id, datetime(2027, 1, 11, 12, 0))
    assert _compte(connexion, "evaluations") == 0


@pytest.mark.parametrize("instant", [PENDANT, _paris(date(2027, 1, 20))], ids=["pendant", "apres"])
def test_ouvrir_ou_reprendre_apres_la_cloture_close_et_rien_d_ecrit(connexion, donnees, evaluation, instant):
    evaluations.clore(connexion, donnees.formation.id, 1_800_000_000)
    avant = _etat(connexion)
    assert evaluations.ouvrir(connexion, donnees.formation.id, instant) is ResultatOuverture.CLOSE
    assert evaluations.reprendre(connexion, donnees.formation.id, instant) is ResultatOuverture.CLOSE
    assert evaluations.suspendre(connexion, donnees.formation.id) is ResultatSuspension.CLOSE
    assert _etat(connexion) == avant
    assert evaluations.lire_par_formation(connexion, donnees.formation.id).ouverte is False


def test_suspendre_et_reprendre_autant_de_fois_que_voulu(connexion, donnees, evaluation, autre):
    for _ in range(3):
        assert evaluations.suspendre(connexion, donnees.formation.id) is ResultatSuspension.SUSPENDUE
        suspendue = evaluations.lire_par_formation(connexion, donnees.formation.id)
        assert (suspendue.ouverte, suspendue.close_le, suspendue.jeton) == (False, None, evaluation.jeton)
        assert evaluations.lire_par_formation(connexion, autre[0].id).ouverte is True  # l'autre est intacte
        avant = _etat(connexion)
        assert evaluations.suspendre(connexion, donnees.formation.id) is ResultatSuspension.DEJA_SUSPENDUE
        assert evaluations.enregistrer_reponse(connexion, evaluation.jeton, donnees.premier.id, REPONSE) is Resultat.FERMEE
        assert _etat(connexion) == avant
        assert evaluations.reprendre(connexion, donnees.formation.id, PENDANT) is ResultatOuverture.OUVERTE
        assert evaluations.lire_par_formation(connexion, donnees.formation.id) == evaluation
    assert evaluations.enregistrer_reponse(connexion, evaluation.jeton, donnees.premier.id, REPONSE) is Resultat.ENREGISTREE


def test_reprendre_hors_periode_refusee_et_rien_d_ecrit(connexion, donnees, evaluation):
    evaluations.suspendre(connexion, donnees.formation.id)
    avant = _etat(connexion)
    assert (
        evaluations.reprendre(connexion, donnees.formation.id, _paris(date(2027, 1, 13)))
        is ResultatOuverture.HORS_PERIODE
    )
    assert _etat(connexion) == avant


def test_suspendre_sans_evaluation(connexion, donnees):
    assert evaluations.suspendre(connexion, donnees.formation.id) is ResultatSuspension.ABSENTE
    assert _etat(connexion) == {table: [] for table in TABLES}


@pytest.mark.parametrize("action", ["ouvrir", "suspendre"])
def test_les_ecritures_d_etat_filtrent_les_evaluations_closes(connexion, donnees, evaluation, action):
    """Espion : le `CHECK` de la base recouvre ce filtre (close implique fermée), aucun scénario ne les sépare."""
    requetes = []
    connexion.set_trace_callback(requetes.append)
    if action == "ouvrir":
        evaluations.ouvrir(connexion, donnees.formation.id, PENDANT)
    else:
        evaluations.suspendre(connexion, donnees.formation.id)
    connexion.set_trace_callback(None)
    [ecriture] = [r for r in requetes if r.startswith("UPDATE evaluations")]
    assert "close_le IS NULL" in ecriture
    assert requetes.index("BEGIN IMMEDIATE") < requetes.index(ecriture) < requetes.index("COMMIT")


def test_ouvrir_lit_la_formation_sous_le_verrou_d_ecriture(connexion, donnees):
    requetes = []
    connexion.set_trace_callback(requetes.append)
    evaluations.ouvrir(connexion, donnees.formation.id, PENDANT)
    connexion.set_trace_callback(None)
    lectures = [i for i, r in enumerate(requetes) if "FROM formations" in r]
    assert lectures and min(lectures) > requetes.index("BEGIN IMMEDIATE")


def test_dates_modifiees_juste_avant_la_transaction_prises_en_compte(monkeypatch, configuration, connexion, donnees):
    """La période est contrôlée sur les dates relues sous le verrou, pas sur une lecture antérieure."""
    joue = _avant_la_transaction(
        monkeypatch,
        configuration,
        lambda v: v.execute(
            "UPDATE formations SET date_debut = '2027-01-12' WHERE id = ?", (donnees.formation.id,)
        ),
    )
    assert evaluations.ouvrir(connexion, donnees.formation.id, PENDANT) is ResultatOuverture.HORS_PERIODE
    assert joue and _compte(connexion, "evaluations") == 0


def test_cloture_entre_la_relecture_et_l_ouverture_impossible(monkeypatch, configuration, connexion, donnees, evaluation):
    evaluations.suspendre(connexion, donnees.formation.id)
    joue = _avant_la_transaction(
        monkeypatch, configuration, lambda v: evaluations.clore(v, donnees.formation.id, 1_800_000_000)
    )
    assert evaluations.reprendre(connexion, donnees.formation.id, PENDANT) is ResultatOuverture.CLOSE
    assert joue and evaluations.lire_par_formation(connexion, donnees.formation.id).ouverte is False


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


def test_suspension_entre_le_controle_de_la_route_et_l_insertion(
    monkeypatch, configuration, connexion, donnees, evaluation
):
    assert evaluations.lire_par_jeton(connexion, evaluation.jeton).ouverte  # contrôle de la route
    joue = _avant_la_transaction(monkeypatch, configuration, lambda v: evaluations.suspendre(v, donnees.formation.id))
    resultat = evaluations.enregistrer_reponse(connexion, evaluation.jeton, donnees.premier.id, REPONSE)
    assert joue and resultat is Resultat.FERMEE
    assert _compte(connexion, "reponses_evaluation") == _compte(connexion, "participations_evaluation") == 0


def test_reponse_refusee_si_close_meme_marquee_ouverte(monkeypatch, connexion, donnees, evaluation):
    """Espion : la base interdit « close et ouverte » ; le contrôle de `close_le` reste une seconde protection."""
    incoherente = replace(evaluation, close_le=1, ouverte=True)
    monkeypatch.setattr(evaluations, "lire_par_jeton", lambda base, jeton: incoherente)
    resultat = evaluations.enregistrer_reponse(connexion, evaluation.jeton, donnees.premier.id, REPONSE)
    assert resultat is Resultat.FERMEE
    assert _compte(connexion, "reponses_evaluation") == _compte(connexion, "participations_evaluation") == 0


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
    assert (close.close_le, close.ouverte) == (1_800_000_000, False)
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
