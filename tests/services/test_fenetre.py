"""Fenêtre du QR (M7) : déterministe, aux secondes près."""

from datetime import date, datetime, timedelta, timezone

import pytest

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


def _evaluation(close_le=None, ouverte=True):
    return Evaluation(1, JETON_EVALUATION, 1, close_le, ouverte)


def _formation(date_fin="2027-01-12", date_debut="2027-01-11"):
    return Formation(1, "Formation", date_debut, date_fin)


def _ouverte(instant, evaluation=None, formation=None):
    return fenetre.evaluation_ouverte(evaluation or _evaluation(), formation or _formation(), instant)


def test_evaluation_ouverte_jusqu_a_la_fin_de_date_fin():
    minuit = datetime(2027, 1, 12, 23, 0, tzinfo=UTC)  # 13/01 00:00 Paris (UTC+1)
    assert _ouverte(datetime(2027, 1, 11, 6, 0, tzinfo=UTC))
    assert _ouverte(minuit - SECONDE)  # date_fin 23:59:59 à Paris
    assert not _ouverte(minuit)
    assert not _ouverte(minuit + timedelta(days=30))


def test_evaluation_date_fin_reportee_reste_ouverte_jusqu_au_nouveau_dernier_jour():
    formation = _formation(date_fin="2027-01-15")
    assert _ouverte(datetime(2027, 1, 12, 23, 0, tzinfo=UTC), formation=formation)
    assert _ouverte(datetime(2027, 1, 15, 22, 59, 59, tzinfo=UTC), formation=formation)
    assert not _ouverte(datetime(2027, 1, 15, 23, 0, tzinfo=UTC), formation=formation)


def test_evaluation_fermee_avant_le_premier_jour_de_la_formation():
    minuit = datetime(2027, 1, 10, 23, 0, tzinfo=UTC)  # 11/01 00:00 Paris (UTC+1)
    assert not _ouverte(minuit - timedelta(days=30))
    assert not _ouverte(minuit - SECONDE)  # veille 23:59:59 à Paris
    assert _ouverte(minuit)
    assert _ouverte(minuit + SECONDE)


def test_evaluation_formation_entiere_reportee_fermee_jusqu_au_nouveau_premier_jour():
    formation = _formation(date_debut="2027-04-07", date_fin="2027-04-09")
    minuit = datetime(2027, 4, 6, 22, 0, tzinfo=UTC)  # 07/04 00:00 Paris (UTC+2)
    assert not _ouverte(datetime(2027, 1, 11, 13, 0, tzinfo=UTC), formation=formation)
    assert not _ouverte(minuit - SECONDE, formation=formation)
    assert _ouverte(minuit, formation=formation)


@pytest.mark.parametrize(
    ("jour", "debut"),
    [
        ("2027-07-13", datetime(2027, 7, 12, 22, 0, tzinfo=UTC)),  # été : Paris = UTC+2
        ("2027-03-28", datetime(2027, 3, 27, 23, 0, tzinfo=UTC)),  # jour du passage à l'heure d'été : minuit avant
        ("2027-03-29", datetime(2027, 3, 28, 22, 0, tzinfo=UTC)),  # lendemain du passage à l'heure d'été
        ("2027-10-31", datetime(2027, 10, 30, 22, 0, tzinfo=UTC)),  # jour du retour à l'heure d'hiver : minuit avant
        ("2027-11-01", datetime(2027, 10, 31, 23, 0, tzinfo=UTC)),  # lendemain du retour à l'heure d'hiver
    ],
)
def test_evaluation_premier_jour_aux_changements_d_heure(jour, debut):
    formation = _formation(date_debut=jour, date_fin=jour)
    assert [_ouverte(t, formation=formation) for t in (debut - SECONDE, debut)] == [False, True]


@pytest.mark.parametrize(
    "evaluation",
    [
        _evaluation(ouverte=False),  # jamais ouverte ou suspendue
        _evaluation(close_le=1, ouverte=False),
        _evaluation(close_le=2_000_000_000, ouverte=True),  # close : un état, pas une borne (seconde protection)
    ],
    ids=["non-ouverte", "close", "close-marquee-ouverte"],
)
def test_evaluation_fermee_selon_son_etat(evaluation):
    instant = datetime(2027, 1, 12, 15, 0, tzinfo=UTC)
    assert _ouverte(instant)  # témoin
    assert not _ouverte(instant, evaluation=evaluation)


def test_evaluation_non_creee_fermee():
    assert fenetre.evaluation_ouverte(None, _formation(), datetime(2027, 1, 12, 15, 0, tzinfo=UTC)) is False


@pytest.mark.parametrize(
    ("jour", "fin"),
    [
        ("2027-07-13", datetime(2027, 7, 13, 22, 0, tzinfo=UTC)),  # été : Paris = UTC+2
        ("2027-03-28", datetime(2027, 3, 28, 22, 0, tzinfo=UTC)),  # passage à l'heure d'été
        ("2027-10-31", datetime(2027, 10, 31, 23, 0, tzinfo=UTC)),  # retour à l'heure d'hiver
    ],
)
def test_evaluation_ouverte_aux_changements_d_heure(jour, fin):
    formation = _formation(date_fin=jour)
    assert [_ouverte(t, formation=formation) for t in (fin - SECONDE, fin)] == [True, False]


@pytest.mark.parametrize("evaluation", [_evaluation(), None, _evaluation(close_le=1, ouverte=False)])
def test_evaluation_ouverte_exige_un_instant_avec_fuseau(evaluation):
    with pytest.raises(ValueError):
        fenetre.evaluation_ouverte(evaluation, _formation(), datetime(2027, 1, 12, 15, 0))
