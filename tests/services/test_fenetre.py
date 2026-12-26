"""Fenêtre du QR (M7) : déterministe, aux secondes près."""

from datetime import date, datetime, timedelta, timezone

import pytest

from app.modeles.demi_journees import DemiJournee
from app.modeles.evaluations import Evaluation
from app.modeles.formations import Formation
from app.services import fenetre

UTC = timezone.utc


@pytest.mark.parametrize("tolerance", [0, 15, 30])
def test_bornes_hiver(tolerance):
    debut, fin = fenetre.fenetre_qr(date(2027, 1, 11), "09:00", tolerance)
    assert debut == datetime(2027, 1, 11, 8, 0, tzinfo=UTC)  # Paris = UTC+1
    assert fin == debut + timedelta(minutes=60 + tolerance)
    seconde = timedelta(seconds=1)
    ouvert = lambda t: fenetre.qr_ouvert(date(2027, 1, 11), "09:00", tolerance, t)  # noqa: E731 - raccourci local, seul l'instant varie entre les assertions
    assert not ouvert(debut - seconde)
    assert ouvert(debut)
    assert ouvert(fin - seconde)
    assert not ouvert(fin)


@pytest.mark.parametrize("tolerance", [0, 15, 30])
def test_bornes_ete(tolerance):
    debut, fin = fenetre.fenetre_qr("2027-07-12", "14:00", tolerance)  # Paris = UTC+2
    assert debut == datetime(2027, 7, 12, 12, 0, tzinfo=UTC)
    assert fin == datetime(2027, 7, 12, 13, tolerance, tzinfo=UTC)  # 12:00 + 60 min + tolérance
    seconde = timedelta(seconds=1)
    assert not fenetre.qr_ouvert("2027-07-12", "14:00", tolerance, debut - seconde)
    assert fenetre.qr_ouvert("2027-07-12", "14:00", tolerance, debut)
    assert fenetre.qr_ouvert("2027-07-12", "14:00", tolerance, fin - seconde)
    assert not fenetre.qr_ouvert("2027-07-12", "14:00", tolerance, fin)


def test_la_fenetre_ne_depend_pas_du_fuseau_de_l_instant_compare():
    debut, _ = fenetre.fenetre_qr(date(2027, 7, 12), "14:00", 0)
    paris = debut.astimezone(timezone(timedelta(hours=2)))
    assert fenetre.qr_ouvert(date(2027, 7, 12), "14:00", 0, paris)
    assert not fenetre.qr_ouvert(date(2027, 7, 12), "14:00", 0, paris - timedelta(seconds=1))


def test_heure_inexistante_au_passage_a_l_heure_d_ete():
    # 2027-03-28 02:30 n'existe pas à Paris (02:00 -> 03:00) : fold=0 garde le décalage d'avant (+01:00).
    debut, _ = fenetre.fenetre_qr(date(2027, 3, 28), "02:30", 0)
    assert debut == datetime(2027, 3, 28, 1, 30, tzinfo=UTC)


def test_heure_ambigue_au_passage_a_l_heure_d_hiver():
    # 2027-10-31 02:30 existe deux fois ; fold=0 = première occurrence (+02:00).
    debut, _ = fenetre.fenetre_qr(date(2027, 10, 31), "02:30", 0)
    assert debut == datetime(2027, 10, 31, 0, 30, tzinfo=UTC)


@pytest.mark.parametrize("tolerance", [-1, 31, 1000, 1.5, "15", None, True])
def test_tolerance_invalide(tolerance):
    with pytest.raises(ValueError):
        fenetre.fenetre_qr(date(2027, 1, 11), "09:00", tolerance)
    with pytest.raises(ValueError):
        fenetre.qr_ouvert(date(2027, 1, 11), "09:00", tolerance, datetime(2027, 1, 11, 8, 30, tzinfo=UTC))


def test_instant_sans_fuseau_refuse():
    with pytest.raises(ValueError):
        fenetre.qr_ouvert(date(2027, 1, 11), "09:00", 0, datetime(2027, 1, 11, 8, 30))


def test_duree_constante():
    assert fenetre.DUREE_QR == timedelta(minutes=60)


# --- plage de la signature assistée (M22) ---
SECONDE = timedelta(seconds=1)


def _plage_ouverte(jour, heure, date_fin, instant):
    return fenetre.plage_assistee_ouverte(jour, heure, date_fin, instant)


def test_plage_assistee_hiver():
    debut, fin = fenetre.plage_assistee(date(2027, 1, 11), "09:00", date(2027, 1, 12))
    assert debut == datetime(2027, 1, 11, 8, 0, tzinfo=UTC)
    assert fin == datetime(2027, 1, 12, 23, 0, tzinfo=UTC)  # 13/01 00:00 Paris (UTC+1)
    assert not _plage_ouverte(date(2027, 1, 11), "09:00", date(2027, 1, 12), debut - SECONDE)
    assert _plage_ouverte(date(2027, 1, 11), "09:00", date(2027, 1, 12), debut)
    assert _plage_ouverte("2027-01-11", "09:00", "2027-01-12", debut)  # chaînes ISO acceptées


def test_plage_assistee_un_jour_ulterieur_de_la_formation():
    assert _plage_ouverte(date(2027, 1, 11), "09:00", date(2027, 1, 14), datetime(2027, 1, 13, 15, 0, tzinfo=UTC))


def test_plage_assistee_date_fin_23h59m59_ouverte_lendemain_00h00_fermee():
    # Hiver : 12/01 23:59:59 Paris = 22:59:59 UTC ; minuit Paris le 13/01 = 23:00 UTC.
    ouverte = lambda t: _plage_ouverte(date(2027, 1, 11), "09:00", date(2027, 1, 12), t)  # noqa: E731 - raccourci local, seul l'instant varie entre les assertions
    assert ouverte(datetime(2027, 1, 12, 22, 59, 59, tzinfo=UTC))
    assert not ouverte(datetime(2027, 1, 12, 23, 0, 0, tzinfo=UTC))
    assert not ouverte(datetime(2027, 1, 13, 10, 0, tzinfo=UTC))


def test_plage_assistee_n_est_pas_arretee_a_date_fin_00h00():
    """Mutation « jusqu'à date_fin 00:00 » : le jour de `date_fin` à midi doit rester ouvert."""
    assert _plage_ouverte(date(2027, 1, 11), "09:00", date(2027, 1, 12), datetime(2027, 1, 12, 11, 0, tzinfo=UTC))


def test_plage_assistee_heure_d_ete():
    debut, fin = fenetre.plage_assistee(date(2027, 7, 12), "14:00", date(2027, 7, 13))
    assert debut == datetime(2027, 7, 12, 12, 0, tzinfo=UTC)
    assert fin == datetime(2027, 7, 13, 22, 0, tzinfo=UTC)  # 14/07 00:00 Paris (UTC+2)


def test_plage_assistee_passage_a_l_heure_d_ete_et_d_hiver():
    # Dernier jour = samedi 27/03/2027 (passage à l'heure d'été la nuit suivante) : minuit du 28 = 23:00 UTC le 27.
    _, fin = fenetre.plage_assistee(date(2027, 3, 26), "09:00", date(2027, 3, 27))
    assert fin == datetime(2027, 3, 27, 23, 0, tzinfo=UTC)
    # Dernier jour = 28/03 (jour du changement, 02:00 -> 03:00) : minuit du 29 = 22:00 UTC le 28 (UTC+2).
    _, fin = fenetre.plage_assistee(date(2027, 3, 27), "09:00", date(2027, 3, 28))
    assert fin == datetime(2027, 3, 28, 22, 0, tzinfo=UTC)
    # Dernier jour = 31/10/2027 (retour à l'heure d'hiver, journée de 25 h) : minuit du 01/11 = 23:00 UTC le 31.
    _, fin = fenetre.plage_assistee(date(2027, 10, 30), "09:00", date(2027, 10, 31))
    assert fin == datetime(2027, 10, 31, 23, 0, tzinfo=UTC)


def test_plage_assistee_demi_journee_le_dernier_jour_a_23h30():
    debut, fin = fenetre.plage_assistee(date(2027, 1, 12), "23:30", date(2027, 1, 12))
    assert debut == datetime(2027, 1, 12, 22, 30, tzinfo=UTC)
    assert fin == datetime(2027, 1, 12, 23, 0, tzinfo=UTC)
    assert not _plage_ouverte(date(2027, 1, 12), "23:30", date(2027, 1, 12), debut - SECONDE)
    assert _plage_ouverte(date(2027, 1, 12), "23:30", date(2027, 1, 12), fin - SECONDE)
    assert not _plage_ouverte(date(2027, 1, 12), "23:30", date(2027, 1, 12), fin)


def test_plage_assistee_utilise_le_meme_debut_que_la_fenetre_qr():
    for jour, heure in [(date(2027, 1, 11), "09:00"), (date(2027, 7, 12), "14:00"), (date(2027, 3, 28), "02:30")]:
        assert fenetre.plage_assistee(jour, heure, jour)[0] == fenetre.fenetre_qr(jour, heure, 0)[0]


def test_plage_assistee_exige_un_instant_avec_fuseau():
    with pytest.raises(ValueError):
        fenetre.plage_assistee_ouverte(date(2027, 1, 11), "09:00", date(2027, 1, 12), datetime(2027, 1, 11, 9, 0))


# --- fenêtre de l'évaluation (M43) ---
JETON_EVALUATION = "j" * 43


def _evaluation(close_le=None):
    return Evaluation(1, JETON_EVALUATION, 1, close_le)


def _formation(date_fin="2027-01-12"):
    return Formation(1, "Formation", "2027-01-11", date_fin)


def _demi_journee(jour="2027-01-12", heure="14:00", identifiant=1):
    return DemiJournee(identifiant, 1, jour, "apres_midi", heure)


def _ouverte(instant, evaluation=None, formation=None, derniere=None):
    return fenetre.evaluation_ouverte(
        evaluation or _evaluation(), formation or _formation(), derniere or _demi_journee(), instant
    )


def test_evaluation_ouverte_du_debut_de_la_derniere_demi_journee_a_la_fin_de_date_fin():
    debut = datetime(2027, 1, 12, 13, 0, tzinfo=UTC)  # 14:00 Paris (UTC+1)
    minuit = datetime(2027, 1, 12, 23, 0, tzinfo=UTC)  # 13/01 00:00 Paris
    assert not _ouverte(debut - SECONDE)
    assert _ouverte(debut)
    assert _ouverte(minuit - SECONDE)  # date_fin 23:59:59 à Paris
    assert not _ouverte(minuit)
    assert not _ouverte(minuit + timedelta(days=30))


def test_evaluation_ouverte_jusqu_a_date_fin_meme_apres_la_derniere_demi_journee():
    formation = _formation(date_fin="2027-01-15")
    assert _ouverte(datetime(2027, 1, 15, 22, 59, 59, tzinfo=UTC), formation=formation)
    assert not _ouverte(datetime(2027, 1, 15, 23, 0, tzinfo=UTC), formation=formation)


def test_evaluation_close_fermee_meme_dans_la_fenetre():
    instant = datetime(2027, 1, 12, 15, 0, tzinfo=UTC)
    assert _ouverte(instant)
    assert not _ouverte(instant, evaluation=_evaluation(close_le=int(instant.timestamp()) - 1))
    # Close à un instant postérieur à `maintenant` : la clôture est un état, pas une borne.
    assert not _ouverte(instant, evaluation=_evaluation(close_le=int(instant.timestamp()) + 3600))


def test_evaluation_non_preparee_ou_sans_demi_journee_fermee():
    instant = datetime(2027, 1, 12, 15, 0, tzinfo=UTC)
    assert fenetre.evaluation_ouverte(None, _formation(), _demi_journee(), instant) is False
    assert fenetre.evaluation_ouverte(_evaluation(), _formation(), None, instant) is False


@pytest.mark.parametrize(
    ("jour", "heure", "debut", "fin"),
    [
        # Été : Paris = UTC+2.
        ("2027-07-13", "14:00", datetime(2027, 7, 13, 12, 0, tzinfo=UTC), datetime(2027, 7, 13, 22, 0, tzinfo=UTC)),
        # Passage à l'heure d'été (28/03, 02:00 -> 03:00) : début en UTC+1, minuit suivant en UTC+2.
        ("2027-03-28", "01:00", datetime(2027, 3, 28, 0, 0, tzinfo=UTC), datetime(2027, 3, 28, 22, 0, tzinfo=UTC)),
        # Retour à l'heure d'hiver (31/10, journée de 25 h) : début en UTC+2, minuit suivant en UTC+1.
        ("2027-10-31", "01:00", datetime(2027, 10, 30, 23, 0, tzinfo=UTC), datetime(2027, 10, 31, 23, 0, tzinfo=UTC)),
    ],
)
def test_evaluation_ouverte_aux_changements_d_heure(jour, heure, debut, fin):
    formation, derniere = _formation(date_fin=jour), _demi_journee(jour, heure)
    ouvert = [
        _ouverte(t, formation=formation, derniere=derniere)
        for t in (debut - SECONDE, debut, fin - SECONDE, fin)
    ]
    assert ouvert == [False, True, True, False]


@pytest.mark.parametrize(
    ("evaluation", "derniere"), [(_evaluation(), _demi_journee()), (None, None), (_evaluation(close_le=1), None)]
)
def test_evaluation_ouverte_exige_un_instant_avec_fuseau(evaluation, derniere):
    with pytest.raises(ValueError):
        fenetre.evaluation_ouverte(evaluation, _formation(), derniere, datetime(2027, 1, 12, 15, 0))


def test_derniere_demi_journee_par_le_debut_le_plus_tardif_quel_que_soit_l_ordre():
    # L'identifiant et l'heure seule donneraient une autre réponse : la date prime.
    matin_j2 = _demi_journee("2027-01-12", "09:00", identifiant=1)
    soir_j1 = _demi_journee("2027-01-11", "18:00", identifiant=3)
    matin_j1 = _demi_journee("2027-01-11", "09:00", identifiant=2)
    for ordre in ([matin_j2, soir_j1, matin_j1], [matin_j1, soir_j1, matin_j2], [soir_j1, matin_j2, matin_j1]):
        assert fenetre.derniere_demi_journee(ordre) is matin_j2
    apres_midi_j2 = _demi_journee("2027-01-12", "14:00", identifiant=4)
    # Même dernier jour, les deux ordres : `max` rend le premier ex aequo, un seul ordre ne prouve rien.
    for ordre in (
        [apres_midi_j2, matin_j2],
        [matin_j2, apres_midi_j2],
        [apres_midi_j2, soir_j1, matin_j2],
        [matin_j2, soir_j1, apres_midi_j2],
    ):
        assert fenetre.derniere_demi_journee(ordre) is apres_midi_j2
    assert fenetre.derniere_demi_journee([]) is None


@pytest.mark.parametrize("apres_midi_en_premier", [True, False])
def test_evaluation_fermee_au_debut_du_matin_du_dernier_jour_ouverte_a_celui_de_l_apres_midi(apres_midi_en_premier):
    matin = _demi_journee("2027-01-12", "09:00", identifiant=1)
    apres_midi = _demi_journee("2027-01-12", "14:00", identifiant=2)
    liste = [apres_midi, matin] if apres_midi_en_premier else [matin, apres_midi]
    derniere = fenetre.derniere_demi_journee(liste)
    assert not _ouverte(datetime(2027, 1, 12, 8, 0, tzinfo=UTC), derniere=derniere)  # 09:00 Paris
    assert _ouverte(datetime(2027, 1, 12, 13, 0, tzinfo=UTC), derniere=derniere)  # 14:00 Paris
